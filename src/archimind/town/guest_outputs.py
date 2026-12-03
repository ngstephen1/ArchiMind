"""Render and publish the exact scene delivered to the guest viewer."""

import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

PAGE_W, PAGE_H = landscape(A3)
PAPER = "#F6F2E9"
INK = "#20382F"
MUTED = "#597264"
MARGIN = 56


def _fit_label(c, text, default_font, size, available):
    font = default_font
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        # Embed the hosted worker's CJK TrueType subset. Local machines without
        # it can still export Unicode using a standard PDF Asian typeface.
        ttc = Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")
        font = "WenQuanYi" if ttc.is_file() else "STSong-Light"
        if font not in pdfmetrics.getRegisteredFontNames():
            face = TTFont(font, str(ttc)) if ttc.is_file() else UnicodeCIDFont(font)
            pdfmetrics.registerFont(face)
    c.setFont(font, min(size, available / max(1, c.stringWidth(text, font, 1))))


def _sheet(c, title, identity, number):
    c.setFillColor(HexColor(PAPER))
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    c.setFillColor(HexColor(INK))
    c.setFont("Helvetica-Bold", 12)
    c.drawString(MARGIN, PAGE_H - 43, "ARCHIMIND   /   DESIGN STUDIO")
    c.setFont("Helvetica", 12)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 43, "RESIDENTIAL CONCEPT")
    c.setStrokeColor(HexColor("#bdc6b9"))
    c.line(MARGIN, PAGE_H - 58, PAGE_W - MARGIN, PAGE_H - 58)
    _fit_label(c, title, "Times-Roman", 37, PAGE_W - 2 * MARGIN)
    c.drawString(MARGIN, PAGE_H - 107, title)
    c.setFont("Helvetica", 11)
    c.drawString(MARGIN, 30, f"Saved design   /   {identity}")
    c.drawRightString(PAGE_W - MARGIN, 30, f"{number:02d}")


def _plans(c, home, level):
    scale = min(715 / home["width"], 566 / home["depth"])
    ox = MARGIN + (715 - home["width"] * scale) / 2
    oy = 85 + (566 - home["depth"] * scale) / 2
    c.setStrokeColor(HexColor("#445447"))
    c.setLineWidth(0.9)
    for room in level["rooms"]:
        floor = next(
            e
            for e in home["elements"]
            if e["kind"] == "floor" and e["room_id"] == room["id"]
        )
        c.setFillColor(HexColor(home["materials"][floor["material"]]["color"]))
        c.rect(
            ox + room["x"] * scale,
            oy + room["y"] * scale,
            room["width"] * scale,
            room["depth"] * scale,
            fill=1,
        )
    for item in sorted(home["elements"], key=lambda el: el["z"]):
        if (
            item.get("level_id") != level["id"]
            or item["kind"] in ("floor", "roof")
            or item["x"] + item["width"] <= 0
            or item["x"] >= home["width"]
            or item["y"] + item["depth"] <= 0
            or item["y"] >= home["depth"]
        ):
            continue
        if item["kind"] in {"wall", "frame", "window"} and item["z"] > level["z"] + 1.2:
            continue
        if item["stage"] == "finishes" and item["height"] < 0.12:
            continue
        if item["z"] > level["z"] + level["height"] - 0.3:
            continue
        c.saveState()
        w, d = item["width"] * scale, item["depth"] * scale
        c.translate(
            ox + (item["x"] + item["width"] / 2) * scale,
            oy + (item["y"] + item["depth"] / 2) * scale,
        )
        c.rotate(item.get("yaw", 0))
        c.setFillColor(HexColor(home["materials"][item["material"]]["color"]))
        if item.get("shape") in ("sphere", "cylinder"):
            c.ellipse(-w / 2, -d / 2, w / 2, d / 2, fill=1, stroke=0)
        else:
            c.rect(-w / 2, -d / 2, w, d, fill=1, stroke=0)
        c.restoreState()
    right = 835
    c.setFillColor(HexColor(INK))
    c.setFont("Helvetica-Bold", 13)
    c.drawString(right, 652, "ROOM SCHEDULE")
    for i, room in enumerate(level["rooms"], start=1):
        x = ox + (room["x"] + room["width"] / 2) * scale
        y = oy + (room["y"] + room["depth"] / 2) * scale
        c.setFillColor(HexColor(INK))
        c.circle(x, y, 9, fill=1, stroke=0)
        c.setFillColor(HexColor("#ffffff"))
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(x, y - 3, str(i))
        c.setFillColor(HexColor(INK))
        row_y = 620 - (i - 1) * 37
        room_label = f"{i:02d}   {room['label']}"
        _fit_label(c, room_label, "Helvetica-Bold", 12, PAGE_W - right - MARGIN)
        c.drawString(right, row_y, room_label)
        c.setFont("Helvetica", 11)
        c.drawString(
            right + 23, row_y - 16, f"{room['width']:.2f} × {room['depth']:.2f} m"
        )
    c.setFillColor(HexColor(MUTED))
    c.setFont("Helvetica", 11)
    c.drawString(right, 105, f"Floor elevation   {level['z']:.2f} m")
    c.drawString(right, 85, "Dimensions are modeled. Verify on site.")
    bar = min(2, home["width"] / 4)
    c.setLineWidth(2)
    c.line(ox, 62, ox + bar * scale, 62)
    c.drawString(ox + bar * scale + 8, 59, f"{bar:g} m")


