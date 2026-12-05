"""Run in Blender with the released Christmas scene open and the output directory after --."""

import sys
from pathlib import Path

import bpy

out = Path(sys.argv[sys.argv.index("--") + 1])
out.mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
objects = list(scene.objects)
names = [obj.name for obj in objects]


def group_between(first, end):
    return objects[names.index(first) : names.index(end, names.index(first))]


study = group_between("Study wreath | vine ring", "Holiday study")
alcove = names.index("Writing alcove fir ring | vine ring")
layers = {
    "salon": list(bpy.data.collections["Holiday salon | Christmas tree"].objects),
    "study": study + objects[alcove : alcove + 44],
    "kitchen": group_between("Pine linen table runner", "Kitchen wreath | vine ring"),
}
scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
try:
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    if any(device.use for device in prefs.devices):
        scene.cycles.device = "GPU"
except TypeError:
    pass
scene.cycles.samples = 8
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 2048, 1024
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 91
scene.render.use_border = False
scene.timeline_markers.clear()
plates = "--plates" in sys.argv
if plates:
    scene.render.resolution_x, scene.render.resolution_y = 1200, 675
    scene.cycles.samples = 20
for room in ("salon", "study", "kitchen", "living", "bedroom", "bathroom"):
    cam = bpy.data.objects["Christmas salon" if room == "salon" else "Holiday " + room]
    scene.camera = cam
    if not plates:
        cam.data.type = "PANO"
        cam.data.panorama_type = "EQUIRECTANGULAR"
    for state in ["on", "off"] if room in layers else ["base"]:
        path = out / f"{room}-{state}{'-plate' if plates else ''}.jpg"
        objects_to_hide = (
            [o for o in layers.get(room, []) if not o.hide_render]
            if state == "off"
            else []
        )
        for obj in objects_to_hide:
            obj.hide_render = True
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        for obj in objects_to_hide:
            obj.hide_render = False
