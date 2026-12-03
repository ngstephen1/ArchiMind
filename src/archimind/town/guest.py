"""Anonymous conference sessions, private capabilities and bounded durable design work."""

import hashlib
import hmac
import json
import os
import secrets
import time
from uuid import UUID, uuid4

from starlette.responses import JSONResponse, Response

from . import service as db

TABLES = {
    "guest_sessions": """id TEXT PRIMARY KEY, owner_hash TEXT NOT NULL, view_hash TEXT NOT NULL,
        peer_hash TEXT NOT NULL, created BIGINT NOT NULL""",
    "guest_tasks": """session TEXT NOT NULL REFERENCES guest_sessions(id) ON DELETE CASCADE,
        id TEXT NOT NULL, seq INTEGER NOT NULL, base INTEGER NOT NULL, request TEXT NOT NULL,
        status TEXT NOT NULL, claim TEXT, updated BIGINT NOT NULL, events TEXT NOT NULL,
        spec TEXT, home TEXT, error TEXT, render_tries INTEGER NOT NULL DEFAULT 0,
        png BYTEA, pdf BYTEA, PRIMARY KEY(session,id), UNIQUE(session,seq)""",
    "guest_ai_reservations": "id TEXT PRIMARY KEY, created BIGINT NOT NULL",
}
NO_CACHE = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}
SESSION_DAYS = 14
MAX_PROVIDER_CALLS = 100


def enabled():
    return os.getenv("TOWN_GUEST_ENABLED") == "1"


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def events_append(events, stage, message):
    return json.dumps(
        [
            *json.loads(events),
            {"stage": stage, "message": message, "at": int(time.time())},
        ]
    )


def new_session(peer):
    now = int(time.time())
    owner, viewer = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    sid = str(uuid4())
    with db.transaction() as q:
        cutoff = now - SESSION_DAYS * 86400
        # SQLite installations may have foreign keys disabled.
        q(
            "DELETE FROM guest_tasks WHERE session IN (SELECT id FROM guest_sessions WHERE created < ?)",
            (cutoff,),
        )
        q("DELETE FROM guest_sessions WHERE created < ?", (cutoff,))
        count = q(
            "SELECT COUNT(*) FROM guest_sessions WHERE created >= ?", (now - 3600,)
        ).fetchone()[0]
        at_peer = q(
            "SELECT COUNT(*) FROM guest_sessions WHERE created >= ? AND peer_hash=?",
            (now - 3600, fingerprint(peer)),
        ).fetchone()[0]
        if count >= 200 or at_peer >= 60:
            raise db.Problem("Guest session capacity reached. Try again later.", 429)
        q(
            "INSERT INTO guest_sessions VALUES (?,?,?,?,?)",
            (sid, fingerprint(owner), fingerprint(viewer), fingerprint(peer), now),
        )
    return {"session": sid, "owner_token": owner, "view_token": viewer}


def access(q, sid, token):
    row = q(
        "SELECT owner_hash,view_hash FROM guest_sessions WHERE id=? AND created>=?",
        (sid, int(time.time()) - SESSION_DAYS * 86400),
    ).fetchone()
    digest = fingerprint(token)
    if row and hmac.compare_digest(digest, row[0]):
        return True
    if row and hmac.compare_digest(digest, row[1]):
        return False
    raise db.Problem("Design link unavailable or expired.", 404)


def retry_used(events):
    return any(event["stage"] == "export_retry" for event in json.loads(events))


def retry_exports(q, sid, number):
    row = q(
        "SELECT id,status,events FROM guest_tasks WHERE session=? AND base=? AND home IS NOT NULL",
        (sid, number - 1),
    ).fetchone()
    if not row:
        raise db.Problem("Saved revision unavailable.", 404)
    job, status, events = row
    if retry_used(events) and status != "failed":
        return  # A repeated POST cannot enqueue another export batch.
    if status != "failed" or retry_used(events):
        raise db.Problem("No export retry is available for this revision.", 409)
    q(
        """UPDATE guest_tasks SET status='rendering',error=NULL,claim=NULL,
        render_tries=0,updated=?,events=? WHERE session=? AND id=?""",
        (
            int(time.time()),
            events_append(
                events, "export_retry", "Retrying exports from the saved revision."
            ),
            sid,
            job,
        ),
    )


