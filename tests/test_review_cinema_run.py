"""The execution half of the 3D shots (longform/cinema.py from run_blender on, and blender/kit.py): faults found by
running each piece with real and odd inputs. The kit's own tests need Blender (pip install bpy) and are skipped without."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

from longform import cinema, segments  # noqa: E402

FPS = cinema.FPS


# ------------------------------------------------------------------ what a text may say

@pytest.mark.parametrize("said, figure", [
    ("three hundred ships", "300 SHIPS"), ("back in two thousand twelve", "2012"), ("in nineteen ninety four", "1994"),
    ("one point four billion dollars", "$1.4B"), ("point two five is one point twenty five", "1.25"),
    ("six fifty a share", "$650"), ("fifteen hundred stores", "1,500"), ("a hundred and thirty seven", "137"),
    ("thirty", "30%"), ("twenty five", "25")])
def test_a_figure_the_narration_spells_out_is_not_an_invented_one(said, figure):
    allowed = cinema.allowed_words([said])
    assert not [f for f in cinema.text_faults([{"body": figure, "font": ""}], allowed) if "not in the script or the narr" in f]


def test_a_figure_nobody_says_is_still_an_invented_one():
    allowed = cinema.allowed_words(["three hundred ships in two thousand twelve"])
    for figure in ("400 SHIPS", "2013", "312"):
        assert cinema.text_faults([{"body": figure, "font": ""}], allowed)


def test_a_text_with_quotes_in_it_can_still_be_left_out(tmp_path):
    low = '"HE SAID "NO"" (t_Who\'s paying?): too close in tone to what is behind it to read (contrast 1.2:1)'
    assert cinema.FAULT_OBJECT.match(low).group(1) == "t_Who's paying?"
    assert cinema.FAULT_OBJECT.match('"A 6" PIPE" (t1), frames 3-90: cut off').group(1) == "t1"
    assert cinema.FAULT_OBJECT.match("the text check could not run") is None
    import hashlib
    (tmp_path / "tests").mkdir()
    script = "kit.start()\nkit.done()\n"
    (tmp_path / "tests" / "preview_text.json").write_text(json.dumps(
        {"hash": hashlib.sha1(script.encode()).hexdigest()[:16], "text": [low]}))
    names = ["t_Who's paying?"]
    (tmp_path / "build.py").write_text(script.replace("kit.done()", f"kit.drop_texts({names!r})\nkit.done()"))
    assert cinema._preview_text(tmp_path) == []


# ------------------------------------------------------------------ Modal

class _Modal:
    """Stands in for the deployed function: fails on a shot's own run, and answers a run of nothing or not."""
    def __init__(self, alive):
        self.alive, self.sent = alive, []

    def remote(self, files, script, cwd, env, timeout):
        self.sent.append(files)
        if script.endswith("hello.py") and self.alive:
            return {"returncode": 0}
        raise RuntimeError("container killed")


def _shot(tmp_path, script="import kit\n"):
    d = tmp_path / "ep" / "cinema" / "s01"
    d.mkdir(parents=True)
    (d / "build.py").write_text(script)
    (d / "shot.json").write_text('{"frames": 90}')
    return d


def test_an_outage_at_modal_is_not_a_fault_of_the_shot(tmp_path, monkeypatch):
    monkeypatch.setattr(cinema.time, "sleep", lambda s: None)
    d = _shot(tmp_path)
    monkeypatch.setattr(cinema, "_modal_blender", lambda: _Modal(False))
    with pytest.raises(cinema._ModalDown):          # Claude is not asked to fix it
        cinema.test(d, 90, 1)
    monkeypatch.setattr(cinema, "_modal_blender", lambda: _Modal(True))
    t = cinema.test(d, 90, 1)                       # Modal runs other things: this scene is too heavy, which Claude can fix
    assert not t["ok"] and "too heavy" in t["error"]


