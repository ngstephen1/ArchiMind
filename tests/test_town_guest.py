"""Guest-owned design, revision, recovery and private download contracts."""

from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from archimind.town import guest, guest_geometry, guest_outputs, guest_worker, service
from archimind.town.api import app


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key, value in {
        "TOWN_MODE": "local",
        "TOWN_DB": str(tmp_path / "town.sqlite"),
        "TOWN_GUEST_ENABLED": "1",
        "TOWN_DAILY_MODEL_CALLS": "9",
        "TOWN_CALL_RESERVE_MICROUSD": "100000",
        "TOWN_DAILY_MICROUSD": "900000",
        "ARCHIMIND_ENABLE_OPENAI_STUDIO": "1",
        "OPENAI_API_KEY": "test",
    }.items():
        monkeypatch.setenv(key, value)
    service.initialize()
    monkeypatch.setattr(
        guest_worker,
        "interpret",
        lambda prompt, example, previous, clarifications: {"title": prompt},
    )
    monkeypatch.setattr(
        guest_geometry,
        "build_design",
        lambda spec, previous: {
            "spec": spec,
            "elements": [
                {
                    "shape": "box",
                    "x": 0,
                    "y": 0,
                    "z": 0,
                    "width": 1,
                    "depth": 1,
                    "height": 1,
                    "yaw": 0,
                    "material": "paint",
                }
            ],
            "materials": {"paint": {"color": spec["title"]}},
        },
        raising=False,
    )
    monkeypatch.setattr(
        guest_outputs,
        "build_outputs",
        lambda home: (
            b"\x89PNG\r\n\x1a\n" + str(home["revision"]).encode(),
            b"%PDF-1.7" + str(home["revision"]).encode(),
        ),
    )
    return TestClient(app, base_url="http://localhost")


def session(client):
    reply = client.post("/api/guest/session", json={})
    assert reply.status_code == 200
    s = reply.json()
    return (
        "/api/guest/" + s["session"],
        {"Authorization": "Bearer " + s["owner_token"]},
        {"Authorization": "Bearer " + s["view_token"]},
    )


def payload(base, title):
    return {"id": str(uuid4()), "base": base, "prompt": title}


def test_guest_two_generations_private_links_and_idempotency(demo):
    url, owner, viewer = session(demo)
    foreign_url, foreign_owner, _ = session(demo)
    assert demo.get(url, headers=foreign_owner).status_code == 404
    assert demo.get(foreign_url, headers=viewer).status_code == 404
    assert demo.get(url).status_code == 401
    first = payload(0, "A quiet study")
    assert demo.post(url + "/design", headers=viewer, json=first).status_code == 403
    assert (
        demo.post(url + "/design", headers=owner, json=first).json()["status"]
        == "queued"
    )
    assert demo.post(url + "/design", headers=owner, json=first).status_code == 202
    assert (
        demo.post(
            url + "/design", headers=owner, json={**first, "prompt": "Changed body"}
        ).status_code
        == 409
    )
    assert (
        demo.post(url + "/design", headers=owner, json=payload(0, "Second")).status_code
        == 409
    )
    for stage in ("planning", "rendering", "ready"):
        assert guest_worker.work_once()
        assert demo.get(url, headers=owner).json()["status"] == stage
    assert not guest_worker.work_once()
    assert (
        demo.get(url + "/revisions/1/book.pdf", headers=viewer).content == b"%PDF-1.71"
    )
    assert (
        demo.get(url + "/revisions/1/book.pdf", headers=foreign_owner).status_code
        == 404
    )
    assert (
        demo.post(
            url + "/edit", headers=viewer, json=payload(1, "Light oak")
        ).status_code
        == 403
    )
    assert (
        demo.post(
            url + "/edit", headers=owner, json=payload(1, "Light oak")
        ).status_code
        == 202
    )
    for _ in range(3):
        assert guest_worker.work_once()
    state = demo.get(url, headers=viewer).json()
    assert state["status"] == "ready" and not state["can_edit"]
    assert state["revision"] == 2 and state["remaining_edits"] == 0
    assert state["home"]["spec"]["title"] == "Light oak" and state["outputs"] == {
        "render": True,
        "book": True,
    }
    assert (
        demo.get(url + "/revisions/1", headers=viewer).json()["home"]["spec"]["title"]
        == "A quiet study"
    )
    assert (
        demo.get(url + "/revisions/2/book.pdf", headers=owner).content == b"%PDF-1.72"
    )
    assert (
        demo.post(url + "/edit", headers=owner, json=payload(1, "One more")).status_code
        == 409
    )
    with service.transaction() as q:
        assert q("SELECT count(*) FROM guest_ai_reservations").fetchone()[0] == 2


def test_guest_crash_recovery_does_not_repeat_model_call(demo):
    url, owner, _ = session(demo)
    assert (
        demo.post(url + "/design", headers=owner, json=payload(0, "First")).status_code
        == 202
    )
    assert guest_worker.claim()["status"] == "interpreting"
    with service.transaction() as q:
        q("UPDATE guest_tasks SET updated=0")
    assert not guest_worker.work_once()
    assert demo.get(url, headers=owner).json()["status"] == "failed"
    assert (
        demo.post(
            url + "/design", headers=owner, json=payload(0, "Replacement")
        ).status_code
        == 202
    )
    assert guest_worker.work_once()
    assert guest_worker.work_once()
    assert guest_worker.claim()["status"] == "rendering"
    with service.transaction() as q:
        q("UPDATE guest_tasks SET updated=0")
    assert guest_worker.work_once()
    assert demo.get(url, headers=owner).json()["status"] == "ready"
    with service.transaction() as q:
        assert q("SELECT count(*) FROM guest_ai_reservations").fetchone()[0] == 2


