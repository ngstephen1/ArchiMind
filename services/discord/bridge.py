"""OpenClaw authenticates transport. Town owns accounts, geometry, and revisions."""

import asyncio
import base64
import hmac
import json
import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from archimind.town import (
    decision_review,
    designer_chair,
    dining_edit,
    photo_layout,
    study_edit,
)
from archimind.town import service as town
from archimind.town.brief_review import WIDTH
from archimind.town.design import Brief, generate, interpret_offline, validate_home
from archimind.town.room_photos import prepare_photo

from . import store

API = "https://discord.com/api/v10"
HERE = Path(__file__).resolve().parent
LOG = logging.getLogger(__name__)


def discord(method, path, **kwargs):
    result = httpx.request(
        method,
        API + path,
        headers={"Authorization": "Bot " + os.environ["DISCORD_BOT_TOKEN"]},
        timeout=18,
        **kwargs,
    )
    result.raise_for_status()
    return result.json() if result.content else {}


def send(channel, text, nonce):
    return discord(
        "POST",
        f"/channels/{channel}/messages",
        json={
            "content": text,
            "allowed_mentions": {"parse": []},
            "nonce": nonce,
            "enforce_nonce": True,
        },
    )


def read_attachment(a):
    u = urlsplit(a["url"])
    if (
        u.scheme != "https"
        or u.netloc != "cdn.discordapp.com"
        or not u.path.startswith(("/attachments/", "/ephemeral-attachments/"))
        or a["size"] > 8 * 1024 * 1024
    ):
        raise town.Problem("Use a Discord image attachment under 8 MiB.")
    with httpx.stream("GET", a["url"], timeout=15) as resp:
        resp.raise_for_status()
        data = bytearray()
        for chunk in resp.iter_bytes():
            data.extend(chunk)
            if len(data) > 8 * 1024 * 1024:
                raise town.Problem("Photo exceeds 8 MiB.")
    return prepare_photo(bytes(data))


def intake(message, project, thread):
    attachments = message.get("attachments", [])
    if len(attachments) != 1:
        raise town.Problem("Upload one room photo at a time.")
    digest, jpeg = read_attachment(attachments[0])
    with town.transaction() as q:
        count = q(
            "SELECT count(*) FROM discord_photos WHERE project=?", (project,)
        ).fetchone()[0]
        if count >= 4:
            raise town.Problem("This pilot accepts four room photos per project.")
        q(
            "INSERT INTO discord_photos VALUES(?,?,?) ON CONFLICT(project,digest) DO NOTHING",
            (project, digest, jpeg),
        )
        q(
            "INSERT INTO discord_photo_sources VALUES(?,?,?) ON CONFLICT(project,digest) DO NOTHING",
            (project, digest, thread + "/" + message["id"]),
        )
    return "Saved the room photo as a private reference. Which furniture must stay? To send up to three photos to OpenAI for a furniture inventory, type ‘review photos 3 x 4 m’ with your measured width and depth."


def guest(actor, text):
    if os.getenv("ARCHIMIND_ENABLE_OPENAI_STUDIO") != "1":
        return "Live chat is disabled. Type ‘link Town’ to work with a saved design."
    with town.transaction() as q:
        now = int(time.time())
        q("DELETE FROM discord_usage WHERE at<?", (now - 86400,))
        count = q(
            "SELECT count(*) FROM discord_usage WHERE actor<>'photo-review' AND actor NOT LIKE 'link:%'"
        ).fetchone()[0]
        last = q(
            "SELECT max(at) FROM discord_usage WHERE actor=?", (actor,)
        ).fetchone()[0]
        if count >= int(os.getenv("DISCORD_DAILY_CHAT_LIMIT", "60")) or (
            last and last > now - 10
        ):
            return "The chat allowance is cooling down. You can still type ‘link Town’ to open your design thread."
        q("INSERT INTO discord_usage VALUES(?,?)", (actor, now))
    from openai import OpenAI

    result = OpenAI(timeout=20, max_retries=0).responses.create(
        model=os.getenv("DISCORD_CHAT_MODEL", "gpt-4.1-mini"),
        store=False,
        max_output_tokens=220,
        instructions="You are ArchiMind, an interior design assistant. Answer this room-design question concisely. Ask for a useful measurement if needed. You have no site survey or saved design in this chat. To upload a photo or save a design the user types link Town. Never claim an action was performed.",
        input=text[:1800],
    )
    return (
        result.output_text[:1700]
        or "Which room or furniture arrangement would you like to change?"
    )