def _elevation(c, home):
    top = max(e["z"] + e["height"] for e in home["elements"])
    bottom = min(0, min(e["z"] for e in home["elements"]))
    left = min(0, min(e["x"] for e in home["elements"]))
    right = max(home["width"], max(e["x"] + e["width"] for e in home["elements"]))
    scale = min(880 / (right - left), 550 / (top - bottom))
    ox = 110 + (880 - (right - left) * scale) / 2 - left * scale
    oy = 95 - bottom * scale
    c.setLineWidth(0.32)
    c.setStrokeColor(HexColor("#879084"))
    for item in sorted(home["elements"], key=lambda e: -(e["y"] + e["depth"] / 2)):
        c.setFillColor(HexColor(home["materials"][item["material"]]["color"]))
        if item.get("shape") == "sphere":
            c.ellipse(
                ox + item["x"] * scale,
                oy + item["z"] * scale,
                ox + (item["x"] + item["width"]) * scale,
                oy + (item["z"] + item["height"]) * scale,
                fill=1,
            )
            continue
        c.rect(
            ox + item["x"] * scale,
            oy + item["z"] * scale,
            item["width"] * scale,
            item["height"] * scale,
            fill=1,
        )
    c.setFillColor(HexColor(INK))
    c.setStrokeColor(HexColor(INK))
    c.setFont("Helvetica", 11)
    datums = home.get("datums") or {
        level["label"]: level["z"] for level in home["levels"]
    }
    for label, height in datums.items():
        y = oy + height * scale
        c.setDash(3, 3)
        c.line(75, y, 1020, y)
        c.drawString(1030, y - 4, f"{label}  {height:.2f} m")


def client_book(home, png):
    identity = hashlib.sha256(
        json.dumps(
            home, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()[:14]
    out = io.BytesIO()
    c = Canvas(out, pagesize=(PAGE_W, PAGE_H), pageCompression=1)
    c.setTitle(home["title"])
    c.setAuthor("ArchiMind")
    _sheet(c, home["title"], identity, 1)
    c.drawImage(
        ImageReader(io.BytesIO(png)),
        MARGIN,
        70,
        PAGE_W - 2 * MARGIN,
        595,
        preserveAspectRatio=True,
        anchor="c",
    )
    c.showPage()
    _sheet(c, "Street elevation", identity, 2)
    _elevation(c, home)
    c.showPage()
    for index, level in enumerate(home["levels"], start=3):
        _sheet(c, f"{level['label']}   /   Furnished plan", identity, index)
        _plans(c, home, level)
        c.showPage()
    c.save()
    return out.getvalue()


def sample_progress(line):
    match = re.search(r"\bSample (\d+)/(\d+)\b", line, re.I)
    if match and int(match[2]) > 0:
        return min(100, 100 * int(match[1]) // int(match[2]))
    return None


def build_outputs(home, report_progress=None):
    with tempfile.TemporaryDirectory(prefix="archimind-guest-") as directory:
        work = Path(directory)
        model = work / "home.json"
        image = work / "render.png"
        model.write_text(json.dumps(home), encoding="utf8")
        script = Path(__file__).with_name("guest_cycles.py")
        blender = os.environ.get("TOWN_BLENDER_BIN") or shutil.which("blender")
        if blender:
            command = [
                blender,
                "-b",
                "-t",
                "2",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(script),
                "--",
            ]
        else:
            # Allows a developer with Blender's official bpy wheel to render locally.
            python = os.environ.get("TOWN_BPY_PYTHON")
            if not python:
                raise RuntimeError(
                    "Configure a Blender executable or a Python environment with bpy."
                )
            command = [python, str(script)]
        log_path = work / "cycles.log"
        with log_path.open("w") as log, log_path.open() as reader:
            with subprocess.Popen(
                [*command, str(model), str(image)],
                cwd=work,
                stdout=log,
                stderr=subprocess.STDOUT,
            ) as process:
                deadline = time.monotonic() + 360
                last = -1
                try:
                    while process.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Blender render timed out")
                        try:
                            process.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
                        for line in reader:
                            progress = sample_progress(line)
                            if (
                                report_progress
                                and progress is not None
                                and progress > last
                            ):
                                try:
                                    report_progress(progress)
                                except Exception:
                                    logging.getLogger(__name__).exception(
                                        "Could not report Cycles sample progress"
                                    )
                                last = progress
                finally:
                    if process.poll() is None:
                        process.kill()
                if process.returncode or not image.is_file():
                    raise RuntimeError(
                        f"Blender render failed: {log_path.read_text()[-1500:]}"
                    )
        png = image.read_bytes()
        return png, client_book(home, png)
