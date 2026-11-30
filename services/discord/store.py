"""Town ownership, short-lived linking proofs and durable Discord deliveries."""

import hashlib
import json
import secrets
import time
import uuid

from archimind.town import service as town

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS discord_shown (message TEXT PRIMARY KEY, after_id TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS discord_render_attempts (message TEXT PRIMARY KEY, attempts INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS discord_render_wake (message TEXT PRIMARY KEY, retry_at BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS discord_drafts (message TEXT PRIMARY KEY, home TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS discord_spaces (thread TEXT PRIMARY KEY, actor TEXT NOT NULL, owner TEXT, project TEXT, challenge TEXT UNIQUE, expires BIGINT, confirm TEXT, candidate TEXT, proposed TEXT, base INTEGER)",
    "CREATE TABLE IF NOT EXISTS discord_receipts (message TEXT PRIMARY KEY, thread TEXT NOT NULL, response TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS discord_photo_sources (project TEXT NOT NULL, digest TEXT NOT NULL, message TEXT NOT NULL, PRIMARY KEY(project,digest))",
    "CREATE TABLE IF NOT EXISTS discord_photos (project TEXT NOT NULL, digest TEXT NOT NULL, jpeg BYTEA NOT NULL, PRIMARY KEY(project,digest))",
    "CREATE TABLE IF NOT EXISTS discord_deliveries (message TEXT PRIMARY KEY, thread TEXT NOT NULL, project TEXT NOT NULL, revision INTEGER NOT NULL, kind TEXT NOT NULL, anchor TEXT, done INTEGER DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS discord_usage (actor TEXT NOT NULL, at BIGINT NOT NULL)",
]


def initialize():
    town.initialize()
    with town.transaction() as q:
        for sql in SCHEMA:
            q(sql)
            if town.os.getenv("DATABASE_URL"):
                name = sql.split()[5]
                q(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
                q(f"REVOKE ALL ON {name} FROM PUBLIC, anon, authenticated")


def hashed(value):
    return hashlib.sha256(value.encode()).hexdigest()


def invite(thread, actor):
    token = secrets.token_urlsafe(32)
    with town.transaction() as q:
        row = q(
            "SELECT actor,owner FROM discord_spaces WHERE thread=?", (thread,)
        ).fetchone()
        if row and (row[0] != actor or row[1]):
            raise town.Problem("This thread already belongs to a designer.", 403)
        q(
            "INSERT INTO discord_spaces(thread,actor,challenge,expires) VALUES(?,?,?,?) ON CONFLICT(thread) DO UPDATE SET challenge=excluded.challenge,expires=excluded.expires,confirm=NULL,candidate=NULL",
            (thread, actor, hashed(token), int(time.time()) + 900),
        )
    return token


def browser_confirm(token, owner, project=None):
    code = secrets.token_hex(8)
    with town.transaction() as q:
        if project:
            town.project(q, owner, project)
        row = q(
            "UPDATE discord_spaces SET challenge=NULL, candidate=?,project=?,confirm=? WHERE challenge=? AND expires>? AND owner IS NULL RETURNING thread",
            (owner, project, hashed(code), hashed(token), int(time.time())),
        ).fetchone()
        if not row:
            raise town.Problem("Link expired or already used.", 410)
    return code


def activate(q, thread, actor, code):
    row = q(
        "SELECT candidate,project FROM discord_spaces WHERE thread=? AND actor=? AND confirm=? AND expires>? AND owner IS NULL",
        (thread, actor, hashed(code), int(time.time())),
    ).fetchone()
    if not row:
        raise town.Problem(
            "The confirmation does not match this person and thread.", 403
        )
    owner, project = row
    if not project:
        project = str(uuid.uuid4())
        q("INSERT INTO projects VALUES(?,?,0)", (project, owner))
    town.project(q, owner, project)
    q(
        "UPDATE discord_spaces SET owner=?,project=?,confirm=NULL,candidate=NULL WHERE thread=?",
        (owner, project, thread),
    )
    return project


def binding(q, thread, actor):
    row = q(
        "SELECT owner,project FROM discord_spaces WHERE thread=? AND actor=?",
        (thread, actor),
    ).fetchone()
    if not row or not row[0]:
        raise town.Problem("Link Town in your private design thread first.", 403)
    return (*row, town.project(q, *row))


def newer_proposal(q, thread, message):
    return q(
        "SELECT 1 FROM discord_deliveries WHERE thread=? AND kind IN ('job','draft') "
        "AND (length(message)>length(?) OR (length(message)=length(?) AND message>?)) LIMIT 1",
        (thread, message, message, message),
    ).fetchone()


def queue(q, message, thread, project, revision, kind):
    q(
        "INSERT INTO discord_deliveries(message,thread,project,revision,kind) VALUES(?,?,?,?,?) ON CONFLICT(message) DO NOTHING",
        (message, thread, project, revision, kind),
    )


def approve(q, thread, actor, message):
    owner, project, head = binding(q, thread, actor)
    row = q(
        "SELECT base,proposed FROM discord_spaces WHERE thread=?", (thread,)
    ).fetchone()
    if not row[1] or row[0] != head:
        raise town.Problem("Ask for a new proposal for the current revision.", 409)
    latest = q(
        "SELECT d.done,COALESCE(s.after_id,d.anchor) FROM discord_deliveries d LEFT JOIN discord_shown s ON s.message=d.message WHERE d.thread=? AND d.revision=? AND d.kind IN ('job','draft') ORDER BY length(d.message) DESC,d.message DESC LIMIT 1",
        (thread, head),
    ).fetchone()
    if not latest or latest[0] != 1 or not latest[1] or int(message) <= int(latest[1]):
        raise town.Problem(
            "Wait for the latest proposed floor plan, then reply ‘approve’.", 409
        )
    new = town.apply(q, owner, project, head, json.loads(row[1]))
    q("UPDATE discord_spaces SET proposed=NULL WHERE thread=?", (thread,))
    queue(q, message, thread, project, new["revision"], "preview")
    return new["revision"]
