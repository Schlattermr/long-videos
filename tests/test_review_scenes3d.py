"""Faults found by rendering every set, prop, pose, camera and paper of the 3D scenes (session review)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from longform import segments, shots
from longform.config import FPS, ROOT

SRC = ROOT / "remotion" / "src"
CAST = {i: {"skin": "#e6b48e", "shirt": "#224488", "pants": "#222222", "hair": "#111111", "hairStyle": "short"} for i in "abc"}


class Ep:
    slug = "t"

    def __init__(self, beats):
        self.timing, self.beats, start = {}, [], 0.0
        for i, (say, secs, shot) in enumerate(beats):
            words = say.split()
            self.timing[f"b{i}"] = {"words": [[w, round(k * secs / len(words), 2)] for k, w in enumerate(words)]}
            shot, _ = shots.fix_shot(dict(shot, kind="scene"), CAST, {"episode": "", "chapters": []}, 0)
            self.beats.append((f"b{i}", {"say": say, "shot": shot}, {"start": start, "seconds": secs, "frames": round(secs * FPS)}))
            start += secs
        self.seg = {"beats": self.beats, "start": 0.0, "end": start, "frames": round(start * FPS)}

    def load(self, name):
        return {"cast": CAST, "title": "x", "chapters": []} if "script" in name else self.timing


def props(*beats):
    ep = Ep(beats)
    return segments.scene_props(ep, ep.seg)


LONG = ("She gets up from the chair, then walks over to the window. Nobody in the office says a word, "
        "and outside, the city keeps moving as if nothing at all had happened that day.")


@pytest.fixture(scope="module")
def renderer(tmp_path_factory):
    """Segment.tsx's own staging code, run in node: js(expression over m, input) -> its JSON."""
    esbuild = ROOT / "remotion" / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("remotion's packages are not installed")
    d = tmp_path_factory.mktemp("seg")
    shutil.copytree(SRC, d / "src")
    (d / "node_modules").symlink_to(ROOT / "remotion" / "node_modules")
    f = d / "src" / "Segment.tsx"
    f.write_text(f.read_text() + "\nexport {prepare, stage, cameraFor, place, layPapers, paperRect, aside, halfWide, beatSpots, fromBeat, occFor};\nexport {readable, groundAt, SETS} from './lowpoly/Sets';\n")
    out = d / "seg.cjs"
    subprocess.run([str(esbuild), str(f), "--bundle", "--platform=node", "--format=cjs", f"--outfile={out}", "--log-level=error",
                    "--external:@remotion/three", "--external:@react-three/fiber", "--external:remotion", "--external:react"], check=True, cwd=d)

    def js(body, data=None):
        code = f"const m = require({json.dumps(str(out))}); const x = require({json.dumps(str(d / "in.json"))}); console.log(JSON.stringify((() => {{ {body} }})()));"
        (d / "in.json").write_text(json.dumps(data))
        r = subprocess.run(["node", "-e", code], capture_output=True, text=True, cwd=d, timeout=60)
        assert r.returncode == 0, r.stderr[-2000:]
        return json.loads(r.stdout)
    return js


# ---- a beat cut into angles is still one moment

def test_every_angle_knows_its_beat():
    p = props((LONG, 12.0, {"set": "office", "cast": [{"id": "a", "mark": "left"}, {"id": "b", "mark": "right"}]}))
    assert len(p["shots"]) > 2 and all(s["beat"] == [0.0, 12.0] for s in p["shots"])


def test_a_walk_happens_once_across_the_cuts(renderer):
    p = props((LONG, 12.0, {"set": "office", "cast": [{"id": "a", "mark": "left", "walk": {"to": "window", "on": "walks"}}, {"id": "b", "mark": "right"}]}))
    assert len(p["shots"]) > 2
    jump = renderer("""let last = null, jump = 0, end = null;
        for (const s of x.shots) { const q = m.prepare(s); for (let t = s.start; t < s.end; t += .05) { const r = m.place(q, q.actors[0], t, null, {});
            if (last) jump = Math.max(jump, Math.hypot(r.x - last.x, r.z - last.z)); last = r; } }
        return {jump, z: last.z};""", p)
    assert jump["jump"] < .15 and jump["z"] < -2.5   # they were put back at their first mark at every cut


def test_keyframes_count_from_the_beat(renderer):
    assert renderer("return m.fromBeat({lit: [[0, 1], [4, 0]], stacks: .5}, 10)") == {"lit": [[10, 1], [14, 0]], "stacks": .5}
    src = (SRC / "Segment.tsx").read_text()
    assert "t={t - shot.start}" not in src   # the place's own clock restarted at each cut


# ---- "continue"

