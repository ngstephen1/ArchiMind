"""Deliver only to the recorded private thread. Edit a stable message on retry."""

import asyncio
import json
import logging
import os
import shutil
import uuid
from pathlib import Path

from archimind.town import render_queue
from archimind.town import service as town

from .bridge import discord, send
from .plan_image import draw_plan

log = logging.getLogger(__name__)


def deliver(row):
    message, thread, project, n, kind, anchor = row
    meta = discord("GET", f"/channels/{thread}")
    if (
        meta.get("type") != 12
        or meta.get("parent_id") != os.environ["DISCORD_ALLOWED_CHANNEL_IDS"]
        or meta.get("guild_id") != os.environ["DISCORD_ALLOWED_GUILD_IDS"]
        or meta.get("thread_metadata", {}).get("invitable", True)
    ):
        raise ValueError("Thread privacy could not be confirmed.")
    with town.transaction() as q:
        owner = q(
            "SELECT owner FROM discord_spaces WHERE thread=? AND project=?",
            (thread, project),
        ).fetchone()
        if not owner:
            raise ValueError("Town link unavailable.")
        town.project(q, owner[0], project)
        if kind == "job":
            job = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    "https://discord.com/channels/" + thread + "/" + message,
                )
            )
            rec = q(
                "SELECT status,result FROM jobs WHERE id=? AND owner=? AND project=?",
                (job, owner[0], project),
            ).fetchone()
            if not rec or rec[0] in {"queued", "running"}:
                return
            results = json.loads(rec[1]) if rec[1] else None
            if rec[0] == "ready" and results:
                home = results[0]
                # An older job must never overwrite a proposal for a newer saved revision.
                if town.project(q, owner[0], project) != n:
                    home = None
                    note = "Your project has changed. Request a new proposal for the latest revision."
                else:
                    q(
                        "UPDATE discord_spaces SET proposed=?,base=? WHERE thread=?",
                        (json.dumps(home), n, thread),
                    )
            else:
                home = None
                note = (
                    results
                    if isinstance(results, str)
                    else "Town could not produce a proposal. The saved design is unchanged."
                )
        elif kind == "draft":
            home = json.loads(
                q(
                    "SELECT home FROM discord_drafts WHERE message=?", (message,)
                ).fetchone()[0]
            )
        else:
            home = town.revision(q, project, n)
        previous = (
            town.revision(q, project, n - 1) if kind == "preview" and n > 1 else None
        )
    marker = f"ArchiMind receipt {message}"
    if not anchor:
        # Recover a successful send whose response was lost, even after nonce expiry.
        cursor = message
        bot = discord("GET", "/users/@me")["id"]
        while True:
            batch = discord(
                "GET", f"/channels/{thread}/messages?after={cursor}&limit=100"
            )
            anchor = next(
                (
                    v["id"]
                    for v in batch
                    if v["author"]["id"] == bot and marker in v["content"]
                ),
                None,
            )
            if anchor or len(batch) < 100:
                break
            cursor = max((v["id"] for v in batch), key=int)
        if not anchor:
            anchor = send(thread, f"{marker} · Preparing your {kind}.", message)["id"]
        with town.transaction() as q:
            q(
                "UPDATE discord_deliveries SET anchor=? WHERE message=?",
                (anchor, message),
            )
    files = []
    caption = (
        f"Revision {n} · "
        + os.environ["TOWN_ORIGIN"]
        + f"/?project={project}&revision={n}"
    )
    if kind == "job" and home is None:
        caption = note
    elif kind == "hd":
        blender = shutil.which(os.getenv("TOWN_BLENDER_BIN", "blender"))
        if not blender:
            raise ValueError(
                "The Blender worker is unavailable. Your saved revision is safe."
            )
        snapshot = {"project": project, "revision": n, "home": home}
        for stage in ["proof", "hd"]:
            status = render_queue.describe(snapshot, Path(blender))[stage]
            if status["state"] in {"failed", "blocked"}:
                raise ValueError(status.get("phase", "Render failed."))
            if status["state"] != "ready":
                if status["state"] == "idle":
                    render_queue.request(snapshot, Path(blender), stage)
                return
        for name in ["bedroom-desk.png", "Client-Book.pdf"]:
            f = render_queue.asset(snapshot, Path(blender), "hd", name)
            if f.stat().st_size > 9 * 1024 * 1024:
                raise ValueError(
                    "This render exceeds the pilot Discord attachment limit."
                )
            files.append((name, f.read_bytes()))
    else:
        if previous:
            files.append(
                ("before.png", draw_plan(previous, f"Before · revision {n - 1}"))
            )
        title = (
            "Proposed design" if kind in {"draft", "job"} else f"After · revision {n}"
        )
        files.append(("plan.png", draw_plan(home, title)))
        if kind in {"job", "draft"}:
            caption = "Proposed floor plan. Reply ‘approve’ to save this design."
    payload = {
        "content": caption + "\n" + marker,
        "allowed_mentions": {"parse": []},
        "attachments": [{"id": i, "filename": f[0]} for i, f in enumerate(files)],
    }
    if not files:
        discord("PATCH", f"/channels/{thread}/messages/{anchor}", json=payload)
    else:
        discord(
            "PATCH",
            f"/channels/{thread}/messages/{anchor}",
            data={"payload_json": json.dumps(payload)},
            files={f"files[{i}]": f for i, f in enumerate(files)},
        )
    with town.transaction() as q:
        q("UPDATE discord_deliveries SET done=1 WHERE message=?", (message,))


def tick():
    with town.transaction() as q:
        rows = q(
            "SELECT message,thread,project,revision,kind,anchor FROM discord_deliveries WHERE done=0 ORDER BY message LIMIT 12"
        ).fetchall()
    for row in rows:
        try:
            deliver(row)
        except ValueError as exc:
            with town.transaction() as q:
                rec = q(
                    "SELECT anchor FROM discord_deliveries WHERE message=?", (row[0],)
                ).fetchone()
            if (
                rec
                and rec[0]
                and "privacy" not in str(exc)
                and "link unavailable" not in str(exc)
            ):
                discord(
                    "PATCH",
                    f"/channels/{row[1]}/messages/{rec[0]}",
                    json={"content": str(exc), "allowed_mentions": {"parse": []}},
                )
            with town.transaction() as q:
                q("UPDATE discord_deliveries SET done=-1 WHERE message=?", (row[0],))
        except Exception as e:
            log.warning("Delivery pending (%s)", type(e).__name__)


async def loop():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception as e:
            log.warning("Delivery poll failed (%s)", type(e).__name__)
        await asyncio.sleep(8)
