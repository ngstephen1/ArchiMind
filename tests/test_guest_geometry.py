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


@pytest.mark.parametrize("seats,expected", [(0, 3), (1, 1), (5, 5)])
def test_lounge_cushions_match_requested_seats(seats, expected):
    p = program()
    r = dict(
        next(r for r in p["rooms"] if r["kind"] in {"living", "salon"}),
        floor=1,
        seats=seats,
    )
    p.update(scope="room", width_m=4, depth_m=4, floor_count=1, rooms=[r])
    cushions = [
        e
        for e in build_design(p)["elements"]
        if (e.get("object_id") or "").startswith(r["id"] + "-settee-")
        and e["material"] == "cream"
    ]
    assert len(cushions) == expected


def test_edited_split_level_privacy_screen_keeps_street_entry_open():
    p = program("split-level")
    p["private_screen_floors"] = [3]
    home = build_design(p)
    bridge = home["levels"][1]["walkways"][0]
    screens = [
        e
        for e in home["elements"]
        if e["level_id"] == "L3" and e["kind"] == "screen" and -0.4 <= e["y"] <= -0.24
    ]
    assert any(e["x"] + e["width"] < bridge["x"] for e in screens)
    assert any(e["x"] > bridge["x"] + bridge["width"] for e in screens)
    for e in screens:
        clear = (
            e["x"] + e["width"] <= bridge["x"]
            or e["x"] >= bridge["x"] + bridge["width"]
        )
        assert clear or e["z"] >= bridge["z"] + 2.15


@pytest.mark.parametrize("scope", ["room", "apartment"])
def test_camera_frames_desks_and_chairs_inside_room_and_survives_finish_edit(scope):
    import math

    p = program()
    r = dict(next(r for r in p["rooms"] if r["kind"] == "study"), floor=1)
    p.update(
        scope=scope,
        width_m=5 if scope == "room" else 12,
        depth_m=4 if scope == "room" else 10,
        floor_count=1,
        rooms=[r],
    )
    home = build_design(p)
    camera = home["cameras"]["interior"]
    room = home["levels"][0]["rooms"][0]
    ex, ey, ez = camera["eye"]
    assert room["x"] + 0.20 < ex < room["x"] + room["width"] - 0.20
    assert room["y"] + 0.20 < ey < room["y"] + room["depth"] - 0.20
    assert not any(part_at(e, (ex, ey, ez)) for e in home["elements"])
    tx, ty, tz = camera["target"]
    horizontal = math.hypot(tx - ex, ty - ey)
    fx, fy = (tx - ex) / horizontal, (ty - ey) / horizontal
    pitch = math.atan2(tz - ez, horizontal)
    ty_limit = math.tan(math.radians(camera["fov"]) / 2)
    for e in home["elements"]:
        if e.get("object_id") not in {r["id"] + "-desk", r["id"] + "-desk-chair"}:
            continue
        for dx in (0, e["width"]):
            for dy in (0, e["depth"]):
                for dz in (0, e["height"]):
                    x, y, z = e["x"] + dx - ex, e["y"] + dy - ey, e["z"] + dz - ez
                    front = (x * fx + y * fy) * math.cos(pitch) + z * math.sin(pitch)
                    assert front > 0
                    assert abs(-x * fy + y * fx) < front * ty_limit * 1.6 * 0.96
                    assert (
                        abs(-(x * fx + y * fy) * math.sin(pitch) + z * math.cos(pitch))
                        < front * ty_limit * 0.96
                    )
    r["finish"] = "terra"
    assert build_design(p, previous=home)["cameras"]["interior"] == camera


def test_custom_dining_room_changes_floor_paint_and_geometry():
    spec = program()
    room = dict(
        spec["rooms"][0],
        kind="dining",
        floor=1,
        seats=4,
        finish="inherit",
        table_shape="round",
        flooring="terracotta-tile",
        wall_color="#234669",
    )
    spec.update(
        scope="room",
        width_m=6,
        depth_m=5,
        floor_count=1,
        rooms=[room],
        palette="japandi",
        private_screen_floors=[],
    )
    home = build_design(spec)
    parts = home["elements"]
    assert any(
        e["material"] == "terracotta-tile" and e["kind"] == "floor" for e in parts
    )
    assert home["materials"]["paint-234669"]["color"] == "#234669"
    top = next(
        e for e in parts if e["object_id"] == room["id"] + "-table" and e["width"] > 0.8
    )
    assert top["shape"] == "cylinder" and top["width"] == top["depth"]
    room["table_shape"] = "oval"
    oval = build_design(spec)["elements"]
    assert any(
        e["object_id"] == room["id"] + "-table" and e["width"] > e["depth"]
        for e in oval
    )


def test_upstairs_floor_edit_frames_the_correct_room_in_house_render():
    p = program()
    home = build_design(p)
    edited = next(r for r in p["rooms"] if r["floor"] > 1)
    edited["flooring"] = "terracotta-tile"
    new = build_design(p, previous=home)
    pose = new["cameras"]["detail"]
    assert pose["room_id"] == edited["id"]
    assert pose["eye"][2] == pytest.approx(
        new["levels"][edited["floor"] - 1]["z"] + 1.46
    )
    assert new["cameras"]["exterior"] == home["cameras"]["exterior"]
