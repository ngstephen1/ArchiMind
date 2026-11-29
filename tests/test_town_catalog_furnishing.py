import json
from pathlib import Path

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
