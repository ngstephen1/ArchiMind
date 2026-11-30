"""Draw saved Town geometry from the same overhead camera at each revision."""

import io

from PIL import Image, ImageDraw, ImageFont


def draw_plan(home, title, frame=None):
    im = Image.new("RGB", (920, 840), "#f8f6ef")
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=19)
    except TypeError:  # Pillow 9.x
        font = ImageFont.load_default()
    d.text((32, 16), title, fill="#20392f", font=font)
    width, depth = frame or (home["width"], home["depth"])
    scale = min(850 / width, 730 / depth)

    def xy(x, y):
        return (35 + x * scale, 790 - y * scale)

    for room in home["rooms"]:
        x, y = room["origin"]
        design = room["design"]
        r = design["room"]
        w, h = r["width_m"], r["depth_m"]
        d.rectangle(
            (*xy(x, y + h), *xy(x + w, y)), fill="#eae6d5", outline="#264539", width=3
        )
        for f in design["furniture"]:
            fx, fy = x + f["x_m"], y + f["y_m"]
            d.rectangle(
                (*xy(fx, fy + f["depth_m"]), *xy(fx + f["width_m"], fy)),
                fill="#ad9272",
                outline="#715b46",
            )
        d.text(
            xy(x + 0.1, y + h - 0.12),
            r["id"],
            fill="#152e26",
            font=font,
            stroke_width=1,
            stroke_fill="#faf8ef",
        )
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()