def test_continue_keeps_the_pose_it_is_told_and_both_walks():
    one = {"set": "office", "camera": {"preset": "wide"}, "cast": [{"id": "a", "mark": "left", "pose": "point"}], "one_angle": True}
    p = props(("One two three four.", 3.0, one), ("Five six seven eight.", 3.0, dict(one, **{"continue": True, "cast": [{"id": "a", "mark": "left", "pose": "slump"}]})))
    assert len(p["shots"]) == 1 and p["shots"][0]["actors"][0]["poses"] == [[0.0, "point"], [3.0, "slump"]]
    assert p["shots"][0]["beat"] == [0.0, 6.0]
    # an unwritten pose ("stand") carries on as they were
    p = props(("One two three four.", 3.0, one), ("Five six seven eight.", 3.0, dict(one, **{"continue": True, "cast": [{"id": "a", "mark": "left"}]})))
    assert p["shots"][0]["actors"][0]["poses"] == [[0.0, "point"]]
    walk = lambda to: [{"id": "a", "mark": "left", "walk": {"to": to}}]
    p = props(("One two three four.", 3.0, dict(one, cast=walk("window"))), ("Five six seven eight.", 3.0, dict(one, **{"continue": True, "cast": walk("right")})))
    assert [s["actors"][0]["walk"]["to"] for s in p["shots"]] == ["window", "right"]


def test_continue_cuts_when_someone_new_is_there_or_the_shot_is_an_insert():
    one = {"set": "office", "one_angle": True, "cast": [{"id": "a", "mark": "left"}]}
    p = props(("One two three four.", 3.0, one), ("Five six seven eight.", 3.0, dict(one, **{"continue": True, "cast": [{"id": "a", "mark": "right"}, {"id": "b", "mark": "left"}]})))
    assert len(p["shots"]) == 2 and [a["id"] for a in p["shots"][0]["actors"]] == ["a"]
    cash = dict(one, props=[{"type": "cash", "at": "center"}])
    p = props(("They said it all had to be in cash today", 4.0, cash), ("And so it was, every last bit of it.", 4.0, dict(cash, **{"continue": True})))
    assert not any((s["camera"] or {}).get("preset") == "detail" and s["end"] - s["start"] > 2 for s in p["shots"])


# ---- cameras

def test_cameras_keep_their_subjects_in_frame_and_never_jolt(renderer):
    cat = shots.catalogue()
    jobs = []
    for s, marks in cat["sets"].items():
        if s == "city":
            continue
        for k, a in enumerate(marks):
            b = marks[(k + 1) % len(marks)]
            xy = cat["spots"][s]
            near = a in xy and b in xy and abs(xy[a][0] - xy[b][0]) + abs(xy[a][1] - xy[b][1]) < .5
            pose = lambda m: [[0, "sit" if m in cat["seats"][s] else "stand"]]
            act = [{"id": "a", "mark": a, "poses": pose(a)}] + ([] if near else [{"id": "b", "mark": b, "poses": pose(b)}])
            for preset in ("medium", "close") + (() if near else ("two_shot", "over_shoulder")):
                jobs.append({"start": 0, "end": 3, "set": s, "actors": act, "camera": {"preset": preset, "subject": "a", "other": "b", "move": "orbit"}})
    bad = renderer("""const bad = [];
        for (const s of x) { let out = 0, jolt = 0, last = null, d0 = null;
            for (let t = 0; t < 3; t += .1) { const g = m.stage(m.prepare(s), t), c = m.cameraFor(s, t, g.spots, g.rots, g.things, g.castAll);
                for (const id of s.camera.preset === 'two_shot' ? ['a', 'b'] : ['a']) if (Math.abs(m.aside(c, g.spots[id])) > m.halfWide(c.fov)) out++;
                if (Math.hypot(c.pos[0] - g.spots.a[0], c.pos[2] - g.spots.a[1]) < 1.2) out++;
                if (last) { const d = c.pos.map((v, i) => v - last[i]); if (d0) jolt = Math.max(jolt, Math.hypot(...d.map((v, i) => v - d0[i]))); d0 = d; } last = c.pos; }
            if (out || jolt > .12) bad.push([s.set, s.actors[0].mark, s.camera.preset, out, jolt]); }
        return bad;""", jobs)
    assert not bad, bad[:10]


def test_a_big_prop_never_stands_in_the_cast(renderer):
    shot = {"start": 0, "end": 3, "set": "airport", "camera": {"preset": "wide"}, "actors": [{"id": "a", "mark": "window"}],
            "props": [{"type": "plane", "at": "window", "dx": 0, "dz": -1.2, "scale": 1.4}]}
    (x, z), (px, pz) = renderer("const g = m.stage(m.prepare(x), 1); return [g.spots.a, g.props[0].pos]", shot)
    assert ((x - px) ** 2 + (z - pz) ** 2) ** .5 >= 2.8   # its wing went through whoever stood at the window


