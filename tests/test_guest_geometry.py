"""Schema-to-scene regression checks for public guest designs."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from archimind.town.guest_geometry import DESIGN_SPEC_SCHEMA, build_design

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "frontend/realistic_viewer/town/examples"
PROGRAMS = json.loads((ROOT / "src/archimind/assets/guest_showcases.json").read_text())


def program(slug="glass-hall"):
    return deepcopy(PROGRAMS[slug]["spec"])


def part_at(element, point):
    return all(
        element[axis] < value < element[axis] + element[size]
        for axis, size, value in zip(
            ("x", "y", "z"), ("width", "depth", "height"), point, strict=True
        )
    )


@pytest.mark.parametrize("slug", PROGRAMS)
def test_saved_examples_match_authored_manifest(slug):
    expected = build_design(program(slug))
    assert {"prompt": PROGRAMS[slug]["prompt"], **expected} == json.loads(
        (EXAMPLES / f"{slug}.json").read_text()
    )
    assert {e["material"] for e in expected["elements"]} <= expected["materials"].keys()
    assert len({e["id"] for e in expected["elements"]}) == len(expected["elements"])


@pytest.mark.parametrize("slug", PROGRAMS)
def test_stairs_have_open_landings_and_reach_each_floor(slug):
    home = build_design(program(slug))
    floors = home["levels"]
    for s, lower, upper in zip(home["stairs"], floors[:-1], floors[1:], strict=True):
        assert s["from_level"] == lower["id"] and s["to_level"] == upper["id"]
        assert s["bottom_z"] == lower["z"] and s["top_z"] == upper["z"]
        assert s["width"] >= 0.90 and s["landing_depth"] >= 0.90
        assert s["y"] > 1 and home["depth"] - s["y"] - s["depth"] >= 1
        run = [
            e
            for e in home["elements"]
            if e["level_id"] == lower["id"] and e["kind"] == "stair"
        ]
        assert len(run) == s["steps"] + 1
        assert max(e["z"] + e["height"] for e in run) == pytest.approx(
            upper["z"], abs=0.001
        )
        assert [e["y"] for e in run] == sorted(e["y"] for e in run)
        over_stair = (
            s["x"] + s["width"] / 2,
            s["y"] + s["depth"] * 0.6,
            upper["z"] - 0.10,
        )
        ceiling = [
            e
            for e in home["elements"]
            if e["level_id"] == upper["id"] and e["kind"] == "floor"
        ]
        assert not any(part_at(e, over_stair) for e in ceiling)
    for level in floors:
        for room in level["rooms"]:
            door = room["door"]
            midpoint = (door["x"], door["y"], level["z"] + 1.2)
            assert door["width"] >= 0.90
            assert not any(
                part_at(e, midpoint) for e in home["elements"] if e["kind"] == "wall"
            )


def test_split_level_walkway_reaches_reference_street_and_stair():
    home = build_design(program("split-level"))
    mezzanine = home["levels"][1]["walkways"][0]
    s = home["stairs"][1]
    assert (
        home["datums"]["Street"]
        == home["entry"]["z"]
        == s["landing_z"]
        == mezzanine["z"]
    )
    assert home["datums"]["Roof"] == pytest.approx(
        (50 + 4 / 12 - 1) * 0.3048, abs=0.0001
    )
    assert mezzanine["depth"] >= s["landing_y"] + s["landing_depth"] - 0.001
    assert mezzanine["x"] + mezzanine["width"] == pytest.approx(s["x"])
    upper = home["levels"][2]
    above = [e for e in home["elements"] if e["level_id"] == upper["id"]]
    for fraction in (0.05, 0.5, 0.95):
        x = mezzanine["x"] + mezzanine["width"] * fraction
        for y in (0.085, mezzanine["depth"] / 2, mezzanine["depth"] - 0.04):
            assert not any(part_at(e, (x, y, upper["z"] - 0.05)) for e in above)
        for z in (0.6, 1.75, 1.95):
            assert not any(
                part_at(e, (x, 0.085, mezzanine["z"] + z))
                for e in home["elements"]
                if e["kind"] in ("frame", "window")
            )


def test_landing_privacy_revision_preserves_lower_floors():
    initial = program()
    before = build_design(initial)
    initial["private_screen_floors"] = [3]
    after = build_design(initial, previous=before)

    def parts(home, level):
        return [
            {k: v for k, v in part.items() if k != "id"}
            for part in home["elements"]
            if part["level_id"] == level
        ]

    assert parts(before, "L1") == parts(after, "L1")
    assert parts(before, "L2") == parts(after, "L2")
    assert parts(before, "L3") != parts(after, "L3")
    assert before["cameras"] == after["cameras"]
    assert before["stairs"] == after["stairs"]


def test_stacked_bedrooms_have_isolated_finish_and_actual_glazing():
    p = program()
    bed = p["rooms"][-3]
    p["rooms"] = [dict(bed, floor=1, id="lower"), dict(bed, floor=2, id="upper")]
    p["floor_count"] = 2
    before = build_design(p)
    p["rooms"][1]["finish"] = "coastal"
    after = build_design(p, previous=before)
    assert before["levels"][0]["rooms"][0]["x"] == before["levels"][1]["rooms"][0]["x"]
    for level in ("L1", "L2"):
        old = [e for e in before["elements"] if e["level_id"] == level]
        new = [e for e in after["elements"] if e["level_id"] == level]
        assert (new == old) == (level == "L1")
        assert any(e["kind"] == "window" for e in new)


def test_single_room_clearance_and_apartment_party_wall():
    p = program()
    study = dict(next(r for r in p["rooms"] if r["kind"] == "study"), floor=1)
    p.update(scope="room", width_m=3, depth_m=4, floor_count=1, rooms=[study])
    study["clear_passage_m"] = 1.35
    scene = build_design(p)
    assert len(scene["levels"][0]["rooms"]) == 1 and scene["stairs"] == []
    assert scene["clearances"][0]["width_m"] >= 1.35
    assert "clear_passage_m" in DESIGN_SPEC_SCHEMA["$defs"]["RoomProgram"]["required"]
    p.update(scope="apartment", width_m=10, depth_m=8)
    scene = build_design(p)
    assert not any(e["kind"] == "landscape" for e in scene["elements"])
    assert not any(e["kind"] == "window" and e["room_id"] for e in scene["elements"])


@pytest.mark.parametrize("change", ["area", "floor", "room-id", "dining"])
def test_unbuildable_program_rejected(change):
    p = program()
    if change == "area":
        p["width_m"] = 7
    if change == "floor":
        p["rooms"][0]["floor"] = 5
    if change == "room-id":
        p["rooms"][1]["id"] = p["rooms"][0]["id"]
    if change == "dining":
        p["rooms"][1]["seats"] = 12
        p["width_m"] = 9
    with pytest.raises(ValueError):
        build_design(p)
