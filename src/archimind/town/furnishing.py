"""Release-backed furniture for proposed Town layouts."""

import math
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from archimind.assets.designer_concepts import approved_pieces
from archimind.models import Furniture
from archimind.style_packs import all_packs

PROFILE = "detailed-v1"
FurnitureKind = Literal[
    "chair",
    "desk",
    "storage",
    "sofa",
    "lamp",
    "bed",
    "wardrobe",
    "dining-table",
    "toilet",
]
REQUIRED_ITEM = re.compile(
    r"(?:^|(?<=[.!?;])\s*)(?:please |i |we |the client )?(?:require|must have|must include|need) (?:a |an |one )?"
    r"(chair|desk|storage|sofa|lamp|bed|wardrobe|dining table|toilet) (?:in|for) (?:the )?"
    r"(bedroom|study|living(?: room)?|salon|kitchen(?:-dining)?|bathroom)\b(?=\s*(?:[.!?;]|$))",
    re.IGNORECASE,
)


class FurnitureTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    room: Literal["bedroom", "study", "living", "salon", "kitchen-dining", "bathroom"]
    category: FurnitureKind


def prompt_furniture_targets(message):
    """Recognize explicit single-item requirements with a named room."""
    rooms = {"living room": "living", "kitchen": "kitchen-dining"}
    return [
        FurnitureTarget(room=rooms.get(room, room), category=category.replace(" ", "-"))
        for category, room in REQUIRED_ITEM.findall(message.lower())
    ]


@dataclass(frozen=True)
class CatalogModel:
    asset_id: str
    name: str
    category: str
    dimensions: tuple[float, float, float]
    sha256: str


def furniture_catalog(category, style):
    """Rank native releases by the requested pack and keep ordering stable."""
    pack_assets = {
        choice.asset_id
        for pack in all_packs()
        if pack.id == style
        for choice in pack.furniture.get(category, ())
    }
    return sorted(
        (
            CatalogModel(
                f"designer:{piece.concept_id}@{piece.version}",
                piece.name,
                category,
                (piece.width_m, piece.depth_m, piece.height_m),
                piece.sha256,
            )
            for piece in approved_pieces()
            if piece.category == category
            and (category != "lamp" or "pendant" not in piece.concept_id)
        ),
        key=lambda model: (model.asset_id not in pack_assets, model.asset_id),
    )


def manual_release(part, furniture_id):
    if furniture_id == "desk-chair":
        return part.get("designer_chair")
    return part.get("designer_collection", {}).get(furniture_id)


def reconcile_manual_release(home, part, furniture_id, record):
    """Keep receipts aligned with the explicit bedroom model selection."""
    saved = part.get("catalog_furniture", {}).get(furniture_id)
    if saved is None:
        return
    binding = record["binding"]
    updated = {
        **saved,
        "asset_id": f"designer:{binding['concept_id']}@{binding['version']}",
        "sha256": binding["sha256"],
        "name": record["name"],
        "dimensions_m": record["dimensions_wdh_m"],
        "alternatives": [],
    }
    part["catalog_furniture"][furniture_id] = updated
    rows = home.get("evidence", {}).get("furniture_catalog", {}).get("placed", [])
    for index, row in enumerate(rows):
        if (row["room"], row["furniture_id"]) == (updated["room"], furniture_id):
            rows[index] = updated.copy()


def catalog_bindings(part):
    """Restore the chosen catalog models after applying a style change."""
    bound = part.get("catalog_furniture", {})
    for binding in part["style"]["bindings"]:
        furniture_id = binding["furniture_id"]
        if not manual_release(part, furniture_id) and (
            chosen := bound.get(furniture_id)
        ):
            binding["asset_id"] = chosen["asset_id"]
            binding["reason"] = "designer"