def conversation(q, sid):
    rows = q(
        """SELECT seq,request,events,base,home IS NOT NULL
        FROM guest_tasks WHERE session=? ORDER BY seq""",
        (sid,),
    ).fetchall()
    return [
        {
            "turn": seq,
            "prompt": json.loads(request)["prompt"],
            "reply": json.loads(events)[-1]["message"],
            "revision": base + 1 if saved else None,
        }
        for seq, request, events, base, saved in rows
    ]


def describe(q, sid, owner, known_revision=0):
    task = q(
        "SELECT status,events,error,request FROM guest_tasks WHERE session=? ORDER BY seq DESC LIMIT 1",
        (sid,),
    ).fetchone()
    row = q(
        "SELECT base, CASE WHEN base+1=? THEN NULL ELSE home END, (png IS NOT NULL), (pdf IS NOT NULL) FROM guest_tasks WHERE session=? AND home IS NOT NULL ORDER BY base DESC,seq DESC LIMIT 1",
        (known_revision, sid),
    ).fetchone()
    number = row[0] + 1 if row else 0
    events = json.loads(task[1]) if task else []
    error = task[2] if task else None
    if not owner:
        for event in events:
            if event["stage"] in {"clarification", "failed"}:
                event["message"] = "The owner needs to review this request."
        if error:
            error = "The owner needs to review this request."
    exports = q(
        "SELECT base,status,events FROM guest_tasks WHERE session=? AND home IS NOT NULL",
        (sid,),
    ).fetchall()
    return {
        "session": sid,
        "can_edit": owner,
        "conversation": conversation(q, sid) if owner else [],
        "revision": number,
        "remaining_edits": max(
            0,
            MAX_PROVIDER_CALLS
            - q("SELECT COUNT(*) FROM guest_ai_reservations").fetchone()[0],
        )
        if owner
        else 0,
        "status": task[0] if task else "empty",
        "events": events,
        "render_progress": events[-1].get("samples_percent")
        if events and task[0] == "rendering"
        else None,
        "error": error,
        "exports": {
            str(base + 1): {
                "status": status,
                "can_retry": owner and status == "failed" and not retry_used(log),
            }
            for base, status, log in exports
        },
        "home": json.loads(row[1]) if row and row[1] else None,
        "home_unchanged": bool(row and number == known_revision),
        "last_request": json.loads(task[3]) if owner and task else None,
        "outputs": {"render": bool(row and row[2]), "book": bool(row and row[3])},
    }


def allowance(q):
    # Reserve $1 for each single, bounded, fixed-model request. Charges remain
    # reserved on errors or expiry; immortal reservations contain no personal data.
    used = q("SELECT COUNT(*) FROM guest_ai_reservations").fetchone()[0]
    if used >= MAX_PROVIDER_CALLS:
        raise db.Problem("The conference guest AI allowance is exhausted.", 429)


def submit(q, sid, action, data):
    if set(data) - {"id", "prompt", "base", "example"}:
        raise db.Problem("Unrecognized design input.")
    if not isinstance(data.get("id"), str):
        raise db.Problem("A request ID is required.")
    job = str(UUID(data["id"]))
    prompt = data.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 1800:
        raise db.Problem("Enter a design request of up to 1,800 characters.")
    base = data.get("base")
    if (
        type(base) is not int
        or base < 0
        or (base == 0) != (action == "design")
        or base > MAX_PROVIDER_CALLS
    ):
        raise db.Problem("Select the correct saved design revision.", 409)
    example = data.get("example")
    if example not in {None, "", "glass-hall", "split-level"}:
        raise db.Problem("Example unavailable.")
    raw = json.dumps(
        {"base": base, "prompt": prompt.strip(), "example": example or None},
        sort_keys=True,
    )
    existing = q(
        "SELECT request FROM guest_tasks WHERE session=? AND id=?", (sid, job)
    ).fetchone()
    if existing:
        if raw != existing[0]:
            raise db.Problem("Request ID is already in use.", 409)
        return
    if (
        os.getenv("ARCHIMIND_ENABLE_OPENAI_STUDIO") != "1"
        or not os.getenv("OPENAI_API_KEY", "").strip()
    ):
        raise db.Problem("Live guest design is unavailable.", 503)
    state = describe(q, sid, True, base)
    if state["revision"] != base:
        raise db.Problem(
            "A newer revision was saved. Refresh and apply your request to the latest design.",
            409,
        )
    if state["status"] in {"queued", "interpreting", "planning"}:
        raise db.Problem("A design is already in progress.", 409)
    now = int(time.time())
    allowance(q)
    seq = q(
        "SELECT COALESCE(MAX(seq),0)+1 FROM guest_tasks WHERE session=?", (sid,)
    ).fetchone()[0]
    q("INSERT INTO guest_ai_reservations VALUES (?,?)", (str(uuid4()), now))
    events = events_append("[]", "queued", "Design request received.")
    q(
        "INSERT INTO guest_tasks(session,id,seq,base,request,status,updated,events) VALUES(?,?,?,?,?,'queued',?,?)",
        (sid, job, seq, base, raw, now, events),
    )


