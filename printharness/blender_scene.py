"""Studio product shots in Blender (Cycles, seamless white floor, key/fill/rim
lights, camera framed on everything in the scene).

    blender -b --python-exit-code 1 -P printharness/blender_scene.py -- spec.json

spec: {"res": 1100, "view": [azimuth, elevation], "zoom": 1.0, "samples": 48,
       "device": "cpu", "out": "file.png",
       "objects": [{"stl": path, "color": [r, g, b], "offset": [x, y, z],
                    "frame": "print" | "assembly", "metal": false}, ...],
       "shots": [{"out": "a.png", "view": [az, el], ...}, ...]}

The scene is built once and every shot in "shots" is rendered from it; a shot
can override out, view, zoom, shift_y, res, res_x, res_y, samples and exposure.
With no "shots", the top-level out and view make the one shot. Azimuth 0
looks from +X, 90 from +Y. "print" STLs (the default) are Z-up as given;
"assembly" STLs are turned so +X points down (for parts modelled lying along
X). Millimetres in, metres in the scene, so lights and depth of field behave
like a real small product shot. Optional: "light" (scale), "world" (ambient),
"spots" (small lights in the model). Run one Blender at a time.
"""
import bpy, sys, os, json, math, mathutils

spec = json.load(open(sys.argv[sys.argv.index("--") + 1]))
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

sc.render.engine = "CYCLES"
if spec.get("device") == "cpu":            # opt-in: skip the GPU entirely
    sc.cycles.device = "CPU"
else:
  try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    sc.cycles.device = "GPU"
  except Exception:
    sc.cycles.device = "CPU"
try:                                       # some distro builds ship without OIDN
    import _cycles
    sc.cycles.use_denoising = bool(getattr(_cycles, "with_openimagedenoise", True))
except ImportError:
    sc.cycles.use_denoising = True
if not sc.cycles.use_denoising:
    print("printharness: this Blender has no OpenImageDenoise; rendering without "
          "denoising (raise samples to compensate)", flush=True)
sc.render.resolution_percentage = 100
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Base Contrast"

world = bpy.data.worlds.new("w")
sc.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (1.0, 1.0, 1.0, 1)
bg.inputs[1].default_value = spec.get("world", 0.15)

MM = mathutils.Matrix.Scale(0.001, 4)
UP = mathutils.Matrix.Rotation(math.radians(90), 4, "Y")   # +X -> -Z


def material(name, rgb, metal=False, rough=0.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = 0.3 if metal else rough
    b.inputs["Metallic"].default_value = 0.9 if metal else 0.0
    return m


objs = []
for i, o in enumerate(spec["objects"]):
    if not os.path.isfile(o["stl"]):
        raise FileNotFoundError(f"no STL at {o['stl']}")
    bpy.ops.wm.stl_import(filepath=o["stl"])
    ob = bpy.context.selected_objects[0]
    frame = UP if o.get("frame", "print") == "assembly" else mathutils.Matrix()
    ob.matrix_world = (MM @ frame
                       @ mathutils.Matrix.Translation(o.get("offset", (0, 0, 0))))
    ob.data.materials.append(material(f"m{i}", o["color"], o.get("metal", False)))
    bpy.context.view_layer.objects.active = ob
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
    except Exception:
        pass
    objs.append(ob)

bpy.context.view_layer.update()
pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
lo = mathutils.Vector([min(p[i] for p in pts) for i in range(3)])
hi = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
ctr, size = (lo + hi) / 2, (hi - lo).length

# seamless white floor
bpy.ops.mesh.primitive_plane_add(size=size * 60, location=(ctr.x, ctr.y, lo.z))
bpy.context.active_object.data.materials.append(
    material("floor", (0.92, 0.92, 0.93), rough=0.8))


def area(name, loc, watts, sz):
    l = bpy.data.lights.new(name, "AREA")
    l.energy, l.size = watts, sz
    ob = bpy.data.objects.new(name, l)
    sc.collection.objects.link(ob)
    ob.location = ctr + mathutils.Vector(loc) * size
    ob.rotation_euler = (ctr - ob.location).to_track_quat("-Z", "Y").to_euler()


k = (size / 0.15) ** 2                       # scale with the scene
L = spec.get("light", 0.1)
area("key", (0.9, 1.1, 1.5), 5.0 * k * L, size * 0.7)
area("fill", (1.3, -1.1, 0.6), 1.5 * k * L, size * 1.0)
area("rim", (-1.4, -0.3, 1.1), 3.0 * k * L, size * 0.5)

# optional small lights placed in the model, e.g. LEDs: "spots": [{"at": [x, y, z]
# mm in the scene frame, "dir": [dx, dy, dz], "watts": w, "cone": full angle deg,
# "color": [r, g, b]}]; "exposure" brightens or darkens the whole frame
for i, sp in enumerate(spec.get("spots", [])):
    l = bpy.data.lights.new(f"spot{i}", "SPOT")
    l.energy = sp["watts"]
    l.spot_size = math.radians(sp.get("cone", 120))
    l.spot_blend = sp.get("blend", 0.6)
    l.color = sp.get("color", (1.0, 1.0, 1.0))
    l.shadow_soft_size = sp.get("radius", 0.5) / 1000
    ob = bpy.data.objects.new(f"spot{i}", l)
    sc.collection.objects.link(ob)
    ob.location = mathutils.Vector(sp["at"]) / 1000
    ob.rotation_euler = mathutils.Vector(sp["dir"]).to_track_quat("-Z", "Y").to_euler()

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.lens = 70
cam.data.clip_start, cam.data.clip_end = 0.001, size * 100


def shoot(shot):
    """Point the camera, set the output, render one still."""
    get = lambda key, default: shot.get(key, spec.get(key, default))
    sc.cycles.samples = get("samples", 48)
    sc.render.resolution_x = get("res_x", get("res", 1600))
    sc.render.resolution_y = get("res_y", get("res", 1600))
    sc.view_settings.exposure = get("exposure", 0.0)
    az, el = (math.radians(a) for a in get("view", (-55, 22)))
    d = mathutils.Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az),
                          math.sin(el)))
    cam.location = ctr + d * size * 2.2 * get("zoom", 1.0)
    cam.data.shift_y = get("shift_y", 0.0)
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = shot["out"]
    bpy.ops.render.render(write_still=True)
    print(f"printharness saved: {shot['out']}", flush=True)


for shot in spec.get("shots") or [{"out": spec["out"]}]:
    shoot(shot)
