"""Deliver only to the recorded private thread. Edit a stable message on retry."""

import asyncio
import json
import logging
import os
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

from archimind.town import render_queue
from archimind.town import service as town

from . import store
from .book_attachment import LIMIT, attachment
from .bridge import discord, process, send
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
                if town.project(q, owner[0], project) != n or store.newer_proposal(
                    q, thread, message
                ):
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
            if name.endswith(".pdf"):
                files.append((name, attachment(f)))
                continue
            if f.stat().st_size > LIMIT:
                raise ValueError(
                    "This render exceeds the pilot Discord attachment limit."
                )
            files.append((name, f.read_bytes()))
    else:
        frame = None
        if previous:
            frame = tuple(max(previous[k], home[k]) for k in ("width", "depth"))
            files.append(
                ("before.png", draw_plan(previous, f"Before · revision {n - 1}", frame))
            )
        title = (
            "Proposed design" if kind in {"draft", "job"} else f"After · revision {n}"
        )
        files.append(("plan.png", draw_plan(home, title, frame)))
        if kind in {"job", "draft"}:
            caption = "Proposed floor plan. Reply ‘approve’ to save this design."
    payload = {
        "content": caption + "\n" + marker,
        "allowed_mentions": {"parse": []},
        "attachments": [{"id": i, "filename": f[0]} for i, f in enumerate(files)],
    }
    posted = None
    if not files:
        discord("PATCH", f"/channels/{thread}/messages/{anchor}", json=payload)
    else:
        posted = discord(
            "PATCH",
            f"/channels/{thread}/messages/{anchor}",
            data={"payload_json": json.dumps(payload)},
            files={f"files[{i}]": f for i, f in enumerate(files)},
        )
    with town.transaction() as q:
        if (
            kind in {"job", "draft"}
            and files
            and posted
            and posted.get("edited_timestamp")
        ):
            observed = datetime.fromisoformat(
                posted["edited_timestamp"].replace("Z", "+00:00")
            )
            # Ignore approvals from the millisecond containing the upload itself.
            after_id = str(
                ((int(observed.timestamp() * 1000) + 1 - 1420070400000) << 22) - 1
            )
            q(
                "INSERT INTO discord_shown VALUES(?,?) ON CONFLICT(message) DO UPDATE SET after_id=excluded.after_id",
                (message, after_id),
            )
        q("UPDATE discord_deliveries SET done=1 WHERE message=?", (message,))


def tick(*, render_worker=False):
    with town.transaction() as q:
        rows = q(
            "SELECT message,thread,project,revision,kind,anchor FROM discord_deliveries WHERE done=0 "
            + ("AND kind='hd' " if render_worker else "")
            + "ORDER BY message LIMIT 12"
        ).fetchall()
    for row in rows:
        try:
            if (
                row[4] == "hd"
                and os.getenv("ARCHIMIND_RENDER_JOB")
                and not render_worker
            ):
                from .render_worker import wake

                wake(row[0])
            else:
                deliver(row)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {403, 404}:
                missing_anchor = (
                    exc.response.status_code == 404
                    and exc.response.json().get("code") == 10008
                )
                with town.transaction() as q:
                    if missing_anchor:
                        q(
                            "UPDATE discord_deliveries SET anchor=NULL WHERE message=?",
                            (row[0],),
                        )
                    else:
                        q(
                            "UPDATE discord_deliveries SET done=-1 WHERE message=?",
                            (row[0],),
                        )
            else:
                log.warning(
                    "Discord delivery pending (HTTP %s)", exc.response.status_code
                )
        except ValueError as exc:
            with town.transaction() as q:
                rec = q(
                    "SELECT anchor FROM discord_deliveries WHERE message=?", (row[0],)
                ).fetchone()
            with town.transaction() as q:
                q("UPDATE discord_deliveries SET done=-1 WHERE message=?", (row[0],))
            if (
                rec
                and rec[0]
                and "privacy" not in str(exc)
                and "link unavailable" not in str(exc)
            ):
                try:
                    discord(
                        "PATCH",
                        f"/channels/{row[1]}/messages/{rec[0]}",
                        json={"content": str(exc), "allowed_mentions": {"parse": []}},
                    )
                except httpx.HTTPError:
                    log.warning("Could not update the failed delivery receipt")
        except Exception as e:
            log.warning("Delivery pending (%s)", type(e).__name__)


def recover_approvals():
    """Recover a recent explicit approval missed while the gateway was reconnecting."""
    cutoff = str((int(time.time() * 1000) - 15 * 60000 - 1420070400000) << 22)
    with town.transaction() as q:
        drafts = q(
            "SELECT s.thread,s.actor,MAX(d.anchor) FROM discord_spaces s "
            "JOIN discord_deliveries d ON d.thread=s.thread AND d.revision=s.base "
            "WHERE s.proposed IS NOT NULL AND d.kind IN ('draft','job') "
            "AND d.done=1 AND d.anchor IS NOT NULL GROUP BY s.thread,s.actor",
        ).fetchall()
    for thread, actor, anchor in drafts:
        try:
            recent = discord("GET", f"/channels/{thread}/messages?limit=30")
        except httpx.HTTPStatusError as exc:
            if (
                exc.response.status_code == 404
                and exc.response.json().get("code") == 10003
            ):
                with town.transaction() as q:
                    q(
                        "UPDATE discord_spaces SET proposed=NULL WHERE thread=?",
                        (thread,),
                    )
            continue
        latest = next((m for m in recent if m["author"]["id"] == actor), None)
        if (
            not latest
            or latest["content"].strip().lower() != "approve"
            or int(latest["id"]) < int(cutoff)
            or int(latest["id"]) <= int(anchor)
        ):
            continue
        with town.transaction() as q:
            seen = q(
                "SELECT 1 FROM discord_receipts WHERE message=?", (latest["id"],)
            ).fetchone()
        if not seen:
            try:
                process(thread, latest["id"])
            except town.Problem:
                continue  # Pending, superseded or earlier than the actual upload.


async def loop():
    last_check = 0.0
    while True:
        try:
            await asyncio.to_thread(tick)
            if time.monotonic() - last_check > 60:
                last_check = time.monotonic()
                await asyncio.to_thread(recover_approvals)
        except Exception as e:
            log.warning("Delivery poll failed (%s)", type(e).__name__)
        await asyncio.sleep(8)