# ---- papers

def paper(**k):
    return {"type": "label", "at": 0.0, "until": 4.0, "place": "top", "text": "Dallas, Texas", **k}


SHOT = [{"start": 0, "end": 2, "set": "boardroom", "camera": {"preset": "wide"}, "actors": [{"id": "a", "mark": "left"}]},
        {"start": 2, "end": 4, "set": "boardroom", "camera": {"preset": "close", "subject": "a"}, "actors": [{"id": "a", "mark": "left"}]}]


def test_two_papers_up_together_are_both_seen_and_apart(renderer):
    all_ = [paper(), paper(type="tag", value=5e7, prefix="$", text="price", at=.2), paper(type="sticky", text="a quote", at=.2)]
    laid, rects = renderer("const l = m.layPapers(x[0], x[1]); return [l, l.map((q, i) => m.paperRect(q.where, x[0][i]))]", [all_, SHOT])
    assert [q["at"] for q in laid] == [0.0, .2, .2]   # the second waited for the first to go, when it went too
    for i in range(3):
        for j in range(i):
            a, b = rects[i], rects[j]
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_long_papers_stay_in_the_frame(renderer):
    text = "a very long line that goes on and on about the place and the date " * 6
    many = [paper(type="sticky", text=text), paper(type="stamp", text=text[:60]), paper(text=text, sub=text),
            paper(type="checklist", text=text[:80], items=[{"text": text[:60], "at": 0}] * 8)]
    for where in ("top", "left", "right", "bottom_left"):
        for x0, y0, x1, y1 in renderer("return x[0].map((p) => m.paperRect(x[1], p))", [many, where]):
            assert x0 >= 0 and y0 >= 0 and x1 <= 1920 and y1 <= 1080


def test_odd_values_reach_the_renderer_as_ones_it_draws():
    p = props(("One two three four.", 3.0, {"set": "store", "opts": {"sign": 1998, "time": "Morning", "screen": None, "ticker": ["A", "B"],
              "accent": "navy blue", "lit": "0.5", "stacks": [[0, "1"], [2, 0]], "products": "#ff0000"},
              "props": [{"type": "sign", "label": 2004, "dx": "0.5", "scale": "2", "color": "red"}],
              "paper": [{"type": "label", "text": 1998}]}))
    s = p["shots"][0]
    o = s["opts"]
    assert (o["sign"], o["time"], o["ticker"], o["lit"], o["stacks"], o["products"]) == ("1998", "day", "A   B", .5, [[0.0, 1.0], [2.0, 0.0]], ["#ff0000"])
    assert "screen" not in o and "accent" not in o
    q = s["props"][0]
    assert (q["label"], q["dx"], q["scale"]) == ("2004", .5, 2.0) and "color" not in q
    assert p["paper"][0]["text"] == "1998"


# ---- in the source

def test_nothing_is_drawn_before_the_fonts():
    src = (SRC / "Segment.tsx").read_text()
    assert re.search(r"if \(!found \|\| !fonts\) return null", src)   # a sign was painted, and kept, in a fallback font


def test_no_unseeded_randomness_in_the_renderer():
    for f in SRC.rglob("*.ts*"):
        assert not re.search(r"Math\.random|Date\.now|new Date\(", f.read_text()), f


def test_the_names_agree_with_the_prompt_and_the_checks():
    seg, var = (SRC / "Segment.tsx").read_text(), (SRC / "lowpoly" / "Variety.tsx").read_text()
    assert {*re.findall(r"case '(\w+)': return", var.split("export const Held", 1)[1].split("export const Decor", 1)[0])} == shots.HOLDS
    for p in shots.CAMERA - {"wide"}:
        assert f"case '{p}'" in seg, p
    for mv in shots.MOVES - {"push"}:
        assert f"case '{mv}'" in seg, mv
    assert set(re.findall(r"(\w+): \w+", (SRC / "lowpoly" / "Concept.tsx").read_text().split("const MOTIFS", 1)[1].split("};", 1)[0].split("{", 2)[-1])) >= set(shots.MOTIFS)
    from longform.write import VISUALS
    cat = shots.catalogue()
    for name in [*cat["sets"], *cat["poses"], *cat["props"]]:
        assert re.search(rf"\b{name}\b", VISUALS), name
    frames = set(re.findall(r"(\w+): \[", var.split("PROP_FRAME", 1)[1].split("};", 1)[0]))
    assert frames == set(cat["props"])
