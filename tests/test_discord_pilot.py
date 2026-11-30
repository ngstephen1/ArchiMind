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
        msg = {"id": f"approve{i}", "content": "approve"}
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
    assert "revision=1" in channels["thread1"]["approve1"]["content"]
    assert (
        channels["thread1"]["approve1"]["content"]
        != channels["thread2"]["approve2"]["content"]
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
    say(2, "propose quiet study")
    say(3, "approve")
    assert "60 mm" in say(4, "Will the chair fit the desk?")
    assert "300 mm" in say(5, "Move the bedroom desk chair 30 cm away from the desk")
    assert "60 mm" in say(6, "Will the chair fit the desk?")
    say(7, "approve")
    response = say(8, "What changed when I moved the chair?")
    assert "revision 2" in response and "300 mm" in response and "360 mm" in response
