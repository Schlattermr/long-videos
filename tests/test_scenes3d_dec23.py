"""Faults seen in frames of the 3D scenes on 23 December: run on Segment.tsx's own staging code."""
import re

import pytest

from longform import segments, shots
from test_review_scenes3d import LONG, SRC, Ep, paper, props, renderer  # noqa: F401  (renderer is a fixture)

DESK = {"start": 0, "end": 6, "set": "office", "camera": {"preset": "detail", "prop": 0},
        "actors": [{"id": "a", "mark": "desk", "poses": [[0, "sit"], [3, "type"]]}], "props": [{"type": "laptop", "at": "desk", "dx": 0, "y": .8}]}


def test_the_laptop_waits_where_they_will_type(renderer):
    xs = renderer("return [1, 3.1, 3.3, 5].map((t) => { const g = m.stage(m.prepare(x), t); return [g.props[0].pos[0], g.spots.a[0]]; })", DESK)
    assert len({round(p, 3) for p, _ in xs}) == 1   # it slid along the desk with them as they got up
    assert abs(xs[-1][0] - xs[-1][1]) < .02         # and is under their hands, also with the prompt's own "dx": 0


def test_an_insert_shows_the_screen_not_the_lid(renderer):
    cam, th = renderer("const g = m.stage(m.prepare(x), 5); return [m.cameraFor(x, 5, g.spots, g.rots, g.things), g.things[0]]", DESK)
    assert cam["pos"][2] < th["at"][2]   # they sit behind the desk, and so does the screen's front


def test_two_planes_do_not_stand_in_each_other(renderer):
    shot = {"start": 0, "end": 3, "set": "airport", "camera": {"preset": "wide"}, "actors": [{"id": "a", "mark": "window"}],
            "props": [{"type": "plane", "at": "window", "dx": 0, "dz": -1.2, "scale": 1.4}]}
    x, z = renderer("return m.stage(m.prepare(x), 1).props[0].pos", shot)
    assert abs(x - 3) > 4.2 or abs(z + 6) > 4.2   # the set's own plane is parked at (3, -6)


def test_notes_keep_off_faces(renderer):
    """Two people and two notes in every set: how many heads a note lies on (legs and desks can be covered)."""
    cat, jobs = shots.catalogue(), []
    for name in cat["sets"]:
        for preset in ("two_shot", "over_shoulder", "medium") if name != "city" else ():
            jobs.append({"start": 0, "end": 5, "set": name, "camera": {"preset": preset, "subject": "a", "other": "b", "move": "push"},
                         "actors": [{"id": i, "mark": k, "poses": [[0, "stand"]]} for i, k in (("a", "left"), ("b", "right"))]})
    notes = [paper(text="Somewhere, 1985", place="bottom_left"), paper(type="tag", value=4e9, prefix="$", text="what the notes came to", place="bottom_right", at=.3)]
    faces = renderer("""const T = require('three'), cam = new T.PerspectiveCamera(40, 16 / 9, .05, 200); let n = 0;
        for (const s of x[1]) { const laid = m.layPapers(x[0], [s]), g = m.stage(m.prepare(s), 2.5), c = m.cameraFor(s, 2.5, g.spots, g.rots, g.things, g.castAll);
            cam.fov = c.fov; cam.position.set(...c.pos); cam.lookAt(...c.look); cam.updateMatrixWorld(true); cam.updateProjectionMatrix();
            for (const a of s.actors) { const [px, pz] = g.spots[a.id], seat = m.place(s, a, 2.5, null, {}).seat;
                const v = new T.Vector3(px, m.groundAt(m.SETS[s.set], px, pz) + (seat ? 1.36 : 1.67), pz).project(cam), X = (v.x + 1) * 960, Y = (1 - v.y) * 540;
                if (v.z < 1 && laid.some((l, i) => { const r = m.paperRect(l.where, x[0][i]); return X > r[0] && X < r[2] && Y > r[1] && Y < r[3]; })) n++; } }
        return n;""", [notes, jobs])
    assert faces == 0, f"{faces} of {len(jobs)}"


def test_story_props_are_hidden_whole():
    seg, var = (SRC / "Segment.tsx").read_text(), (SRC / "lowpoly" / "Variety.tsx").read_text()
    assert re.search(r"return <group userData=\{\{whole: true\}\} position=\{\[p\.pos\[0\]", var)
    unit = seg.split("const unitOf", 1)[1].split("\n};", 1)[0]
    assert unit.index("userData.whole") < unit.index("span > 2.4")   # a sign lost its board and kept its post


