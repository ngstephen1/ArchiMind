"""Same-origin local demo or authenticated hosted API."""

import asyncio
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from archimind.studio.contracts import StudioError

from . import decision_review, designer_chair, photo_concept, photo_layout, render_queue
from . import service as db
from .design import digest, validate_home
from .service_drawings import service_study


def identity(request):
    origin = request.headers.get("origin")
    if os.getenv("TOWN_MODE") == "local":
        if request.url.hostname not in {"localhost", "127.0.0.1"} or (
            origin and origin != str(request.base_url).rstrip("/")
        ):
            raise db.Problem("Local access only.", 403)
        return "local-designer"
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise db.Problem("Sign in to design.", 401)
    req = urllib.request.Request(
        os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/user",
        headers={"Authorization": auth, "apikey": os.environ["SUPABASE_ANON_KEY"]},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)["id"]
    except urllib.error.HTTPError:
        raise db.Problem("Sign in again.", 401) from None
    except OSError:
        raise db.Problem("Sign-in service unavailable.", 503) from None


def handle(request, data):
    path = request.path_params.get("path", "").split("/")
    if path[0] == "guest":
        from . import guest

        return guest.handle(request, path[1:], data)
    owner = identity(request)
    if (
        len(path) == 4
        and path[0] == "projects"
        and path[2] == "room-photo"
        and request.method == "GET"
        and os.getenv("TOWN_MODE") == "local"
    ):
        with db.transaction() as q:
            head = db.project(q, owner, path[1])
            home = db.revision(q, path[1], head) if head else {}
            if not any(
                x["photo_sha256"] == path[3]
                for x in home.get("photo_home", {}).get("sources", [])
            ):
                raise db.Problem("Room source unavailable.", 404)
            row = q(
                "SELECT jpeg FROM town_private_room_images WHERE project=? AND hash=?",
                (path[1], path[3]),
            ).fetchone()
            if row:
                return Response(
                    content=bytes(row[0]),
                    media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store"},
                )
            raise db.Problem("Room source unavailable.", 404)
    if path == ["designer-chairs"] and request.method == "GET":
        return {"chairs": designer_chair.chair_options()}
    if path == ["bedroom-collection"] and request.method == "GET":
        return {"concepts": designer_chair.chair_options(collection=True)}
    if path == ["projects"] and request.method == "POST":
        return db.create(owner)
    if (
        path == ["showcase-project"]
        and request.method == "POST"
        and os.getenv("TOWN_MODE") == "local"
    ):
        static = Path(os.getenv("TOWN_STATIC", ""))
        available = [
            json.loads(source.read_text())
            for name in ("showcase.json", "furnished-showcase.json")
            if (source := static / name).is_file()
        ]
        if not available:
            raise db.Problem("Rebuild the local Town to edit its showcase.", 503)
        home = next(
            (home for home in available if data == {"home_id": home["id"]}), None
        )
        if (
            not home
            or digest({k: v for k, v in home.items() if k != "id"}) != home["id"]
        ):
            raise db.Problem("The showcase has changed. Reload the house.", 409)
        validate_home(home)
        return db.create(owner, home=home)
    if path == ["jobs"] and request.method == "POST":
        return db.enqueue(owner, db.Request.model_validate(data))
    if len(path) == 3 and path[0] == "projects" and path[2] == "decision-review":
        if request.method == "POST":
            return decision_review.check(
                owner, path[1], decision_review.ReviewRequest.model_validate(data)
            )
        with db.transaction() as q:
            db.project(q, owner, path[1])
        return {
            kind: decision_review.settings(kind)[0] for kind in decision_review.RUBRICS
        }
    if (
        len(path) == 3
        and path[0] == "projects"
        and path[2] == "bookmark-photo"
        and request.method == "POST"
    ):
        from . import bookmarks

        blender = render_queue.configuration()
        if not blender:
            raise db.Problem(
                "A local Blender renderer is required for a photographic view.", 503
            )
        n = data["revision"]
        with db.transaction() as q:
            views = bookmarks.handle(q, owner, path[1], "GET", {})["views"]
            pose = next((v for v in views if v == data.get("pose")), None)
            if pose is None:
                raise db.Problem("Reopen the saved bookmark before rendering.", 409)
            home = db.revision(q, path[1], n)
        image = bookmarks.photograph(
            {"project": path[1], "revision": n, "home": home}, pose, blender
        )
        return FileResponse(image, media_type="image/png")
    if len(path) >= 3 and path[0] == "projects" and path[2] == "render":
        blender = render_queue.configuration()
        if blender is None:
            raise db.Problem("Configure a local Blender renderer.", 503)
        p = path[1]
        n = int(request.query_params.get("revision", "0"))
        if n <= 0:
            raise db.Problem("Select an applied revision.")
        with db.transaction() as q:
            db.project(q, owner, p)
            home = db.revision(q, p, n)
        if home.get("photo_home"):
            raise db.Problem(
                "For a photo home, enter a room, bookmark its view, and choose Town / Blender in Compare.",
                409,
            )
        snapshot = {"project": p, "revision": n, "home": home}
        if len(path) == 3 and request.method == "GET":
            return render_queue.describe(snapshot, blender)
        if len(path) == 3 and request.method == "POST":
            return render_queue.request(snapshot, blender, data.get("stage"))
        if len(path) == 5 and request.method == "GET":
            asset = render_queue.asset(snapshot, blender, path[3], path[4])
            return FileResponse(asset, filename=asset.name)
        raise db.Problem("Render action unavailable.", 404)
    with db.transaction() as q:
        if (
            len(path) == 4
            and path[0] == "projects"
            and path[2] == "furniture-edit"
            and path[3] in {"preview", "apply"}
            and request.method == "POST"
        ):
            from . import furniture_edit

            return furniture_edit.request(q, owner, path[1], data, path[3] == "apply")
        if (
            len(path) == 4
            and path[0] == "projects"
            and path[2] == "partition"
            and path[3] in {"preview", "apply"}
            and request.method == "POST"
        ):
            from . import renovation

            base = db.project(q, owner, path[1])
            if not base or base != data.get("base"):
                raise db.Problem("Reopen the latest saved revision.", 409)
            try:
                home, summary = renovation.edit(db.revision(q, path[1], base), data)
                result = designer_chair.finish_preview(
                    q, owner, path[1], base, home, data, path[3] == "apply"
                )
                return {**result, "summary": summary}
            except ValueError as exc:
                raise db.Problem(str(exc)) from exc
        if (
            len(path) == 4
            and path[0] == "projects"
            and path[2] == "room-edit"
            and path[3] in {"preview", "apply"}
            and request.method == "POST"
        ):
            from . import dining_edit, study_edit

            base = db.project(q, owner, path[1])
            if not base or data.get("base") != base:
                raise db.Problem(
                    "Reopen the latest saved revision before editing.", 409
                )
            message = data.get("message")
            if not isinstance(message, str) or len(message) > 300:
                raise db.Problem("Enter a room edit of up to 300 characters.")
            applying = path[3] == "apply"
            if applying and not isinstance(data.get("preview_id"), str):
                raise db.Problem("Preview this edit first.", 409)
            home = db.revision(q, path[1], base)
            module = study_edit if "study" in message.lower() else dining_edit
            try:
                home, summary = module.edit(home, message)
                result = designer_chair.finish_preview(
                    q, owner, path[1], base, home, data, applying
                )
            except ValueError as exc:
                raise db.Problem(str(exc)) from exc
            return {**result, "summary": summary}
        if (
            len(path) == 4
            and path[0] == "projects"
            and path[2] == "finish"
            and path[3] in {"preview", "apply"}
            and request.method == "POST"
        ):
            from . import scoped_finish

            return scoped_finish.change(q, owner, path[1], data, path[3] == "apply")
        if len(path) == 3 and path[0] == "projects" and path[2] == "bookmarks":
            from . import bookmarks

            return bookmarks.handle(q, owner, path[1], request.method, data)
        if (
            len(path) == 3
            and path[0] == "projects"
            and path[2] == "service-study"
            and request.method == "GET"
        ):
            p = path[1]
            db.project(q, owner, p)
            n = int(request.query_params.get("revision", "0"))
            if n < 1:
                raise db.Problem("Select a saved revision.")
            home = db.revision(q, p, n)
            if not home.get("service_layout"):
                raise db.Problem(
                    "This revision has no kitchen and bathroom fixture program.", 404
                )
            return {"home_id": home["id"], "drawings": service_study(p, n, home)}
        if (
            len(path) == 4
            and path[0] == "projects"
            and path[2]
            in {"designer-chair", "bedroom-collection", "chair-pullout", "chair-chat"}
            and path[3] in {"preview", "apply"}
            and request.method == "POST"
        ):
            if path[2] == "chair-chat":
                return designer_chair.chair_chat(
                    q, owner, path[1], data, apply=path[3] == "apply"
                )
            if path[2] == "chair-pullout":
                return designer_chair.chair_pullout(
                    q, owner, path[1], data, apply=path[3] == "apply"
                )
            return designer_chair.chair_change(
                q,
                owner,
                path[1],
                data,
                apply=path[3] == "apply",
                collection=path[2] == "bedroom-collection",
            )
        if len(path) == 2 and path[0] == "projects" and request.method == "GET":
            p = path[1]
            head = db.project(q, owner, p)
            n = int(request.query_params.get("revision", head))
            return {
                "project": p,
                "revision": n,
                "head": head,
                "history": [
                    {
                        "base": base,
                        "status": status,
                        "message": json.loads(raw).get("message", ""),
                    }
                    for base, status, raw in q(
                        "SELECT base,status,request FROM jobs WHERE project=? AND owner=? AND base<=? ORDER BY created DESC,id DESC LIMIT 20",
                        (p, owner, n),
                    )
                ],
                "latest_job": next(
                    (
                        r[0]
                        for r in q(
                            "SELECT id FROM jobs WHERE project=? AND owner=? AND base=? ORDER BY created DESC,id DESC LIMIT 1",
                            (p, owner, n),
                        )
                    ),
                    None,
                ),
                "home": db.revision(q, p, n) if n else None,
            }
        if (
            len(path) == 3
            and path[0] == "projects"
            and path[2] == "undo"
            and request.method == "POST"
        ):
            p = path[1]
            base = data["base"]
            db.project(q, owner, p)
            if base < 2:
                raise db.Problem("No earlier applied home.")
            return db.apply(q, owner, p, base, db.revision(q, p, base - 1))
        if path[0] == "jobs" and len(path) in (2, 3):
            db.expire_jobs(q, int(time.time()))
            row = q(
                "SELECT project,base,status,result FROM jobs WHERE id=? AND owner=?",
                (path[1], owner),
            ).fetchone()
            if not row:
                raise db.Problem("Job unavailable.", 404)
            p, base, status, result = row
            result = json.loads(result) if result else None
            if path[-1] == "events" and request.method == "GET":
                after = int(request.query_params.get("after", "0"))
                events = [
                    json.loads(r[0])
                    for r in q(
                        "SELECT payload FROM job_events WHERE job=? AND seq>? ORDER BY seq",
                        (path[1], after),
                    )
                ]
                message = json.loads(
                    q("SELECT request FROM jobs WHERE id=?", (path[1],)).fetchone()[0]
                )["message"]
                return {
                    "events": events,
                    "status": status,
                    "message": message,
                    "base": base,
                }
            if len(path) == 2 and request.method == "GET":
                return {"status": status, "result": result}
            if request.method == "POST" and path[-1] == "cancel":
                q(
                    "UPDATE jobs SET status='cancelled',result=NULL WHERE id=? AND status IN ('queued','running','ready')",
                    (path[1],),
                )
                return {"cancelled": True}
            if (
                request.method == "POST"
                and path[-1] == "furniture"
                and status == "ready"
            ):
                from .furnishing import swap_draft_furniture

                index = data["index"]
                if type(index) is not int or not 0 <= index < len(result):
                    raise db.Problem("Choose a valid layout index.")
                if (
                    db.project(q, owner, p) != base
                    or result[index]["id"] != data["home_id"]
                ):
                    raise db.Problem(
                        "The furniture proposal changed. Reopen the layout.", 409
                    )
                try:
                    updated = swap_draft_furniture(
                        result[index],
                        data["room"],
                        data["furniture_id"],
                        data["asset_id"],
                    )
                except ValueError as exc:
                    raise db.Problem(str(exc)) from None
                q("UPDATE jobs SET result=? WHERE id=?", (json.dumps(result), path[1]))
                return {"home": updated}
            if request.method == "POST" and path[-1] == "apply" and status == "ready":
                index = data.get("index")
                if type(index) is not int or not 0 <= index < len(result):
                    raise db.Problem("Choose a valid layout index.")
                candidate = result[index]
                if "home_id" in data and candidate["id"] != data["home_id"]:
                    raise db.Problem(
                        "The furniture proposal changed. Reopen the layout.", 409
                    )
                if (
                    candidate.get("evidence", {})
                    .get("furniture_catalog", {})
                    .get("missing_required")
                ):
                    raise db.Problem(
                        "Resolve the missing required furniture before applying this layout.",
                        409,
                    )
                return db.apply(q, owner, p, base, candidate)
    raise db.Problem("Unavailable action.", 404)