def test_limits_apply_across_sessions_and_survive_expiry(demo, monkeypatch):
    monkeypatch.setattr(guest, "MAX_PROVIDER_CALLS", 1)
    url, owner, _ = session(demo)
    assert (
        demo.post(url + "/design", headers=owner, json=payload(0, "First")).status_code
        == 202
    )
    with service.transaction() as q:
        q("UPDATE guest_sessions SET created=0")
    assert demo.get(url, headers=owner).status_code == 404
    second, second_owner, _ = session(demo)
    assert (
        demo.post(
            second + "/design", headers=second_owner, json=payload(0, "Another")
        ).status_code
        == 429
    )


def test_invalid_request_id_returns_client_error(demo):
    url, owner, _ = session(demo)
    for value in [None, {}, "bad", 42]:
        assert (
            demo.post(
                url + "/design",
                headers=owner,
                json={**payload(0, "A study"), "id": value},
            ).status_code
            == 400
        )


def test_reference_programs_match_public_recordings_and_check_visible_edits():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    catalog = json.loads(
        (root / "src/archimind/assets/guest_showcases.json").read_text()
    )
    assert set(catalog) == {"glass-hall", "split-level"}
    for key, reference in catalog.items():
        recorded = json.loads(
            (root / f"frontend/realistic_viewer/town/examples/{key}.json").read_text()
        )
        assert reference == {name: recorded[name] for name in ("spec", "prompt")}
    old = guest_geometry.build_design(catalog["glass-hall"]["spec"])
    renamed = guest_geometry.build_design(
        dict(old["spec"], title="Different title"), previous=old
    )
    assert not guest_worker.scene_changed(old, renamed)
    private = guest_geometry.build_design(
        dict(old["spec"], private_screen_floors=[2]), previous=old
    )
    assert guest_worker.scene_changed(old, private)


def test_clarification_reply_recovers_context_and_keeps_owner_input_private(
    demo, monkeypatch
):
    url, owner, viewer = session(demo)
    received = []

    def interpret(prompt, example, previous, clarifications):
        received.append(clarifications)
        if not clarifications:
            raise guest_worker.Clarification("Can the study use the garden side?")
        return {"title": prompt}

    monkeypatch.setattr(guest_worker, "interpret", interpret)
    first = payload(0, "Keep dinner for six and add a quiet study.")
    demo.post(url + "/design", headers=owner, json=first).raise_for_status()
    assert guest_worker.work_once()
    failed = demo.get(url, headers=owner).json()
    assert (
        failed["status"] == "failed"
        and failed["last_request"]["prompt"] == first["prompt"]
    )
    assert demo.get(url, headers=viewer).json()["last_request"] is None
    second = payload(0, "Yes, use the garden side.")
    demo.post(url + "/design", headers=owner, json=second).raise_for_status()
    for _ in range(3):
        assert guest_worker.work_once()
    assert received == [
        [],
        [
            {
                "request": first["prompt"],
                "question": "Can the study use the garden side?",
            }
        ],
    ]
    latest = demo.get(url + "?known_revision=1", headers=owner).json()
    assert (
        latest["home_unchanged"]
        and latest["home"] is None
        and latest["outputs"]["book"]
    )
    latest = demo.get(url + "?known_revision=2", headers=owner).json()
    assert not latest["home_unchanged"] and latest["home"]


def test_concurrent_paid_admissions_and_claims_are_atomic(demo, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(guest, "MAX_PROVIDER_CALLS", 1)
    participants = [session(demo) for _ in range(4)]

    def attempt(participant):
        url, owner, _ = participant
        return demo.post(
            url + "/design", headers=owner, json=payload(0, "A study")
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as senders:
        assert sorted(senders.map(attempt, participants)) == [202, 429, 429, 429]
        tasks = list(senders.map(lambda _: guest_worker.claim(), range(4)))
    assert sum(task is not None for task in tasks) == 1
    with service.transaction() as q:
        assert q("SELECT count(*) FROM guest_ai_reservations").fetchone()[0] == 1


def test_guest_cors_and_invalid_prompt_dont_use_budget(demo):
    url, owner, _ = session(demo)
    origin = "http://localhost:8790"
    preflight = {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization,Content-Type",
    }
    assert (
        demo.options(url + "/design", headers=preflight).headers[
            "access-control-allow-origin"
        ]
        == origin
    )
    assert (
        "access-control-allow-origin"
        not in demo.options(
            url + "/design", headers={**preflight, "Origin": "https://other.invalid"}
        ).headers
    )
    for prompt in [" ", "x" * 1801]:
        assert (
            demo.post(
                url + "/design", headers=owner, json=payload(0, prompt)
            ).status_code
            == 400
        )
    with service.transaction() as q:
        assert q("SELECT count(*) FROM guest_ai_reservations").fetchone()[0] == 0