PHOTO_LIMIT = "The daily photo review allowance is used. Your photos remain available."


def photo_quota_used(q):
    day = int(time.time()) - 86400
    return (
        q(
            "SELECT COUNT(*) FROM discord_usage WHERE actor='photo-review' AND at>?",
            (day,),
        ).fetchone()[0]
        >= 3
    )


def work(thread, actor, message, *, review_attachment=None):
    msg = message["id"]
    brief_text = message.get("content", "").strip()
    text = " ".join(brief_text.split())
    # Town's existing live worker interprets free-form briefs outside the save transaction.
    folded = text.casefold()
    chair_command = re.fullmatch(
        r"(?:move|pull|slide) (?:the |this )?(?:bedroom )?(?:desk )?chair (?:back )?(?:30 ?cm|300 ?mm|0\.3 ?m) away from the desk[.!]?",
        folded,
    )
    if "\n" in brief_text and any(
        "\n" in match[0] for match in re.finditer(WIDTH, brief_text, re.I)
    ):
        return "Please put each passage instruction and its complete measurement on one line, for example ‘Keep a 90 cm passage’. Then resend your brief so Town can distinguish it from furniture dimensions."
    if folded.startswith("review photos"):
        size = re.fullmatch(
            r"review photos (\d+(?:\.\d+)?) ?(?:x|×) ?(\d+(?:\.\d+)?) ?m", folded
        )
        if not size:
            return "To send up to three saved room photos to OpenAI for a furniture inventory, type ‘review photos 3 x 4 m’ using your measured width and depth."
        with town.transaction() as q:
            _, project, _ = store.binding(q, thread, actor)
            prior = q(
                "SELECT response FROM discord_receipts WHERE message=? AND thread=?",
                (msg, thread),
            ).fetchone()
            if prior:
                return prior[0]
            if photo_quota_used(q):
                return PHOTO_LIMIT
            if review_attachment is None:
                rows = q(
                    "SELECT p.jpeg,s.message,p.digest FROM discord_photos p LEFT JOIN discord_photo_sources s ON s.project=p.project AND s.digest=p.digest WHERE p.project=?",
                    (project,),
                ).fetchall()
                rows = sorted(
                    rows,
                    key=lambda row: (
                        int(row[1].split("/")[-1]) if row[1] else 0,
                        row[2],
                    ),
                )[:3]
            else:
                rows = []
            if not rows and review_attachment is None:
                return "Attach a room photo in this thread before requesting its inventory."
            if any(not 1.5 <= float(v) <= 15 for v in size.groups()):
                return "Enter measured room sides between 1.5 and 15 m."
        if review_attachment is not None:
            digest, jpeg = read_attachment(review_attachment)
            rows = [(jpeg, None, digest)]
        with town.transaction() as q:
            store.binding(q, thread, actor)
            prior = q(
                "SELECT response FROM discord_receipts WHERE message=? AND thread=?",
                (msg, thread),
            ).fetchone()
            if prior:
                return prior[0]
            if photo_quota_used(q):
                return PHOTO_LIMIT
            q(
                "INSERT INTO discord_usage VALUES(?,?)",
                ("photo-review", int(time.time())),
            )
        study = photo_layout.draft(
            {
                "width": float(size[1]),
                "depth": float(size[2]),
                "consent": True,
                "photos": [base64.b64encode(bytes(row[0])).decode() for row in rows],
            }
        )
        items = ", ".join(
            f"{item['label']} (photo {item['photo']})" for item in study["furniture"]
        )
        answer = f"Photo inventory for your {size[1]} × {size[2]} m room: {items or 'no identifiable pieces'}. {study['uncertainty']} Confirm dimensions of pieces you want to keep."[
            :1800
        ]
        sources = [
            f"Photo {i}: "
            + (
                f"https://discord.com/channels/{os.getenv('DISCORD_ALLOWED_GUILD_IDS')}/{message_id}"
                if message_id and "/" in message_id
                else (
                    f"attached image {digest[:8]}"
                    if review_attachment is not None
                    else f"saved reference {digest[:8]}"
                )
            )
            for i, (_, message_id, digest) in enumerate(rows, 1)
        ]
        answer = answer[:1500] + "\n" + "\n".join(sources)
        with town.transaction() as q:
            q(
                "INSERT INTO discord_receipts VALUES(?,?,?) ON CONFLICT(message) DO NOTHING",
                (msg, thread, answer),
            )
        return answer
    design_request = re.search(
        r"\b(?:design|propose|create|arrange|rearrange|add|move|make|seat)\b", folded
    ) and not folded.startswith(
        (
            "why ",
            "how much",
            "how far",
            "how many",
            "what changed",
            "what did",
            "does ",
            "is ",
            "will the ",
            "will my ",
            "will this ",
        )
    )
    if (
        not design_request
        and not message.get("attachments")
        and ("?" in text or folded.startswith(("why ", "explain ", "measure ")))
    ):
        with town.transaction() as q:
            _, project, head = store.binding(q, thread, actor)
            if not head:
                return "Approve a design first so I can measure the selected revision."
            home = town.revision(q, project, head)
            prev = town.revision(q, project, head - 1) if head > 1 else None
        facts = decision_review.evidence(home, head, prev)
        answer = [f"Saved revision {head}."]
        gap = facts["bedroom_footprints"]
        if gap and ("chair" in folded or "desk" in folded):
            answer.append(
                f"The modeled footprint gap between {gap['chair_id']} and {gap['desk_id']} is {round(1000 * gap['footprint_gap_m'])} mm. Chair fit also needs the desk's clear underside height and width."
            )
        if "window" in folded or "daylight" in folded:
            for name, distance in facts.get(
                "bedroom_desk_to_window_centers_m", {}
            ).items():
                answer.append(
                    f"The Belaya desk center is {distance:g} m from {name}'s center in plan. Screen glare needs an on-site check."
                )
        if "changed" in folded or "move" in folded:
            if "chair_displacement_m" in facts:
                answer.append(
                    f"The bedroom chair moved {round(1000 * facts['chair_displacement_m'])} mm since revision {head - 1}."
                )
        if len(answer) == 1:
            answer.append(
                "I can check bedroom chair-to-desk spacing, the desk-to-window distance, or the last chair move. Which measurement would help?"
            )
        return " ".join(answer)
    study_move = folded.removeprefix("propose ").startswith(
        (
            "move the study folio table and chair together",
            "move the study table and chair together",
        )
    )
    broad_study_move = (
        folded.removeprefix("propose ").startswith("move the study ") and not study_move
    )
    if (
        not message.get("attachments")
        and folded
        not in {"approve", "render", "render hd", "full-quality render", "help"}
        and not chair_command
        and not study_move
        and (
            broad_study_move or not folded.startswith(("confirm ", "seat ", "propose "))
        )
    ):
        with town.transaction() as q:
            owner, project, head = store.binding(q, thread, actor)
        job = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL, "https://discord.com/channels/" + thread + "/" + msg
            )
        )
        req = town.Request(
            id=job,
            project=project,
            base=head,
            brief=Brief(),
            message=brief_text[:1800],
            live=True,
            agent_team=True,
        )
        with town.transaction() as q:
            town.enqueue(owner, req, existing_transaction=q)
            if (
                not store.newer_proposal(q, thread, msg)
                and not q(
                    "SELECT 1 FROM discord_deliveries WHERE message=?", (msg,)
                ).fetchone()
            ):
                q("UPDATE discord_spaces SET proposed=NULL WHERE thread=?", (thread,))
            store.queue(q, msg, thread, project, head, "job")
        return "Town is reviewing your brief. I’ll post its floor plan or clarification in this thread."
    with town.transaction() as q:
        old = q(
            "SELECT response FROM discord_receipts WHERE message=? AND thread=?",
            (msg, thread),
        ).fetchone()
        if old:
            return old[0]
        if re.fullmatch(r"confirm [a-f0-9]{16}", text, re.I):
            store.activate(q, thread, actor, text.split()[1].lower())
            answer = "Town linked. Attach a room photo, or type ‘propose quiet study’ to see a furnished concept. Type ‘approve’ only when you want to save it."
        else:
            owner, project, head = store.binding(q, thread, actor)
            saved = town.revision(q, project, head) if head else None
            if message.get("attachments"):
                answer = None
            elif text.lower() == "approve":
                n = store.approve(q, thread, actor, msg)
                answer = f"Saved revision {n}. Preparing your floor-plan preview."
            elif text.lower() in {"render", "render hd", "full-quality render"}:
                if not head:
                    raise town.Problem("Approve a design first.")
                other = q(
                    "SELECT message FROM discord_deliveries WHERE project=? AND revision=? AND kind='hd' AND done>=0",
                    (project, head),
                ).fetchone()
                if other:
                    answer = (
                        f"Revision {head} already has a render request in this thread."
                    )
                else:
                    if (
                        q(
                            "SELECT count(*) FROM discord_deliveries WHERE done=0 AND kind='hd'"
                        ).fetchone()[0]
                        >= 3
                    ):
                        raise town.Problem(
                            "The render queue is full. Your design is saved.", 429
                        )
                    since = str(
                        (int(time.time() * 1000) - 30 * 86400000 - 1420070400000) << 22
                    )
                    if (
                        q(
                            "SELECT count(*) FROM discord_deliveries WHERE kind='hd' AND message>=?",
                            (since,),
                        ).fetchone()[0]
                        >= 12
                    ):
                        raise town.Problem(
                            "The pilot has used its twelve full renders for this 30-day period.",
                            429,
                        )
                    store.queue(q, msg, thread, project, head, "hd")
                    answer = f"Requested a full-quality render of revision {head}."
            elif (
                chair_command
                or text.lower().startswith("propose ")
                or re.match(r"^(seat|move) ", text, re.I)
            ):
                if store.newer_proposal(q, thread, msg):
                    return "A newer proposal already exists in this thread."
                brief = (
                    brief_text.split(maxsplit=1)[1]
                    if folded.startswith("propose ")
                    else brief_text
                )
                if chair_command:
                    proposed = designer_chair.chair_pullout(
                        q, owner, project, {"base": head}, apply=False
                    )["home"]
                    description = "Pulled the bedroom desk chair 300 mm away from the Belaya desk in the proposed layout."
                elif saved and re.match(r"^(seat|move the study)", brief, re.I):
                    edit = (
                        study_edit.edit
                        if "study" in brief.lower()
                        else dining_edit.edit
                    )
                    proposed, description = edit(saved, brief)
                else:
                    parsed = interpret_offline(Brief(), brief)
                    proposed = generate(parsed, saved)[0]
                    description = f"Modeled {len(proposed['rooms'])} rooms on a {parsed.width:g} × {parsed.depth:g} m lot; requested passage {parsed.passage_m:g} m."
                validate_home(proposed)
                q(
                    "UPDATE discord_spaces SET proposed=?,base=? WHERE thread=?",
                    (json.dumps(proposed), head, thread),
                )
                answer = (
                    description
                    + " Review the proposed floor plan. Type ‘approve’ to save or submit a different proposal."
                )
                # Freeze this particular proposal so another edit cannot change the preview.
                q("INSERT INTO discord_drafts VALUES(?,?)", (msg, json.dumps(proposed)))
                store.queue(q, msg, thread, project, head, "draft")
            else:
                return "Use ‘propose quiet study’, ‘propose bright study’, ‘approve’, or ‘render hd’. For a saved salon, try ‘Seat six at one table in the salon’. To keep an existing desk, share its width, depth and clear underside height."
        if answer is not None:
            q("INSERT INTO discord_receipts VALUES(?,?,?)", (msg, thread, answer))
            return answer
    return intake(message, project, thread)