def test_a_shot_modal_could_not_run_is_left_for_the_next_job(tmp_path, monkeypatch):
    files = {"cinema/plan.json": {"shots": [{"id": f"s{k:02d}", "title": "T", "frames": 90, "beats": []} for k in (1, 2)]}}
    ep = type("Ep", (), {"dir": tmp_path, "has": lambda s, n: n in files, "load": lambda s, n: files[n],
                         "save": lambda s, n, d: files.__setitem__(n, json.loads(json.dumps(d))),
                         "path": lambda s, *p: (tmp_path.joinpath(*p).parent.mkdir(parents=True, exist_ok=True), tmp_path.joinpath(*p))[1]})()
    monkeypatch.setattr(cinema.shutil, "which", lambda n: n)
    monkeypatch.setattr(cinema, "_modal_ready", lambda: True)
    monkeypatch.setattr(cinema, "_recipes", lambda: [])
    monkeypatch.setattr(cinema, "BUILDERS", 1)

    def down(*a, **k):
        raise cinema._ModalDown("no answer")
    for stage in ("_build_one", "text_gate", "pop_gate", "render_shot"):
        files.pop("cinema/results.json", None)
        with monkeypatch.context() as m:
            m.setattr(cinema, "_build_one", lambda *a: (True, "", 1))
            m.setattr(cinema, "text_gate", lambda *a: [])
            m.setattr(cinema, "pop_gate", lambda *a: [])
            m.setattr(cinema, stage, down)
            cinema.build(ep)
        assert [s["id"] for s in cinema.todo(ep)] == ["s01", "s02"], stage


# ------------------------------------------------------------------ the finished clip

def _renderer(level=None, frames=60):
    """run_blender as Modal would answer: every frame a picture with things in it (level: a near-black one)."""
    a = np.zeros((108, 192, 3), np.uint8)
    a[:, :96], a[:, 96:] = (200, 40, 40), (40, 160, 60)
    a[40:60, 80:120] = (240, 240, 240)
    if level is not None:
        a = np.full_like(a, level)
        a[50:54, 90:94] = 240

    def run(shot_dir, mode, out, frame=0, timeout=0, frames=(), extra=None, engine=""):
        for f in range(frames[0], frames[1] + 1):
            Image.fromarray(a).save(out.replace("####", f"{f:04d}") + ".png")
        (shot_dir / "text_report.json").write_text(json.dumps({"problems": [], "boxes": {}, "frames": 60}))
        (shot_dir / "finish.json").write_text(json.dumps({"bloom": 0, "grain": 0, "vignette": 0, "warmth": 0}))
        return subprocess.CompletedProcess([], 0, "", "")
    return run


class _Ep:
    slug = "x"

    def __init__(self, d):
        self.dir = d


