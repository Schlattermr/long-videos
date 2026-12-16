"""Fixes after the Delta episode's reuse run of 2026-12-16."""
import wave

import numpy as np


def _b(say, sec):
    return {"say": say}, {"seconds": sec}


def test_three_opening_lines_make_three_intro_shots():
    """Delta's cold open (a 2 s fade, then lines of 5.7, 9.6 and 6.4 s) came out as one 24 s shot."""
    from longform.cinema import _intro_groups
    run = [_b("", 2), _b("a", 5.7), _b("b", 9.6), _b("c", 6.4)]
    assert [len(g) for g in _intro_groups(run, 3)] == [2, 1, 1]   # the silent fade goes with the hook
    assert [len(g) for g in _intro_groups(run, 2)] == [2, 2]
    many = [_b("", 1)] + [_b(str(i), 3) for i in range(7)]
    groups = _intro_groups(many, 3)
    assert len(groups) == 3 and sum(len(g) for g in groups) == len(many)
    assert all(str(g[-1][0]["say"]).strip() for g in groups)   # each ends on a spoken line


def test_a_bare_ratio_names_what_it_is_compared_with():
    from longform.segments import ratio_note
    pts = [{"label": "2022", "value": 576}, {"label": "2023", "value": 323}, {"label": "2024", "value": 203},
           {"label": "2025", "value": 312}]
    assert ratio_note("2.8× more", 0, pts) == "2.8× more than 2024"
    assert ratio_note("2.8x", 0, pts) == "2.8× 2024's"
    assert ratio_note("about 2.8x more", 0, pts) == "about 2.8× more than 2024"
    assert ratio_note("nearly 3x", 0, pts) == "nearly 3× 2024's"       # an approximate ratio fits more loosely
    assert ratio_note("up 1.8x", 0, pts) == "1.8× more than 2023"
    assert ratio_note("2.8 times as much", 0, pts) == "2.8× as much as 2024"
    assert ratio_note("3.6x less", 2, pts) == "3.6x less"             # 203 is 2.8× less than 576, not 3.6×
    assert ratio_note("9× more", 0, pts) == "9× more"            # no bar fits: left alone
    assert ratio_note("2.8× more than 2024", 0, pts) == "2.8× more than 2024"


def test_an_arrows_sticky_keeps_its_words(tmp_path, monkeypatch):
    """"gasoline and diesel" became "gasoline, diesel" on the next line, and the sticky swapped and moved."""
    from longform import segments
    prev = {"kind": "flow", "title": "Swaps", "nodes": [
        {"id": "plant", "label": "Trainer plant", "value": "", "at": 0},
        {"id": "partners", "label": "BP and Phillips 66", "value": "", "at": 0}],
        "links": [{"from": "plant", "to": "partners", "label": "gasoline and diesel", "amount": None, "at": 0}]}
    said = {(x["from"], x["to"]): x["label"] for x in prev["links"] if x.get("label")}
    links = [{"from": "plant", "to": "partners", "label": "gasoline, diesel"}, {"from": "partners", "to": "delta", "label": "jet fuel"}]
    for x in links:   # what diagram_data does on a flow building on the one before
        if (x["from"], x["to"]) in said:
            x["label"] = said[(x["from"], x["to"])]
    assert links[0]["label"] == "gasoline and diesel" and links[1]["label"] == "jet fuel"
    assert "an arrow's sticky, once up, keeps its words" in open(segments.__file__).read()


def _tone(path, parts, sr=16000):
    """A wav of (seconds, loud?) parts: noise where loud, near silence elsewhere."""
    rng = np.random.default_rng(1)
    x = np.concatenate([(rng.normal(0, 3000 if loud else 2, int(sec * sr))) for sec, loud in parts]).astype(np.int16)
    with wave.open(str(path), "w") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(x.tobytes())


def test_a_cut_is_never_inside_a_word(tmp_path):
    """"Still": its "s", a 50 ms gap, then "till". The aligned start fell in that gap, and the "s" stayed on the
    line before ("s... still")."""
    from longform.voice import _onsets
    w = tmp_path / "t.wav"
    # 0-1 s speech, 0.6 s pause, "s" 0.1 s, gap 0.05 s, "till" 0.4 s
    _tone(w, [(1.0, True), (0.6, False), (0.1, True), (0.05, False), (0.4, True)])
    assert abs(_onsets(w, [0.0, 1.72])[1] - 1.6) < 0.02     # timed in the gap: cut before the "s"
    assert abs(_onsets(w, [0.0, 1.80])[1] - 1.6) < 0.02     # timed inside "till": the same
    assert _onsets(w, [0.0, 1.3])[1] == 1.3                 # in a real pause: left where it is


