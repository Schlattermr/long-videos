"""The checks on a 3D shot (longform/cinema.py) and the kit it is built with (blender/kit.py): good shots that were
refused, and kit calls that did something else than they say. Each was seen in a render first."""
import json
import subprocess

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from longform import cinema
from test_review_cinema_run import _Ep, _kit


def _page(ink, px=54, paper=(225, 222, 214)):
    """A page with a line of typewriter text, and where the text is."""
    im = Image.new("RGB", (1920, 1080), paper)
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(cinema.KIT / "fonts" / "Newsreader-Light.ttf"), px)
    d.rectangle((0, 900, 1920, 1080), fill=(60, 40, 30))
    d.text((400, 500), "Repaid by March 2019", font=font, fill=ink)
    return im, ["t1", *(round(v) for v in d.textbbox((400, 500), "Repaid by March 2019", font=font))]


def _blender(page_at, box, frames=30):
    """run_blender as Modal would answer: page_at(frame) at the size asked for, and the kit's reports."""
    def run(shot_dir, mode, out, frame=0, timeout=0, frames_=(), extra=None, **k):
        scale = int((extra or {}).get("CINEMA_SCALE", 100))
        rng = k.get("frames") or (1, frames)
        for f in [int(x) for x in str(frame).split(",")] if mode == "still" else range(rng[0], rng[1] + 1):
            im = page_at(f)
            if scale != 100:   # (Blender's pixel filter is a little wider than this: the real loss is larger)
                im = im.resize((1920 * scale // 100, 1080 * scale // 100), Image.LANCZOS)
            im.save(out.replace("####", f"{f:04d}") + ("" if mode == "still" else ".png"), compress_level=1)
        boxes = {str(f): [box] for f in sorted({*range(1, frames + 1, 3), *cinema.test_frames(frames)})}
        (shot_dir / "text_report.json").write_text(json.dumps({"problems": [], "boxes": boxes, "frames": frames, "bodies": {"t1": "Repaid"}}))
        (shot_dir / "pops.json").write_text("[]")
        (shot_dir / "finish.json").write_text(json.dumps({"bloom": .25, "grain": .02, "vignette": .3, "warmth": 0}))
        return subprocess.CompletedProcess([], 0, "IN_FRAME_CHECK all inside\nCYCLES on OPTIX: Tesla\n", "")
    return run


def _shot(tmp_path):
    d = tmp_path / "cinema" / "s01"
    d.mkdir(parents=True)
    (d / "build.py").write_text("import kit\nkit.done()\n")
    return d


def test_a_readable_text_is_not_refused_for_how_it_blurs_in_the_small_preview(tmp_path, monkeypatch):
    """7.4:1 at full size measured 2.7:1 in the quarter-size preview: nearly every label was sent back, then left out."""
    dark, box = _page((70, 70, 72))
    pale, _ = _page((190, 187, 180))
    d = _shot(tmp_path)
    monkeypatch.setattr(cinema, "run_blender", _blender(lambda f: dark, box))
    assert cinema.test(d, 30, 1)["unreadable"] == []
    assert cinema.preview(d, 30, 1)["text"] == [] and cinema.text_gate(d, 30) == []
    small = np.asarray(dark.resize((480, 270), Image.LANCZOS))
    assert cinema.text_contrast(small, box, .25) < cinema.TEXT_CONTRAST          # (what it was refused for)
    # paled by something between the test stills: still found
    stills = cinema.test_frames(30)
    monkeypatch.setattr(cinema, "run_blender", _blender(lambda f: pale if 7 <= f <= 9 and f not in stills else dark, box))
    got = cinema.preview(d, 30, 1)["text"]
    assert len(got) == 1 and "frame 7" in got[0] and cinema.text_gate(d, 30) == got


def test_the_finished_clips_text_is_measured_at_full_size(tmp_path, monkeypatch, capsys):
    page, box = _page((95, 95, 97), 46)
    half = np.asarray(page.resize((960, 540), Image.LANCZOS))
    assert cinema.text_contrast(half, box, .5) < cinema.TEXT_CONTRAST < cinema.text_contrast(np.asarray(page), box)
    _shot(tmp_path)
    monkeypatch.setattr(cinema, "run_blender", _blender(lambda f: page, box))
    assert cinema._render_shot(_Ep(tmp_path), {"id": "s01", "frames": 30}, {"CINEMA_ENGINE": "CYCLES"}, 30)
    assert "CYCLES on OPTIX" in capsys.readouterr().out   # (the README sends the owner to the log for it)


def test_the_test_stills_are_measured_with_the_shots_finish_on(tmp_path):
    page, box = _page((110, 110, 112))
    page.save(tmp_path / "f.png")
    (tmp_path / "finish.json").write_text(json.dumps({"bloom": .6, "grain": .04, "vignette": .5, "warmth": 0}))
    plain, aired = cinema._rgb(tmp_path / "f.png"), cinema._rgb(tmp_path / "f.png", finish=cinema.finish_filter(tmp_path))
    assert plain.shape == aired.shape == (1, 1080, 1920, 3)
    assert cinema.text_contrast(aired[0], box) < cinema.text_contrast(plain[0], box) - .2
    assert cinema._rgb(tmp_path / "none.png").shape == (0, 1080, 1920, 3)


# ------------------------------------------------------------------ the kit, in Blender

def test_lines_on_a_crooked_page_are_not_on_top_of_each_other(tmp_path):
    got = _kit(tmp_path, '''
h = kit.empty("page"); h.rotation_euler = (0, 0, .26)
for i, t in enumerate(["INVOICE FOR THE MONTH", "TOTAL DUE IN THIRTY DAYS"]):
    kit.text(t, .09, (-.7, .3 - .2 * i, .01), (0, 0, 0), font="type").parent = h
kit.camera((0, -.6, 2.2), (0, 0, 0)); got = [kit.text_report()["problems"]]
kit.start(); kit.text("CRUDE OIL", .2, (0, -.1, 1)); kit.text("NORTH", .2, (.1, -.12, 1.05)); kit.camera((0, -4, 1), (0, 0, 1))
got.append(kit.text_report()["problems"])
''')
    assert got[0] == [] and len(got[1]) == 1 and "on top of the text" in got[1][0]["problem"]


def test_only_a_thing_that_travels_counts_as_popping_in(tmp_path):
    """Labels riding with the camera, and groups popped by their parent, were refused as crates appearing out of nothing."""
    got = _kit(tmp_path, '''
def cam():
    c = kit.camera((0, -8, 2), (0, 0, 1)); kit.push(c, (0, -5, 2)); return c
c = cam(); b = kit.box((.5, .2, .01)); b.parent = c; b.location = (0, -.3, -2); kit.pop(b, 60); got = [kit.check_pops()]
kit.start(); cam(); g = kit.empty("g", (0, 0, 1)); b = kit.box((.4, .4, .4)); b.parent = g; b.location = (1.2, 0, 0); kit.pop(g, 60)
got.append(kit.check_pops())
def crate():
    cam(); b = kit.box((.5, .5, .5), (-2, 0, .25), name="crate"); kit.move(b, "location", {1: (-2, 0, .25), 240: (2, 0, .25)}); kit.pop(b, 60)
kit.start(); crate(); p = kit.check_pops(); got.append(p)
kit.start(); crate(); kit.cover_pops(p); got.append(kit.check_pops())
''')
    assert got[0] == got[1] == got[3] == []
    assert got[2][0]["object"] == "crate" and got[2][0]["size"][0] >= .5   # full grown, for the housing built round it


def test_kit_calls_in_an_unusual_order_or_size(tmp_path):
    got = _kit(tmp_path, '''
b = kit.box(); kit.pop(b, 100, out=110); got = {"short pop": [size(b, f) for f in (99, 110, 115, 200)]}
kit.start(); kit.camera((0, -6, 2), (0, 0, 1)); c = kit.camera((5, -6, 2), (5, 0, 1)); got["second camera"] = list(kit.orbit(c, 20).location)
kit.start(); _, boxes, _ = kit.conveyor(box_size=(1.5, .8, .8)); got["first seen"], got["apart"] = [], []
for f in range(1, 241):
    bpy.context.scene.frame_set(f)
    if f == 1: x = sorted(o.location.x for o in boxes); got["apart"] = min(b - a for a, b in zip(x, x[1:]))
    got["first seen"] += [o.location.x + .75 for o in boxes if not o.hide_render and f > 1 and o.name not in was]
    was = {o.name for o in boxes if not o.hide_render}
kit.start(); kit.camera(); kit._cues.clear(); kit.callout((0, 0, 1), (1, 0, 2), "A", frame=30); got["callout"] = sorted({f for f, _, _ in kit._cues})
''')
    assert got["short pop"] == [0, 0, 0, 0]              # (it came back and stayed)
    assert got["second camera"] == [5, 0, 1]             # (it swung round the first camera's subject)
    assert got["first seen"] and max(got["first seen"]) < -3 and got["apart"] > 1.5   # inside the tunnel; not run together
    assert got["callout"] == [40]                        # with the card, not with the marker before it


def test_a_text_that_comes_on_with_its_group_is_timed(tmp_path):
    """Its own size never changes: it counted as shown from frame 1, so one far too early or too late went unnoticed."""
    got = _kit(tmp_path, '''
kit.camera((0, -6, 1), (0, 0, 1))
for n, f, z in (("early", 100, 1), ("late", 235, 1.5)):
    g = kit.empty(n, (0, 0, z)); t = kit.text(n, .2, name="t_" + n); t.parent = g; kit.pop(g, f)
got = [kit.check_frame()]
kit.done(); got.append({t["object"]: t["shows"] for t in kit._texts})
kit.start(); kit.camera((0, -4, 1.5), (0, 0, 1.5), lens=18); t = kit.text("EDGE", .3, (2.9, 0, 2.8), align="CENTER"); kit.face_camera(t)
got.append(kit.text_report()["problems"])
''')
    assert [p["object"] for p in got[0]] == ["t_late"] and "still appearing" in got[0][0]["problem"]
    assert got[1]["t_late"] >= 235 and 100 <= got[1]["t_early"] <= 106
    assert got[2] == []   # square to an 18 mm lens, out at the side: not "turned 39 degrees away"


def test_a_label_that_glides_along_may_pop_on(tmp_path):
    """The housing built round it hid its words, and the shot was dropped. A sheet with no words on it still counts."""
    got = _kit(tmp_path, '''
def card(words):
    kit.start(); kit.camera((0, -8, 2), (0, 0, 1)); g = kit.empty("g")
    for o in [kit.box((1.2, .04, .4))] + ([kit.text("OCT", .2, (-.2, -.04, -.05))] if words else []): o.parent = g
    kit.move(g, "location", {1: (-1.5, 0, .9), 240: (1.5, 0, .9)}); kit.pop(g, 60); return kit.check_pops()
got = [card(True), card(False)]
''')
    assert got[0] == [] and len(got[1]) == 1


@pytest.mark.parametrize("size, saved", [([1.2, .04, .4], True), ([.5, .5, .5], False)])
def test_a_card_no_housing_fits_is_taken_out(tmp_path, monkeypatch, size, saved):
    src = "x = 1\nkit.done()\n"
    (tmp_path / "build.py").write_text(src)
    monkeypatch.setattr(cinema, "pop_gate", lambda d, n: [])
    monkeypatch.setattr(cinema, "text_gate", lambda d, n: ["hidden"] if "cover_pops" in (d / "build.py").read_text() else [])
    left = cinema.cover_pops(tmp_path, 90, [{"object": "card", "at": [0, 0, 1], "way": [1, 0, 0], "size": size, "on": True}])
    assert (left == []) is saved
    assert (tmp_path / "build.py").read_text() == ("x = 1\nkit.drop_objects(['card'])\nkit.done()\n" if saved else src)   # (a crate is the shot's subject)


def test_mist_a_script_made_itself_hides_nothing(tmp_path):
    got = _kit(tmp_path, '''
m = bpy.data.materials.new("mist"); nt = m.node_tree; nt.nodes.clear()
nt.links.new(nt.nodes.new("ShaderNodeVolumePrincipled").outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs["Volume"])
b = kit.box((8, 6, 4), (0, 0, 2), m, name="mist"); kit.text("OPEN", .3, (-.4, -.08, .9)); kit.camera((0, -5.5, 1.5), (0, 0, 1))
got = [kit.text_report()["problems"], kit.check_frame()]; kit.paint(b, kit.CONCRETE); got.append(kit.text_report()["problems"])
''')
    assert got[0] == got[1] == [] and "hidden behind mist" in got[2][0]["problem"]
