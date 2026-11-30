import copy
import io
import json

import pytest
from PIL import Image

from archimind.town import service as town
from services.discord import bridge, delivery, store


def test_two_designers_keep_revisions_and_delivery_on_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "db"))
    monkeypatch.setenv("TOWN_ORIGIN", "https://town.example")
    monkeypatch.setenv("DISCORD_ALLOWED_GUILD_IDS", "guild")
    monkeypatch.setenv("DISCORD_ALLOWED_CHANNEL_IDS", "lobby")
    store.initialize()
    for i in (1, 2):
        thread, actor, owner = (f"thread{i}", f"actor{i}", f"owner{i}")
        token = store.invite(thread, actor)
        code = store.browser_confirm(token, owner)
        with pytest.raises(town.Problem):
            store.browser_confirm(token, "wrong")
        with pytest.raises(town.Problem), town.transaction() as q:
            store.activate(q, thread, "other", code)
        bridge.work(thread, actor, {"id": f"confirm{i}", "content": "confirm " + code})
        proposed = bridge.work(
            thread, actor, {"id": f"draft{i}", "content": "propose quiet study"}
        )
        assert "floor plan" in proposed
        with town.transaction() as q:
            q(
                "UPDATE discord_deliveries SET done=1,anchor=? WHERE thread=?",
                ("100", thread),
            )
        msg = {"id": str(110 + i), "content": "approve"}
        assert bridge.work(thread, actor, msg) == bridge.work(thread, actor, msg)
        with pytest.raises(town.Problem), town.transaction() as q:
            store.binding(q, thread, "other")
        with town.transaction() as q:
            _, project, revision = store.binding(q, thread, actor)
            assert revision == 1
            with pytest.raises(town.Problem):
                town.project(q, "wrong", project)
    store.initialize()
    channels = {}

    def transport(method, path, **kw):
        if path == "/users/@me":
            return {"id": "bot"}
        _, _, room, *rest = path.split("/")
        if not rest:
            return {
                "type": 12,
                "guild_id": "guild",
                "parent_id": "lobby",
                "thread_metadata": {"invitable": False},
            }
        if method == "GET":
            return list(channels.get(room, {}).values())
        anchor = rest[-1]
        png = kw["files"]["files[0]"][1]
        assert Image.open(io.BytesIO(png)).format == "PNG"
        channels[room][anchor]["content"] = json.loads(kw["data"]["payload_json"])[
            "content"
        ]

    def send(room, text, nonce):
        m = {"id": nonce, "content": text, "author": {"id": "bot"}}
        channels.setdefault(room, {})[nonce] = m
        return m

    monkeypatch.setattr(delivery, "discord", transport)
    monkeypatch.setattr(delivery, "send", send)
    delivery.tick()
    original = copy.deepcopy(channels)
    store.initialize()
    delivery.tick()
    assert original == channels and len(channels) == 2
    assert "revision=1" in channels["thread1"]["111"]["content"]
    assert (
        channels["thread1"]["111"]["content"] != channels["thread2"]["112"]["content"]
    )


def test_saved_chair_proposal_and_measurement(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "town"))
    store.initialize()
    code = store.browser_confirm(store.invite("private", "tester"), "owner")

    def say(i, text):
        return bridge.work("private", "tester", {"id": str(i), "content": text})

    say(1, "confirm " + code)
    say(2, "propose\nquiet study")
    with town.transaction() as q:
        q("UPDATE discord_deliveries SET done=1,anchor=message WHERE message='2'")
    say(3, "approve")
    assert "60 mm" in say(4, "Will the chair fit the desk?")
    assert "300 mm" in say(5, "Move the bedroom desk chair 30 cm away from the desk")
    assert "60 mm" in say(6, "Will the chair fit the desk?")
    with town.transaction() as q:
        q("UPDATE discord_deliveries SET done=1,anchor=message WHERE message='5'")
    say(7, "approve")
    response = say(8, "What changed when I moved the chair?")
    assert "revision 2" in response and "300 mm" in response and "360 mm" in response


def test_gateway_restart_recovers_only_a_new_private_approval(tmp_path, monkeypatch):
    import time

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "town"))
    store.initialize()
    thread, actor = "design-thread", "visitor"
    code = store.browser_confirm(store.invite(thread, actor), "owner")
    bridge.work(thread, actor, {"id": "link", "content": "confirm " + code})
    stamp = (int(time.time() * 1000) - 1420070400000) << 22
    bridge.work(thread, actor, {"id": str(stamp), "content": "propose quiet study"})
    with town.transaction() as q:
        q("UPDATE discord_deliveries SET done=1,anchor=?", (str(stamp + 1),))
    current = {"id": str(stamp + 2), "content": "approve", "author": {"id": actor}}
    monkeypatch.setattr(delivery, "discord", lambda *args: [current])
    recovered = []

    def process(t, m):
        recovered.append((t, m))
        return bridge.work(t, actor, current)

    monkeypatch.setattr(delivery, "process", process)
    current["author"]["id"] = "someone else"
    delivery.recover_approvals()
    assert not recovered
    current["author"]["id"] = actor
    delivery.recover_approvals()
    delivery.recover_approvals()
    assert recovered == [(thread, current["id"])]