def valid_revision(value):
    return (
        value.isascii()
        and value.isdecimal()
        and len(value) <= 9
        and not value.startswith("0")
    )


def handle(request, path, data):
    if not enabled():
        raise db.Problem("Guest demo unavailable.", 404)
    post = request.method == "POST"
    if (
        post
        and request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/json"
    ):
        raise db.Problem("Use JSON for guest requests.", 415)
    if path == ["session"] and post:
        if data:
            raise db.Problem("Unexpected session options.")
        return JSONResponse(
            new_session(request.client.host if request.client else "unknown"),
            headers=NO_CACHE,
        )
    if not path or len(path[0]) != 36:
        raise db.Problem("Design link unavailable.", 404)
    sid = path[0]
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer ") or not 40 <= len(auth[7:]) <= 128:
        raise db.Problem("A private design link is required.", 401)
    with db.transaction() as q:
        owner = access(q, sid, auth[7:])
        if len(path) == 1 and not post:
            known = request.query_params.get("known_revision", "")
            return JSONResponse(
                describe(q, sid, owner, int(known) if valid_revision(known) else 0),
                headers=NO_CACHE,
            )
        if len(path) == 2 and post and path[1] in {"design", "edit"}:
            if not owner:
                raise db.Problem("This link is for viewing and downloading.", 403)
            submit(q, sid, path[1], data)
            return JSONResponse(
                describe(q, sid, owner), status_code=202, headers=NO_CACHE
            )
        if (
            post
            and len(path) == 4
            and path[1] == "revisions"
            and valid_revision(path[2])
            and path[3] == "retry-exports"
        ):
            if not owner:
                raise db.Problem("This link is for viewing and downloading.", 403)
            if data:
                raise db.Problem("The export retry only uses the saved revision.")
            retry_exports(q, sid, int(path[2]))
            return JSONResponse(
                describe(q, sid, owner), status_code=202, headers=NO_CACHE
            )
        if (
            not post
            and len(path) in (3, 4)
            and path[1] == "revisions"
            and valid_revision(path[2])
        ):
            kind = path[3] if len(path) == 4 else "home"
            columns = {"home": "home", "render.png": "png", "book.pdf": "pdf"}
            if kind in columns:
                row = q(
                    "SELECT "
                    + columns[kind]
                    + " FROM guest_tasks WHERE session=? AND base=? AND home IS NOT NULL ORDER BY seq DESC LIMIT 1",
                    (sid, int(path[2]) - 1),
                ).fetchone()
                if row and row[0] is not None:
                    if kind == "home":
                        return JSONResponse(
                            {"revision": int(path[2]), "home": json.loads(row[0])},
                            headers=NO_CACHE,
                        )
                    media = "image/png" if kind == "render.png" else "application/pdf"
                    return Response(
                        bytes(row[0]),
                        media_type=media,
                        headers={
                            **NO_CACHE,
                            "Content-Disposition": f'inline; filename="ArchiMind-r{path[2]}-{kind}"',
                        },
                    )
        raise db.Problem("Design output unavailable.", 404)