def test_unreadable_text_is_named_for_leaving_out():
    from longform.cinema import FAULT_OBJECT
    assert FAULT_OBJECT.match('"OWNED OUTRIGHT" (text.001), frames 157-230: on top of the text "APRIL 2012"').group(1) == "text.001"
    assert FAULT_OBJECT.match('"$300M A YEAR" (t2): too close in tone to what is behind it').group(1) == "t2"
    assert FAULT_OBJECT.match('"SELL OR\nHOLD" (sign), frames 3-9: cut off by the frame edge').group(1) == "sign"
    assert FAULT_OBJECT.match("the text check could not run") is None


def test_leaving_text_out_goes_before_kit_done(tmp_path, monkeypatch):
    from longform import cinema
    (tmp_path / "build.py").write_text("import kit\nkit.start()\nt = kit.text('X', name='t2')\nkit.done(bloom=.2)\n")
    calls = []
    monkeypatch.setattr(cinema, "text_gate", lambda d, f: calls.append((d / "build.py").read_text()) or [])
    bad, left = cinema.leave_out_texts(tmp_path, 90, ['"X" (t2): too close in tone'])
    assert bad == [] and left == ["t2"]
    assert "kit.drop_texts(['t2'])\nkit.done(" in (tmp_path / "build.py").read_text()
    # a fault that names no text: nothing changes and the shot is still dropped
    (tmp_path / "build.py").write_text("kit.done()\n")
    bad, left = cinema.leave_out_texts(tmp_path, 90, ["the text check could not run"])
    assert bad and left == [] and (tmp_path / "build.py").read_text() == "kit.done()\n"


def test_the_frame_scan_skips_beats_under_a_3d_shot():
    """The empty board under a planned 3D shot read as 'black for 9.5 s' eleven times, and held the post."""
    from longform import visual_check
    assert "t[\"id\"] in under" in open(visual_check.__file__).read()


def test_photo_crop_keeps_the_subject_in_view():
    import subprocess
    js = r'''
const src = require("fs").readFileSync("scenes/board.html", "utf8"); const a = src.indexOf("function aim(");
eval(src.slice(a, src.indexOf("\n}\n", a) + 2));
const out = [];
for (const [f, iw, ih] of [[[.5, .2], 800, 1200], [null, 800, 1200]]) {
  const img = {naturalWidth: iw, naturalHeight: ih, clientWidth: 600, clientHeight: 400, complete: true, style: {}};
  aim(img, f); out.push(img.style.objectPosition);
}
console.log(JSON.stringify(out));'''
    got = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip()
    assert got == '["50.0% 0.0%","50.0% 28.4%"]'


def test_popping_things_get_a_housing_before_kit_done(tmp_path, monkeypatch):
    from longform import cinema
    src = "import kit\nkit.start()\nkit.done(bloom=.2)\n"
    (tmp_path / "build.py").write_text(src)
    pop = {"object": "b0", "frame": 16, "at": [-2.5, 0, .98], "way": [.08, 0, 0], "size": [.5, .45, .36], "on": True, "why": "appears"}
    monkeypatch.setattr(cinema, "pop_gate", lambda d, f: [])
    monkeypatch.setattr(cinema, "text_gate", lambda d, f: [])
    assert cinema.cover_pops(tmp_path, 90, [pop]) == []
    out = (tmp_path / "build.py").read_text()
    assert "kit.cover_pops([{" in out and out.index("kit.cover_pops") < out.index("kit.done(")
    # still popping after the cover: build.py is put back and the shot is dropped
    (tmp_path / "build.py").write_text(src)
    monkeypatch.setattr(cinema, "pop_gate", lambda d, f: [pop])
    assert cinema.cover_pops(tmp_path, 90, [pop]) == [pop]
    assert (tmp_path / "build.py").read_text() == src
    # covering them spoilt the text: put back too
    monkeypatch.setattr(cinema, "pop_gate", lambda d, f: [])
    monkeypatch.setattr(cinema, "text_gate", lambda d, f: ["X unreadable"])
    assert cinema.cover_pops(tmp_path, 90, [pop]) and (tmp_path / "build.py").read_text() == src
    # a check that did not run names no object: nothing is changed, the shot is dropped
    assert cinema.cover_pops(tmp_path, 90, [{"object": "", "why": "the pop check did not run"}])


def test_the_pipeline_only_kit_calls_are_not_offered_to_claude():
    from longform import cinema
    api = cinema._kit_api()
    assert "kit.conveyor(" in api
    assert all(f"kit.{n}(" not in api for n in ("cover_pops", "drop_objects", "drop_texts"))
