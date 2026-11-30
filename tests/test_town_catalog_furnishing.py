import json
from pathlib import Path

import pytest

from archimind.town.design import Brief, digest, generate, validate_home
from archimind.town.furnishing import (
    FurnitureTarget,
    furnish_draft,
    prompt_furniture_targets,
    swap_draft_furniture,
)


def test_catalog_places_versioned_model_and_swaps_without_moving_it():
    brief = Brief(width=15, depth=16, formal_salon=True)
    [target] = prompt_furniture_targets("I need a chair in the study.")
    assert prompt_furniture_targets("I don't need a chair in the study.") == []
    home = furnish_draft(generate(brief)[0], brief, [target])
    evidence = home["evidence"]["furniture_catalog"]
    assert not evidence["missing_required"]
    chair = next(
        item
        for item in evidence["placed"]
        if item["room"] == "study" and item["category"] == "chair"
    )
    assert chair["asset_id"].startswith("designer:oak-sage-writing-chair@")
    assert len(chair["sha256"]) == 64
    study = next(
        part for part in home["rooms"] if part["design"]["room"]["id"] == "study"
    )
    piece = next(
        item
        for item in study["design"]["furniture"]
        if item["id"] == chair["furniture_id"]
    )
    original_pose = {k: v for k, v in piece.items() if k != "name"}
    old_id = home["id"]
    variant = next(
        row for row in chair["alternatives"] if row["asset_id"] != chair["asset_id"]
    )
    swap_draft_furniture(home, "study", chair["furniture_id"], variant["asset_id"])
    assert {k: v for k, v in piece.items() if k != "name"} == original_pose
    assert home["id"] != old_id
    assert any(
        binding["asset_id"] == variant["asset_id"]
        for binding in study["style"]["bindings"]
    )
    validate_home(home)


def test_missing_required_catalog_item_keeps_geometry_valid():
    brief = Brief(width=15, depth=16, formal_salon=True)
    home = furnish_draft(
        generate(brief)[0],
        brief,
        [FurnitureTarget(room="bathroom", category="dining-table")],
    )
    [missing] = home["evidence"]["furniture_catalog"]["missing_required"]
    assert (missing["room"], missing["category"]) == ("bathroom", "dining-table")
    assert len(home["rooms"]) == 6
    validate_home(home)


def test_furnished_showcase_retains_the_checked_six_room_source():
    root = Path(__file__).resolve().parents[1]
    home = json.loads(
        (root / "frontend/realistic_viewer/town/furnished-showcase.json").read_text()
    )
    original = json.loads(
        (root / "docs/data/furnished-residence/home.json").read_text()
    )
    assert home["furniture_profile"] == "detailed-v1"
    assert len(home["rooms"]) == len(original["rooms"]) == 6
    assert [part["design"] for part in home["rooms"]] == [
        part["design"] for part in original["rooms"]
    ]
    assert home["id"] == digest(
        {key: value for key, value in home.items() if key != "id"}
    )
    validate_home(home)


def test_locked_room_keeps_verified_furniture_read_only():
    brief = Brief(width=15, depth=16, formal_salon=True)
    target = FurnitureTarget(room="study", category="chair")
    home = furnish_draft(generate(brief)[0], brief, [target], optional=False)
    original = home["evidence"]["furniture_catalog"]["placed"][0]
    alternate = next(
        row["asset_id"]
        for row in original["alternatives"]
        if row["asset_id"] != original["asset_id"]
    )
    locked = brief.model_copy(update={"locks": ["study"]})
    furnish_draft(home, locked, [target], optional=False)
    [listed] = home["evidence"]["furniture_catalog"]["placed"]
    assert listed["asset_id"] == original["asset_id"]
    assert listed["alternatives"] == []
    with pytest.raises(ValueError, match="room is locked"):
        swap_draft_furniture(home, "study", listed["furniture_id"], alternate)


@pytest.mark.parametrize(
    ("category", "endpoint", "collection"),
    [("chair", "designer-chair", False), ("bed", "bedroom-collection", True)],
)
def test_explicit_designer_selection_supersedes_catalog_match(
    monkeypatch, tmp_path, category, endpoint, collection
):
    from starlette.testclient import TestClient

    from archimind.town import designer_chair, service
    from archimind.town.api import app

    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "town.sqlite"))
    service.initialize()
    brief = Brief(width=15, depth=16, formal_salon=True)
    home = furnish_draft(
        generate(brief)[0],
        brief,
        [FurnitureTarget(room="bedroom", category=category)],
        optional=False,
    )
    [match] = home["evidence"]["furniture_catalog"]["placed"]
    slot = match["furniture_id"]
    project = service.create("local-designer", home=home)["project"]
    options = designer_chair.chair_options(collection=collection)
    model = (
        next(c for c in options if c["concept_id"] == "upholstered-linen-bed")
        if collection
        else options[0]
    )
    binding = {key: model[key] for key in ("concept_id", "version", "sha256")}
    client = TestClient(app, base_url="http://127.0.0.1")
    path = f"/api/projects/{project}/{endpoint}"
    payload = {"base": 1, "binding": binding}
    preview = client.post(path + "/preview", json=payload)
    assert preview.is_success, preview.text
    saved = client.post(
        path + "/apply", json={**payload, "preview_id": preview.json()["home"]["id"]}
    )
    assert saved.is_success, saved.text
    result = saved.json()["home"]
    [evidence] = result["evidence"]["furniture_catalog"]["placed"]
    assert evidence["sha256"] == binding["sha256"]
    assert not evidence["alternatives"]
    bedroom = next(p for p in result["rooms"] if p["design"]["room"]["id"] == "bedroom")
    assert bedroom["catalog_furniture"][slot]["sha256"] == binding["sha256"]
    [render_binding] = [
        r for r in bedroom["style"]["bindings"] if r["furniture_id"] == slot
    ]
    assert render_binding["reason"] == "designer"
    assert render_binding["asset_id"] is None