def process(channel, msg):
    parent = os.environ["DISCORD_ALLOWED_CHANNEL_IDS"]
    guild = os.environ["DISCORD_ALLOWED_GUILD_IDS"]
    meta = discord("GET", f"/channels/{channel}")
    private = (
        meta.get("type") == 12
        and meta.get("parent_id") == parent
        and not meta.get("thread_metadata", {}).get("invitable", True)
    )
    if meta.get("guild_id") != guild or not (private or channel == parent):
        return ""
    m = discord("GET", f"/channels/{channel}/messages/{msg}")
    if m["author"].get("bot") or m.get("webhook_id") or m["channel_id"] != channel:
        return ""
    actor = m["author"]["id"]
    if private:
        with town.transaction() as q:
            if not q(
                "SELECT 1 FROM discord_spaces WHERE thread=? AND actor=?",
                (channel, actor),
            ).fetchone():
                return ""
        return work(channel, actor, m)
    if m.get("attachments"):
        return "Please type ‘link Town’, then share your photo in the linked private thread."
    if m.get("content", "").strip().lower() in {
        "link town",
        "start design",
        "restart link",
    }:
        with town.transaction() as q:
            now = int(time.time())
            pending = q(
                "SELECT thread,challenge FROM discord_spaces WHERE actor=? AND owner IS NULL AND expires>? ORDER BY expires DESC LIMIT 1",
                (actor, now),
            ).fetchone()
            if pending and m["content"].strip().lower() != "restart link":
                return f"Continue in <#{pending[0]}>. If you lost the confirmation, type ‘restart link’ here for a fresh link."
            key = "link:" + actor
            if (
                q(
                    "SELECT count(*) FROM discord_usage WHERE actor=? AND at>?",
                    (key, now - 3600),
                ).fetchone()[0]
                >= 3
            ):
                return "You have started three links this hour. Continue in your existing private thread or try again later."
            q("INSERT INTO discord_usage VALUES(?,?)", (key, now))
        # Only invite the requester; disable member invites on the new private thread.
        if pending:
            tid = pending[0]
        else:
            t = discord(
                "POST",
                f"/channels/{parent}/threads",
                json={
                    "name": "ArchiMind design",
                    "type": 12,
                    "invitable": False,
                    "auto_archive_duration": 1440,
                },
            )
            if (
                t.get("type") != 12
                or t.get("parent_id") != parent
                or t["thread_metadata"].get("invitable", True)
            ):
                raise town.Problem(
                    "Discord did not create the requested private thread.", 503
                )
            tid = t["id"]
            discord("PUT", f"/channels/{tid}/thread-members/{actor}")
        token = store.invite(tid, actor)
        send(
            tid,
            "Sign in to Town, then enter the confirmation here. "
            + os.environ["ARCHIMIND_LINK_ORIGIN"].rstrip("/")
            + "/link#"
            + token,
            msg,
        )
        return "Your private design thread is ready: <#" + tid + ">."
    return guest(actor, m.get("content", ""))