def test_photo_review_requires_owner_dimensions_and_source(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "town"))
    store.initialize()
    code = store.browser_confirm(store.invite("thread", "actor"), "owner")
    bridge.work("thread", "actor", {"id": "link", "content": "confirm " + code})

    def check(actor, text):
        return bridge.work("thread", actor, {"id": "review", "content": text})

    assert "measured" in check("actor", "review photos")
    with pytest.raises(town.Problem):
        check("someone else", "review photos 3 x 4 m")
    assert "Attach" in check("actor", "review photos 3 x 4 m")
    with town.transaction() as q:
        _, project, _ = store.binding(q, "thread", "actor")
        q("INSERT INTO discord_photos VALUES(?,?,?)", (project, "source", b"sample"))
    with pytest.raises(town.Problem, match="8 MiB"):
        bridge.work(
            "thread",
            "actor",
            {"id": "bad", "content": "review photos 3 x 4 m"},
            review_attachment={
                "url": "https://cdn.discordapp.com/attachments/a/b/c.jpg",
                "size": 9 << 20,
            },
        )
    with town.transaction() as q:
        assert q("SELECT COUNT(*) FROM discord_usage").fetchone()[0] == 0
    requests = []

    def analyze(data):
        requests.append(data)
        return {
            "furniture": [{"label": "writing desk", "photo": 1}],
            "uncertainty": "Scale is approximate.",
        }

    monkeypatch.setattr(bridge.photo_layout, "draft", analyze)
    assert "writing desk (photo 1)" in check("actor", "review photos 3 x 4 m")
    check("actor", "review photos 3 x 4 m")
    assert (
        len(requests) == 1 and requests[0]["width"] == 3 and requests[0]["depth"] == 4
    )


def test_older_draft_cannot_replace_newer_request(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "db"))
    store.initialize()
    code = store.browser_confirm(store.invite("room", "visitor"), "owner")
    bridge.work("room", "visitor", {"id": "1", "content": "confirm " + code})
    bridge.work("room", "visitor", {"id": "2", "content": "propose quiet study"})
    clarification = bridge.work(
        "room", "visitor", {"id": "8", "content": "Keep a 90 cm\npassage."}
    )
    assert "complete measurement on one line" in clarification
    jobs = []
    monkeypatch.setattr(town, "enqueue", lambda owner, req, **kwargs: jobs.append(req))
    bridge.work(
        "room",
        "visitor",
        {
            "id": "10",
            "content": "Can you design a home for four?\nKeep a 90 cm passage.",
        },
    )
    assert len(jobs) == 1 and jobs[0].message.endswith("\nKeep a 90 cm passage.")
    with pytest.raises(town.Problem, match="new proposal"):
        bridge.work("room", "visitor", {"id": "11", "content": "approve"})
    assert "newer proposal" in bridge.work(
        "room", "visitor", {"id": "9", "content": "propose bright study"}
    )
    with town.transaction() as q:
        assert store.newer_proposal(q, "room", "2")


def test_guest_chat_offline(monkeypatch):
    monkeypatch.delenv("ARCHIMIND_ENABLE_OPENAI_STUDIO", raising=False)
    assert "disabled" in bridge.guest("visitor", "Which chair fits?")


def test_outbox_failure_rolls_back_live_job(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key, value in {
        "TOWN_MODE": "local",
        "TOWN_DB": str(tmp_path / "db"),
        "OPENAI_API_KEY": "unused",
        "ARCHIMIND_ENABLE_OPENAI_STUDIO": "1",
        "TOWN_DAILY_MODEL_CALLS": "9",
        "TOWN_DAILY_MICROUSD": "900000",
        "TOWN_CALL_RESERVE_MICROUSD": "100000",
    }.items():
        monkeypatch.setenv(key, value)
    store.initialize()
    code = store.browser_confirm(store.invite("thread", "actor"), "owner")
    bridge.work("thread", "actor", {"id": "1", "content": "confirm " + code})

    def fail(*args):
        raise RuntimeError("test delivery interruption")

    monkeypatch.setattr(store, "queue", fail)
    with pytest.raises(RuntimeError, match="delivery interruption"):
        bridge.work(
            "thread",
            "actor",
            {"id": "2", "content": "Will you design a home for four?"},
        )
    with town.transaction() as q:
        assert q("SELECT count(*) FROM jobs").fetchone()[0] == 0
