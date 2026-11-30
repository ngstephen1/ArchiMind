"""Wake a bounded Cloud Run job; keep Blender off the Discord gateway."""

import os
import time

import httpx

from archimind.town import service as town

from . import store


def wake(message):
    # A lost Run API acknowledgment can start another job. The worker lock
    # below prevents it from computing or posting the same render twice.
    now = int(time.time())
    with town.transaction() as q:
        claimed = q(
            "INSERT INTO discord_render_wake VALUES(?,?) ON CONFLICT(message) "
            "DO UPDATE SET retry_at=excluded.retry_at WHERE discord_render_wake.retry_at<=? RETURNING message",
            (message, now + 600, now),
        ).fetchone()
        if not claimed:
            return
        attempts = q(
            "INSERT INTO discord_render_attempts VALUES(?,1) ON CONFLICT(message) "
            "DO UPDATE SET attempts=discord_render_attempts.attempts+1 RETURNING attempts",
            (message,),
        ).fetchone()[0]
    if attempts > 3:
        raise ValueError(
            "The render worker could not complete this request after three starts. Your saved revision and preview are available."
        )
    auth = httpx.get(
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
        headers={"Metadata-Flavor": "Google"},
        timeout=5,
    )
    auth.raise_for_status()
    name = os.environ["ARCHIMIND_RENDER_JOB"]
    result = httpx.post(
        f"https://run.googleapis.com/v2/{name}:run",
        headers={"Authorization": "Bearer " + auth.json()["access_token"]},
        json={},
        timeout=20,
    )
    if result.is_error:
        raise RuntimeError(f"Render worker launch returned HTTP {result.status_code}")


def main():
    import psycopg

    from .delivery import tick

    store.initialize()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as lock:
        if not lock.execute("SELECT pg_try_advisory_lock(47388513)").fetchone()[0]:
            return
        while True:
            with town.transaction() as q:
                # An active worker extends the lease so the gateway never starts a
                # second billable task just because a healthy HD render takes time.
                q(
                    "UPDATE discord_render_wake SET retry_at=? WHERE message IN "
                    "(SELECT message FROM discord_deliveries WHERE done=0 AND kind='hd')",
                    (int(time.time()) + 600,),
                )
                if not q(
                    "SELECT 1 FROM discord_deliveries WHERE kind='hd' AND done=0"
                ).fetchone():
                    return
            tick(render_worker=True)
            time.sleep(4)


if __name__ == "__main__":
    main()