@pytest.mark.parametrize(
    ("message", "split", "missing_room"),
    [
        ("We need six people at one table in the kitchen.", False, "kitchen-dining"),
        (
            "Seat six people at one table in the kitchen and a second table is not required.",
            True,
            "kitchen-dining",
        ),
        (
            "Seat six people at one table in the kitchen, preferably near the window, and a second table is not required.",
            True,
            "kitchen-dining",
        ),
        (
            "Seat six people at one table in the kitchen if possible, or seat six people at one table in the salon.",
            False,
            "salon",
        ),
        (
            "Seat six people at one table in the salon if possible, or split dining between the kitchen and salon.",
            True,
            None,
        ),
        (
            "Seat six people at one table in the kitchen if possible, or split dining between the kitchen and salon.",
            True,
            None,
        ),
    ],
)
def test_named_kitchen_dining_gap_is_visible_in_walkable_draft(
    monkeypatch, tmp_path, message, split, missing_room
):
    from uuid import uuid4

    from starlette.testclient import TestClient

    from archimind.town import service
    from archimind.town.api import app

    monkeypatch.setenv("TOWN_MODE", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TOWN_DB", str(tmp_path / "town.sqlite"))
    monkeypatch.setenv("ARCHIMIND_ENABLE_OPENAI_STUDIO", "1")
    monkeypatch.setenv("TOWN_DAILY_MODEL_CALLS", "1")
    monkeypatch.setenv("TOWN_DAILY_MICROUSD", "10")
    monkeypatch.setenv("TOWN_CALL_RESERVE_MICROUSD", "10")
    monkeypatch.setattr(service.provider, "configuration", lambda _: ("mock", "mock"))
    monkeypatch.setattr(
        service.provider,
        "request",
        lambda schema, *args, **kwargs: schema(
            priority="balanced",
            style="scandinavian",
            formal_salon=True,
            clarification="",
            unsupported=[],
        ),
    )
    service.initialize()
    client = TestClient(app, base_url="http://127.0.0.1")
    project = client.post("/api/projects", json={}).json()["project"]
    submission = client.post(
        "/api/jobs",
        json={
            "id": str(uuid4()),
            "project": project,
            "base": 0,
            "message": message,
            "live": True,
            "furnish_catalog": True,
            "brief": {
                "width": 15,
                "depth": 16,
                "formal_salon": True,
                "service_layout": True,
                "compare_tradeoffs": True,
                "split_dining": split,
            },
        },
    )
    assert submission.is_success, submission.text
    job = submission.json()["job"]
    assert service.work_once()
    response = client.get(f"/api/jobs/{job}").json()
    assert response["status"] == "ready", response
    for home in response["result"]:
        gaps = home["evidence"]["furniture_catalog"]["missing_required"]
        if missing_room:
            [gap] = gaps
            assert (gap["room"], gap["category"]) == (
                missing_room,
                "dining for 6 at one table",
            )
        else:
            assert not gaps
            comparison = home["evidence"]["comparison"]
            assert comparison["required_dining_seats"] == 6
            assert comparison["split_dining"]
        validate_home(home)
    applied = client.post(f"/api/jobs/{job}/apply", json={"index": 0})
    assert applied.status_code == (409 if missing_room else 200), applied.text
    assert client.get(f"/api/projects/{project}").json()["revision"] == (
        0 if missing_room else 1
    )


def test_manual_release_updates_evidence_without_an_existing_catalog_slot():
    from archimind.town.designer_chair import chair_options
    from archimind.town.furnishing import reconcile_manual_release

    brief = Brief(width=15, depth=16, formal_salon=True)
    home = generate(brief)[0]
    bedroom = next(p for p in home["rooms"] if p["design"]["room"]["id"] == "bedroom")
    first, second = chair_options()

    def released(row):
        return {
            "binding": {key: row[key] for key in ("concept_id", "version", "sha256")},
            "name": row["name"],
            "dimensions_wdh_m": [row["width_m"], row["depth_m"], row["height_m"]],
        }

    bedroom["designer_chair"] = released(first)
    target = FurnitureTarget(room="bedroom", category="chair")
    furnish_draft(home, brief, [target], optional=False)
    [fit] = home["evidence"]["furniture_catalog"]["placed"]
    assert fit["sha256"] == first["sha256"]
    assert "catalog_furniture" not in bedroom
    reconcile_manual_release(home, bedroom, "desk-chair", released(second))
    assert fit["sha256"] == second["sha256"]


def test_named_salon_capacity_gap_survives_unrelated_room_lock():
    from archimind.town.furnishing import dining_gap

    prior = Brief(width=15, depth=16, formal_salon=True, split_dining=True)
    previous = generate(prior)[0]
    locked_revision = prior.model_copy(update={"locks": ["study"], "dining_seats": 6})
    message = (
        "Seat six people at one table in the salon and a second table is not required."
    )
    assert dining_gap(locked_revision, previous, message) == {
        "room": "salon",
        "category": "dining for 6 at one table",
        "reason": "verified capacity is 4 at this table",
    }


@pytest.mark.parametrize(
    "qualifier", ["if possible", "if  possible", "when possible", "where feasible"]
)
def test_preferred_six_seats_accepts_four_seat_salon_fallback(qualifier):
    from archimind.town.brief_review import requirement_controls
    from archimind.town.furnishing import dining_gap

    message = f"Seat six people at one table in the kitchen {qualifier}, otherwise four at one table in the salon."
    brief = Brief(width=15, depth=16, formal_salon=True, compare_tradeoffs=True)
    normalized, questions = requirement_controls(
        brief, message, None, preview_catalog_gaps=True
    )
    assert not questions
    assert normalized.dining_seats == 4
    assert dining_gap(normalized, None, message) is None
    explicit = brief.model_copy(update={"dining_seats": 6})
    kept, questions = requirement_controls(
        explicit, message, None, preview_catalog_gaps=True
    )
    assert questions and kept.dining_seats == 6
    split = brief.model_copy(update={"split_dining": True})
    split_message = "Prefer six at one table in the kitchen if possible, otherwise two at one table in the salon and two at one table in the kitchen."
    normalized, questions = requirement_controls(
        split, split_message, None, preview_catalog_gaps=True
    )
    assert not questions and normalized.dining_seats == 4


def test_saved_chair_move_preserves_split_seating_and_reports_named_table_gap(
    monkeypatch,
):
    from uuid import uuid4

    from archimind.town import agents, service

    original = Brief(
        width=15,
        depth=16,
        formal_salon=True,
        service_layout=True,
        compare_tradeoffs=True,
        dining_seats=6,
        split_dining=True,
    )
    previous = generate(original)[0]
    moved = original.model_copy(update={"shift_bedroom_chair": True})
    request = service.Request(
        project=uuid4(),
        id=uuid4(),
        base=1,
        brief=moved,
        furnish_catalog=True,
        message="Seat six people at one table in the kitchen.",
    )
    monkeypatch.setattr(service, "_interpret", lambda req, home: req.brief)
    events = []
    results = agents.coordinate(
        request, previous, service.interpret, lambda *event: events.append(event)
    )
    assert {
        artifact["id"]
        for _, _, label, artifact in events
        if label == "Furnished candidate"
    } == {home["id"] for home in results}
    assert {
        artifact["candidate"]
        for agent, state, label, artifact in events
        if agent == "D"
        and state == "completed"
        and label.startswith("Validate candidate ")
    } == {home["id"] for home in results}

    assert [state for agent, state, _, _ in events if agent == "C"][-1] == "completed"

    def chair_x(home):
        bedroom = next(
            room["design"]
            for room in home["rooms"]
            if room["design"]["room"]["id"] == "bedroom"
        )
        return next(
            piece["x_m"]
            for piece in bedroom["furniture"]
            if piece["id"] == "desk-chair"
        )

    assert results
    for home in results:
        validate_home(home)
        assert abs(chair_x(home) - chair_x(previous)) >= 0.1
        assert home["evidence"]["comparison"]["required_dining_seats"] == 6
        assert (
            home["evidence"]["furniture_catalog"]["missing_required"][0]["room"]
            == "kitchen-dining"
        )


@pytest.mark.parametrize(
    "message",
    [
        "Six people at one  table in the kitchen? Four dining seats are required.",
        "Keep a passage of  at least 90 cm between the sofa and cabinet.",
        "For dinner at a  restaurant, seat six people at one table. We need four dining seats.",
        "Seat four at one  table in the kitchen. Seat two at another table in the formal salon.",
        "Avoid a plan with a formal  salon.",
    ],
)
def test_extra_horizontal_spaces_preserve_brief_requirements(message):
    from archimind.town.brief_review import requirement_controls, salon_choice

    plain = message.replace("  ", " ")
    brief = Brief(
        width=15, depth=16, formal_salon=True, compare_tradeoffs=True, split_dining=True
    )

    def review(text):
        return requirement_controls(brief, text, None, preview_catalog_gaps=True)

    assert review(message) == review(plain)
    assert salon_choice(message)[0] == salon_choice(plain)[0]