def _pixel(mp4, x, frame=0):
    """The colour a player shows: decoded as BT.709, which HD without a label is taken for."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-vf",
                          f"select=eq(n\\,{frame}),scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(1080, 1920, 3)[200, x].astype(int)


def test_the_clip_keeps_blenders_colours_beside_the_rest_of_the_episode(tmp_path, monkeypatch):
    (tmp_path / "cinema" / "s01").mkdir(parents=True)
    monkeypatch.setattr(cinema, "run_blender", _renderer())
    clip = cinema.render_shot(_Ep(tmp_path), {"id": "s01", "frames": 60})
    assert clip == tmp_path / "cinema" / "s01" / "clip.mp4"
    assert np.abs(_pixel(clip, 200) - (200, 40, 40)).max() <= 4 and np.abs(_pixel(clip, 1700) - (40, 160, 60)).max() <= 4


def test_a_job_stopped_while_encoding_leaves_no_clip_that_counts_as_delivered(tmp_path, monkeypatch):
    d = tmp_path / "cinema" / "s01"
    d.mkdir(parents=True)
    monkeypatch.setattr(cinema, "run_blender", _renderer())

    def stopped(*a):
        raise KeyboardInterrupt
    monkeypatch.setattr(cinema, "clip_faults", stopped)   # (the first thing after the encode)
    with pytest.raises(KeyboardInterrupt):
        cinema.render_shot(_Ep(tmp_path), {"id": "s01", "frames": 60})
    assert not (d / "clip.mp4").exists()


def test_a_cycles_render_too_dark_to_make_out_is_done_in_eevee(tmp_path, monkeypatch):
    (tmp_path / "cinema" / "outro").mkdir(parents=True)
    engines = []

    def run(*a, engine="", **k):
        engines.append(engine.upper())
        return _renderer(5 if engine == "cycles" else None)(*a, **k)
    monkeypatch.setattr(cinema, "run_blender", run)
    monkeypatch.setattr(cinema, "RENDERER", "cycles")
    assert cinema.render_shot(_Ep(tmp_path), {"id": "outro", "frames": 120})
    assert engines[0] == "CYCLES" and engines[-1] == "EEVEE"


def test_a_fix_that_did_not_help_leaves_the_kept_clip_its_own_sounds(tmp_path, monkeypatch):
    d = tmp_path / "cinema" / "s01"
    d.mkdir(parents=True)
    (d / "build.py").write_text("old\n")
    (d / "clip.mp4").write_bytes(b"clip")
    (d / "sound.json").write_text("[[10, \"slap\"]]")
    (d / "render_faults.json").write_text(json.dumps({"blank": [], "flicker": .2, "flicks": [3]}))
    monkeypatch.setattr(cinema, "_brief", lambda *a: "")
    monkeypatch.setattr(cinema, "_call", lambda *a: "```python\nnew\n```")

    def test(shot_dir, frames, n):   # (a Blender run writes the new script's sounds)
        (shot_dir / "sound.json").write_text("[[50, \"click\"]]")
        return {"ok": False}
    monkeypatch.setattr(cinema, "test", test)
    assert cinema._remake(_Ep(tmp_path), {"id": "s01", "frames": 90}, "", d, None, False)
    assert json.loads((d / "sound.json").read_text()) == [[10, "slap"]] and (d / "clip.mp4").read_bytes() == b"clip"


# ------------------------------------------------------------------ the splice

def _video(path, vf, frames):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", vf, "-frames:v", str(frames), "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", str(path)], check=True)


def test_the_episode_ends_in_its_fade_to_black_under_the_outro_shot(tmp_path, monkeypatch):
    part = tmp_path / "01-board.mp4"
    _video(part, "color=c=black:s=1920x1080:r=30", 150)
    _video(tmp_path / "cinema" / "outro" / "clip.mp4", "color=c=white:s=1920x1080:r=30", 120)
    monkeypatch.setattr(cinema, "delivered", lambda ep: [{"id": "outro", "start": 11.0, "frames": 120}])
    segs = [{"start": 0.0, "end": 10.0, "frames": 300}, {"start": 10.0, "end": 15.0, "frames": 150}]
    monkeypatch.setattr(segments, "plan_segments", lambda ep: segs)
    out = cinema.splice(_Ep(tmp_path), [str(tmp_path / "00.mp4"), str(part)])
    assert out[0] == str(tmp_path / "00.mp4") and cinema._frames(Path(out[1])) == 150
    light = cinema._gray(Path(out[1])).mean(axis=(1, 2))
    assert light[29] < 30 and light[30] > 200 and light[74] > 200          # the shot, from its first frame
    assert light[112] == pytest.approx(light[60] / 2, abs=25) and light[149] < 15   # then down to black over 2.5 s


def test_a_shot_that_will_not_splice_is_dropped_whole_and_its_beats_are_looked_at(tmp_path, monkeypatch):
    from longform import visual_check
    monkeypatch.setattr(cinema, "DROPPED", set())
    parts = [tmp_path / f"{k}.mp4" for k in range(2)]
    for p in parts:
        _video(p, "color=c=red:s=64x36:r=30", 60)
    (tmp_path / "cinema" / "s01").mkdir(parents=True)
    (tmp_path / "cinema" / "s01" / "clip.mp4").write_bytes(b"broken")
    _video(tmp_path / "cinema" / "s02" / "clip.mp4", "color=c=blue:s=64x36:r=30", 20)
    monkeypatch.setattr(cinema, "delivered", lambda ep: [{"id": "s01", "start": 1.0, "frames": 60, "beats": ["b1", "b2"]},
                                                         {"id": "s02", "start": 3.2, "frames": 20, "beats": ["b3"]}])
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"start": 0.0, "end": 2.0, "frames": 60}, {"start": 2.0, "end": 4.0, "frames": 60}])
    monkeypatch.setattr(segments, "render_all", lambda ep: list(parts))
    looked = []
    monkeypatch.setattr(visual_check, "check_dropped", lambda ep, beats: looked.append((sorted(beats), set(cinema.DROPPED))))
    out = cinema.splice(_Ep(tmp_path), list(parts))
    assert looked == [(["b1", "b2"], {"s01"})]     # dropped first, so its beats are drawn when they are looked at
    assert [Path(p).name for p in out] == ["0.mp4", "1.cinema.mp4"]   # and the other shot still goes in


def test_the_look_at_dropped_beats_goes_into_the_merged_report(tmp_path, monkeypatch):
    from longform import visual_check
    from longform.episode import Episode
    ep = Episode.__new__(Episode)
    ep.dir, ep.slug = tmp_path, "x"
    ep.save("final/visual-check.json", {"checked": 5, "problems": [], "first": [], "repairs": [], "shards": [0]})
    monkeypatch.setattr(segments, "plan_segments", lambda e: [{"beats": [("b0", {}, {})]}, {"beats": [("b1", {}, {})]}])
    drawn = []
    monkeypatch.setattr(segments, "render_all", lambda e, only=None: drawn.append(only))
    bad = {"id": "b1", "severity": "minor", "time": 3, "at": "0:03", "what": "small", "file": ""}
    monkeypatch.setattr(visual_check, "_check", lambda e, group, only, minutes: {"checked": 2, "problems": [bad]})
    monkeypatch.setattr(visual_check, "remember", lambda e, r: None)
    monkeypatch.delenv("VISUAL_CHECK", raising=False)
    visual_check.check_dropped(ep, {"b1"})
    got = ep.load("final/visual-check.json")
    assert drawn == [{1}] and got["checked"] == 7 and got["problems"] == [bad]


# ------------------------------------------------------------------ the kit, in Blender

KIT = '''
import json, os, sys
sys.path.insert(0, {kit!r})
os.environ.update(CINEMA_FRAMES="240", CINEMA_SHOT={dir!r}, CINEMA_MODE="check")
import bpy, kit
from mathutils import Vector
def at(o, f):
    bpy.context.scene.frame_set(f)
    return [round(v, 2) for v in o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation]
def size(o, f):
    bpy.context.scene.frame_set(f)
    return round(o.scale[0], 2)
kit.start()
{body}
print("GOT", json.dumps(got))
'''


def _kit(tmp_path, body):
    pytest.importorskip("bpy", reason="needs Blender (pip install bpy)")
    r = subprocess.run([sys.executable, "-c", KIT.format(kit=str(cinema.KIT), dir=str(tmp_path), body=body)], capture_output=True, text=True)
    line = [ln for ln in r.stdout.splitlines() if ln.startswith("GOT ")]
    assert line, r.stdout[-1500:] + r.stderr[-1500:]
    return json.loads(line[-1][4:])


def test_camera_moves_add_up(tmp_path):
    got = _kit(tmp_path, '''
c = kit.camera((0, -6, 2), (1, 0, 1)); kit.push(c, (0, -4, 2)); kit.orbit(c, 20)
got = {"push+orbit": at(c, 1)}
kit.start(); c = kit.camera((0, -6, 2), (1, 0, 1)); kit.orbit(c, 20); kit.push(c, (0, -4, 2)); got["orbit+push"] = at(c, 1)
kit.start(); c = kit.camera((0, -6, 2), (0, 0, 1)); kit.push(c, (0, -4, 2), 1, 100)
kit.callout((0, 0, 1), (1, 0, 2), "A"); kit.push(c, (2, -4, 2), 100, 240); got["two pushes"] = [at(c, f) for f in (1, 100, 240)]
kit.start(); c = kit.camera((0, -6, 2), (0, 0, 1)); kit.orbit(c, 20, end=100); kit.orbit(c, -20, start=100)
got["two orbits"] = [at(c, f) for f in (1, 100, 240)]
''')
    assert got["push+orbit"] == got["orbit+push"] == [0, -6, 2]        # (the camera started a metre off)
    assert got["two pushes"] == [[0, -6, 2], [0, -4, 2], [2, -4, 2]]   # (the first push was lost)
    assert got["two orbits"][0] == got["two orbits"][2] == [0, -6, 2] and got["two orbits"][1][0] > 1.9


def test_easing_and_pops_do_what_they_say(tmp_path):
    got = _kit(tmp_path, '''
got = {}
for e in ("LINEAR", "EASE_IN", "EASE_OUT", "EASE_IN_OUT"):
    o = kit.box(); kit.move(o, "location", {1: (0, 0, 0), 101: (1, 0, 0)}, e); kit.pop(o, 5); got[e] = [at(o, f)[0] for f in (26, 51)]
o = kit.box(); kit.pop(o, 20, out=80); kit.pop(o, 120); got["pop"] = [size(o, f) for f in (10, 60, 100, 160)]
kit.camera((0, -6, 2), (0, 0, 1)); a = bpy.data.objects["aim"]; kit.move(a, "location", {1: (0, 0, 1), 240: (3, 2, 1)})
got["focus"] = at(bpy.context.scene.camera.data.dof.focus_object, 240)
t = kit.text(1200); got["number"] = t.data.body; bpy.data.objects.remove(t); got["check"] = kit.check_frame()
''')
    assert got["LINEAR"] == [.25, .5]              # (the pop after it eased the move too)
    assert got["EASE_IN"][1] < .4 and got["EASE_OUT"][1] > .6 and got["EASE_IN_OUT"][1] == .5   # (all three were the same)
    assert got["pop"] == [0, 1, 0, 1]              # (it never came back)
    assert got["focus"] == [3, 2, 1]               # (the focus stayed where the aim had been)
    assert got["number"] == "1200" and got["check"] == []   # (a deleted text stopped the shot)


def test_a_callouts_line_never_crosses_its_card(tmp_path):
    got = _kit(tmp_path, '''
L = kit.callout((0, 0, 1), (-1, 0, 1.8), "MADE BEFORE", "the camera", size=.1)
kit.camera((1, -6, 2), (0, 0, 1))
R = kit.callout((0, 0, 1), (1, 0, 1.8), "RIGHT", size=.1); E = kit.callout((0, 0, 1), (-2, 0, 1.2), "NO ROOM THERE", size=.1)
turned = bpy.data.objects["callout"].constraints[0].target is bpy.context.scene.camera
kit._place_callouts(); got = [turned] + [round(c[2].location.x, 2) for c in (L, R, E)]
''')
    assert got[0] and got[1] < 0 < got[2] and got[3] > 0


def test_haze_is_a_box_round_the_set_that_lets_sunlight_in(tmp_path):
    got = _kit(tmp_path, '''
kit.world(haze=.02); kit.world(haze=.01, haze_colour=(1, .5, .2)); kit.plane((20, 20)); c = kit.camera((0, -30, 5)); kit.light("SUN", (0, 0, 900)); kit._fit_haze()
h = [o for o in bpy.context.scene.objects if o.name.startswith("haze")]; w = bpy.context.scene.world.node_tree
got = [len(h), any(l.to_socket.name == "Volume" for l in w.links), list(h[0].location), list(h[0].scale)]
''')
    n, endless, at, size = got
    assert n == 1 and not endless                   # (a world without end let no sun or sky through: a black picture)
    assert at[1] - size[1] / 2 < -30 and size[2] < 10
    assert at[2] - size[2] / 2 < 0                  # clear of the floor's plane


def test_glass_can_be_seen_through(tmp_path):
    got = _kit(tmp_path, '''
got = [bpy.context.scene.eevee.use_raytracing]; b = kit.box(mat=kit.GLASS); got += [bpy.context.scene.eevee.use_raytracing, b.active_material.use_raytrace_refraction]
''')
    assert got == [True, True, True]   # (the first: on for every scene, for its reflections)


def test_a_dark_card_and_dark_ink_have_no_sheen(tmp_path):
    """The key light's reflection turned the callout's black card mid-grey: 3.2:1 with its own words, now 5.4:1."""
    got = _kit(tmp_path, '''
kit.camera(); kit.callout((0, 0, 1), (1, 0, 2), "A", "b"); kit.text("dark", colour=(.05, .05, .05), name="t"); kit.back_texts(["t"])
got = {m.name: m.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value for m in bpy.data.materials if m.users}
''')
    assert got["callout_card"] == got["text_ink"] == got["text_back"] == 0 and got["dot"] > 0


def test_the_kit_claude_sees_offers_no_image_loading():
    from longform import cinema
    api = cinema._kit_api()
    assert "image_plane" not in api and "image=" not in api and "kit.sheet(" in api


def test_the_3d_job_knows_the_past_episodes_looks():
    """The job had only the private repository's skills/, so without state/episodes.json it worked out another look for the
    episode than every other machine: the 3D shots came in different colours from the scenes around them."""
    from pathlib import Path
    job = (Path(__file__).parent.parent / ".github" / "workflows" / "cinema.yml").read_text()
    private = job.split("path: private\n", 1)[1].split("- name:", 1)[0]
    assert re.search(r"sparse-checkout: \|.*\n +skills\n +state\n", private)
    assert "STATE_DIR: ${{ github.workspace }}/private/state" in job