async def api(request: Request):
    try:
        photo_action = request.path_params.get("path")
        multi_photo = photo_action in {"photo-home", "photo-home-suggest"}
        concept = photo_action in {"photo-concept", "photo-layout"}
        if concept or multi_photo:
            if os.getenv("TOWN_MODE") != "local" or request.method != "POST":
                raise db.Problem("Photo concepts require the local Town studio.", 404)
            identity(request)
            if (
                request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                raise db.Problem("Use the Town image form.", 415)
        limit = 12000
        if concept:
            limit = (8 if photo_action == "photo-layout" else 4) * 1024 * 1024
        if multi_photo:
            limit = 12 * 1024 * 1024
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > limit:
                raise db.Problem("Request too large.", 413)
        data = json.loads(body) if body else {}
        if not isinstance(data, dict):
            raise ValueError
        if multi_photo:
            from . import photo_home

            if photo_action == "photo-home":
                result = await asyncio.to_thread(
                    photo_home.save, identity(request), data
                )
            else:
                result = await asyncio.to_thread(photo_home.suggest, data)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        if concept:
            action = (
                photo_layout.draft
                if photo_action == "photo-layout"
                else photo_concept.restyle
            )
            result = await asyncio.to_thread(action, data)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        result = await asyncio.to_thread(handle, request, data)
        return result if isinstance(result, Response) else JSONResponse(result)
    except db.Problem as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    except StudioError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except (KeyError, ValueError, ValidationError, TypeError):
        return JSONResponse({"error": "Invalid design request."}, status_code=400)


async def health(request):
    return JSONResponse({"status": "ok"})


routes = [
    Route("/health", health),
    Route("/api/{path:path}", api, methods=["GET", "POST"]),
]
if os.getenv("TOWN_STATIC"):
    routes.append(
        Mount("/", StaticFiles(directory=Path(os.environ["TOWN_STATIC"]), html=True))
    )
app = Starlette(routes=routes)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("TOWN_ORIGIN", "http://localhost:8790")],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)