def placement_candidates(room, dimensions):
    width, depth, height = dimensions
    if height > room["ceiling_height_m"]:
        return
    margin = 0.08
    max_x = room["width_m"] - margin - width
    max_y = room["depth_m"] - margin - depth
    if min(max_x, max_y) < margin:
        return
    window = next(iter(room["windows"]), None)
    if window and height > window["sill_height_m"]:
        window = None
    # Try the perimeter first, leaving the middle free for circulation.
    points = [
        (x, y)
        for x in (margin, max_x)
        for y in (margin, max_y, room["depth_m"] / 2 - depth / 2)
    ]
    points += [
        (room["width_m"] * fraction - width / 2, y)
        for y in (margin, max_y)
        for fraction in (0.25, 0.5, 0.75)
    ]
    if window:
        wx = {
            "east": room["width_m"],
            "west": 0,
        }.get(window["wall"], window["offset_m"] + window["width_m"] / 2)
        wy = {
            "north": room["depth_m"],
            "south": 0,
        }.get(window["wall"], window["offset_m"] + window["width_m"] / 2)
        points.sort(
            key=lambda xy: math.hypot(xy[0] + width / 2 - wx, xy[1] + depth / 2 - wy)
        )
    for x, y in points:
        if not (margin <= x <= max_x and margin <= y <= max_y):
            continue
        wall_positions = {
            "north": (room["depth_m"] - y - depth, x, x + width),
            "south": (y, x, x + width),
            "east": (room["width_m"] - x - width, y, y + depth),
            "west": (x, y, y + depth),
        }
        blocked = False
        for opening in room["windows"]:
            gap, start, end = wall_positions[opening["wall"]]
            offset = opening["offset_m"]
            if (
                height > opening["sill_height_m"]
                and gap < 0.3
                and end > offset
                and start < offset + opening["width_m"]
            ):
                blocked = True
                break
        if not blocked:
            yield round(x, 4), round(y, 4)


def fit_catalog_item(home, part, target, brief):
    from .design import apply_style, validate_home

    rid = target.room
    design = part["design"]
    entries = design["furniture"]
    slot = f"catalog-{target.category}"
    existing = next((f for f in entries if f["id"] == slot), None)
    if existing:
        return part.get("catalog_furniture", {}).get(slot)
    for model in furniture_catalog(target.category, brief.style):
        width, depth, height = model.dimensions
        for x, y in placement_candidates(design["room"], model.dimensions):
            item = Furniture(
                id=slot,
                name=model.name,
                category=target.category,
                width_m=width,
                depth_m=depth,
                height_m=height,
                x_m=x,
                y_m=y,
            ).model_dump(mode="json")
            entries.append(item)
            original_style = part["style"]
            try:
                apply_style(home, brief.style, only_room=rid)
                validate_home(home, passage_m=brief.passage_m)
            except ValueError:
                entries.pop()
                part["style"] = original_style
                continue
            evidence = {
                "room": rid,
                "category": target.category,
                "furniture_id": slot,
                "name": model.name,
                "asset_id": model.asset_id,
                "sha256": model.sha256,
                "dimensions_m": list(model.dimensions),
                "passage_m": brief.passage_m,
            }
            evidence["alternatives"] = catalog_options(evidence, brief.style)
            part.setdefault("catalog_furniture", {})[slot] = evidence
            catalog_bindings(part)
            return evidence
    return None


def match_existing(part, target, brief):
    """Recognize a model already verified in the requested room."""
    bindings = {
        b["furniture_id"]: b.get("asset_id")
        for b in part.get("style", {}).get("bindings", [])
    }
    models = {
        model.asset_id: model
        for model in furniture_catalog(target.category, brief.style)
    }
    for item in part["design"]["furniture"]:
        if item["category"] != target.category:
            continue
        if manual := manual_release(part, item["id"]):
            release = manual["binding"]
            return {
                "room": target.room,
                "category": target.category,
                "furniture_id": item["id"],
                "name": manual["name"],
                "asset_id": f"designer:{release['concept_id']}@{release['version']}",
                "sha256": release["sha256"],
                "dimensions_m": manual["dimensions_wdh_m"],
                "passage_m": brief.passage_m,
                "alternatives": [],
            }
        model = models.get(bindings.get(item["id"]))
        if model is None or model.dimensions != tuple(
            item[k] for k in ("width_m", "depth_m", "height_m")
        ):
            continue
        evidence = {
            "room": target.room,
            "category": target.category,
            "furniture_id": item["id"],
            "name": model.name,
            "asset_id": model.asset_id,
            "sha256": model.sha256,
            "dimensions_m": list(model.dimensions),
            "passage_m": brief.passage_m,
        }
        evidence["alternatives"] = catalog_options(evidence, brief.style)
        return evidence
    return None


def dining_gap(brief, previous, message=""):
    """Report a known capacity shortfall while preserving the selected requirement."""
    from .brief_review import named_single_table_requirements
    from .design import dining_capacity

    if brief.locks or brief.shift_bedroom_chair or brief.closer_study_desk:
        return None
    previous = previous or {}
    salon = brief.formal_salon or any(
        p["design"]["room"]["id"] == "salon" for p in previous.get("rooms", [])
    )
    services = brief.service_layout or bool(previous.get("service_layout"))
    if not brief.split_dining:
        for seats, room in named_single_table_requirements(message):
            capacity = 4 if salon or (room == "kitchen-dining" and services) else 0
            if seats > capacity:
                return {
                    "room": room,
                    "category": f"dining for {seats} at one table",
                    "reason": f"verified capacity is {capacity} at this table",
                }
    capacity = dining_capacity(salon=salon, services=services, split=brief.split_dining)
    if brief.dining_seats <= capacity:
        return None
    arrangement = "across the dining rooms" if brief.split_dining else "at one table"
    return {
        "room": "dining",
        "category": f"dining for {brief.dining_seats} {arrangement}",
        "reason": f"verified capacity is {capacity} for this arrangement",
    }


