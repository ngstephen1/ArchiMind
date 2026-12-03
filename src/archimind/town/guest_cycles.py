"""Build a Cycles image from the guest revision in an isolated Blender process."""

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Vector


def linear(hex_color):
    channels = bytes.fromhex(hex_color.lstrip("#"))
    return tuple(
        c / 3294.6 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4
        for c in channels[:3]
    )


def material(name, data):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    bsdf = nodes.get("Principled BSDF")
    rgb = linear(data["color"])
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = data.get("roughness", 0.55)
    bsdf.inputs["Metallic"].default_value = data.get("metalness", 0)
    if "glass" in name or data.get("opacity", 1) < 0.9:
        transmit = bsdf.inputs.get("Transmission Weight") or bsdf.inputs["Transmission"]
        transmit.default_value = 0.96
        bsdf.inputs["Base Color"].default_value = (0.85, 0.94, 0.95, 1)
        bsdf.inputs["Roughness"].default_value = 0.055
        return mat
    coords = nodes.new("ShaderNodeNewGeometry").outputs["Position"]
    if "brick" in name:
        xyz = nodes.new("ShaderNodeSeparateXYZ")
        link(coords, xyz.inputs[0])
        add = nodes.new("ShaderNodeMath")
        add.operation = "ADD"
        link(xyz.outputs["X"], add.inputs[0])
        link(xyz.outputs["Y"], add.inputs[1])
        uv = nodes.new("ShaderNodeCombineXYZ")
        link(add.outputs[0], uv.inputs["X"])
        link(xyz.outputs["Z"], uv.inputs["Y"])
        brick = nodes.new("ShaderNodeTexBrick")
        link(uv.outputs[0], brick.inputs["Vector"])
        for key, val in (
            ("Scale", 1),
            ("Mortar Size", 0.004),
            ("Brick Width", 0.25),
            ("Row Height", 0.078),
        ):
            brick.inputs[key].default_value = val
        brick.inputs["Color1"].default_value = (*[c * 0.8 for c in rgb], 1)
        brick.inputs["Color2"].default_value = (*[min(1, c * 1.18) for c in rgb], 1)
        brick.inputs["Mortar"].default_value = (0.34, 0.29, 0.23, 1)
        link(brick.outputs["Color"], bsdf.inputs["Base Color"])
        detail = brick.outputs["Fac"]
    else:
        scale = nodes.new("ShaderNodeVectorMath")
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = (
            (2, 74, 40)
            if name in ("oak", "walnut") or name.endswith("-wood")
            else (36, 36, 36)
        )
        link(coords, scale.inputs[0])
        grain = nodes.new("ShaderNodeTexNoise")
        link(scale.outputs[0], grain.inputs["Vector"])
        grain.inputs["Scale"].default_value = 1.8
        grain.inputs["Detail"].default_value = 2
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (*[c * 0.74 for c in rgb], 1)
        ramp.color_ramp.elements[1].color = (*[min(1, c * 1.20) for c in rgb], 1)
        link(grain.outputs["Fac"], ramp.inputs[0])
        link(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        detail = grain.outputs["Fac"]
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.20
    bump.inputs["Distance"].default_value = 0.003
    link(detail, bump.inputs["Height"])
    link(bump.outputs[0], bsdf.inputs["Normal"])
    return mat


def primitives():
    shapes = {}
    for name, add, args in (
        ("box", bpy.ops.mesh.primitive_cube_add, {"size": 1}),
        (
            "sphere",
            bpy.ops.mesh.primitive_uv_sphere_add,
            {"segments": 16, "ring_count": 8, "radius": 0.5},
        ),
        (
            "cylinder",
            bpy.ops.mesh.primitive_cylinder_add,
            {"vertices": 24, "radius": 0.5, "depth": 1},
        ),
    ):
        add(**args)
        obj = bpy.context.object
        shapes[name] = (
            [tuple(v.co) for v in obj.data.vertices],
            [tuple(p.vertices) for p in obj.data.polygons],
        )
        bpy.data.objects.remove(obj, do_unlink=True)
    return shapes


def build_meshes(home):
    shapes = primitives()
    batches = defaultdict(lambda: ([], []))
    for item in home["elements"]:
        key = item["material"]
        kind = item.get("shape", "box")
        points, polygons = shapes.get(kind, shapes["box"])
        vertices, faces = batches[key]
        offset = len(vertices)
        w, d, h = (item[k] for k in ("width", "depth", "height"))
        cx, cy, cz = item["x"] + w / 2, item["y"] + d / 2, item["z"] + h / 2
        rot = math.radians(item.get("yaw", 0))
        cs, sn = math.cos(rot), math.sin(rot)
        vertices.extend(
            (cx + x * w * cs - y * d * sn, cy + x * w * sn + y * d * cs, cz + z * h)
            for x, y, z in points
        )
        faces.extend(tuple(offset + i for i in face) for face in polygons)
    for key, (vertices, faces) in batches.items():
        mesh = bpy.data.meshes.new(key)
        mesh.from_pydata(vertices, [], faces)
        obj = bpy.data.objects.new(key, mesh)
        bpy.context.collection.objects.link(obj)
        obj.data.materials.append(material(key, home["materials"][key]))
        bevel = obj.modifiers.new("Edge catches", "BEVEL")
        bevel.width = 0.007
        bevel.segments = 2
        bevel.limit_method = "ANGLE"
        obj.modifiers.new("Surface normals", "WEIGHTED_NORMAL")


def render(home, output):
    import _cycles  # Blender registers the Cycles module when bpy initializes.

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_meshes(home)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Soft daylight")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    background.inputs[0].default_value = (0.77, 0.85, 1.0, 1)
    background.inputs[1].default_value = 0.68
    meadow = (
        Path(__file__).resolve().parents[3]
        / "frontend/realistic_viewer/town/materials/meadow-4k.jpg"
    )
    if meadow.is_file():
        environment = scene.world.node_tree.nodes.new("ShaderNodeTexEnvironment")
        environment.image = bpy.data.images.load(str(meadow))
        scene.world.node_tree.links.new(
            environment.outputs["Color"], background.inputs[0]
        )
        background.inputs[1].default_value = 0.9
    bpy.ops.object.light_add(type="SUN", location=(-12, -18, 24))
    sun = bpy.context.object
    sun.rotation_euler = Vector((0.6, 0.8, -0.95)).to_track_quat("-Z", "Y").to_euler()
    sun.data.energy = 3.5
    sun.data.color = (1.0, 0.88, 0.72)
    sun.data.angle = math.radians(7)
    for level in home["levels"]:
        for room in level["rooms"]:
            bpy.ops.object.light_add(
                type="AREA",
                location=(
                    room["x"] + room["width"] / 2,
                    room["y"] + room["depth"] / 2,
                    level["z"] + level["height"] - 0.25,
                ),
            )
            lamp = bpy.context.object.data
            lamp.color = (1, 0.84, 0.68)
            lamp.energy = 11 * room["width"] * room["depth"]
            lamp.size = max(0.5, min(room["width"], room["depth"]) * 0.65)
    pose = (
        home["cameras"].get("detail")
        or home["cameras"][
            "interior" if home["scope"] in {"room", "apartment"} else "exterior"
        ]
    )
    eye, target = Vector(pose["eye"]), Vector(pose["target"])
    bpy.ops.object.camera_add(location=eye)
    camera = bpy.context.object
    camera.rotation_euler = (target - eye).to_track_quat("-Z", "Y").to_euler()
    camera.data.sensor_fit = "VERTICAL"
    camera.data.lens = camera.data.sensor_height / (
        2 * math.tan(math.radians(pose["fov"]) / 2)
    )
    camera.data.clip_start = 0.035
    scene.camera = camera
    scene.render.engine = "CYCLES"
    scene.cycles.use_denoising = _cycles.with_openimagedenoise
    scene.cycles.samples = 12 if scene.cycles.use_denoising else 32
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    source, destination = sys.argv[-2:]
    render(json.loads(Path(source).read_text()), destination)
