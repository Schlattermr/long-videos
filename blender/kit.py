"""The toolkit every Blender shot is built with: how a shot is built, never what is in it.

A shot's build.py (written fresh for each shot by Claude, see longform/cinema.py) starts with
kit.start() and ends with kit.done(...). In between it makes its own set, lights, camera move and
text with these helpers, or with plain bpy where they don't fit. The helpers carry the lessons
of the cinema skill, so a fresh script doesn't repeat its mistakes: low grain, a lit backdrop
and haze instead of a 3D demo on black, thin rims instead of flat glows, eased moves that never
stop, labels square to the camera and kept inside the frame.

Run by `python -m longform.cinema still|render <shot folder>`, which sets:
  CINEMA_MODE    still (one frame), render (the whole animation) or check (the in-frame check only)
  CINEMA_FRAMES  the shot's length in frames (30 fps)
  CINEMA_FRAME   the frame for a still, or several ("6,1,12", with #### in CINEMA_OUT)
  CINEMA_OUT     the still's PNG, or the frame pattern for a render (…/frame_####)
  CINEMA_RANGE   with render: only frames first-last (the shot is rendered in chunks)
  CINEMA_SAMPLES EEVEE samples (32 by default); with CINEMA_ENGINE=CYCLES, Cycles samples (48)
  CINEMA_ENGINE  CYCLES to render with Cycles on the GPU (set by longform/cinema.py for every run, unless CINEMA_RENDERER=eevee);
                 anything else: EEVEE
  CINEMA_SCALE   resolution percentage (100; lower only for quick tests)
Units: 1 Blender unit = 1 metre. Frames count from 1.
"""
import json
import math
import os
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR, OLD_FONTS = ROOT / "blender" / "fonts", ROOT / "scenes" / "assets" / "fonts"
FONTS = {   # role -> file (see blender/fonts/README.md)
    "title": FONT_DIR / "InstrumentSerif-Regular.ttf",   # titles: a condensed serif
    "serif": FONT_DIR / "Newsreader-Light.ttf",          # light serif sub-lines, quotes, body text
    "ui": OLD_FONTS / "Inter-Variable.ttf",              # interface text, labels
    "display": OLD_FONTS / "Anton-Regular.ttf",          # bold condensed sans, headlines
    "heavy": OLD_FONTS / "ArchivoBlack-Regular.ttf",     # bold sans, label first lines, stamps
    "tall": OLD_FONTS / "BebasNeue-Regular.ttf",         # tall caps, numbers
    "hand": FONT_DIR / "Caveat-Bold.ttf",                # handwriting: anything handwritten
    "type": FONT_DIR / "CourierPrime-Regular.ttf",       # typewriter, documents
}
FPS, W, H = 30, 1920, 1080
MODE = os.getenv("CINEMA_MODE", "still")
FRAMES = int(os.getenv("CINEMA_FRAMES", "240"))
SHOT_DIR = Path(os.getenv("CINEMA_SHOT", "."))
_labels = []   # objects check_frame() looks at
_texts = []    # (body, font file) of every kit.text, for the spelling and glyph check outside Blender
_cues = []     # [frame, effect] of everything that pops in, for the shot's sound effects (sound.json, see done())


# ------------------------------------------------------------------ scene

def _cycles(s) -> None:
    """Cycles on the GPU: OptiX, else CUDA (or HIP, Metal, oneAPI). With no GPU this
    raises, so the render fails in seconds and is done in EEVEE instead (Cycles on two CPU cores would take hours)."""
    s.render.engine = "CYCLES"
    s.render.use_persistent_data = True   # what doesn't move stays loaded from frame to frame: the same picture, sooner
    c = s.cycles
    c.samples = int(os.getenv("CINEMA_SAMPLES", "48"))
    c.use_adaptive_sampling, c.adaptive_threshold = True, 0.02
    c.use_denoising = True
    try:
        c.denoiser = "OPENIMAGEDENOISE"
        c.denoising_use_gpu = True
    except (AttributeError, TypeError):
        pass   # (older or newer Blender: the default denoiser does)
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 6, 3, 3
    c.transmission_bounces, c.transparent_max_bounces = 6, 8
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            prefs.compute_device_type = kind
            getattr(prefs, "refresh_devices", prefs.get_devices)()
        except Exception:
            continue
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == kind
            c.device = "GPU"
            print(f"CYCLES on {kind}: {', '.join(d.name for d in gpus)}", flush=True)
            return
    raise RuntimeError("CYCLES needs a GPU and none was found")


def start(samples: int | None = None) -> bpy.types.Scene:
    """An empty scene set up for the shot: 1920x1080, 30 fps, frames 1..CINEMA_FRAMES, AgX
    colour, soft volumetric shadows. Call first."""
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    s = bpy.context.scene
    s.render.engine = "BLENDER_EEVEE"
    s.render.resolution_x, s.render.resolution_y = W, H
    s.render.resolution_percentage = int(os.getenv("CINEMA_SCALE", "100"))   # lower only for quick tests
    s.render.fps, s.frame_start, s.frame_end = FPS, 1, FRAMES
    s.eevee.taa_render_samples = samples or int(os.getenv("CINEMA_SAMPLES", "32"))
    s.eevee.use_volumetric_shadows = True
    s.eevee.volumetric_tile_size = "8"   # world()/haze_box() refine this when there is haze
    s.eevee.volumetric_samples = 64
    s.eevee.use_shadows = True
    s.eevee.use_raytracing = True   # reflections of what is in the picture: without them metal was a flat grey
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    if os.getenv("CINEMA_ENGINE", "").upper() == "CYCLES":
        _cycles(s)
    s.render.film_transparent = False
    s.render.image_settings.file_format = "PNG"
    world()
    return s


def world(colour=(0.02, 0.022, 0.026), strength: float = 1.0, haze: float = 0.0, haze_colour=(1, 1, 1)):
    """The world: a dim background light (never pure black) and, with haze > 0, haze filling the
    whole scene so light beams show as cones (0.005-0.03 reads in a room, 0.001-0.004 in a street or landscape; more
    greys the frame out)."""
    s = bpy.context.scene
    w = s.world or bpy.data.worlds.new("world")
    s.world = w
    nt = w.node_tree
    nt.nodes.clear()
    bg, out = nt.nodes.new("ShaderNodeBackground"), nt.nodes.new("ShaderNodeOutputWorld")
    bg.inputs["Color"].default_value = (*colour, 1)
    bg.inputs["Strength"].default_value = strength
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    # The haze fills a box round the whole set (sized by done()), not the world: a world's volume has no end, so it
    # swallowed all light from a sun or the sky (the picture went black), and in EEVEE no beam showed in it at all.
    for o in [o for o in s.objects if o.name.startswith("haze_world")]:   # (called again: the last call counts)
        bpy.data.objects.remove(o, do_unlink=True)
    if haze > 0:
        haze_box((100, 100, 100), (0, 0, 0), haze, colour=haze_colour).name = "haze_world"
    return w


def _fit_haze():
    """kit.world's haze box round everything in the set: the objects, the lamps, and the camera all along its move."""
    s = bpy.context.scene
    box = next((o for o in s.objects if o.name.startswith("haze_world")), None)
    if box is None:
        return
    pts = []
    for f in sorted({max(1, round(1 + k * (FRAMES - 1) / 6)) for k in range(7)}):
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        for o in s.objects:
            if o.name.startswith("haze") or o.hide_render:
                continue
            m = o.evaluated_get(dg).matrix_world
            if o.type in ("MESH", "CURVE", "FONT", "SURFACE", "META"):
                pts += [m @ Vector(c) for c in o.evaluated_get(dg).bound_box]
            elif o.type == "CAMERA" or (o.type == "LIGHT" and o.data.type != "SUN"):
                pts.append(m.translation.copy())
    s.frame_set(1)
    lo, hi = Vector(map(min, *pts)), Vector(map(max, *pts))
    pad = max(hi - lo) * .02 + .2   # (clear of the walls and the floor: never in the same plane)
    box.location, box.scale = (lo + hi) / 2, hi - lo + Vector((pad, pad, pad)) * 2


def _clean_haze():
    """Haze needs finer volume tiles and 64+ samples, or it renders with a dotted pattern."""
    e = bpy.context.scene.eevee
    e.volumetric_tile_size = "4"
    e.taa_render_samples = max(e.taa_render_samples, 64)


