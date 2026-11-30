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
    result.raise_for_status()


def main():
    import psycopg

    from .delivery import tick

    store.initialize()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as lock:
        if not lock.execute("SELECT pg_try_advisory_lock(47388513)").fetchone()[0]:
            return
        while True:
            with town.transaction() as q:
                if not q(
                    "SELECT 1 FROM discord_deliveries WHERE kind='hd' AND done=0"
                ).fetchone():
                    return
            tick(render_worker=True)
            time.sleep(4)


if __name__ == "__main__":
    main()