def event(data):
    c, m = data.get("conversation", ""), data.get("message", "")
    if not all(isinstance(s, str) and re.fullmatch(r"\d{15,21}", s) for s in [c, m]):
        raise town.Problem("Invalid Discord message.")
    try:
        return process(c, m)
    except ValueError as e:
        return str(e)[:1200]
    except town.Problem as e:
        return str(e)


async def inbound(req):
    if not hmac.compare_digest(
        req.headers.get("authorization", ""),
        "Bearer " + os.environ["ARCHIMIND_BRIDGE_TOKEN"],
    ):
        return JSONResponse({}, status_code=403)
    return JSONResponse({"text": await asyncio.to_thread(event, await req.json())})


async def link(req):
    html = (
        (HERE / "link.html")
        .read_text()
        .replace("__SUPABASE__", json.dumps(os.environ["SUPABASE_URL"]))
        .replace("__ANON__", json.dumps(os.environ["SUPABASE_ANON_KEY"]))
    )
    return HTMLResponse(
        html,
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
        },
    )


async def confirm(req):
    from archimind.town.api import identity

    if req.headers.get("origin") != os.environ[
        "ARCHIMIND_LINK_ORIGIN"
    ] or not req.headers.get("authorization", "").startswith("Bearer "):
        return JSONResponse({}, status_code=403)
    try:
        user = await asyncio.to_thread(identity, req)
        data = await req.json()
        code = await asyncio.to_thread(
            store.browser_confirm, data["token"], user, data.get("project") or None
        )
        return JSONResponse({"code": code}, headers={"Cache-Control": "no-store"})
    except town.Problem as e:
        return JSONResponse({"error": str(e)}, status_code=e.status)


@asynccontextmanager
async def lifespan(app):
    store.initialize()
    from .delivery import loop

    job = asyncio.create_task(loop())
    try:
        yield
    finally:
        job.cancel()


app = Starlette(
    routes=[
        Route("/event", inbound, methods=["POST"]),
        Route("/link", link),
        Route("/confirm", confirm, methods=["POST"]),
        Route("/health", lambda req: JSONResponse({"status": "ok"})),
    ],
    lifespan=lifespan,
)