def haze_box(size=(10, 10, 4), at=(0, 0, 2), density: float = 0.02, floor_heavy: bool = False,
             colour=(1, 1, 1)):
    """Haze in a box only (mist over a floor or a model, light shafts in one place). With
    floor_heavy, densest at the bottom and gone at the top, for mist lying on a surface."""
    _clean_haze()
    bpy.ops.mesh.primitive_cube_add(size=1, location=at)
    box = bpy.context.object
    box.scale = size
    box.name = "haze"
    m = bpy.data.materials.new("haze")
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    v = nt.nodes.new("ShaderNodeVolumePrincipled")
    v.inputs["Color"].default_value = (*colour[:3], 1)
    v.inputs["Anisotropy"].default_value = 0.3   # light scatters forward: beams read
    if floor_heavy:   # density falls with height inside the box
        tc, sep = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeMapRange")
        ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.0, 0.6
        ramp.inputs["To Min"].default_value, ramp.inputs["To Max"].default_value = density, 0.0
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        nt.links.new(sep.outputs["Z"], ramp.inputs["Value"])
        nt.links.new(ramp.outputs[0], v.inputs["Density"])
    else:
        v.inputs["Density"].default_value = density
    nt.links.new(v.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    box.data.materials.append(m)
    return box


# ------------------------------------------------------------------ materials

def material(name: str, colour=(0.8, 0.8, 0.8), rough: float = 0.5, metal: float = 0.0, bump: float = 0.0,
             bump_scale: float = 60.0, emit: float = 0.0, emit_colour=None, alpha: float = 1.0, transmission: float = 0.0):
    """A Principled material. bump > 0 adds fine noise to the surface (paper fibres at ~0.05 and
    scale 300, wood ~0.2 and 8, worn metal ~0.1 and 40): flat surfaces read as fake, so most
    things want a little. emit > 0 makes it glow (screens, bulbs, neon) in emit_colour."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*colour[:3], 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Transmission Weight"].default_value = transmission
    if transmission:   # EEVEE shows glass as a dark block unless it traces what is behind it (as Cycles always does)
        m.use_raytrace_refraction = bpy.context.scene.eevee.use_raytracing = True
    if emit:
        b.inputs["Emission Color"].default_value = (*(emit_colour or colour)[:3], 1)
        b.inputs["Emission Strength"].default_value = emit
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
    if bump:
        n, bm = nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeBump")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = bump_scale, 8
        bm.inputs["Strength"].default_value = bump
        nt.links.new(n.outputs["Fac"], bm.inputs["Height"])
        nt.links.new(bm.outputs["Normal"], b.inputs["Normal"])
        # the same noise varies the roughness a little: smudges, wear
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = max(0, rough - .15), min(1, rough + .15)
        nt.links.new(n.outputs["Fac"], mr.inputs["Value"])
        nt.links.new(mr.outputs[0], b.inputs["Roughness"])
    return m


def _matt(mat):
    """No sheen at all: the lamps' reflection turned a black card, or dark ink, mid-grey, and its words unreadable."""
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Specular IOR Level"].default_value, b.inputs["Roughness"].default_value = 0, 1
    return mat


PAPER = dict(colour=(0.86, 0.83, 0.76), rough=0.85, bump=0.05, bump_scale=300)
OLD_PAPER = dict(colour=(0.78, 0.70, 0.55), rough=0.9, bump=0.08, bump_scale=250)
WOOD = dict(colour=(0.16, 0.08, 0.035), rough=0.45, bump=0.2, bump_scale=8)
METAL = dict(colour=(0.6, 0.6, 0.62), rough=0.3, metal=1.0, bump=0.08, bump_scale=40)
BRASS = dict(colour=(0.75, 0.55, 0.25), rough=0.3, metal=1.0, bump=0.06, bump_scale=40)
CONCRETE = dict(colour=(0.35, 0.34, 0.32), rough=0.9, bump=0.3, bump_scale=20)
GLASS = dict(colour=(0.95, 0.97, 1.0), rough=0.05, transmission=1.0)


def image_material(path, name: str = "image", rough: float = 0.6, emit: float = 0.0):
    """A material showing an image (a photo, never words: those are kit.text; a screen when emit > 0)."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path))
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    if emit:
        nt.links.new(tex.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit
    return m


def paint(obj, mat):
    """Give obj the material (a material, or a dict like kit.PAPER)."""
    if isinstance(mat, dict):
        mat = material(obj.name + "_mat", **mat)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


# ------------------------------------------------------------------ objects

def box(size=(1, 1, 1), at=(0, 0, 0), mat=None, bevel: float = 0.0, name: str = "box"):
    """A box of size (x, y, z) metres centred at `at`. bevel rounds the edges a little so they
    catch light (0.003-0.02): sharp CG edges look fake."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=at)
    o = bpy.context.object
    o.name, o.scale = name, size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments = bevel, 3
    if mat is not None:
        paint(o, mat)
    return o


def plane(size=(1, 1), at=(0, 0, 0), rot=(0, 0, 0), mat=None, name: str = "plane"):
    """A flat rectangle (w, h) lying on the ground; rot in degrees (90, 0, 0 stands it up facing -Y)."""
    bpy.ops.mesh.primitive_plane_add(size=1, location=at, rotation=[math.radians(r) for r in rot])
    o = bpy.context.object
    o.name, o.scale = name, (*size, 1)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mat is not None:
        paint(o, mat)
    return o


def sheet(size=(0.21, 0.297), at=(0, 0, 0), rot_z: float = 0.0, mat=None, curl: float = 0.004, image=None, name="sheet"):
    """A sheet of paper with a little thickness and curl, so it catches light (A4 by default; its waves dip up to half
    of curl below `at`: lay it 0.004 above a desk, or the desk shows through). image puts a picture or printed page on it."""
    o = plane(size, at, (0, 0, rot_z), name=name)
    o.modifiers.new("thick", "SOLIDIFY").thickness = 0.0006
    sub = o.modifiers.new("sub", "SUBSURF")   # simple: more vertices to bend, corners stay square
    sub.subdivision_type, sub.levels, sub.render_levels = "SIMPLE", 4, 4
    if curl:   # a gentle waviness, as real paper never lies flat
        tex = bpy.data.textures.new(name + "_wave", "CLOUDS")
        tex.noise_scale = 0.15
        d = o.modifiers.new("wave", "DISPLACE")
        d.texture, d.strength, d.mid_level = tex, curl, 0.5
    paint(o, image_material(image, name + "_img", rough=0.85) if image else (mat or PAPER))
    return o


def image_plane(path, width: float = 1.0, at=(0, 0, 0), rot=(90, 0, 0), emit: float = 0.0, name="picture"):
    """A plane showing an image at its own aspect ratio, `width` metres wide (a photo, a
    poster, a screen with emit ~2-6). Standing up and facing -Y by default."""
    img = bpy.data.images.load(str(path))
    w, h = img.size
    o = plane((width, width * h / max(w, 1)), at, rot, name=name)
    paint(o, image_material(path, name, emit=emit))
    return o


def text(body: str, size: float = 0.1, at=(0, 0, 0), rot=(90, 0, 0), font: str = "ui", colour=(0.95, 0.95, 0.95),
         emit: float = 0.0, align: str = "LEFT", depth: float = 0.0, width: float = 0.0, name: str = "text"):
    """Real text in the scene. font is a role from kit.FONTS (title, serif, ui, display, heavy,
    tall, hand, type). Standing up facing the camera at -Y by default; rot (0, 0, z) lays it on a
    desk. emit > 0 for glowing interface text (1-4). width > 0 wraps lines to that many metres.
    Every text is checked by check_frame()."""
    c = bpy.data.curves.new(name, "FONT")
    c.body, c.size, c.align_x, c.extrude = str(body), size, align, depth
    c.font = bpy.data.fonts.load(str(FONTS.get(font, font)), check_existing=True)
    if width:
        c.text_boxes[0].width = width
    o = bpy.data.objects.new(name, c)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.rotation_euler = at, [math.radians(r) for r in rot]
    o.data.materials.append(_matt(material(name + "_ink", colour, emit=emit)))
    _labels.append(o)
    _texts.append({"body": str(body), "font": Path(str(FONTS.get(font, font))).name, "object": o.name})
    return o


def line(points, width: float = 0.003, colour=(1, 1, 1), emit: float = 3.0, name: str = "line"):
    """A thin glowing line through the points (a callout leader, a route on a map, a thread).
    draw_on() animates it drawing itself."""
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", width, 2
    sp = c.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, xyz in zip(sp.points, points):
        p.co = (*xyz, 1)
    o = bpy.data.objects.new(name, c)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(material(name + "_glow", colour, emit=emit))
    return o


def callout(point, label_at, title: str, sub: str = "", frame: int = 1, size: float = 0.06, colour=(1, 1, 1)):
    """A documentary callout: a small marker on the subject at `point`, a thin white leader line
    drawing out to `label_at`, and a label card there (a bold first line, a lighter sub-line beneath, on its own
    solid backing) running on from `label_at` away from the subject, kept square to the camera. (To the left when it is
    left of `point` and fits the frame there, else to the right: see _place_callouts.) Appears from `frame`. Returns the
    objects."""
    bpy.ops.mesh.primitive_uv_sphere_add(radius=size * 0.12, location=point)
    dot = bpy.context.object
    paint(dot, material("dot", colour, emit=4))
    ln = line([point, label_at], width=size * 0.02, colour=colour, emit=2.5)
    draw_on(ln, frame, frame + 15)
    # one holder turns to the camera (x right, y up), so the lines and their card stay together from any angle
    hold = empty("callout", label_at)
    face_camera(hold)
    dark = sum(colour[:3]) / 3 < .4   # dark words get a pale card
    t1 = text(title, size, (size * .4, size * .15, 0), (0, 0, 0), font="heavy", colour=colour, emit=0 if dark else 1.2)
    t2 = text(sub, size * 0.6, (size * .4, -size * .7, 0), (0, 0, 0), font="ui", colour=colour if dark else (.8, .8, .8),
              emit=0 if dark else .8) if sub else None
    bpy.context.view_layer.update()   # the texts' widths
    w = max(t.dimensions.x for t in (t1, t2) if t) + size * .8
    top, low = size * 1.2, -size * (1.1 if sub else .2)
    card = box((w, top - low, size * .04), mat=_matt(material("callout_card", (.8, .8, .78) if dark else (.02, .022, .028))),
               name="callout_card")
    card.location = (w / 2, (top + low) / 2, -size * .06)
    for o in (card, t1, t2):
        if o:
            o.parent = hold
    for o in (dot, card, t1, t2):
        if o:
            pop(o, frame + (0 if o is dot else 10))
    _cues[:] = [c for c in _cues if c[2] != dot.name]   # (the sound belongs to the card, not to the marker a third of a second before it)
    hold["callout"] = json.dumps([o.name for o in (dot, ln, card, t1, t2) if o])   # (drop_texts takes it out whole)
    hold["width"], hold["shown"] = w, frame + 25   # (for _place_callouts)
    return [o for o in (dot, ln, card, t1, t2) if o]


def _place_callouts():
    """A callout left of what it points at gets its card on the far side of the line's end: running right from
    there, the leader line was drawn straight across the card and its words. Left as it is where the card would
    then leave the frame. Run by done(), when the camera and its move are known."""
    from bpy_extras.object_utils import world_to_camera_view
    s = bpy.context.scene
    for hold in [o for o in s.objects if "callout" in o and "width" in o]:
        dot, _, *parts = json.loads(hold["callout"])
        dot, parts = bpy.data.objects.get(dot), [bpy.data.objects[n] for n in parts if n in bpy.data.objects]
        if dot is None or not parts:
            continue
        w, left, fits = hold["width"], True, True
        for f in {min(FRAMES, max(1, int(hold["shown"]))), FRAMES}:
            s.frame_set(f)
            see = lambda p: world_to_camera_view(s, s.camera, p)
            left = left and see(hold.matrix_world.translation).x < see(dot.matrix_world.translation).x
            fits = fits and see(hold.matrix_world @ Vector((-w, 0, 0))).x > 0.05
        if left and fits:
            for o in parts:
                o.location.x -= w
    s.frame_set(1)


# ------------------------------------------------------------------ light

def light(kind: str = "AREA", at=(3, -3, 4), aim=(0, 0, 0), power: float = 500, colour=(1, 1, 1), size: float = 1.0,
          spot_deg: float = 45, name: str = ""):
    """A light at `at` pointed at `aim`. kind AREA (soft, size in metres), SPOT (a beam, shows as a
    cone in haze), POINT (a bulb) or SUN (power is then strength ~2-6). Power in watts."""
    li = bpy.data.lights.new(name or kind.lower(), kind)
    li.energy, li.color = power, colour
    if kind == "AREA":
        li.size = size
    elif kind == "SPOT":
        li.spot_size, li.spot_blend, li.shadow_soft_size = math.radians(spot_deg), 0.3, size * 0.2
    elif kind == "POINT":
        li.shadow_soft_size = size * 0.1
    o = bpy.data.objects.new(li.name, li)
    bpy.context.scene.collection.objects.link(o)
    o.location = at
    aim_at(o, aim)
    return o


def rig(target=(0, 0, 0), key=600, rim=400, fill=60, warm=(1, .85, .7), cool=(.6, .75, 1), spread: float = 4.0):
    """The house lighting: a warm key from the front side and above, a cool rim from behind on
    the other side (the thin bright edge that separates subject from background) and a little
    fill. Returns (key, rim, fill); move or recolour them to suit the shot."""
    t = Vector(target)
    k = light("AREA", t + Vector((spread * .6, -spread * .7, spread * .8)), t, key, warm, size=1.2, name="key")
    r = light("SPOT", t + Vector((-spread * .7, spread * .8, spread * .5)), t, rim, cool, size=.4, spot_deg=35, name="rim")
    f = light("AREA", t + Vector((-spread * .3, -spread, spread * .3)), t, fill, (1, 1, 1), size=3, name="fill")
    return k, r, f


def flicker(obj, frame: int, prop: str = "energy"):
    """A light (or an emissive text's strength) stutters on at `frame` and stays on: off, on,
    off, on, hold. obj is a light object (energy) or any object with a material (emission)."""
    target, path = (obj.data, prop) if obj.type == "LIGHT" else \
        (obj.active_material.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"], "default_value")
    full = getattr(target, path)
    for f, on in ((frame - 1, 0), (frame, 1), (frame + 2, 0), (frame + 3, 1), (frame + 5, .3), (frame + 6, 1)):
        setattr(target, path, full * on)
        target.keyframe_insert(path, frame=f)
    _constant(target, path)


# ------------------------------------------------------------------ camera and motion

def camera(at=(0, -6, 2), aim=(0, 0, 1), lens: float = 50, fstop: float = 2.8, focus=None):
    """The shot camera at `at` looking at `aim`, with depth of field focused on `focus` (an
    object or a point; the aim point by default). Lower fstop = shallower focus (1.4-4). The
    camera tracks an empty named "aim", so moving or animating that empty re-aims it."""
    cam = bpy.data.cameras.new("camera")
    cam.lens, cam.dof.use_dof, cam.dof.aperture_fstop = lens, True, fstop
    o = bpy.data.objects.new("camera", cam)
    bpy.context.scene.collection.objects.link(o)
    bpy.context.scene.camera = o
    o.location = at
    target = empty("aim", aim)
    con = o.constraints.new("TRACK_TO")
    con.target, con.track_axis, con.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
    # (by default the aim itself, so the focus goes with it when the aim is moved)
    cam.dof.focus_object = focus if isinstance(focus, bpy.types.Object) else empty("focus", focus) if focus else target
    for x in bpy.context.scene.objects:   # labels made before the camera, or facing an earlier one
        for c in x.constraints:
            if c.name.startswith("face_camera"):
                c.target = o
    return o


def empty(name: str = "empty", at=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.location = at
    return o


def aim_at(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def move(obj, prop: str, keys: dict, ease: str = "EASE_IN_OUT"):
    """Keyframes {frame: value} on obj.<prop> ("location", "rotation_euler" in radians, "scale",
    or a data path like 'data.energy'), eased: EASE_IN_OUT, EASE_IN (starts slowly), EASE_OUT (ends slowly) or
    LINEAR. The house rule: the camera always moves."""
    target, attr = obj, prop
    if "." in prop:
        *path, attr = prop.split(".")
        for p in path:
            target = getattr(target, p)
    for f, v in sorted(keys.items()):
        setattr(target, attr, v)
        target.keyframe_insert(attr, frame=f)
    _ease(target, ease, attr)


def push(cam, to, start: int = 1, end: int | None = None):
    """A slow push-in (or any glide) of the camera from where it is (at `start`, after any earlier push) to `to`
    over the shot."""
    at = list(cam.location)   # (after a depsgraph update that is where it is on frame 1, not where the last push left it)
    for fc in _fcurves(cam, "location"):
        at[fc.array_index] = fc.evaluate(start)
    move(cam, "location", {start: tuple(at), end or FRAMES: tuple(to)})


def orbit(cam, degrees: float = 20, centre=None, start: int = 1, end: int | None = None):
    """Swing the camera around `centre` (the aim point by default) by `degrees` over the shot:
    10-40 degrees reads as cinema, more as a turntable. Labels stay square with face_camera()."""
    aim = next((c.target for c in cam.constraints if c.type == "TRACK_TO" and c.target), None)   # (its own: a second camera has a second aim)
    centre = Vector(centre or (aim or bpy.data.objects["aim"]).location)
    pivot = empty("orbit", centre)
    bpy.context.view_layer.update()   # the pivot's matrix is stale until then: the camera jumped onto the aim point
    # an orbit made earlier swings inside this one; and with the parent's inverse the camera's own location stays in
    # the scene's coordinates, so kit.push before or after an orbit still means the same places
    top = cam
    while top.parent is not None and top.parent.name.startswith("orbit"):
        top = top.parent
    top.parent, top.matrix_parent_inverse = pivot, pivot.matrix_world.inverted()
    move(pivot, "rotation_euler", {start: (0, 0, 0), end or FRAMES: (0, 0, math.radians(degrees))})
    return pivot


def drift(obj, amount=(0.02, 0.02, 0.01), period: int = 90, offset: int = 0):
    """A small slow wander (floating panels, a hanging lamp): never perfectly still."""
    base = Vector(obj.location)
    keys = {}
    for i, f in enumerate(range(1 + offset, FRAMES + period, max(1, period // 2))):
        s = 1 if i % 2 else -1
        keys[f] = tuple(base + Vector((amount[0] * s, amount[1] * -s * .6, amount[2] * s * .8)))
    move(obj, "location", keys)


def pop(obj, frame: int, overshoot: float = 1.12, out: int | None = None):
    """Pop in at `frame` (scale 0, past full size, settle over half a second); with `out`,
    shrink away over the last quarter second before that frame."""
    full = tuple(obj.scale)
    if not any(full) and "popped" in obj:   # popped out before: back to the size it had
        full = tuple(obj["popped"])
    obj["popped"] = full
    if frame > 2:   # (a piece already there when the shot opens makes no sound)
        body = str(getattr(obj.data, "body", "")) if obj.type == "FONT" else ""
        _cues.append([int(frame), ("cash" if "$" in body else "click") if obj.type == "FONT" else "slap", obj.name])
    keys = {frame: (0, 0, 0), frame + 9: tuple(v * overshoot for v in full), frame + 15: full}
    if frame > 1:
        keys[frame - 1] = (0, 0, 0)
    if out:   # (soon after it came: it stops growing there, or it came back after `out` and stayed)
        out = max(out, frame + 2)
        keys = {f: v for f, v in keys.items() if f <= frame or f < out - 8}
        keys[max(out - 8, frame + 1)], keys[out] = full, (0, 0, 0)
    move(obj, "scale", keys)


def draw_on(curve_obj, start: int, end: int):
    """A line draws itself from its first point to its last between the two frames."""
    move(curve_obj, "data.bevel_factor_end", {start: 0.0, end: 1.0})
    curve_obj.data.bevel_factor_mapping_end = "SPLINE"


def face_camera(obj):
    """Keep obj square to the camera during any move (labels, cards, floating panels): its own x points right, y up and z
    at the camera, so a card is thin along z."""
    con = obj.constraints.new("COPY_ROTATION")
    con.name = "face_camera"   # (kit.camera points it at itself when it is made later)
    con.target = bpy.context.scene.camera
    return con


def _fcurves(idblock, attr: str = ""):
    """The animation curves of a datablock; with attr, only the ones of that property of it (or of a part of it,
    such as a node's input)."""
    if attr:
        path = idblock.path_from_id(attr)
        return [fc for fc in _fcurves(idblock.id_data) if fc.data_path == path]
    ad = getattr(idblock, "animation_data", None)
    act = ad and ad.action
    if not act:
        return []
    if hasattr(act, "fcurves"):   # Blender 4.3 and older
        return list(act.fcurves)
    from bpy_extras import anim_utils   # 4.4+: layered actions
    bag = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)
    return list(bag.fcurves) if bag else []


def _ease(idblock, ease: str, attr: str):
    """Only the curves of the property just keyed: a kit.pop used to turn a LINEAR move of the same thing into an
    eased one."""
    # LINEAR is a kind of curve in Blender, not an easing: asked for as one, it stopped the whole script (two shots lost).
    # And an easing does nothing to a BEZIER curve: EASE_IN and EASE_OUT came out the same as EASE_IN_OUT.
    kind = "LINEAR" if ease == "LINEAR" else "SINE" if ease in ("EASE_IN", "EASE_OUT") else "BEZIER"
    ease = ease if ease in ("EASE_IN", "EASE_OUT", "AUTO") else "EASE_IN_OUT"
    for fc in _fcurves(idblock, attr):
        for k in fc.keyframe_points:
            k.interpolation, k.easing = kind, ease
            k.handle_left_type = k.handle_right_type = "AUTO_CLAMPED"


def _constant(idblock, attr: str):
    for fc in _fcurves(idblock, attr):
        for k in fc.keyframe_points:
            k.interpolation = "CONSTANT"


# ------------------------------------------------------------------ checking and finishing

def _live(objs) -> list:
    """The objects still in the file: one the script made and then deleted stopped the whole shot at its check."""
    out = []
    for o in objs:
        try:
            if o.name in bpy.data.objects:
                out.append(o)
        except ReferenceError:
            pass
    return out


def check_frame(objs=None, margin: float = 0.04) -> list:
    """Every text (and any objects given) fully inside the frame, in front of the camera, and not hidden
    behind something else, at seven frames through the shot (while it is shown: a text scaled to nothing
    is skipped). Prints and returns the problems ([] = all good)."""
    from bpy_extras.object_utils import world_to_camera_view
    s = bpy.context.scene
    problems, seen = [], set()
    frames = sorted({max(1, min(FRAMES, round(1 + k * (FRAMES - 1) / 6))) for k in range(7)})
    for f in frames:
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = s.camera.matrix_world.translation
        for o in _live((objs or []) + _labels):
            if max(abs(v) for v in o.evaluated_get(dg).matrix_world.to_scale()) < 1e-4 or not _shown(o):
                continue   # not there at this frame (itself, or the card it is on)
            ev = o.evaluated_get(dg)
            pts = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
            for p in pts:
                x, y, z = world_to_camera_view(s, s.camera, p)
                if not (margin < x < 1 - margin and margin < y < 1 - margin and z > 0):
                    if (o.name, "out") not in seen:
                        problems.append({"object": o.name, "frame": f, "x": round(x, 2), "y": round(y, 2),
                                         "problem": "cut off by the frame edge"})
                        seen.add((o.name, "out"))
                    break
            else:
                # something nearer the camera than the text, across most of it: the text is hidden (a storefront
                # in front of the sign behind it). Gaps between letters see through to what is behind: not counted.
                mid = sum(pts, Vector()) / 8
                aims = [mid] + [mid.lerp(p, .5) for p in pts[::2]]
                blocked, by = 0, ""
                for a in aims:
                    d = (a - cam)
                    hit = _ray(s, dg, cam, d.normalized(), far=d.length + 1)
                    if hit and hit[1] != o.name and hit[0] < d.length - .03:
                        blocked, by = blocked + 1, hit[1]
                if blocked >= 4 and (o.name, "hid") not in seen:
                    problems.append({"object": o.name, "frame": f, "problem": f"hidden behind {by}"})
                    seen.add((o.name, "hid"))
    # still coming on in the last 0.4 s: the shot cuts away mid-reveal, before it can be read (a text that
    # leaves at the end, down to nothing, is meant)
    late = max(1, FRAMES - 12)
    for o in _live((objs or []) + _labels):
        s.frame_set(FRAMES)   # (its size in the set: it may come on with the group it is in)
        end = max(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.to_scale())
        s.frame_set(late)
        before = max(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.to_scale())
        if end > 1e-4 and before < .9 * end:
            problems.append({"object": o.name, "frame": late, "problem": "still appearing in the last 0.4 s: "
                             "it comes on too late to be read before the cut"})
    s.frame_set(1)
    print("IN_FRAME_CHECK", json.dumps(problems) if problems else "all inside the frame and in view", flush=True)
    return problems


TEXT_MIN_EM, TEXT_MAX_TURN, TEXT_MARGIN = 0.035, 35.0, 0.03   # an em of the frame's height; degrees off facing


def _shown(o) -> bool:
    """Whether a text is drawn at all at the current frame: not hidden (itself or a parent, keyframed or not)
    and not faded (every Principled material on it at least 0.9 opaque). A text fading in or out is checked
    once it is fully there."""
    p = o
    while p is not None:
        if p.hide_render:
            return False
        p = p.parent
    for slot in o.material_slots:
        m = slot.material
        if m is not None and m.use_nodes and m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == "BSDF_PRINCIPLED" and n.inputs["Alpha"].default_value < 0.9:
                    return False
    return True


def _overlap(p, q) -> float:
    """How much of the smaller of two texts the other covers on screen: their own outlines (corners in order), since the
    upright boxes round two lines on a page lying a little crooked overlap though the lines don't."""
    def area(t):
        return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(t, t[1:] + t[:1])) / 2
    p, q = (t if area(t) > 0 else t[::-1] for t in (p, q))
    both = p
    for a, b in zip(q, q[1:] + q[:1]):   # p cut along each side of q
        side = [(b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) for x, y in both]
        cut = []
        for k, (c, d) in enumerate(zip(both, both[1:] + both[:1])):
            m, n = side[k], side[(k + 1) % len(both)]
            if m >= 0:
                cut.append(c)
            if m * n < 0:
                cut.append(tuple(u + (v - u) * m / (m - n) for u, v in zip(c, d)))
        both = cut
    return abs(area(both)) / max(min(area(p), area(q)), 1e-6)


def text_report(step: int = 3) -> dict:
    """The hard readability check of every text in the scene (kit.text or plain bpy), every `step` frames and at
    the test frames, while it is shown (at least 0.9 of its resting size, not hidden or faded): wholly inside the frame, facing the
    camera (within TEXT_MAX_TURN degrees, never from behind), big enough (an em at least TEXT_MIN_EM of the
    frame's height) and with nothing in front of it. Also where each text is on screen at each of those frames
    (pixels, top-left origin), so its contrast can be measured on the rendered frames outside Blender.
    Writes text_report.json in the shot folder and returns {"problems": [...], "boxes": {frame: [...]}}."""
    from bpy_extras.object_utils import world_to_camera_view
    sc = bpy.context.scene
    texts = [o for o in sc.objects if o.type == "FONT" and str(o.data.body).strip()]
    frames = sorted(set(range(1, FRAMES + 1, step)) | {FRAMES} |
                    {int(x) for x in os.getenv("CINEMA_FRAME", "").split(",") if x.strip().isdigit()})
    frames = [f for f in frames if 1 <= f <= FRAMES]
    size = {}
    for f in frames:
        sc.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        for o in texts:   # a hidden or faded text counts as not there (size 0) at that frame
            size.setdefault(o.name, []).append(max(abs(v) for v in o.evaluated_get(dg).matrix_world.to_scale())
                                               if _shown(o) else 0.0)
    # its resting size: the middle of the sizes it is shown at (kit.pop overshoots to 1.12 and settles back, so the
    # largest size would leave the settled text unchecked); frames under 0.9 of it are it growing in or shrinking out
    big = {}
    for k, v in size.items():
        on = sorted(x for x in v if x > 1e-4)
        big[k] = on[len(on) // 2] if on else 0.0
    problems, boxes, bad = [], {}, {}
    for k, f in enumerate(frames):
        sc.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = sc.camera.matrix_world.translation
        corners = {}   # each text's front face on screen at this frame, in pixels
        for o in texts:
            if big[o.name] < 1e-4 or size[o.name][k] < 0.9 * big[o.name]:
                continue   # not on screen yet, or on its way in or out
            ev = o.evaluated_get(dg)
            mw = ev.matrix_world
            pts = [mw @ Vector(c) for c in ev.bound_box]
            proj = [world_to_camera_view(sc, sc.camera, p) for p in pts]
            why = []
            if not all(TEXT_MARGIN < x < 1 - TEXT_MARGIN and TEXT_MARGIN < y < 1 - TEXT_MARGIN and z > 0 for x, y, z in proj):
                why.append(("edge", "cut off by the frame edge or behind the camera"))
            mid = sum(pts, Vector()) / 8
            normal = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
            # (off to the side of a wide lens a card square to the camera faces past it, and is still drawn undistorted)
            turn = min(math.degrees(math.acos(max(-1.0, min(1.0, normal.dot(d.normalized())))))
                       for d in (cam - mid, sc.camera.matrix_world.to_3x3() @ Vector((0, 0, 1))))
            if turn > TEXT_MAX_TURN:
                why.append(("turn", f"turned {turn:.0f} degrees away from the camera" + (" (seen from behind)" if turn > 90 else "")))
            a = world_to_camera_view(sc, sc.camera, mw @ Vector((0, 0, 0)))
            b = world_to_camera_view(sc, sc.camera, mw @ Vector((0, o.data.size, 0)))
            em = math.hypot((a.x - b.x) * W / H, a.y - b.y)
            if em < TEXT_MIN_EM:
                why.append(("small", f"too small to read: its letters are {em * H:.0f} px high, at least {TEXT_MIN_EM * H:.0f}"))
            aims = [mid] + [mid.lerp(p, .6) for p in pts]
            blocked, by = 0, ""
            for t in aims:
                d = t - cam
                hit = _ray(sc, dg, cam, d.normalized(), far=d.length + 1)
                if hit and hit[1] != o.name and hit[0] < d.length - .02:
                    blocked, by = blocked + 1, hit[1]
            if blocked >= 2:
                why.append(("hidden", f"partly hidden behind {by}"))
            if all(z > 0 for _, _, z in proj):
                xs, ys = [x * W for x, _, _ in proj], [(1 - y) * H for _, y, _ in proj]
                corners[o.name] = [(xs[k], ys[k]) for k in (1, 5, 6, 2)]
                boxes.setdefault(f, []).append([o.name, round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))])
            for cat, w in why:
                bad.setdefault((o.name, cat), []).append((f, w))
        # two texts on top of each other on screen (one written over the other on one episode's tank): both unreadable
        here = boxes.get(f, [])
        for x in range(len(here)):
            for y in range(x + 1, len(here)):
                a, b = here[x], here[y]
                if _overlap(corners[a[0]], corners[b[0]]) > .12:
                    bad.setdefault((a[0], "overlap"), []).append((f, f"on top of the text \"{str(bpy.data.objects[b[0]].data.body)[:30]}\""))
    for (name, _), hits in bad.items():
        fs = [f for f, _ in hits]
        problems.append({"object": name, "body": str(bpy.data.objects[name].data.body)[:60],
                         "frames": f"{fs[0]}-{fs[-1]}" if len(fs) > 1 else str(fs[0]), "problem": hits[0][1]})
    sc.frame_set(1)
    out = {"problems": problems, "boxes": boxes, "step": step, "frames": FRAMES,
           "bodies": {o.name: str(o.data.body)[:60] for o in texts}}
    try:
        (SHOT_DIR / "text_report.json").write_text(json.dumps(out))
    except OSError:
        pass
    print("TEXT_REPORT", json.dumps(problems) if problems else "[]", flush=True)
    return out


def _is_mist(ob) -> bool:
    """A volume and no surface: haze a script made itself, under any name (a sign seen through it was "hidden")."""
    outs = [n for sl in ob.material_slots if sl.material and sl.material.node_tree
            for n in sl.material.node_tree.nodes if n.type == "OUTPUT_MATERIAL"]
    return bool(outs) and all(n.inputs["Volume"].is_linked and not n.inputs["Surface"].is_linked for n in outs)


def _ray(s, dg, origin, d, far: float = 1000.0):
    """The first surface a ray from the camera meets: haze, and objects hidden from the render,
    are looked through. (distance, object name) or None."""
    o, gone = origin.copy(), 0.0
    for _ in range(6):
        hit, loc, _n, _i, ob, _m = s.ray_cast(dg, o, d, distance=far - gone)
        if not hit:
            return None
        gone += (loc - o).length
        if ob is not None and (ob.name.startswith("haze") or ob.hide_render or _is_mist(ob)):
            o = loc + d * 1e-3
            continue
        return gone, ob.name if ob else ""
    return None


def _fit_camera():
    """The lens made to suit the set's scale, before anything is checked or rendered (the same in every mode).
    Blender cuts away everything within 10 cm of a new camera, and a real lens that close is sharp in a sliver a
    millimetre deep: a correct close-up of coins rendered as an empty picture. Then, if the picture still melts into
    blur somewhere, the aperture is closed until it doesn't."""
    s = bpy.context.scene
    cam = s.camera
    if not cam or cam.type != "CAMERA" or cam.data.type != "PERSP":
        return
    d, dof = cam.data, cam.data.dof
    near = 1e9
    for f in sorted({round(1 + k * (FRAMES - 1) / 12) for k in range(13)}):
        s.frame_set(f)
        ev = cam.evaluated_get(bpy.context.evaluated_depsgraph_get())
        at = dof.focus_object or bpy.data.objects.get("aim")
        near = min(near, (at.matrix_world.translation - ev.matrix_world.translation).length if at else ev.data.dof.focus_distance)
    s.frame_set(1)
    d.clip_start = min(d.clip_start, max(near * .1, 1e-4))
    if not dof.use_dof:
        return
    lens = d.lens / 1000
    if near < 1:   # as much of the picture in focus as a set a metre away would have
        dof.aperture_fstop *= max(1, (1 - lens) / max(near - lens, .002))
    for _ in range(5):
        if not any("out of focus" in p["why"] for p in check_camera(say=False)):
            return
        dof.aperture_fstop *= 2
    dof.use_dof = False


def check_camera(blur: float = 0.015, near: float = 0.05, share: float = 0.85, say: bool = True) -> list:
    """What the camera actually sees, about 24 times through the shot (not only at the test frames):
    a frame where nearly all of the view is a surface right against the lens, or is so far out of
    focus that nothing can be made out, renders as a flat, empty colour. Prints and returns the
    problems ([] = all good)."""
    s = bpy.context.scene
    cam = s.camera
    if not cam or cam.type != "CAMERA" or cam.data.type != "PERSP":   # (a flat top-down map camera: rays don't fan out)
        print("CAMERA_CHECK not run (not a perspective camera)", flush=True)
        return []
    step = max(1, FRAMES // 24)
    grid = [(x / 6, y / 4) for x in range(1, 6) for y in range(1, 4)]   # 15 points spread over the frame
    bad = []
    for f in list(range(1, FRAMES + 1, step)) + [FRAMES]:
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = cam.evaluated_get(dg)
        mw, data = ev.matrix_world, ev.data
        origin = mw.translation
        fwd = (mw.to_3x3() @ Vector((0, 0, -1))).normalized()
        tl, tr, br, bl = [Vector(c) for c in (data.view_frame(scene=s)[i] for i in (3, 0, 1, 2))]   # local corners (view_frame: TR, BR, BL, TL)
        focus = fo = None
        if data.dof.use_dof:
            fo = data.dof.focus_object
            focus = (fo.evaluated_get(dg).matrix_world.translation - origin).dot(fwd) if fo else data.dof.focus_distance
        lens = data.lens / 1000
        aperture = lens / max(data.dof.aperture_fstop, 0.1)
        sensor = data.sensor_width / 1000
        close = soft = hits = 0
        against = {}
        touch = min(near, focus / 2) if focus and focus > 0 else near   # (a close-up of a coin is meant to be close)
        sharp = False   # something is in focus: the focus point itself in view, or a sampled point
        if focus and fo:
            to = fo.evaluated_get(dg).matrix_world.translation - origin
            r = _ray(s, dg, origin, to.normalized(), data.clip_end)
            sharp = to.dot(fwd) > 0 and r is not None and abs(r[0] - to.length) < max(0.05, 0.1 * to.length)
        for gx, gy in grid:
            local = tl.lerp(tr, gx).lerp(bl.lerp(br, gx), gy)
            d = (mw.to_3x3() @ local).normalized()
            r = _ray(s, dg, origin, d, data.clip_end)
            if r is None:
                continue   # sky or background: not a surface against the lens
            hits += 1
            depth = r[0] * d.dot(fwd)
            if depth < touch:
                close += 1
                against[r[1]] = against.get(r[1], 0) + 1
            elif focus and focus > lens:
                c = aperture * lens * abs(depth - focus) / (depth * (focus - lens))   # blur circle on the sensor
                if c / sensor > blur:
                    soft += 1
                else:
                    sharp = True
        n = len(grid)
        if close >= share * n:
            bad.append((f, f"the camera is right up against or inside \"{max(against, key=against.get)}\""))
        elif not sharp and close + soft >= share * n:   # (a shallow-focus shot with a sharp subject is fine)
            bad.append((f, "nearly everything in view is far out of focus (the focus point is not what fills the frame)"))
    s.frame_set(1)
    problems, run = [], None   # runs of frames with the same problem
    for f, why in bad:
        if run and run["why"] == why and f - run["to"] <= step:
            run["to"] = f
        else:
            run = {"from": f, "to": f, "why": why}
            problems.append(run)
    for p in problems:   # where the camera is then, so a fix can move it
        s.frame_set(p["from"])
        p["why"] += " (camera at " + ", ".join(f"{v:.2f}" for v in cam.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation) + ")"
    s.frame_set(1)
    if say:   # (the pipeline reads the first such line)
        print("CAMERA_CHECK", json.dumps(problems) if problems else "the camera sees the scene throughout", flush=True)
    return problems


def _drawn(o, dg) -> float:
    """How much of a mesh is drawn at the current frame: 0 when hidden (itself or a parent) or scaled to nothing,
    else its size times its least opacity."""
    p = o
    while p is not None:
        if p.hide_render:
            return 0.0
        p = p.parent
    a = 1.0
    for slot in o.material_slots:
        m = slot.material
        if m is not None and m.use_nodes and m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == "BSDF_PRINCIPLED":
                    a = min(a, n.inputs["Alpha"].default_value)
    return max(abs(v) for v in o.evaluated_get(dg).matrix_world.to_scale()) * a


def check_pops(step: int = 3) -> list:
    """Things that travel (boxes on a belt, cars, crates) and come into being or vanish in plain view: a viewer
    sees a box appear out of nothing at the start of the conveyor and blink out at its end. A moving thing has to
    arrive from out of frame or out of something (a machine, a chute, a doorway, a tunnel) and leave the same way.
    Prints and returns the problems ([] = all good)."""
    from bpy_extras.object_utils import world_to_camera_view
    sc = bpy.context.scene
    if not sc.camera:   # nothing is seen (the camera check sends that back)
        (SHOT_DIR / "pops.json").write_text("[]")
        return []
    meshes = [o for o in sc.objects if o.type == "MESH"]
    frames = list(range(1, FRAMES + 1, step))
    seen = {o.name: [] for o in meshes}   # (frame, drawn, world centre, centre as the camera has it, size)
    for f in frames:
        sc.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        eye = sc.camera.matrix_world.inverted()
        for o in meshes:
            ev = o.evaluated_get(dg)
            c = sum((ev.matrix_world @ Vector(v) for v in ev.bound_box), Vector()) / 8
            seen[o.name].append((f, _drawn(o, dg), c.copy(), eye @ c, ev.dimensions.copy()))
    problems = []
    for o in meshes:
        rows = seen[o.name]
        top = max(r[1] for r in rows)
        if top <= 1e-6:
            continue
        dims = max(rows, key=lambda r: r[1])[4]   # (full grown: a housing made for a crate still popping in was too small for it)
        size = max(dims) or 0.1
        # how far it goes while it is there at its size (a group popped by its parent only grows out from it), through the
        # set and past the camera (a label that rides with the camera stays where it is on screen)
        there = [r for r in rows if r[1] >= .8 * top][::4]
        far = min(max((a[k] - b[k]).length for a in there for b in there) for k in (2, 3))
        if far < max(0.3, size):   # it doesn't travel: a callout popping on is not this
            continue
        for k in range(1, len(rows)):
            (f0, d0), (f1, d1) = rows[k - 1][:2], rows[k][:2]
            on, off = d0 < .05 * top <= d1, d1 < .05 * top <= d0
            if not (on or off):
                continue
            f = f1 if on else f0   # the frame it is there at, next to the one it isn't
            sc.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            ev = o.evaluated_get(dg)
            c = sum((ev.matrix_world @ Vector(v) for v in ev.bound_box), Vector()) / 8
            v = world_to_camera_view(sc, sc.camera, c)
            if not (0.02 < v.x < 0.98 and 0.02 < v.y < 0.98 and v.z > 0):
                continue   # off screen when it comes or goes: fine
            cam = sc.camera.matrix_world.translation
            d = c - cam
            hit = _ray(sc, dg, cam, d.normalized(), far=d.length + size)
            if hit and hit[1] != o.name and hit[0] < d.length - size / 2:
                continue   # inside or behind something when it comes or goes: fine
            if min(dims) < .15 * size and any((sum((t.matrix_world @ Vector(v) for v in t.bound_box), Vector()) / 8 - c).length < size * .6
                                              for t in (x.evaluated_get(dg) for x in sc.objects if x.type == "FONT")):
                continue   # a label (a flat card with words on it): it is meant to pop on, also where it glides along
            # where and which way it was going, for cover_pops: the nearest two samples it is drawn in
            near = [r for r in (rows[k:k + 2] if on else rows[max(0, k - 2):k]) if r[1] >= .05 * top]
            way = (near[-1][2] - near[0][2]) if len(near) > 1 else (rows[k][2] - rows[k - 1][2])
            problems.append({"object": o.name, "frame": f, "at": [round(x, 3) for x in c], "way": [round(x, 3) for x in way],
                             "size": [round(x, 3) for x in dims], "on": bool(on),
                             "why": ("appears out of nothing" if on else "vanishes") + " in plain view while moving"})
    sc.frame_set(1)
    first = {}
    for p in problems:
        first.setdefault(p["object"], p)
    try:   # every one, for cover_pops (the printed line has the first of each thing)
        (SHOT_DIR / "pops.json").write_text(json.dumps(problems))
    except OSError:
        pass
    print("POP_CHECK", json.dumps(list(first.values())[:12]) if problems else "nothing pops in or out in view", flush=True)
    return problems


TUNNEL = {"colour": (0.2, 0.22, 0.25), "rough": 0.5, "metal": 0.4}


def _tunnel(mouth, into, inner_w: float, inner_h: float, depth: float, floor: float = 0.0, opening=None, mat=None,
            name: str = "tunnel"):
    """A steel housing whose open mouth is at `mouth` (its bottom edge on z = floor) and whose inside runs `depth`
    metres along `into` (a horizontal direction). Inside it is solid black, so whatever is in there can't be seen:
    a thing that rides in through the mouth is swallowed by the dark, and one can come out of it. opening (w, h,
    from the floor) is the hole in the mouth's face; the whole face is open without it. A yellow bar marks the
    mouth. Returns the parts."""
    u = Vector((into[0], into[1], 0))
    u = u.normalized() if u.length > 1e-6 else Vector((1, 0, 0))
    w = Vector((-u.y, u.x, 0))
    yaw = math.atan2(u.y, u.x)
    m = Vector((mouth[0], mouth[1], floor))
    if mat is None:
        mat = material(name + "_steel", **TUNNEL)
    dark = material(name + "_inside", colour=(0.005, 0.005, 0.006), rough=1.0)
    t, parts = 0.05, []

    def part(size, at, mt, nm):   # size and place along (into, across, up), from the mouth's bottom middle
        o = box(size, (0, 0, 0), mt, name=f"{name}_{nm}")
        o.location = m + u * at[0] + w * at[1] + Vector((0, 0, at[2]))
        o.rotation_euler = (0, 0, yaw)
        parts.append(o)
        return o
    W, H, D = inner_w, inner_h, depth
    for k in (-1, 1):
        part((D + t, t, H + t), (D / 2, k * (W / 2 + t / 2), (H + t) / 2), mat, f"side{k}")
    part((D + 2 * t, W + 3 * t, t), (D / 2, 0, H + t * 1.5), mat, "top")
    part((t, W + 2 * t, H + t), (D + t / 2, 0, (H + t) / 2), mat, "back")
    ow, oh, ob = opening if opening else (W, H, 0.0)
    ow, oh = min(ow, W), min(oh, H - ob)
    if ob > 1e-3:
        part((t, W, ob), (0, 0, ob / 2), mat, "sill")
    if H - (ob + oh) > 1e-3:
        part((t, W, H - ob - oh + t), (0, 0, ob + oh + (H - ob - oh + t) / 2), mat, "lintel")
    if W - ow > 1e-3:
        for k in (-1, 1):
            part((t, (W - ow) / 2, oh), (0, k * (ow / 2 + (W - ow) / 4), ob + oh / 2), mat, f"jamb{k}")
    part((D - 0.08, W - 0.02, H - 0.02), (0.06 + (D - 0.08) / 2, 0, H / 2), dark, "dark")
    part((t * 1.4, ow + 0.1, 0.06), (-t, 0, ob + oh + 0.04), material(name + "_bar", colour=(0.95, 0.76, 0.19), rough=0.5), "bar")
    return parts


def conveyor(start=(-3, 0, 0), end=(3, 0, 0), height: float = 0.8, width: float = 0.9, box_size=(0.5, 0.45, 0.36),
             spacing: float = 1.0, speed: float = 0.8, tunnel: float = 1.3, box_mat=None, belt_mat=None, name: str = "belt"):
    """A conveyor belt from start to end (points on the floor) with boxes riding it, and a steel tunnel housing
    over each end: the boxes come out of the first tunnel and go into the last, so none ever appears out of nothing
    or vanishes in view. Use this for any belt (a belt drawn by hand whose boxes appear and vanish at its ends is a
    fault that gets the shot sent back). The boxes are named {name}_box_N; returns (belt, boxes, tunnels).
    speed in m/s along the belt; box_size is (along, across, up)."""
    a, b = Vector((start[0], start[1], 0)), Vector((end[0], end[1], 0))
    L = (b - a).length
    u = (b - a).normalized()
    yaw = math.atan2(u.y, u.x)
    # a box comes into being wholly inside its tunnel, and never runs into the next one (big boxes on a default belt did both)
    T, spacing = max(tunnel, box_size[0] + .2), max(spacing, box_size[0] * 1.25)
    belt_mat = belt_mat or material(name + "_rubber", colour=(0.03, 0.03, 0.035), rough=0.9)
    frame_mat = material(name + "_frame", colour=(0.22, 0.24, 0.28), rough=0.4, metal=0.6)
    box_mat = box_mat or material(name + "_card", colour=(0.62, 0.45, 0.28), rough=0.8, bump=0.05, bump_scale=40)
    belt = box((L + 2 * T, width, 0.06), (0, 0, 0), belt_mat, bevel=0.01, name=name)
    belt.location = (a + b) / 2 + Vector((0, 0, height - 0.03))
    belt.rotation_euler = (0, 0, yaw)
    w = Vector((-u.y, u.x, 0))
    n_legs = max(2, int(L // 1.5) + 1)
    for i in range(n_legs):
        for k in (-1, 1):
            leg = box((0.06, 0.06, height - 0.06), (0, 0, 0), frame_mat, name=f"{name}_leg{i}{k}")
            leg.location = a + u * (L * i / (n_legs - 1)) + w * (k * (width / 2 - 0.05)) + Vector((0, 0, (height - 0.06) / 2))
            leg.rotation_euler = (0, 0, yaw)
    for k in (-1, 1):
        rail = box((L + 2 * T, 0.04, 0.1), (0, 0, 0), frame_mat, name=f"{name}_rail{k}")
        rail.location = (a + b) / 2 + w * (k * (width / 2 + 0.02)) + Vector((0, 0, height - 0.02))
        rail.rotation_euler = (0, 0, yaw)
    bl, bw, bh = box_size
    inner_w, inner_h = max(width + 0.2, bw + 0.3), height + bh + 0.35
    opening = (bw + 0.2, bh + 0.12, height - 0.02)   # the sill just under the belt: level with it, the two flickered
    tunnels = (_tunnel(a, -u, inner_w, inner_h, T, opening=opening, name=f"{name}_in")
               + _tunnel(b, u, inner_w, inner_h, T, opening=opening, name=f"{name}_out"))
    # each box loops: drawn only from well inside the first tunnel to well inside the last
    P = L + 2 * T
    n = max(1, int(P // spacing))
    lo, hi = -T + bl / 2 + 0.12, L + T - bl / 2 - 0.12
    boxes = []
    for i in range(n):
        o = box((bl, bw, bh), (0, 0, 0), box_mat, bevel=0.015, name=f"{name}_box_{i}")
        o.rotation_euler = (0, 0, yaw)
        shown = None
        for f in range(1, FRAMES + 1):
            s_ = ((i * P / n + speed * (f - 1) / FPS) % P) - T
            o.location = a + u * s_ + Vector((0, 0, height + bh / 2))
            o.keyframe_insert("location", frame=f)
            vis = lo < s_ < hi
            if vis != shown:
                o.hide_render = o.hide_viewport = not vis
                o.keyframe_insert("hide_render", frame=f)
                o.keyframe_insert("hide_viewport", frame=f)
                shown = vis
        for fc in _fcurves(o):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR" if fc.data_path == "location" else "CONSTANT"
        boxes.append(o)
    return belt, boxes, tunnels


def cover_pops(problems) -> None:
    """The pipeline adds this line before kit.done when things still pop in or out of view after every fix: each
    thing that appears or vanishes on or near the floor gets a tunnel housing built around the spot, its dark
    mouth facing the way it travels, so it comes out of (or goes into) the housing. A thing that pops in mid-air
    (nothing could hide it) is taken out of the shot instead."""
    gone, built = [], []   # (mouth, way) of each housing: one serves every pop at the same spot
    for i, p in enumerate(problems):
        o = bpy.data.objects.get(p.get("object", ""))
        if o is None or o.name in gone:
            continue
        sx, sy, sz = p.get("size") or o.dimensions
        at, way = Vector(p["at"]), Vector((*p["way"][:2], 0))
        bottom = at.z - sz / 2
        # in the air, not going anywhere along the ground, or a card carrying text (a housing round a label would
        # make no sense): take it out
        if bottom > 1.6 or way.length < 1e-6 or any(c.type == "FONT" for c in o.children_recursive):
            gone.append(o.name)
            continue
        way.normalize()
        size = max(sx, sy)
        # the mouth just past it, the way it goes when it appears (it comes out), behind it when it vanishes
        if p.get("on"):
            mouth, into = at + way * (size / 2 + 0.08), -way
        else:
            mouth, into = at - way * (size / 2 + 0.08), way
        mouth.z = 0
        if any((mouth - m).length < size + 0.3 and into.dot(d) > 0.7 for m, d in built):
            continue
        built.append((mouth, into))
        # from the floor up past its top, the hole just bigger than it (a box on a belt rides in at belt height)
        lift = max(0.0, bottom - 0.05)
        _tunnel((mouth.x, mouth.y), (into.x, into.y), size + 0.45, lift + sz + 0.35, size + 0.6, floor=0.0,
                opening=(size + 0.25, sz + 0.15, lift), name=f"cover{i}")
    drop_objects(gone)
    print("POPS_COVERED", json.dumps([p.get("object") for p in problems]), flush=True)


def drop_objects(names) -> None:
    """Take objects (and what hangs from them) out of the shot."""
    gone = set()
    for n in names:
        o = bpy.data.objects.get(n)
        if o is None:
            continue
        gone.add(o.name)
        gone.update(c.name for c in o.children_recursive)
    for n in gone:
        ob = bpy.data.objects.get(n)
        if ob is not None:
            if ob in _labels:
                _labels.remove(ob)
            bpy.data.objects.remove(ob, do_unlink=True)
    _texts[:] = [t for t in _texts if t["object"] not in gone]
    if gone:
        print("OBJECTS_DROPPED", json.dumps(sorted(gone)), flush=True)


def back_texts(names) -> None:
    """Texts too close in tone to what is behind them, made pale on a dark card of their own that moves and pops with
    them (the pipeline adds this line before kit.done when Claude's fixes left them unreadable: better than losing
    the words)."""
    bpy.context.view_layer.update()
    card = _matt(material("text_back", (.012, .013, .016)))
    ink = material("text_ink", (.95, .95, .93), emit=1.2)
    for name in names:
        o = bpy.data.objects.get(name)
        if o is None or o.type != "FONT":
            continue
        q, size = [Vector(c) for c in o.bound_box], o.data.size
        lo, hi = Vector(map(min, *q)), Vector(map(max, *q))
        o.data.materials.clear()
        o.data.materials.append(ink)
        o.data.extrude = max(o.data.extrude, size * .03)   # the letters stand clear of the card's face
        w, h, t = hi.x - lo.x + size * .7, hi.y - lo.y + size * .4, size * .02
        b = box((w, h, t), mat=card, name=f"{name}_back")
        b.parent = o
        b.location = ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, size * .01 - t / 2)
    print("TEXTS_BACKED", json.dumps(list(names)), flush=True)


def drop_texts(names) -> None:
    """Take texts out of the shot, with the card behind each (the pipeline adds this line before kit.done when a
    text stays unreadable after every fix: the shot airs without it rather than not at all). A text's card is its
    parent, or a flat mesh just behind it about its size, if it carries no other text."""
    sc = bpy.context.scene
    gone = set()
    for name in names:
        o = bpy.data.objects.get(name)
        if o is None or o.type != "FONT":
            continue
        if o.parent is not None and "callout" in o.parent:   # half a label, or a line pointing at nothing, says nothing
            for part in json.loads(o.parent["callout"]):
                gone |= {part, *(ch.name for ch in bpy.data.objects[part].children_recursive)} if part in bpy.data.objects else set()
            continue
        # where the text is fully there: the frame where it is largest (one that pops in late has no size at the
        # shot's middle, and its card was left behind empty: one episode's price and month panels)
        def _pts(f):
            sc.frame_set(f)
            ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
            q = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
            return max((a - b).length for a in q for b in q), f
        sc.frame_set(max(_pts(f) for f in sorted({max(1, round(1 + k * (FRAMES - 1) / 10)) for k in range(11)}))[1])
        dg = bpy.context.evaluated_depsgraph_get()
        ev = o.evaluated_get(dg)
        pts = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
        mid = sum(pts, Vector()) / 8
        span = max((a - b).length for a in pts for b in pts) or 0.1
        cards = []
        p = o.parent
        if p is not None and p.type == "MESH":
            cards.append(p)
        for m in sc.objects:
            if m.type != "MESH" or m in cards or m.name in gone:
                continue
            me = m.evaluated_get(dg)
            q = [me.matrix_world @ Vector(c) for c in me.bound_box]
            c = sum(q, Vector()) / 8
            size = max((a - b).length for a in q for b in q)
            # about the text's size (a backing, not a wall) and right behind it
            if span * .8 <= size <= span * 3.5 and (c - mid).length < span * .6:
                cards.append(m)
                continue
            # a bigger panel the text sat on (a screen, a board): flat, the text's middle over it, and no
            # other text on it (one episode's padlock shot kept an empty grey panel)
            lo = Vector((min(v.x for v in q), min(v.y for v in q), min(v.z for v in q)))
            hi = Vector((max(v.x for v in q), max(v.y for v in q), max(v.z for v in q)))
            dims = sorted(hi - lo)
            pad = max(.05, span * .2)
            over = all(lo[k] - pad <= mid[k] <= hi[k] + pad for k in range(3))
            others = [t for t in sc.objects if t.type == "FONT" and t.name not in names and t.name not in gone]
            near = any(all(lo[k] - pad <= x[k] <= hi[k] + pad for k in range(3))
                       for x in (sum((t.evaluated_get(dg).matrix_world @ Vector(cc) for cc in t.evaluated_get(dg).bound_box), Vector()) / 8
                                 for t in others))
            if over and dims[0] < .25 * dims[2] and size <= max(span * 5, 3.5) and not near:   # (never a wall: too big, or other words on it)
                cards.append(m)
        for c in cards:   # never a card that carries another text, kept
            if any(t.type == "FONT" and t.name not in names and (t.parent == c) for t in sc.objects):
                continue
            for ch in list(c.children_recursive):
                if ch.type == "FONT" and ch.name not in names:
                    break
            else:
                gone.add(c.name)
        gone.add(o.name)
        for ch in o.children_recursive:
            gone.add(ch.name)
    sc.frame_set(1)
    for n in gone:
        ob = bpy.data.objects.get(n)
        if ob is not None:
            if ob in _labels:
                _labels.remove(ob)
            bpy.data.objects.remove(ob, do_unlink=True)
    _texts[:] = [t for t in _texts if t["object"] not in gone]
    print("TEXTS_DROPPED", json.dumps(sorted(gone)), flush=True)


def done(bloom: float = 0.25, grain: float = 0.02, vignette: float = 0.3, warmth: float = 0.0):
    """End of build.py. Saves the finish (applied after rendering: bloom on bright parts 0-1,
    film grain 0-0.06 and keep it low, vignette 0-1, warmth -1 cool to +1 warm), runs the
    in-frame check, saves the .blend and renders what CINEMA_MODE asks for."""
    (SHOT_DIR / "finish.json").write_text(json.dumps(
        {"bloom": float(bloom), "grain": min(grain, 0.06), "vignette": float(vignette), "warmth": float(warmth)}))
    # The shot is silent; what pops in is written down so the episode's sound design can put an effect on it
    # (longform/cinema.py sound_events, snapped to the music's beat there). Several at once play as one.
    (SHOT_DIR / "sound.json").write_text(json.dumps(sorted({(f, k) for f, k, n in _cues if n in bpy.data.objects})))   # not a text or thing dropped since (drop_texts, cover_pops)
    try:
        _fit_camera()
    except Exception as e:   # the shot is rendered with the camera as written
        print(f"camera not fitted ({type(e).__name__}: {e})", flush=True)
        bpy.context.scene.frame_set(1)
    try:
        _fit_haze()
    except Exception as e:   # the haze keeps its first, large box
        print(f"haze not fitted ({type(e).__name__}: {e})", flush=True)
        bpy.context.scene.frame_set(1)
    try:
        _place_callouts()
    except Exception as e:   # the cards stay where the script put them
        print(f"callouts not placed ({type(e).__name__}: {e})", flush=True)
        bpy.context.scene.frame_set(1)
    check_frame()
    try:   # when each text first shows (a tenth of its final size), every third frame
        sc = bpy.context.scene
        first = {}
        for f in range(1, FRAMES + 1, 3):
            sc.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            for t in _texts:
                o = bpy.data.objects.get(t["object"])
                if o is not None and t["object"] not in first and max(o.evaluated_get(dg).matrix_world.to_scale()) > 1e-3 and _shown(o):
                    first[t["object"]] = f
        for t in _texts:
            t["shows"] = first.get(t["object"])
        sc.frame_set(1)
    except Exception as e:
        print(f"text timing not measured ({e})", flush=True)
    print("TEXTS_ON_SCREEN", json.dumps(_texts), flush=True)
    try:
        text_report()
    except Exception as e:   # the check itself broke: reported as a fault, so the shot can't pass without it
        print("TEXT_REPORT", json.dumps([{"object": "", "body": "", "frames": "", "problem": f"the text check could not run ({type(e).__name__}: {e})"}]), flush=True)
        try:
            (SHOT_DIR / "text_report.json").write_text(json.dumps({"problems": [{"object": "", "problem": f"check failed: {e}"}], "boxes": {}, "error": True}))
        except OSError:
            pass
    if MODE == "still":   # (tests only: the final render has passed it)
        try:
            check_pops()
        except Exception as e:   # a check that can't run never fails the shot
            print(f"POP_CHECK not run ({type(e).__name__}: {e})", flush=True)
            bpy.context.scene.frame_set(1)
        try:
            check_camera()
        except Exception as e:   # a check that can't run never fails the shot
            print(f"CAMERA_CHECK not run ({type(e).__name__}: {e})", flush=True)
            bpy.context.scene.frame_set(1)
    s = bpy.context.scene
    bpy.ops.wm.save_as_mainfile(filepath=str(SHOT_DIR / "shot.blend"))
    if MODE == "still":   # CINEMA_FRAME may list several ("6,1,12"): CINEMA_OUT then has #### for the number
        out = os.environ.get("CINEMA_OUT", str(SHOT_DIR / "still.png"))
        for f in [int(x) for x in os.getenv("CINEMA_FRAME", str(FRAMES // 2)).split(",")]:
            s.frame_set(f)
            s.render.filepath = out.replace("####", f"{f:04d}")
            bpy.ops.render.render(write_still=True)
    elif MODE == "render":
        s.render.filepath = os.environ["CINEMA_OUT"]
        rng = os.getenv("CINEMA_RANGE", "")   # "first-last": one chunk of the animation
        if rng:
            s.frame_start, s.frame_end = (int(x) for x in rng.split("-"))
        bpy.ops.render.render(animation=True)
