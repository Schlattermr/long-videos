"""How fast this computer renders the kind of shot the pipeline will ask for.

Run it from a Command Prompt (Blender stays closed; nothing of yours is touched):

    "C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe" -b --python benchmark.py

(use your own Blender folder and version in the path). It renders one 1920x1080 test frame
(a desk with papers, text, key/rim/fill lights, haze and depth of field) five ways and prints
the seconds each took, then a summary to paste back. The frames are saved next to this file in
benchmark_frames/ so the looks can be compared. Takes about 2-10 minutes on a GPU.

Optional: add "-- 25" at the end to render at 25% size, a quick check that it runs at all.
"""
import math
import os
import platform
import sys
import time

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "benchmark_frames")
PCT = int(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv[:-1] else 100


def eevee_engine() -> str:
    """EEVEE's engine id changed in 4.2 (BLENDER_EEVEE_NEXT) and back again in 4.5+."""
    ids = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    return "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in ids else "BLENDER_EEVEE"


def gpu_setup() -> str:
    """Turn on the best GPU backend Cycles has here; '' if there is none (CPU only)."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except KeyError:
        return ""
    for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.refresh_devices() if hasattr(prefs, "refresh_devices") else prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == backend]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            return f"{backend}: " + ", ".join(d.name for d in gpus)
    return ""


def material(name, colour, rough, bump, scale):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = colour
    bsdf.inputs["Roughness"].default_value = rough
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 8
    b = nt.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = bump
    nt.links.new(noise.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def build(haze: bool):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = 1920, 1080
    s.render.resolution_percentage = PCT
    s.render.image_settings.file_format = "PNG"
    world = bpy.data.worlds.new("world")
    s.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.01, 0.012, 0.015, 1)

    bpy.ops.mesh.primitive_plane_add(size=6)
    bpy.context.object.data.materials.append(material("wood", (0.12, 0.06, 0.03, 1), 0.45, 0.2, 8))
    paper = material("paper", (0.85, 0.82, 0.74, 1), 0.85, 0.05, 300)
    ink = bpy.data.materials.new("ink")
    ink.diffuse_color = (0.05, 0.05, 0.05, 1)
    for i, (x, y, r) in enumerate([(-0.6, 0.1, 8), (0.5, -0.1, -6), (0.0, 0.45, 3), (-0.2, -0.5, -12), (0.9, 0.5, 15)]):
        bpy.ops.mesh.primitive_plane_add(size=1, location=(x, y, 0.002 + i * 0.001))
        sheet = bpy.context.object
        sheet.scale = (0.42, 0.6, 1)
        sheet.rotation_euler.z = math.radians(r)
        sheet.data.materials.append(paper)
        bpy.ops.object.text_add(location=(x - 0.3, y + 0.35, 0.01 + i * 0.001))
        text = bpy.context.object
        text.data.body = "CASE FILE %02d" % (i + 1)
        text.data.size = 0.07
        text.rotation_euler.z = math.radians(r)
        text.data.materials.append(ink)

    for name, loc, energy, size, colour in [("key", (2, -2, 3), 900, 0.8, (1, 0.85, 0.7)),
                                            ("rim", (-2.5, 2, 1.5), 500, 0.3, (0.6, 0.75, 1)),
                                            ("fill", (0, -3, 2), 80, 3, (1, 1, 1))]:
        light = bpy.data.lights.new(name, "AREA" if name == "fill" else "SPOT")
        light.energy, light.color = energy, colour
        if name == "fill":
            light.size = size
        else:
            light.spot_size, light.shadow_soft_size = math.radians(45), size
        ob = bpy.data.objects.new(name, light)
        s.collection.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (Vector((0, 0, 0)) - ob.location).to_track_quat("-Z", "Y").to_euler()

    if haze:
        bpy.ops.mesh.primitive_cube_add(size=8, location=(0, 0, 2))
        m = bpy.data.materials.new("haze")
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.remove(nt.nodes["Principled BSDF"])
        vol = nt.nodes.new("ShaderNodeVolumePrincipled")
        vol.inputs["Density"].default_value = 0.02
        nt.links.new(vol.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
        bpy.context.object.data.materials.append(m)

    cam = bpy.data.cameras.new("camera")
    cam.lens = 50
    cam.dof.use_dof, cam.dof.aperture_fstop, cam.dof.focus_distance = True, 2.0, 2.6
    ob = bpy.data.objects.new("camera", cam)
    s.collection.objects.link(ob)
    s.camera = ob
    ob.location = (0.6, -1.9, 1.6)
    ob.rotation_euler = (Vector((0, 0, 0)) - ob.location).to_track_quat("-Z", "Y").to_euler()
    return s


def render(label, engine, samples, haze, gpu=""):
    s = build(haze)
    s.render.engine = engine
    if engine == "CYCLES":
        s.cycles.device = "GPU" if gpu else "CPU"
        s.cycles.samples = samples
        s.cycles.use_adaptive_sampling = True
        s.cycles.use_denoising = True
        s.cycles.max_bounces = 6
    else:
        s.eevee.taa_render_samples = samples
        if hasattr(s.eevee, "use_volumetric_shadows"):
            s.eevee.use_volumetric_shadows = True
    s.render.filepath = os.path.join(OUT, label + ".png")
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    seconds = time.time() - t0
    print(f"BENCH {label}: {seconds:.1f} s", flush=True)
    return seconds


def main():
    os.makedirs(OUT, exist_ok=True)
    gpu = gpu_setup()
    eevee = eevee_engine()
    runs = [("cycles_64_nohaze", "CYCLES", 64, False), ("cycles_64_haze", "CYCLES", 64, True),
            ("cycles_128_haze", "CYCLES", 128, True), ("eevee_32_haze", eevee, 32, True),
            ("eevee_64_haze", eevee, 64, True)]
    results = []
    # A first, unmeasured EEVEE render compiles its shaders, so the timed ones are like frame 2 onward.
    render("warmup", eevee, 1, True, gpu)
    for label, engine, samples, haze in runs:
        try:
            results.append((label, render(label, engine, samples, haze, gpu)))
        except Exception as e:  # keep going: one failed mode still leaves the others
            results.append((label, None))
            print(f"BENCH {label}: failed: {e}", flush=True)
    print("\n===== paste everything below this line back to Claude =====")
    print(f"Blender {bpy.app.version_string} | {platform.system()} {platform.release()} | "
          f"{platform.processor() or platform.machine()} | {os.cpu_count()} threads | "
          f"GPU {gpu or 'none found: Cycles ran on the CPU'} | size {PCT}%")
    for label, seconds in results:
        print(f"{label:18s} {'failed' if seconds is None else f'{seconds:6.1f} s'}")


main()