def test_words_on_signs_can_be_read(renderer):
    ink = renderer("return x.map(([bg, c]) => m.readable(bg, c))", [["#f2a93b", "#ffffff"], ["#ffd23f", "#ffd23f"], ["#123a9c", "#1e6fd9"], ["#1b3f99", "#ffd23f"]])
    assert ink == ["#14161c", "#14161c", "#ffffff", "#ffd23f"]


def test_signs_keep_their_colour_from_shot_to_shot():
    # the shots with a soft background draw everything through the tone curve, the others skipped it for signs
    for f in SRC.rglob("*.tsx"):
        assert "toneMapped={false}" not in f.read_text(), f


def test_nobody_in_the_background_stands_in_their_chair():
    rest = (SRC / "lowpoly" / "Extras.tsx").read_text().split("case 'restaurant'", 1)[1].split("case '", 1)[0]
    assert "'laugh'" not in rest


@pytest.mark.parametrize("set_name", ["map_room"])
def test_people_stand_on_the_map_not_in_it(renderer, set_name):
    marks = [v for v in shots.catalogue()["spots"][set_name].values()]
    assert renderer("return x.map(([a, b]) => m.groundAt(m.SETS.map_room, a, b))", marks) == [.14] * len(marks)


# ---- someone walking in front of the camera

def _walk(preset, **k):
    return {"start": 0, "end": 5, "set": "warehouse", "camera": {"preset": preset, "subject": "a", "other": "b", "move": "push"},
            "actors": [{"id": "a", "mark": "back_right", "poses": [[0, "stand"]]},
                       {"id": "b", "mark": "left", "poses": [[0, "stand"]], "walk": {"to": "forklift", "start": .8, "end": 3.4}}], **k}


def test_the_camera_holds_while_one_of_two_people_walks(renderer):
    for preset in ("two_shot", "over_shoulder"):
        step = renderer("""const q = m.prepare(x); let last = null, step = 0;
            for (let t = 0; t < 5; t += .1) { const g = m.stage(q, t), c = m.cameraFor(q, t, g.spots, g.rots, g.things, g.castAll);
                if (last) step = Math.max(step, Math.hypot(...c.pos.map((v, i) => v - last[i]))); last = c.pos; }
            return step;""", _walk(preset))
        assert step < .15, (preset, step)   # it swung round with them and crossed the room in one frame


def test_nobody_is_filmed_over_a_walking_shoulder():
    cast = [{"id": "a", "mark": "left"}, {"id": "b", "mark": "right", "walk": {"to": "window", "on": "gets"}}]
    p = props((LONG, 12.0, {"set": "office", "camera": {"preset": "over_shoulder", "subject": "a", "other": "b"}, "cast": cast}))
    walk = p["shots"][0]["actors"][1]["walk"]["start"]
    assert len(p["shots"]) > 3 and all(s["camera"]["preset"] != "over_shoulder" for s in p["shots"] if s["start"] < walk + 5)
    cast[1].pop("walk")
    p = props((LONG, 12.0, {"set": "office", "camera": {"preset": "over_shoulder", "subject": "a", "other": "b"}, "cast": cast}))
    assert p["shots"][0]["camera"]["preset"] == "over_shoulder"


def test_what_is_hidden_is_decided_once_for_the_shot(renderer):
    same = renderer("const q = m.prepare(x); return m.occFor(q) === m.occFor(q) && m.occFor(q).length === 5", _walk("wide"))
    assert same and "own={own}" in (SRC / "Segment.tsx").read_text()   # a desk's monitor popped in as someone got up behind it


def test_a_third_pose_right_after_getting_up_is_no_jump(renderer):
    a = {"id": "a", "mark": "desk", "poses": [[0, "sit"], [1, "stand"], [1.15, "point"]]}
    xs = renderer("return Array.from({length: 30}, (_, i) => m.place(x, x.actors[0], .8 + i * .03, null, {}).x)",
                  {"start": 0, "end": 3, "set": "office", "camera": {}, "actors": [a]})
    assert max(abs(p - q) for p, q in zip(xs, xs[1:])) < .1 and xs[-1] != xs[0]


def test_a_thumbnail_scene_without_its_people_is_not_an_empty_room():
    ep = Ep([])
    shot = {"set": "boardroom", "camera": {"preset": "close", "subject": "boss"}, "cast": [{"id": "boss", "mark": "head"}]}
    with pytest.raises(ValueError):   # (package._background then uses a photo)
        segments.thumbnail_props(ep, shot)
    assert segments.thumbnail_props(ep, dict(shot, cast=[{"id": "a", "mark": "head"}]))["shots"][0]["actors"]
    assert segments.thumbnail_props(ep, {"set": "vault"})["shots"]   # a place on its own was asked for
