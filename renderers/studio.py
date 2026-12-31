"""ReelWeave's procedural product studio. Run inside Blender, followed by -- scene.json."""
from pathlib import Path
from math import pi, cos, sin, radians
import json
import os
import random
import sys

import bpy

source = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
spec = json.loads(source.read_text(encoding="utf8"))
kind = spec["kind"]
brand = spec["brand"]
accent = tuple((c / 255) ** 2.2 for c in bytes.fromhex(spec["accent"].lstrip("#")))
rng = random.Random(74)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = {"draft": 3, "preview": 5, "full": 12}[spec["quality"]]
scene.cycles.use_denoising = False
scene.cycles.use_adaptive_sampling = False
scene.cycles.max_bounces = 0
scene.render.use_persistent_data = True
scene.render.resolution_x, scene.render.resolution_y = spec["width"], spec["height"]
scene.render.resolution_percentage = 100
scene.render.fps = spec["fps"]
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.compression = 12
scene.render.filepath = "//f"
scene.frame_end = spec["frames"]
scene.view_settings.view_transform = "Standard"
scene.world = bpy.data.worlds.new("Midnight")
scene.world.color = (0.006, 0.008, 0.013)
bpy.context.preferences.filepaths.save_version = 0


def scale(colour, f):
    return tuple(x * f for x in colour)


