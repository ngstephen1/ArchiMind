"""One metre-based architectural model for guest drawings, walkthroughs and exports.

Coordinates denote the lower left front corner of each part. Positive Y runs
from street to garden, Z is elevation, and yaw rotates around a part's centre.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RoomProgram(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,39}$")
    kind: Literal[
        "bedroom",
        "bathroom",
        "living",
        "kitchen-dining",
        "salon",
        "study",
        "library",
        "studio",
        "dining",
        "utility",
        "guest",
        "fitness",
    ]
    label: str = Field(min_length=1, max_length=60)
    floor: int = Field(ge=1, le=5)
    side: Literal["front", "garden", "either"]
    seats: int = Field(ge=0, le=12)
    clear_passage_m: float = Field(default=0, ge=0, le=1.80, allow_inf_nan=False)
    wall_color: str = Field(default="inherit", pattern=r"^(inherit|#[0-9A-Fa-f]{6})$")
    flooring: Literal["inherit", "oak", "walnut", "concrete", "terracotta-tile"] = (
        "inherit"
    )
    table_shape: Literal["rectangular", "round", "oval"] = "rectangular"
    finish: Literal[
        "inherit",
        "sage",
        "walnut",
        "terra",
        "coastal",
        "charcoal",
        "japandi",
        "industrial",
        "mid-century",
    ]


class DesignProgram(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=100)
    scope: Literal["room", "apartment", "house"]
    archetype: Literal["glass-hall", "split-level", "courtyard"]
    width_m: float = Field(ge=3, le=28, allow_inf_nan=False)
    depth_m: float = Field(ge=3, le=24, allow_inf_nan=False)
    floor_count: int = Field(ge=1, le=5)
    palette: Literal[
        "sage",
        "walnut",
        "terra",
        "coastal",
        "charcoal",
        "japandi",
        "industrial",
        "mid-century",
    ]
    screen_density: Literal["open", "medium", "private"]
    private_screen_floors: list[int] = Field(max_length=5)
    rooms: list[RoomProgram] = Field(min_length=1, max_length=30)


# Self-contained schema accepted by the provider's strict structured output.
DESIGN_SPEC_SCHEMA = DesignProgram.model_json_schema()
# SQLite revisions and recorded examples can predate the clearance field. OpenAI
# strict mode still requires all fields; zero expresses an unspecified clearance.
_room_schema = DESIGN_SPEC_SCHEMA["$defs"]["RoomProgram"]
_room_schema["required"] = list(_room_schema["properties"])
for field in _room_schema["properties"].values():
    field.pop("default", None)
PALETTES = {
    "sage": ("#809077", "#D2B48A", "#DCD4C3"),
    "walnut": ("#925C40", "#976F4E", "#E6D7BE"),
    "terra": ("#B65F48", "#B68B60", "#EBD1B8"),
    "coastal": ("#608D91", "#D4B994", "#DDE5DB"),
    "charcoal": ("#53585A", "#8E7761", "#CDC9BD"),
}
SURFACES = {
    "brick": "#BAA597",
    "plaster": "#EEE9DB",
    "stone": "#CBC4B2",
    "oak": "#BE9A6C",
    "walnut": "#70503D",
    "frame": "#363C38",
    "brass": "#AD8D51",
    "glass": "#9AC6C9",
    "fabric": "#98A38A",
    "cream": "#F3E8D4",
    "sage": "#71856B",
    "rust": "#AC6951",
    "leaf": "#506E46",
    "soil": "#574A3B",
    "olive": "#69794F",
    "new-leaf": "#859356",
    "shadow-leaf": "#435D42",
    "chalk": "#E8D8B5",
    "grass": "#A5A576",
    "asphalt": "#96938C",
    "ceramic": "#D4BCA1",
    "porcelain": "#F7F2E5",
    "charcoal": "#474B49",
    "metal": "#A6AAA2",
    "paper": "#E9DCBC",
    "ink": "#314F50",
    "woven": "#CCBC9C",
}


STYLE_PALETTES = {
    "japandi": ("#ABB09B", "#C5AA82", "#DDD8C9"),
    "industrial": ("#697076", "#786353", "#A7A6A1"),
    "mid-century": ("#B87143", "#895938", "#E5D6B9"),
}


def _materials(program):
    palette = program.palette
    colors = dict(SURFACES)
    active = {palette, *(room.finish for room in program.rooms)}
    palettes = {**PALETTES, **{k: v for k, v in STYLE_PALETTES.items() if k in active}}
    for room in program.rooms:
        if room.wall_color != "inherit":
            colors["paint-" + room.wall_color[1:].lower()] = room.wall_color
        if room.flooring == "concrete":
            colors["concrete"] = "#92918A"
        if room.flooring == "terracotta-tile":
            colors["terracotta-tile"] = "#B86F51"
    for name, (upholstery, wood, wall) in palettes.items():
        colors.update(
            {f"{name}-cloth": upholstery, f"{name}-wood": wood, f"{name}-wall": wall}
        )
    colors["brick"] = {"terra": "#A47561", "charcoal": "#807F76"}.get(
        palette, colors["brick"]
    )
    materials = {}
    for name, color in colors.items():
        metal = name in {"frame", "brass", "metal"}
        materials[name] = {
            "color": color,
            "roughness": 0.36 if metal else 0.76,
            "metalness": 0.65 if metal else 0,
            "opacity": 0.28 if name == "glass" else 1,
        }
    return materials


class _Model:
    def __init__(self, program):
        self.program = program
        self.elements = []
        self.levels = []
        self.stairs = []
        self.clearances = []
        self.level = None
        self.room = None
        self.object_id = None

    def part(self, kind, mat, x, y, z, w, d, h, *, shape="box", exterior=False, yaw=0):
        if min(w, d, h) <= 0:
            raise ValueError(f"Invalid {kind} dimensions")
        stage = {
            "floor": "massing",
            "wall": "massing",
            "roof": "massing",
            "stair": "massing",
            "rail": "openings",
            "door": "openings",
            "window": "openings",
            "frame": "openings",
            "furniture": "furniture",
            "screen": "finishes",
            "decor": "finishes",
            "landscape": "finishes",
        }[kind]
        e = {
            "id": f"p{len(self.elements)}",
            "level_id": self.level["id"],
            "room_id": self.room["id"] if self.room else None,
            "object_id": self.object_id,
            "kind": kind,
            "stage": stage,
            "material": mat,
            "shape": shape,
            "exterior": exterior,
            "yaw": yaw,
        }
        e.update(
            {
                k: round(v, 4)
                for k, v in zip(
                    ("x", "y", "z", "width", "depth", "height"),
                    (x, y, z, w, d, h),
                    strict=True,
                )
            }
        )
        self.elements.append(e)
        return e


def _validate(p):
    if len({r.id for r in p.rooms}) != len(p.rooms):
        raise ValueError(
            "Use one unique ID per room, including rooms on different floors."
        )
    if p.scope != "house" and p.floor_count != 1:
        raise ValueError("Use a house for a design with multiple floors.")
    if any(sum(r.floor == n for r in p.rooms) > 6 for n in range(1, p.floor_count + 1)):
        raise ValueError("At most six rooms fit on each guest floor.")
    if p.scope == "room":
        if max(p.width_m, p.depth_m) > 15:
            raise ValueError("Individual-room studies allow up to 15 m per side.")
        if len(p.rooms) != 1:
            raise ValueError("A single-room design needs exactly one room.")
    elif p.width_m < 9 or p.depth_m < 8:
        raise ValueError("This circulation layout needs at least 9 × 8 m.")
    if any(
        r.clear_passage_m and r.kind not in {"library", "study", "studio"}
        for r in p.rooms
    ):
        raise ValueError(
            "Desk-side clear passage can be checked in a study, library or studio."
        )
    if any(
        r.seats and r.kind not in {"living", "salon", "kitchen-dining", "dining"}
        for r in p.rooms
    ):
        raise ValueError("Seating counts apply to a dining table or lounge group.")
    floors = set(range(1, p.floor_count + 1))
    if {r.floor for r in p.rooms} != floors:
        raise ValueError("Place at least one room on each requested floor.")
    if any(n not in floors for n in p.private_screen_floors):
        raise ValueError("The screen must refer to a floor in this home.")


def _floor_program(p, i, hall_x, hall_w):
    requested = [r for r in p.rooms if r.floor == i + 1]
    if p.scope == "room":
        assignments = [(requested[0], 0, 0, p.width_m, p.depth_m)]
    else:
        # Sort within wings so a garden-facing room reaches the rear glazing.
        wings = [[], []]
        for side in ("front", "garden", "either"):
            for room in [r for r in requested if r.side == side]:
                available = sorted(range(2), key=lambda j: len(wings[j]))
                if side != "either":
                    available = [
                        j for j in available if all(r.side != side for r in wings[j])
                    ]
                if not available:
                    raise ValueError(f"Only two {side}-facing rooms fit this floor.")
                wings[available[0]].append(room)
        assignments = []
        for index, wing in enumerate(wings):
            if not wing:
                continue
            wing.sort(key=lambda r: {"front": 0, "either": 1, "garden": 2}[r.side])
            x = 0 if index == 0 else hall_x + hall_w
            w = hall_x if index == 0 else p.width_m - x
            d = p.depth_m / len(wing)
            if d < 2.65 or w < 2.5:
                raise ValueError(
                    "The room program needs more floor area for circulation."
                )
            for j, room in enumerate(wing):
                assignments.append((room, x, j * d, w, d))
    result = []
    for r, x, y, w, d in assignments:
        result.append(
            {
                **r.model_dump(exclude_defaults=True),
                "x": round(x, 4),
                "y": round(y, 4),
                "width": round(w, 4),
                "depth": round(d, 4),
            }
        )
    return result


def _room_walls(m, room, level, hall_x):
    x, y, w, d = (room[k] for k in ("x", "y", "width", "depth"))
    z, h = level["z"], level["height"]
    p = m.program
    palette = p.palette if room["finish"] == "inherit" else room["finish"]
    # Each side wall has its own window. Interior dividers have a full door gap.
    outside_x = 0 if x == 0 else x + w - 0.14
    if p.scope == "room":
        outside_x = x + w - 0.14
    wall = (
        "paint-" + room["wall_color"][1:].lower()
        if room.get("wall_color", "inherit") != "inherit"
        else f"{palette}-wall"
    )
    if p.scope == "apartment":
        # The two side boundaries adjoin neighbouring units. Daylight comes from
        # the street/garden elevations; a side partition cannot contain glazing.
        m.part("wall", wall, outside_x, y, z, 0.14, d, h, exterior=True)
    else:
        sy = y + d * 0.34
        span = min(2.4, d * 0.38)
        sill, head = 0.84, min(2.47, h - 0.3)
        m.part("wall", wall, outside_x, y, z, 0.14, sy - y, h, exterior=True)
        m.part(
            "wall",
            wall,
            outside_x,
            sy + span,
            z,
            0.14,
            y + d - sy - span,
            h,
            exterior=True,
        )
        m.part("wall", wall, outside_x, sy, z, 0.14, span, sill, exterior=True)
        m.part(
            "wall", wall, outside_x, sy, z + head, 0.14, span, h - head, exterior=True
        )
        m.part(
            "window",
            "glass",
            outside_x + 0.045,
            sy,
            z + sill,
            0.035,
            span,
            head - sill,
            exterior=True,
        )
        m.part(
            "frame",
            "oak",
            outside_x - 0.03,
            sy - 0.04,
            z + sill - 0.04,
            0.21,
            span + 0.08,
            0.055,
            exterior=True,
        )
    xwall = (x + w - 0.12 if x < hall_x else x) if p.scope != "room" else 0
    # The doorway is near the front end to leave the middle of the room usable.
    door_y = y + min(0.55, d * 0.15)
    room["door"] = {
        "x": round(xwall + 0.06, 4),
        "y": round(door_y + 0.49, 4),
        "width": 0.98,
    }
    m.part("wall", wall, xwall, y, z, 0.12, door_y - y, h)
    m.part("wall", wall, xwall, door_y + 0.98, z, 0.12, y + d - door_y - 0.98, h)
    m.part("wall", wall, xwall, door_y, z + 2.15, 0.12, 0.98, h - 2.15)
    if y > 0:
        m.part("wall", wall, x, y, z, w, 0.12, h)


def _facade(m, x, w, y, level, *, rear=False):
    z, h = level["z"], level["height"]
    p = m.program
    broad = (
        not rear
        and x == 0
        and p.scope != "room"
        and p.archetype in {"glass-hall", "split-level"}
    )
    # Rooms that only touch the front or rear may be empty wings used as galleries.
    band = min(1.0, w * 0.15)
    count = max(1, min(4, int(w / 1.75)))
    if broad:
        count = 2 if w > 6 else 1
        band = 0.26
    bay = (w - 2 * band) / count
    window = bay * (0.89 if broad else 0.77 if rear else 0.57)
    sill = 0.22 if broad else 0.63 if rear else 0.76
    head = h - (0.24 if broad else 0.46)
    last = x
    for i in range(count):
        start = x + band + i * bay + (bay - window) / 2
        m.part("wall", "brick", last, y, z, start - last, 0.18, h, exterior=True)
        m.part("wall", "brick", start, y, z, window, 0.18, sill, exterior=True)
        m.part(
            "wall", "brick", start, y, z + head, window, 0.18, h - head, exterior=True
        )
        m.part(
            "window",
            "glass",
            start,
            y + 0.045,
            z + sill,
            window,
            0.035,
            head - sill,
            exterior=True,
        )
        for edge in (start, start + window - 0.04):
            m.part(
                "frame",
                "frame",
                edge,
                y + 0.025,
                z + sill,
                0.04,
                0.07,
                head - sill,
                exterior=True,
            )
        if window > 1.15:
            m.part(
                "frame",
                "frame",
                start + window * 0.54,
                y + 0.025,
                z + sill,
                0.035,
                0.07,
                head - sill,
                exterior=True,
            )
        for elev in (sill, head - 0.045):
            m.part(
                "frame",
                "frame",
                start,
                y + 0.025,
                z + elev,
                window,
                0.07,
                0.045,
                exterior=True,
            )
        m.part(
            "frame",
            "stone",
            start - 0.045,
            y - 0.045,
            z + sill - 0.055,
            window + 0.09,
            0.27,
            0.055,
            exterior=True,
        )
        if broad:
            # Deep returns put the window on a different plane from the projecting fins.
            m.part(
                "frame",
                "stone",
                start - 0.06,
                y - 0.25,
                z + sill - 0.10,
                window + 0.12,
                0.44,
                0.09,
                exterior=True,
            )
            m.part(
                "frame",
                "frame",
                start,
                y + 0.022,
                z + h * 0.67,
                window,
                0.07,
                0.045,
                exterior=True,
            )
        last = start + window
    m.part("wall", "brick", last, y, z, x + w - last, 0.18, h, exterior=True)


def _screens(m, x, y, w, level, density):
    # Fixed slat section, varying pitch: changing privacy alters real gaps and shadows.
    pitch = {"open": 0.34, "medium": 0.21, "private": 0.125}[density]
    count = max(2, math.floor(w / pitch))
    for j in range(count):
        m.part(
            "screen",
            "walnut",
            x + w * (j + 0.5) / count - 0.033,
            y,
            level["z"],
            0.066,
            0.14,
            level["height"],
            exterior=True,
        )
    for offset in (0.1, level["height"] - 0.12):
        m.part(
            "screen",
            "frame",
            x,
            y + 0.09,
            level["z"] + offset,
            w,
            0.08,
            0.065,
            exterior=True,
        )


class _Furniture:
    """Place furniture in room coordinates, reflected away from the hall door."""

    def __init__(self, model, room):
        self.model = model
        self.room = room
        self.z = model.level["z"]
        self.w, self.d = room["width"], room["depth"]
        self.mirror = room["x"] > 0 or model.program.scope == "room"
        self.finish = (
            model.program.palette if room["finish"] == "inherit" else room["finish"]
        )
        self.wood = f"{self.finish}-wood"
        self.cloth = f"{self.finish}-cloth"
        self.schedule = room.setdefault("furniture", [])

    def item(self, name, label):
        item_id = f"{self.room['id']}-{name}"
        self.model.object_id = item_id
        self.schedule.append({"id": item_id, "label": label})

    def part(self, mat, x, y, z, w, d, h, shape="box", kind="furniture"):
        if x < 0.12 or y < 0.12 or x + w > self.w - 0.08 or y + d > self.d - 0.08:
            raise ValueError(
                f"The {self.room['label']} is too small for its furniture."
            )
        if self.mirror:
            x = self.w - x - w
        return self.model.part(
            kind,
            mat,
            self.room["x"] + x,
            self.room["y"] + y,
            self.z + z,
            w,
            d,
            h,
            shape=shape,
        )

    def legs(self, x, y, w, d, z=0.70, thickness=0.055):
        for dx in (0.035, w - thickness - 0.035):
            for dy in (0.035, d - thickness - 0.035):
                self.part(self.wood, x + dx, y + dy, 0, thickness, thickness, z)

    def chair(self, x, y, back):
        w, d = 0.43, 0.43
        self.legs(x, y, w, d, 0.42, 0.045)
        self.part(self.cloth, x, y, 0.42, w, d, 0.095)
        self.part(
            self.wood,
            x + 0.016,
            y + (0 if back == "front" else d - 0.055),
            0.5,
            w - 0.032,
            0.055,
            0.34,
        )

    def pot(self, x, y, z, size):
        self.part(
            "ceramic",
            x + size * 0.21,
            y + size * 0.21,
            z,
            size * 0.58,
            size * 0.58,
            size * 0.54,
            "cylinder",
            "decor",
        )
        for dx, dy, dz, diameter in (
            (0.22, 0.12, 0.58, 0.52),
            (0.04, 0.3, 0.51, 0.48),
            (0.44, 0.3, 0.67, 0.44),
            (0.29, 0.23, 0.88, 0.42),
        ):
            self.part(
                "leaf",
                x + size * dx,
                y + size * dy,
                z + size * dz,
                size * diameter,
                size * diameter,
                size * 0.52,
                "sphere",
                "decor",
            )

    def bookcase(self, x, y, w, d=0.36):
        self.item("shelves", "Open timber bookcase")
        self.part(self.wood, x, y, 0, 0.045, d, 1.76)
        self.part(self.wood, x + w - 0.045, y, 0, 0.045, d, 1.76)
        tones = ("ink", "rust", "cream", "sage", "brass")
        for j in range(4):
            h = 0.16 + j * 0.49
            self.part(self.wood, x, y, h, w, d, 0.04)
            if j < 3:
                for k in range(min(6, int((w - 0.16) / 0.085))):
                    self.part(
                        tones[(j + k) % len(tones)],
                        x + 0.08 + k * 0.085,
                        y + 0.07,
                        h + 0.04,
                        0.065,
                        0.2,
                        0.20 + 0.035 * ((k + j) % 3),
                    )

    def bed(self):
        w = min(1.64, self.w - 1.10)
        length = 2.0
        x, y = 0.24, self.d - 0.24 - length
        self.item("bed", "Upholstered platform bed")
        self.part(self.wood, x + 0.065, y + 0.08, 0.08, w - 0.13, length - 0.16, 0.21)
        self.part(self.cloth, x, y, 0.25, w, length, 0.13)
        self.part("cream", x + 0.025, y + 0.03, 0.38, w - 0.05, length - 0.06, 0.21)
        self.part("woven", x + 0.015, y + 0.016, 0.575, w - 0.03, length * 0.61, 0.065)
        self.part(self.cloth, x - 0.025, y + length - 0.07, 0.3, w + 0.05, 0.09, 0.83)
        pillow_w = w / 2 - 0.1
        for dx in (0.06, w / 2 + 0.025):
            self.part(
                "cream", x + dx, y + length - 0.48, 0.59, pillow_w, 0.33, 0.13, "sphere"
            )
        if self.w - w > 1.36:
            self.item("nightstand", "Bedside cabinet and shaded reading light")
            n = x + w + 0.07
            self.part(self.wood, n, self.d - 0.60, 0.07, 0.40, 0.36, 0.44)
            self.part(
                "brass", n + 0.18, self.d - 0.45, 0.51, 0.035, 0.035, 0.23, "cylinder"
            )
            self.part(
                "cream", n + 0.08, self.d - 0.54, 0.72, 0.24, 0.24, 0.16, "cylinder"
            )
        if y > 1.0:
            self.item("wardrobe", "Full-height wardrobe")
            sw = min(1.5, self.w - 0.94)
            self.part(self.wood, 0.22, 0.22, 0, sw, 0.58, 2.12)
            for ix in range(2):
                self.part(
                    "brass",
                    0.22 + sw * 0.5 + (0.04 if ix else -0.05),
                    0.80,
                    0.88,
                    0.018,
                    0.035,
                    0.26,
                )

    def desk(self):
        passage = max(0.90, self.room.get("clear_passage_m", 0))
        x = 0.26
        w = min(1.65, self.w - 0.14 - x - passage)
        if w < 0.85:
            raise ValueError("The desk and requested passage need a wider room.")
        y = self.d - 0.91
        self.item("desk", "Writing desk with task lamp")
        self.legs(x, y, w, 0.65, 0.71)
        self.part(self.wood, x, y, 0.71, w, 0.65, 0.055)
        self.part("ink", x + 0.22, y + 0.10, 0.765, min(0.80, w - 0.5), 0.38, 0.008)
        self.part("brass", x + w - 0.28, y + 0.34, 0.765, 0.18, 0.18, 0.025, "cylinder")
        self.part("brass", x + w - 0.21, y + 0.42, 0.79, 0.028, 0.028, 0.39, "cylinder")
        self.part("cream", x + w - 0.29, y + 0.33, 1.16, 0.19, 0.19, 0.14, "cylinder")
        self.item("desk-chair", "Upholstered desk chair")
        self.chair(x + (w - 0.43) / 2, y - 0.58, "front")
        if self.d > 3.1:
            self.bookcase(x, 0.22, min(w, 1.60))
        self.model.clearances.append(
            {
                "room_id": self.room["id"],
                "label": "Clear strip beside desk group",
                "width_m": round(self.w - 0.14 - (x + w), 3),
                "basis": "modelled footprint",
            }
        )

    def lounge(self):
        x = 0.29
        n = self.room["seats"] or 3
        if n > 6:
            raise ValueError("This lounge group accommodates up to six seats.")
        count = 2 if n > 3 else 1
        per_sofa = math.ceil(n / count)
        w = per_sofa * 0.61 + 0.17
        if w + 0.8 > self.w or (count == 2 and self.d < 3.8):
            raise ValueError(f"Allow a larger shell for {n} lounge seats.")
        y = self.d - 1.16
        self.item("rug", "Bound wool rug")
        self.part(
            "woven",
            x,
            0.60,
            0.006,
            min(w + 0.35, self.w - 0.8),
            max(0.8, self.d - 1.15),
            0.018,
            kind="decor",
        )
        for i in range(count):
            sy = y if i == 0 else 0.29
            actual_seats = per_sofa if i == 0 else n - per_sofa
            sw = actual_seats * 0.61 + 0.17
            self.item(f"settee-{i + 1}", "Upholstered settee")
            self.part("walnut", x + 0.09, sy + 0.08, 0.08, sw - 0.18, 0.66, 0.15)
            self.part(self.cloth, x, sy, 0.20, sw, 0.84, 0.22)
            self.part(self.cloth, x, sy + (0.72 if i == 0 else 0), 0.42, sw, 0.12, 0.42)
            for k in range(actual_seats):
                self.part(
                    "cream",
                    x + 0.09 + k * 0.61,
                    sy + (0.07 if i == 0 else 0.16),
                    0.42,
                    0.595,
                    0.59,
                    0.11,
                )
            for dx in (0, sw - 0.085):
                self.part(self.cloth, x + dx, sy, 0.39, 0.085, 0.79, 0.21)
        self.item("coffee-table", "Round timber pedestal table")
        cx = x + w * 0.48 - 0.31
        cy = (y + 0.84 + 0.29) / 2 - 0.32 if count == 2 else y - 0.96
        self.part(self.wood, cx + 0.16, cy + 0.16, 0.03, 0.32, 0.32, 0.33, "cylinder")
        self.part(self.wood, cx, cy, 0.36, 0.64, 0.64, 0.065, "cylinder")
        self.pot(cx + 0.21, cy + 0.21, 0.425, 0.23)

    def dine(self, kitchen):
        n = self.room["seats"] or 4
        shape = self.room.get("table_shape", "rectangular")
        if shape == "rectangular":
            across = math.ceil(n / 2)
            tw = max(0.76, across * 0.57)
            # Preserve a strip along the hall side and a clear gap beyond counters.
            if self.w < tw + 1.1 or self.d < (4.0 if kitchen else 2.65):
                raise ValueError(f"The requested table for {n} needs a larger room.")
            y = self.d * 0.49 if kitchen else (self.d - 0.8) / 2
            y = max(y, 1.48) if kitchen else y
            x = 0.32
            self.item("table", f"One dining table for {n}")
            self.legs(x, y, tw, 0.78, 0.71, 0.065)
            self.part(self.wood, x, y, 0.71, tw, 0.78, 0.055)
            for j in range(n):
                i = j // 2
                self.item(f"dining-chair-{j + 1}", f"Dining chair {j + 1}")
                self.chair(
                    x + (i + 0.5) * tw / across - 0.215,
                    y - 0.48 if j % 2 == 0 else y + 0.84,
                    "front" if j % 2 == 0 else "back",
                )
        else:
            # Space chairs around the perimeter and keep their backs facing out.
            depth = max(0.95, n * 0.64 / math.pi)
            width = depth if shape == "round" else depth * 1.45
            cx = self.w / 2
            cy = (self.d + (1 if kitchen else 0)) / 2
            if width + 1.6 > self.w or depth + 1.6 + (1 if kitchen else 0) > self.d:
                raise ValueError(
                    f"The requested {shape} table and chairs need a larger room."
                )
            self.item("table", f"One {shape} dining table for {n}")
            self.part(
                self.wood,
                cx - width / 2,
                cy - depth / 2,
                0.71,
                width,
                depth,
                0.055,
                "cylinder",
            )
            self.part(self.wood, cx - 0.19, cy - 0.19, 0, 0.38, 0.38, 0.71, "cylinder")
            for j in range(n):
                a = 2 * math.pi * j / n
                x = cx + (width / 2 + 0.29) * math.cos(a)
                y = cy + (depth / 2 + 0.29) * math.sin(a)
                self.item(f"dining-chair-{j + 1}", f"Dining chair {j + 1}")
                start = len(self.model.elements)
                self.chair(x - 0.215, y - 0.215, "front")
                rotation = (a + math.pi / 2) * (-1 if self.mirror else 1)
                px = self.room["x"] + (self.w - x if self.mirror else x)
                py = self.room["y"] + y
                for part in self.model.elements[start:]:
                    dx = part["x"] + part["width"] / 2 - px
                    dy = part["y"] + part["depth"] / 2 - py
                    part["x"] = round(
                        px
                        + dx * math.cos(rotation)
                        - dy * math.sin(rotation)
                        - part["width"] / 2,
                        4,
                    )
                    part["y"] = round(
                        py
                        + dx * math.sin(rotation)
                        + dy * math.cos(rotation)
                        - part["depth"] / 2,
                        4,
                    )
                    part["yaw"] = round(math.degrees(rotation), 4)
        if kitchen:
            self.item("cabinets", "Kitchen cabinets, sink and cooktop")
            cw = min(self.w - 1.02, 3.25)
            self.part(self.wood, 0.24, 0.22, 0.09, cw, 0.60, 0.78)
            self.part("stone", 0.22, 0.20, 0.87, cw + 0.04, 0.64, 0.05)
            self.part("metal", 0.32, 0.30, 0.921, 0.47, 0.38, 0.024)
            self.part("metal", 0.52, 0.25, 0.94, 0.03, 0.03, 0.25, "cylinder")
            self.part("charcoal", 0.24 + cw - 0.63, 0.27, 0.922, 0.52, 0.46, 0.022)
            for k in range(2):
                self.part(
                    "frame",
                    0.24 + cw - 0.61 + k * 0.245,
                    0.36,
                    0.948,
                    0.20,
                    0.20,
                    0.007,
                    "cylinder",
                )

    def bath(self):
        x = 0.22
        self.item("shower", "Glazed shower enclosure")
        self.part("stone", x, self.d - 1.19, 0.02, 0.94, 0.96, 0.06)
        self.part("glass", x + 0.90, self.d - 1.19, 0.08, 0.035, 0.96, 1.94)
        self.part("brass", x + 0.09, self.d - 0.34, 1.0, 0.032, 0.032, 0.94, "cylinder")
        self.item("basin", "Vanity with vessel basin")
        self.part(self.wood, x, 0.26, 0.13, 0.84, 0.47, 0.62)
        self.part("stone", x - 0.015, 0.24, 0.75, 0.87, 0.52, 0.065)
        self.part("porcelain", x + 0.20, 0.31, 0.81, 0.44, 0.31, 0.14, "sphere")
        self.item("wc", "Close-coupled toilet")
        self.part(
            "porcelain", x, self.d * 0.47 - 0.16, 0.03, 0.49, 0.35, 0.37, "sphere"
        )
        self.part(
            "porcelain",
            x + 0.05,
            self.d * 0.47 - 0.24,
            0.31,
            0.53,
            0.49,
            0.16,
            "sphere",
        )
        self.part("porcelain", x, self.d * 0.47 - 0.19, 0.36, 0.15, 0.4, 0.4)

    def furnish(self):
        kind = self.room["kind"]
        if kind in {"bedroom", "guest"}:
            self.bed()
        elif kind in {"study", "library", "studio"}:
            self.desk()
        elif kind in {"kitchen-dining", "dining"}:
            self.dine(kind == "kitchen-dining")
        elif kind == "bathroom":
            self.bath()
        elif kind == "utility":
            self.bookcase(0.26, self.d - 0.62, min(self.w - 1, 1.8))
            self.item("washer", "Front-loading laundry machine")
            self.part("porcelain", 0.27, 0.28, 0.04, 0.62, 0.63, 0.84)
            self.part("charcoal", 0.34, 0.90, 0.25, 0.47, 0.025, 0.47, "sphere")
        elif kind == "fitness":
            self.item("mat", "Exercise mat and free weights")
            self.part("sage", 0.29, self.d - 2.16, 0.015, 0.78, 1.85, 0.035)
            for k in range(2):
                self.part(
                    "charcoal",
                    0.43 + k * 0.24,
                    self.d - 1.98,
                    0.05,
                    0.16,
                    0.16,
                    0.14,
                    "sphere",
                )
        else:
            self.lounge()
        self.model.object_id = None


def _stairs_for(p, levels, hall_x, hall_w):
    stairs = []
    for i, (lower, upper) in enumerate(zip(levels, levels[1:])):
        rise = upper["z"] - lower["z"]
        steps = math.ceil(rise / 0.18)
        landing = 0.96
        tread = min(0.29, (p.depth_m - 2.1 - landing) / steps)
        depth = tread * steps + landing
        half = steps // 2
        mid_z = lower["z"] + rise * half / steps
        if p.archetype == "split-level" and p.floor_count == 4 and i == 1:
            mid_z = (19 + 4 / 12 - 1) * 0.3048
        stairs.append(
            {
                "id": f"stair-{i + 1}",
                "from_level": lower["id"],
                "to_level": upper["id"],
                "x": round(hall_x + (hall_w - 1.08) / 2, 4),
                "y": round((p.depth_m - depth) / 2, 4),
                "width": 1.08,
                "depth": round(depth, 4),
                "steps": steps,
                "bottom_z": lower["z"],
                "top_z": upper["z"],
                "landing_depth": landing,
                "landing_z": round(mid_z, 4),
                "landing_y": round((p.depth_m - depth) / 2 + tread * half, 4),
            }
        )
    return stairs


def _stair_parts(m, s):
    x, y, w = s["x"], s["y"], s["width"]
    t = (s["depth"] - s["landing_depth"]) / s["steps"]
    mid = s["steps"] // 2
    for i in range(s["steps"]):
        if i == mid:
            m.part(
                "stair", "oak", x, y, s["landing_z"] - 0.13, w, s["landing_depth"], 0.13
            )
            y += s["landing_depth"]
        if i < mid:
            climb = (s["landing_z"] - s["bottom_z"]) / mid
            z = s["bottom_z"] + (i + 1) * climb
        else:
            climb = (s["top_z"] - s["landing_z"]) / (s["steps"] - mid)
            z = s["landing_z"] + (i - mid + 1) * climb
        m.part("stair", "oak", x, y, z - climb - 0.065, w, t, climb + 0.065)
        # Segmented steel guard with continuous upper edge at each tread.
        for edge in (x + 0.024, x + w - 0.044):
            m.part("rail", "frame", edge, y + t * 0.5, z, 0.018, 0.018, 0.90)
            m.part("rail", "walnut", edge - 0.013, y, z + 0.88, 0.044, t, 0.046)
        y += t


def _slab(m, level, stair, bridge=None):
    w, d = m.program.width_m, m.program.depth_m
    z = level["z"]
    if stair:
        x, y = stair["x"] - 0.035, stair["y"] - 0.035
        sw, sd = stair["width"] + 0.07, stair["depth"] + 0.07
        if bridge:
            # The street bridge is halfway up the level below. Cut the slab above
            # its full length, while keeping a continuous room-side passage.
            left, end = bridge["x"], bridge["depth"]
            m.part("floor", "stone", 0, 0, z - 0.18, left, d, 0.18)
            m.part("floor", "stone", left, end, z - 0.18, x - left, d - end, 0.18)
            m.part("rail", "frame", left - 0.04, 0, z + 0.95, 0.035, end, 0.04)
            for i in range(math.ceil(end)):
                m.part("rail", "frame", left - 0.04, i, z, 0.035, 0.035, 0.95)
        else:
            m.part("floor", "stone", 0, 0, z - 0.18, x, d, 0.18)
        m.part("floor", "stone", x + sw, 0, z - 0.18, w - x - sw, d, 0.18)
        front_start = max(x, bridge["x"] + bridge["width"]) if bridge else x
        m.part(
            "floor",
            "stone",
            front_start,
            0,
            z - 0.18,
            x + sw - front_start if bridge else sw,
            y,
            0.18,
        )
        m.part("floor", "stone", x, y + sd, z - 0.18, sw, d - y - sd, 0.18)
    else:
        m.part("floor", "stone", 0, 0, z - 0.18, w, d, 0.18)


def _glass_hall(m, level, x, w, entry_z, bridge=None):
    p = m.program
    z, h = level["z"], level["height"]
    # Four physical panes with slim bronze profiles. Leave a usable front entry.
    bays = 3 if w < 3.6 else 4
    bw = w / bays
    if bridge:
        edges = [
            x,
            bridge["x"] - 0.04,
            bridge["x"] + bridge["width"] + 0.04,
            x + w * 0.72,
            x + w,
        ]
        front_bays = [(a, b - a) for a, b in zip(edges, edges[1:])]
        entry_bay = 1
    else:
        front_bays = [(x + j * bw, bw) for j in range(bays)]
        entry_bay = 0
    for j, (xx, pane_w) in enumerate(front_bays):
        lower = z
        upper = z + h
        if j == entry_bay and entry_z + 2.08 > z and entry_z < upper:
            if entry_z > z:
                m.part(
                    "window",
                    "glass",
                    xx,
                    0.065,
                    z,
                    pane_w,
                    0.035,
                    entry_z - z,
                    exterior=True,
                )
            lower = max(lower, entry_z + 2.08)
        if upper - lower > 0.01:
            m.part(
                "window",
                "glass",
                xx,
                0.065,
                lower,
                pane_w,
                0.035,
                upper - lower,
                exterior=True,
            )
        m.part("frame", "frame", xx, 0.025, z, 0.048, 0.10, h, exterior=True)
    m.part("frame", "frame", x + w - 0.044, 0.025, z, 0.044, 0.10, h, exterior=True)
    if bridge and entry_z < z + h < entry_z + 2.16:
        start = bridge["x"] - 0.04
        end = bridge["x"] + bridge["width"] + 0.04
        for a, length in ((x, start - x), (end, x + w - end)):
            m.part(
                "frame",
                "frame",
                a,
                0.025,
                z + h - 0.075,
                length,
                0.10,
                0.075,
                exterior=True,
            )
    else:
        m.part("frame", "frame", x, 0.025, z + h - 0.075, w, 0.10, 0.075, exterior=True)
    # Garden-side hall glazing establishes a clear view through the gallery.
    m.part(
        "window",
        "glass",
        x,
        p.depth_m - 0.12,
        z + 0.08,
        w,
        0.055,
        h - 0.16,
        exterior=True,
    )
    for j in range(bays + 1):
        m.part(
            "frame",
            "frame",
            x + j * bw - 0.018,
            p.depth_m - 0.16,
            z,
            0.038,
            0.095,
            h,
            exterior=True,
        )


def _landscape(m, hall_x, hall_w, entry_z):
    p = m.program
    if p.scope != "house":
        return
    w = p.width_m
    # A street-level bridge crosses a lower court in the split-level building.
    left = hall_x + hall_w * 0.44 if entry_z else w + 2.5
    m.part(
        "landscape",
        "stone",
        -3.0,
        -5.0,
        -0.20,
        left + 3.0,
        2.98,
        entry_z + 0.2,
        exterior=True,
    )
    if entry_z:
        for j in range(3):
            top = entry_z * (3 - j) / 4
            m.part(
                "landscape",
                "brick",
                left + j * 0.8,
                -5,
                -0.20,
                0.8,
                2.96,
                top + 0.2,
                exterior=True,
            )
            m.part(
                "landscape",
                "stone",
                left + j * 0.8,
                -5,
                top,
                0.8,
                2.96,
                0.055,
                exterior=True,
            )
        for xx in (-2.78, -0.5, 1.78, 4.06):
            if xx + 1.60 < hall_x:
                m.part(
                    "landscape",
                    "frame",
                    xx,
                    -2.11,
                    entry_z + 0.10,
                    0.038,
                    0.038,
                    1.0,
                    exterior=True,
                )
                m.part(
                    "landscape",
                    "frame",
                    xx,
                    -2.11,
                    entry_z + 1.08,
                    min(2.30, hall_x - xx),
                    0.045,
                    0.05,
                    exterior=True,
                )
    else:
        m.part(
            "landscape",
            "stone",
            hall_x,
            -2.05,
            -0.04,
            hall_w,
            2.05,
            0.07,
            exterior=True,
        )
    # Narrow joints divide the sandstone paving into modules across the promenade.
    for i in range(math.ceil((left + 3.0) / 1.18)):
        xx = -3 + i * 1.18
        m.part(
            "landscape",
            "asphalt",
            xx,
            -4.99,
            entry_z + 0.001,
            0.016,
            2.94,
            0.008,
            exterior=True,
        )
    for j in range(3):
        m.part(
            "landscape",
            "asphalt",
            -3,
            -4.94 + j * 0.97,
            entry_z + 0.001,
            left + 3,
            0.014,
            0.009,
            exterior=True,
        )
    m.part(
        "landscape",
        "chalk",
        -3,
        -5.09,
        entry_z - 0.10,
        left + 3,
        0.12,
        0.14,
        exterior=True,
    )
    m.part(
        "landscape",
        "asphalt",
        -3,
        -8.2,
        entry_z - 0.13,
        left + 3,
        3.10,
        0.12,
        exterior=True,
    )

    def tree(x, y, base, scale):
        m.part(
            "landscape",
            "walnut",
            x - 0.09 * scale,
            y - 0.09 * scale,
            base,
            0.18 * scale,
            0.18 * scale,
            2.5 * scale,
            shape="cylinder",
            exterior=True,
        )
        for j in range(17):
            a = j * 2.39996
            radius = (0.25 + 0.71 * (j % 5) / 4) * scale
            h = (2.37 + (0.58 * math.sin(a * 1.34))) * scale
            leaf = ("olive", "new-leaf", "shadow-leaf", "leaf")[j % 4]
            m.part(
                "landscape",
                leaf,
                x + math.cos(a) * radius - 0.56 * scale,
                y + math.sin(a) * radius - 0.48 * scale,
                base + h,
                (1.18 + 0.12 * math.cos(a)) * scale,
                (1.03 + 0.13 * math.sin(a)) * scale,
                (1.02 + 0.15 * math.sin(a * 1.6)) * scale,
                shape="sphere",
                exterior=True,
            )

    tree(-1.82, -1.35, 0, 1.18)
    tree(w + 1.31, p.depth_m * 0.75, 0, 1.36)
    # Beds frame the entry without blocking the central glazing.
    for start, length in (
        (0.24, hall_x - 0.6),
        (hall_x + hall_w + 0.28, w - hall_x - hall_w - 0.58),
    ):
        m.part(
            "landscape", "stone", start, -1.65, -0.02, length, 0.92, 0.25, exterior=True
        )
        m.part(
            "landscape",
            "soil",
            start + 0.055,
            -1.58,
            0.22,
            length - 0.11,
            0.78,
            0.04,
            exterior=True,
        )
        for j in range(max(2, int(length / 0.42))):
            px = start + 0.12 + j * 0.42
            for k in range(2):
                diam = 0.30 + 0.09 * math.sin(j * 1.8 + k)
                m.part(
                    "landscape",
                    ("olive", "grass", "sage")[(j + k) % 3],
                    px,
                    -1.51 + k * 0.32,
                    0.23,
                    diam,
                    diam,
                    0.25 + 0.14 * math.cos(j + 2 * k),
                    shape="sphere",
                    exterior=True,
                )
    d = p.depth_m
    for i in range(3):
        x = p.width_m * (i + 0.5) / 3
        m.part(
            "landscape",
            "stone",
            x - 0.63,
            d + 0.44,
            -0.01,
            1.26,
            1.26,
            0.24,
            exterior=True,
        )
        m.part(
            "landscape",
            "soil",
            x - 0.53,
            d + 0.54,
            0.23,
            1.06,
            1.06,
            0.035,
            exterior=True,
        )
        m.part(
            "landscape",
            "walnut",
            x - 0.065,
            d + 1.0,
            0.26,
            0.13,
            0.13,
            1.82,
            shape="cylinder",
            exterior=True,
        )
        for dx, dy, z, w, h in (
            (-0.68, -0.48, 1.64, 0.98, 1.14),
            (-0.12, -0.45, 1.70, 0.89, 0.99),
            (-0.43, -0.4, 2.03, 0.94, 1.04),
        ):
            m.part(
                "landscape",
                "leaf",
                x + dx,
                d + 1.03 + dy,
                z,
                w,
                0.88,
                h,
                shape="sphere",
                exterior=True,
            )


def _interior_camera(model, previous, room=None, elevation=0):
    """Frame a functional furniture group in the room, using its authored dimensions."""
    rooms = model.levels[0]["rooms"]
    room = room or next(
        (
            r
            for r in rooms
            if r["kind"] in ("living", "salon", "kitchen-dining", "dining")
        ),
        rooms[0],
    )
    focus_names = {
        "bedroom": ("bed", "nightstand"),
        "guest": ("bed", "nightstand"),
        "study": ("desk", "desk-chair"),
        "library": ("desk", "desk-chair"),
        "studio": ("desk", "desk-chair"),
        "dining": ("table", "dining-chair-"),
        "kitchen-dining": ("table", "dining-chair-"),
        "living": ("settee-", "coffee-table"),
        "salon": ("settee-", "coffee-table"),
        "bathroom": ("basin", "wc", "shower"),
        "utility": ("washer",),
        "fitness": ("mat",),
    }[room["kind"]]
    objects = tuple(f"{room['id']}-{name}" for name in focus_names)
    parts = [
        e
        for e in model.elements
        if e["room_id"] == room["id"]
        and e["object_id"]
        and e["object_id"].startswith(objects)
    ]
    low = [min(e[a] for e in parts) for a in ("x", "y", "z")]
    high = [
        max(e[a] + e[b] for e in parts)
        for a, b in (("x", "width"), ("y", "depth"), ("z", "height"))
    ]
    target = [(a + b) / 2 for a, b in zip(low, high)]
    target[2] = max(elevation + 0.60, target[2] + 0.10)
    # Shoot from the circulation side, toward the group and a modelled wall or window.
    # A limit on the camera distance keeps the desk visible in an unusually large room.
    rx, ry, rw, rd = (room[k] for k in ("x", "y", "width", "depth"))
    dx = -0.55 if room["door"]["x"] < rx + rw / 2 else 0.55
    dy = -math.sqrt(1 - dx * dx) if target[1] >= ry + rd / 2 else math.sqrt(1 - dx * dx)
    span = math.hypot(high[0] - low[0], high[1] - low[1])
    distance = min(
        max(2.0, span * 1.19),
        ((rx + 0.29 if dx < 0 else rx + rw - 0.29) - target[0]) / dx,
        ((ry + 0.29 if dy < 0 else ry + rd - 0.29) - target[1]) / dy,
    )
    eye = [target[0] + dx * distance, target[1] + dy * distance, elevation + 1.46]
    pose = {
        "eye": [round(v, 3) for v in eye],
        "target": [round(v, 3) for v in target],
        "fov": min(
            78, max(45, math.ceil(math.degrees(2 * math.atan2(span * 0.52, distance))))
        ),
        "room_id": room["id"],
    }
    prior_cameras = (previous or {}).get("cameras", {})
    old = prior_cameras.get("detail") or prior_cameras.get("interior", {})
    # Preserve exact comparison framing for local changes that leave the group in view.
    if (
        old.get("room_id") == room["id"]
        and math.dist(old["target"], pose["target"]) <= 0.22
        and math.dist(old["eye"], pose["eye"]) < 0.25
        and abs(old["fov"] - pose["fov"]) <= 2
        and rx + 0.20 < old["eye"][0] < rx + rw - 0.20
        and ry + 0.20 < old["eye"][1] < ry + rd - 0.20
    ):
        return old
    return pose


def build_design(spec: dict, *, previous: dict | None = None) -> dict:
    """Turn a fully resolved brief into a scene. Identical specs produce identical geometry."""
    p = DesignProgram.model_validate(spec)
    _validate(p)
    m = _Model(p)
    w, d = p.width_m, p.depth_m
    split = p.archetype == "split-level" and p.scope == "house" and p.floor_count == 4
    hall_w = 5.30 if split else min(4.8, max(2.95, w * 0.22))
    hall_x = (w - hall_w) * (0.50 if p.archetype != "split-level" else 0.47)
    if p.scope == "room":
        hall_x = w
    if split:
        # Z zero is the B2 datum at 1′-0″ on the reference drawing.
        datums = [
            ("B2", 1),
            ("B1", 9 + 7 / 12),
            ("L1", 12 + 7 / 12),
            ("Street", 19 + 4 / 12),
            ("L2", 25 + 2 / 12),
            ("L3", 37 + 9 / 12),
            ("Roof", 50 + 4 / 12),
        ]
        datums = {label: round((ft - 1) * 0.3048, 4) for label, ft in datums}
        labels = ["B2", "L1", "L2", "L3"]
        heights = [datums[k] for k in labels + ["Roof"]]
    else:
        labels = [f"Level {i + 1}" for i in range(p.floor_count)]
        heights = [round(i * 3.12, 4) for i in range(p.floor_count + 1)]
        datums = {**dict(zip(labels, heights)), "Roof": heights[-1]}
    for i in range(p.floor_count):
        m.levels.append(
            {
                "id": f"L{i + 1}",
                "label": labels[i],
                "z": heights[i],
                "height": round(heights[i + 1] - heights[i], 4),
                "rooms": _floor_program(p, i, hall_x, hall_w),
                "walkways": [],
            }
        )
    m.stairs = _stairs_for(p, m.levels, hall_x, hall_w)
    entry_z = datums["Street"] if split else 0
    walkway = None
    if split:
        entrance_stair = m.stairs[1]
        walkway = {
            "x": round(entrance_stair["x"] - 0.98, 4),
            "y": 0,
            "width": 0.98,
            "depth": round(
                entrance_stair["landing_y"] + entrance_stair["landing_depth"], 4
            ),
            "z": entrance_stair["landing_z"],
        }
        m.levels[1]["walkways"].append(walkway)
    for i, level in enumerate(m.levels):
        m.level = level
        m.room = None
        z, h = level["z"], level["height"]
        _slab(m, level, m.stairs[i - 1] if i else None, walkway if i == 2 else None)
        for room in level["rooms"]:
            m.room = room
            _room_walls(m, room, level, hall_x)
            palette = room["finish"] if room["finish"] != "inherit" else p.palette
            m.part(
                "floor",
                room.get("flooring")
                if room.get("flooring", "inherit") != "inherit"
                else f"{palette}-wood",
                room["x"] + 0.06,
                room["y"] + 0.06,
                z,
                room["width"] - 0.12,
                room["depth"] - 0.12,
                0.024,
            )
            if room.get("flooring") == "terracotta-tile":
                # Model 400 mm tiles with continuous grout in both the viewer and Cycles.
                for axis in ("width", "depth"):
                    for seam in range(1, math.ceil((room[axis] - 0.12) / 0.40)):
                        along_x = axis == "width"
                        m.part(
                            "floor",
                            "stone",
                            room["x"] + 0.06 + (seam * 0.40 if along_x else 0),
                            room["y"] + 0.06 + (0 if along_x else seam * 0.40),
                            z + 0.024,
                            0.005 if along_x else room["width"] - 0.12,
                            room["depth"] - 0.12 if along_x else 0.005,
                            0.001,
                        )
            _Furniture(m, room).furnish()
        m.room = None
        if p.scope == "room":
            _facade(m, 0, w, 0, level)
            _facade(m, 0, w, d - 0.18, level, rear=True)
        else:
            for xx, ww in ((0, hall_x), (hall_x + hall_w, w - hall_x - hall_w)):
                _facade(m, xx, ww, 0, level)
                _facade(m, xx, ww, d - 0.18, level, rear=True)
                m.part(
                    "frame",
                    "stone",
                    xx,
                    -0.042,
                    z + h - 0.12,
                    ww,
                    0.23,
                    0.095,
                    exterior=True,
                )
                # An unprogrammed wing is an open gallery with a closed enclosure.
                if not any(abs(r["x"] - xx) < 0.01 for r in level["rooms"]):
                    m.part(
                        "wall",
                        "plaster",
                        0 if xx == 0 else w - 0.14,
                        0,
                        z,
                        0.14,
                        d,
                        h,
                        exterior=True,
                    )
            if p.scope == "apartment":
                # Front-door opening from the shared landing to a private gallery.
                opening = 1.04
                margin = (hall_w - opening) / 2
                for xx in (hall_x, hall_x + margin + opening):
                    m.part("wall", "plaster", xx, 0, z, margin, 0.16, h, exterior=True)
                m.part(
                    "wall",
                    "plaster",
                    hall_x + margin,
                    0,
                    z + 2.14,
                    opening,
                    0.16,
                    h - 2.14,
                    exterior=True,
                )
                m.part(
                    "wall",
                    "plaster",
                    hall_x,
                    d - 0.16,
                    z,
                    hall_w,
                    0.16,
                    h,
                    exterior=True,
                )
            else:
                _glass_hall(m, level, hall_x, hall_w, entry_z, walkway)
                if i + 1 in p.private_screen_floors and z > entry_z:
                    # Privacy screens cover the actual glazed landing at the edited level.
                    start, end = hall_x + 0.10, hall_x + hall_w - 0.10
                    spans = [(start, end)]
                    if walkway and z < entry_z + 2.15:
                        # The street bridge joins the midlanding below this floor.
                        # Leave the full entry width and headroom through the fins and rails.
                        spans = [
                            (start, walkway["x"] - 0.04),
                            (walkway["x"] + walkway["width"] + 0.04, end),
                        ]
                    for left, right in spans:
                        _screens(m, left, -0.37, right - left, level, "private")
            density = (
                "private" if i + 1 in p.private_screen_floors else p.screen_density
            )
            if p.archetype == "split-level":
                _screens(m, 0.22, -0.67, hall_x * 0.84, level, density)
            elif p.archetype == "glass-hall":
                _screens(m, 0.21, -0.44, hall_x * 0.19, level, density)
                _screens(m, hall_x * 0.63, -0.44, hall_x * 0.17, level, density)
            elif density == "private":
                _screens(m, 0.21, -0.22, hall_x * 0.45, level, density)
        if p.archetype == "glass-hall" and p.floor_count > 1 and i == 1:
            # A low chair sits offset from the stair centreline in the front landing.
            xx, yy = hall_x + hall_w - 0.78, 0.36
            m.object_id = "reading-landing-chair"
            m.part(
                "furniture", "walnut", xx + 0.045, yy + 0.06, z + 0.08, 0.48, 0.52, 0.23
            )
            m.part("furniture", "sage-cloth", xx, yy, z + 0.30, 0.58, 0.63, 0.12)
            m.part("furniture", "sage-cloth", xx, yy, z + 0.41, 0.58, 0.10, 0.33)
            m.object_id = "reading-landing-lamp"
            m.part(
                "furniture",
                "brass",
                xx - 0.4,
                yy + 0.04,
                z,
                0.25,
                0.25,
                0.04,
                shape="cylinder",
            )
            m.part(
                "furniture",
                "brass",
                xx - 0.29,
                yy + 0.15,
                z + 0.04,
                0.035,
                0.035,
                1.07,
                shape="cylinder",
            )
            m.part(
                "furniture",
                "cream",
                xx - 0.41,
                yy + 0.03,
                z + 1.09,
                0.28,
                0.28,
                0.18,
                shape="cylinder",
            )
            m.object_id = None
        if i < len(m.stairs):
            _stair_parts(m, m.stairs[i])
    if split:
        # Enter between L1 and L2 and walk on a mezzanine to the stair landing.
        m.level = m.levels[1]
        bridge_x, bridge_w = walkway["x"], walkway["width"]
        m.part(
            "floor",
            "stone",
            bridge_x,
            0,
            entry_z - 0.13,
            bridge_w,
            walkway["depth"],
            0.13,
        )
        m.part(
            "floor",
            "stone",
            bridge_x,
            -2,
            entry_z - 0.16,
            bridge_w,
            2,
            0.16,
            exterior=True,
        )
        for xx in (bridge_x + 0.02, bridge_x + bridge_w - 0.05):
            m.part(
                "rail", "frame", xx, -2, entry_z + 0.9, 0.035, 2, 0.04, exterior=True
            )
            for yy in (-1.94, -1.0, -0.06):
                m.part(
                    "rail", "frame", xx, yy, entry_z, 0.035, 0.035, 0.9, exterior=True
                )
        entry = {
            "level_id": "L2",
            "x": round(bridge_x + bridge_w / 2, 4),
            "y": 0.36,
            "z": entry_z,
        }
    elif p.scope == "room":
        door = m.levels[0]["rooms"][0]["door"]
        entry = {"level_id": "L1", "x": 0.42, "y": door["y"], "z": 0}
    else:
        entry = {
            "level_id": "L1",
            "x": round(hall_x + hall_w * (0.5 if p.scope == "apartment" else 0.14), 4),
            "y": 0.58,
            "z": 0,
        }
    m.level = m.levels[-1]
    roof = heights[-1]
    m.part(
        "roof", "frame", -0.055, -0.055, roof, w + 0.11, d + 0.11, 0.115, exterior=True
    )
    m.part(
        "roof",
        "stone",
        0.055,
        0.055,
        roof + 0.115,
        w - 0.11,
        d - 0.11,
        0.045,
        exterior=True,
    )
    m.level = m.levels[0]
    _landscape(m, hall_x, hall_w, entry_z)
    first = m.levels[0]["rooms"][0]
    target = [
        round(first["x"] + first["width"] * 0.43, 3),
        round(first["y"] + first["depth"] * 0.69, 3),
        0.96,
    ]
    eye = [
        round(first["x"] + first["width"] * 0.79, 3),
        round(first["y"] + 0.39, 3),
        1.57,
    ]
    cameras = {
        "exterior": {
            "eye": [w * 1.31, -max(w * 1.02, roof * 1.62), roof * 0.58 + 1.75],
            "target": [w * 0.47, d * 0.16, roof * 0.43],
            "fov": 41,
        },
        "interior": (
            _interior_camera(m, previous)
            if p.scope in ("room", "apartment")
            else {"eye": eye, "target": target, "fov": 64}
        ),
    }
    if p.scope == "house" and previous and previous["scope"] == "house":
        old_rooms = {r["id"]: r for r in previous["spec"]["rooms"]}
        for level in m.levels:
            for room in level["rooms"]:
                old = old_rooms.get(room["id"])
                if not old:
                    continue
                surface_fields = (
                    "finish",
                    "flooring",
                    "wall_color",
                    "table_shape",
                    "seats",
                )
                if any(old.get(k) != room.get(k) for k in surface_fields) or (
                    room["finish"] == "inherit"
                    and p.palette != previous["spec"]["palette"]
                ):
                    cameras["detail"] = _interior_camera(m, previous, room, level["z"])
                    break
            if "detail" in cameras:
                break
    return {
        "schema_version": 1,
        "scope": p.scope,
        "archetype": p.archetype,
        "title": p.title,
        "width": w,
        "depth": d,
        "height": roof,
        "spec": p.model_dump(exclude_defaults=True),
        "materials": _materials(p),
        "levels": m.levels,
        "stairs": m.stairs,
        "datums": datums,
        "entry": entry,
        "cameras": cameras,
        "clearances": m.clearances,
        "elements": m.elements,
    }