def furnish_draft(home, brief, required, *, optional=True, missing_dining=None):
    """Furnish the checked plan without sacrificing its required clearances."""
    from .design import apply_style, digest, refresh_geometry_evidence

    parts = {part["design"]["room"]["id"]: part for part in home["rooms"]}
    home["furniture_profile"] = PROFILE
    if home.get("style_pack", {}).get("id") != brief.style:
        apply_style(home, brief.style)
    additions = (
        [
            FurnitureTarget(room="living", category="chair"),
            FurnitureTarget(room="bedroom", category="storage"),
            FurnitureTarget(room="study", category="lamp"),
            FurnitureTarget(room="salon", category="lamp"),
        ]
        if optional
        else []
    )
    targets = dict.fromkeys([*required, *additions])
    placed, missing = [], []
    for target in targets:
        part = parts.get(target.room)
        placed_item = None
        if part:
            placed_item = next(
                (
                    row
                    for row in part.get("catalog_furniture", {}).values()
                    if row["category"] == target.category
                    and any(
                        f["id"] == row["furniture_id"]
                        for f in part["design"]["furniture"]
                    )
                ),
                None,
            )
            if not placed_item:
                placed_item = match_existing(part, target, brief)
            if (
                not placed_item
                and target.room not in brief.locks
                and (
                    target in required
                    or not any(
                        f["category"] == target.category
                        for f in part["design"]["furniture"]
                    )
                )
            ):
                placed_item = fit_catalog_item(home, part, target, brief)
        if placed_item:
            if target.room in brief.locks:
                placed_item = {**placed_item, "alternatives": []}
            elif not manual_release(part, placed_item["furniture_id"]):
                part.setdefault("catalog_furniture", {})[
                    placed_item["furniture_id"]
                ] = placed_item
                catalog_bindings(part)
            placed.append(placed_item)
        elif target in required:
            reason = (
                "room is missing"
                if not part
                else "room is locked"
                if target.room in brief.locks
                else "no verified model fits the available space and passage"
            )
            missing.append(
                {"room": target.room, "category": target.category, "reason": reason}
            )
    if missing_dining:
        missing.append(missing_dining)
    refresh_geometry_evidence(home)
    home["evidence"]["furniture_catalog"] = {
        "placed": placed,
        "missing_required": missing,
        **({"locked_rooms": list(brief.locks)} if brief.locks else {}),
    }
    home.pop("id", None)
    home["id"] = digest(home)
    return home


def catalog_options(evidence, style):
    dimensions = tuple(evidence["dimensions_m"])
    return [
        {"asset_id": model.asset_id, "name": model.name, "sha256": model.sha256}
        for model in furniture_catalog(evidence["category"], style)
        if model.dimensions == dimensions
    ]


def swap_draft_furniture(home, room, furniture_id, asset_id):
    """Change a verified model inside an unchanged validated reservation."""
    from .design import digest

    plan = home.get("evidence", {}).get("furniture_catalog", {})
    match = next(
        (
            row
            for row in plan.get("placed", [])
            if row["room"] == room and row["furniture_id"] == furniture_id
        ),
        None,
    )
    if match is None:
        raise ValueError("Select a catalog piece in this proposal.")
    if room in plan.get("locked_rooms", []):
        raise ValueError("This room is locked in the proposal.")
    part = next(r for r in home["rooms"] if r["design"]["room"]["id"] == room)
    if manual_release(part, furniture_id):
        raise ValueError(
            "Change this bedroom model through Bedroom designer furniture."
        )
    options = catalog_options(match, home["style_pack"]["id"])
    candidate = next((row for row in options if row["asset_id"] == asset_id), None)
    if candidate is None:
        raise ValueError("Choose a verified replacement with the same dimensions.")
    piece = next(f for f in part["design"]["furniture"] if f["id"] == furniture_id)
    match.update(candidate)
    piece["name"] = candidate["name"]
    part["catalog_furniture"][furniture_id] = match.copy()
    catalog_bindings(part)
    home.pop("id", None)
    home["id"] = digest(home)
    return home