def paint(name, stops, axis=(1, 0, 0), radial=False):
    """Editable matcap. Softbox strips stay noise-free on a CPU at low samples."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.cycles.emission_sampling = "NONE"
    tree = mat.node_tree
    tree.nodes.clear()

    def node(name, col):
        n = tree.nodes.new("ShaderNode" + name)
        n.location = (col * 235, 0)
        return n

    link = tree.links.new
    if radial:
        xyz = node("TexCoord", 0)
        dist = node("VectorMath", 1)
        dist.operation = "DISTANCE"
        link(xyz.outputs["Generated"], dist.inputs[0])
        dist.inputs[1].default_value = (0.5, 0.5, 0.5)
        source_value = dist.outputs["Value"]
    else:
        normal = node("NewGeometry", -1)
        view = node("VectorTransform", 0)
        view.vector_type, view.convert_from, view.convert_to = "NORMAL", "WORLD", "CAMERA"
        link(normal.outputs["Normal"], view.inputs[0])
        dot = node("VectorMath", 1)
        dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = axis
        link(view.outputs[0], dot.inputs[0])
        adjust = node("Math", 2)
        adjust.operation = "MULTIPLY_ADD"
        adjust.inputs[1].default_value = adjust.inputs[2].default_value = 0.5
        link(dot.outputs["Value"], adjust.inputs[0])
        source_value = adjust.outputs[0]
    ramp = node("ValToRGB", 3)
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements.remove(ramp.color_ramp.elements[1])
    for i, (p, colour) in enumerate(stops):
        e = ramp.color_ramp.elements.new(p) if i else ramp.color_ramp.elements[0]
        e.position = p
        e.color = (*colour, 1)
    link(source_value, ramp.inputs[0])
    light = node("Emission", 4)
    link(ramp.outputs[0], light.inputs[0])
    output = node("OutputMaterial", 5)
    link(light.outputs[0], output.inputs[0])
    mat.diffuse_color = (*stops[len(stops) // 2][1], 1)
    return mat


black = (.004, .006, .009)
steel = (.64, .76, .89)
white = (.99, .98, .94)
carbon = paint("Brushed graphite", [
    (0, scale(accent, 1.8)), (.025, scale(accent, .4)), (.06, black),
    (.12, scale(steel, .04)), (.21, scale(steel, .15)), (.32, scale(steel, .045)),
    (.56, black), (.76, scale(steel, .018)), (.87, black), (.95, scale(steel, .07)),
    (.975, scale(steel, .58)), (1, white)], (1, .17, 0))
foil = paint("Citrus foil", [(0, white), (.06, scale(accent, .32)),
    (.27, scale(accent, 1.45)), (.5, accent), (.8, scale(accent, .65)),
    (.92, scale(accent, .4)), (1, white)])
ink = paint("Porcelain ink", [(0, scale(white, .3)), (.3, white),
    (.55, white), (.87, scale(white, .64)), (1, white)])
metal = paint("Chrome", [(0, white), (.06, accent), (.13, black), (.22, white),
    (.32, scale(steel, .26)), (.42, black), (.57, scale(steel, .76)), (.69, white),
    (.79, black), (.92, scale(steel, .5)), (1, white)], (1, .3, 0))
dew = paint("Condensation", [(0, white), (.19, scale(steel, .25)), (.48, black),
    (.78, scale(steel, .04)), (.9, scale(steel, .7)), (.95, white), (1, accent)],
    (-.33, .87, .34))


def mesh(name, verts, faces, mat, parent=None, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(mat)
    if smooth:
        for face in data.polygons:
            face.use_smooth = True
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    return obj


def turn(name, profile, mat, parent, n=128):
    verts = [(r * cos(i * 2*pi/n), r * sin(i * 2*pi/n), z)
             for r, z in profile for i in range(n)]
    faces = [(b+i, b+j, b+j+n, b+i+n) for b in range(0, len(verts)-n, n)
             for i in range(n) for j in [(i+1) % n]]
    return mesh(name, verts, faces, mat, parent, True)


def ring(name, radius, z, thickness, mat, parent):
    t = [(radius + thickness*cos(i*pi/8), z + thickness*sin(i*pi/8)) for i in range(17)]
    return turn(name, t, mat, parent)


def text(body, z, width, mat, height=.7):
    """Convert type to a mesh, then wrap vertices around the cylinder."""
    data = bpy.data.curves.new(body, "FONT")
    data.body, data.align_x, data.align_y = body, "CENTER", "CENTER"
    data.offset = .013 if body == brand else 0
    tmp = bpy.data.objects.new(body, data)
    scene.collection.objects.link(tmp)
    bpy.context.view_layer.update()
    s = min(width / max(.01, tmp.dimensions.x), height / max(.01, tmp.dimensions.y))
    tmp.data.size = s
    tmp.rotation_euler = (pi/2, 0, 0)
    tmp.data.materials.append(mat)
    tmp.parent = root
    # A cylindrical projection keeps the printed label tight to the rotating can.
    bpy.context.view_layer.objects.active = tmp
    tmp.select_set(True)
    bpy.ops.object.convert(target="MESH")
    tmp.select_set(False)
    mod = tmp.modifiers.new("Curve type", "SUBSURF")
    mod.subdivision_type, mod.levels = "SIMPLE", 2
    bpy.ops.object.modifier_apply(modifier=mod.name)
    for v in tmp.data.vertices:
        a = v.co.x
        v.co = (1.005 * sin(a), v.co.y+z, 1.005*cos(a))


def stripe(z, radius, height, tilt=0):
    vs = []
    for i in range(101):
        x = (i / 50 - 1) * radius
        for side in (-1, 1):
            vs.append((1.003*sin(x), -1.003*cos(x), z + side*height/2 + tilt*x))
    return mesh("Solar stripe", vs, [(i, i+1, i+3, i+2) for i in range(0, 200, 2)], foil, root)


def sphere(name, loc, size, mat, parent, segments=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=segments//2, location=loc)
    obj = bpy.context.object
    obj.name, obj.parent, obj.scale = name, parent, (size,)*3
    obj.data.materials.append(mat)
    for f in obj.data.polygons:
        f.use_smooth = True
    obj.select_set(False)
    return obj


root = bpy.data.objects.new("Product motion", None)
scene.collection.objects.link(root)
bpy.ops.object.camera_add(location=(0, -12, 0))
cam = scene.camera = bpy.context.object
cam.data.type = "ORTHO"
cam.rotation_euler = (pi/2, 0, 0)
cam.select_set(False)
bg = paint("Backlight falloff", [(0, scale(accent, .65)), (.12, scale(accent, .25)),
    (.24, (.025, .016, .019)), (.34, black), (.52, (.001, .002, .004))], radial=True)
bpy.ops.mesh.primitive_plane_add(size=14, location=(-1, 4, .72), rotation=(pi/2, 0, 0))
wall = bpy.context.object
wall.data.materials.append(bg)
wall.select_set(False)
if kind == "space":
    sphere("Planet", (0, 0, 0), 1.15, foil, root, 96)
    for i in range(3):
        track = ring("Orbit", 1.52 + .48*i, 0, .009, ink, root)
        track.rotation_euler = (radians(20+i*8), radians(17), 0)
        moon = sphere("Moon", (1.52 + .48*i, 0, 0), .13+i*.04, metal, track)
        for frame in range(1, spec["frames"]+1):
            a = i*2 + frame / spec["frames"] * (2*pi / (i+1))
            moon.location = ((1.52+.48*i)*cos(a), (1.52+.48*i)*sin(a), 0)
            moon.keyframe_insert("location", frame=frame)
else:
    bottle = kind == "bottle"
    profile = [(0, -2.05), (.8, -2.05), (.9, -2.02), (.988, -1.88), (1, -1.8),
               (1, 1.4 if bottle else 1.78), (.99, 1.48 if bottle else 1.84)]
    profile += [(.96,1.54), (.84,1.62), (.52,1.65), (0,1.65)] if bottle else [
        (.95,1.92), (.85,2.02), (.835,2.09), (0,2.09)]
    turn("Body", profile, carbon, root)
    ring("Foot", .805, -2.045, .032, metal, root)
    if bottle:
        turn("Cap", [(.52,1.6), (.54,1.66), (.54,2.36), (.52,2.39), (0,2.39)], metal, root)
        ring("Collar", .54, 1.72, .02, foil, root)
    else:
        ring("Rolled rim", .852, 2.1, .049, metal, root)
        turn("Lid", [(.852,2.10), (.76,2.084), (0,2.103)], metal, root)
        tab = ring("Pull tab", .19, 2.126, .05, carbon, root)
        tab.scale = (1, 1.64, 1)
        tab.location.y = .14
        ring("Button", .065, 2.125, .02, metal, root)
    text(brand, .83, 2.35, ink, .55)
    text("S K I N   C A R E" if bottle else "S P A R K L I N G", .43, 1.23, ink, .105)
    for i in range(-7,8):
        stripe(-.39+i*.086, (.67**2-(i*.086)**2)**.5, .078-(i+7)*.0027, .155)
    text("S E R U M" if bottle else "Y U Z U", -1.26, .95, foil, .16)
    text("100 ML" if bottle else "330 ML", -1.56, .46, ink, .08)
    for z in (-1.77, 1.35 if bottle else 1.74):
        turn("Pinstripe", [(1.002,z), (1.002,z+.014)], foil, root)
    if not bottle:
        bead = sphere("Condensation", (0,0,0), .02, dew, root, 12)
        for i in range(310):
            a, z = rng.uniform(-2.7,2.7), rng.uniform(-1.78,1.72)
            if abs(a) < 1.05 and -1.64 < z < 1.14:
                continue
            drop = bpy.data.objects.new("Dew", bead.data)
            scene.collection.objects.link(drop)
            drop.parent = root
            drop.location = (sin(a),-cos(a),z)
            s = .009 + .04*rng.random()**3
            drop.scale = (s,s,s*1.13)
        bpy.data.objects.remove(bead, do_unlink=True)

# Each shot is editable through a single animated rig and an orthographic dolly.
shots = {
    "hero": [(-4, -8, -18, 7.6, -.18), (-2, 0, 0, 6.1, 0)],
    "orbit": [(-10, 16, -71, 6.8, -.2), (9, -12, 44, 5.9, .05)],
    "macro": [(-21, -22, -25, 3.05, 1.6), (-4, -10, 8, 3.9, .48)],
    "bottle": [(-9, 8, -35, 7, .1), (-1, 0, 0, 6, .15)],
    "space": [(0, 3, 0, 10, 0), (15, -5, 12, 8.9, 0)]
}
aspect = spec["width"] / spec["height"]
for frame, params in zip((1, max(2, scene.frame_end)), shots[kind]):
    x, y, z, scale_cam, offset = params
    root.rotation_euler = tuple(map(radians, (x,y,z)))
    root.keyframe_insert("rotation_euler", frame=frame)
    cam.data.ortho_scale = scale_cam * max(1, aspect)
    cam.data.keyframe_insert("ortho_scale", frame=frame)
    cam.location.z = offset
    cam.location.x = sin(radians(y)) * offset
    cam.keyframe_insert("location", frame=frame)

scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(source.with_name("shot.blend")), compress=True)
if os.getenv("RW_STILL"):
    scene.frame_set(int(os.environ["RW_STILL"]))
    scene.render.filepath = scene.render.frame_path()
    bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
