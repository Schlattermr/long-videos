import json
import pytest
"""Fixes from one episode's review: no long empty waits on boards and graphics, no stand-in caption for a
missing photo after a repair, and a picture with nothing in it caught by its edges.

    python -m pytest tests/test_boards_and_text_fixes.py
"""
import os
import tempfile

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

import numpy as np  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from longform import cinema, segments, visual_check  # noqa: E402


def test_a_late_word_never_leaves_the_screen_empty():
    pieces = [{"_at": 4.55}, {"_at": 9.8}]
    segments._no_long_waits(pieces, "_at", 0.0)
    assert [p["_at"] for p in pieces] == [segments.FIRST_WAIT, segments.FIRST_WAIT + segments.MAX_WAIT]


def test_pieces_already_on_time_keep_their_words():
    pieces = [{"at": 10.3}, {"at": 11.0}, {"at": 12.4}]
    segments._no_long_waits(pieces, "at", 10.0)
    assert [p["at"] for p in pieces] == [10.3, 11.0, 12.4]


class _Ep:
    def __init__(self, media):
        self.media = media

    def has(self, name):
        return True

    def load(self, name):
        return dict(self.media)


def test_a_repaired_board_drops_a_photo_with_no_picture_beside_a_number():
    shot = {"kind": "board", "items": [{"type": "photo", "query": "A hotel guest", "caption": "the guest"},
                                       {"type": "number", "value": 15.6}]}
    new, media = visual_check._photos_follow(_Ep({"c07b003:0": None}), "c07b003", shot, {})
    assert [it["type"] for it in new["items"]] == ["number"]
    assert media == {}


def test_a_repaired_board_keeps_photos_found_at_their_new_places():
    shot = {"kind": "board", "items": [{"type": "photo", "query": "gone"}, {"type": "number", "value": 1},
                                       {"type": "photo", "query": "found"}]}
    new, media = visual_check._photos_follow(_Ep({}), "b", shot, {"found": {"file": "x.jpg"}})
    assert [it["type"] for it in new["items"]] == ["number", "photo"]
    assert media == {"b:1": {"file": "x.jpg"}}


def test_a_photo_alone_on_the_board_still_becomes_its_caption():
    shot = {"kind": "board", "items": [{"type": "photo", "query": "gone", "caption": "the guest"}]}
    new, _ = visual_check._photos_follow(_Ep({}), "b", shot, {})
    assert new["items"] == [{"type": "note", "text": "the guest"}]


def test_edges_tell_a_flat_blur_from_a_page_of_type():
    yy, xx = np.mgrid[0:270, 0:480].astype(np.float32)
    blur = 150 - 40 * (((xx - 240) / 240) ** 2 + ((yy - 135) / 135) ** 2)   # a tan surface, out of focus, vignetted
    page = np.full((270, 480), 235, np.float32)
    for row in range(60, 220, 24):                                           # a few lines of type
        page[row:row + 6, 60:300:3] = 40
    assert cinema._edges(blur) < cinema.EMPTY
    assert cinema._edges(page) > cinema.EMPTY


def test_test_frames_spread_through_the_shot_with_the_middle_as_hero():
    fs = cinema.test_frames(276)
    assert fs[0] == 1 and fs[-1] == 276 and len(fs) == cinema.TEST_FRAMES
    assert fs[len(fs) // 2] == 138


def test_frame_runs_read_as_ranges():
    assert cinema._runs([3, 4, 5, 9, 11, 12]) == "3-5, 9, 11-12"


def _fake_preview(tmp_path, monkeypatch, paint):
    """preview() with a Blender run that writes `paint(frame)` (a 270x480 grey array) for every frame."""
    import subprocess
    from PIL import Image

    def run(shot_dir, mode, out, frame=0, timeout=0, frames=(), extra=None, engine=""):
        assert mode == "render" and extra["CINEMA_SCALE"] == str(cinema.PREVIEW_SCALE)
        for f in range(1, 91):
            Image.fromarray(paint(f).astype(np.uint8)).save(out.replace("####", f"{f:04d}") + ".png")
        (tmp_path / "text_report.json").write_text(json.dumps({"problems": [], "boxes": {}, "bodies": {}, "frames": 90}))
        return subprocess.CompletedProcess([], 0, "", "")
    monkeypatch.setattr(cinema, "run_blender", run)
    return cinema.preview(tmp_path, 90, 1)


def _scene(f):
    a = np.full((270, 480), 90.0)
    a[60:200, 100 + f:220 + f] = 200   # a lit box moving across
    a[::20, :] = 30                    # and lines with sharp edges
    return a


def test_preview_passes_a_clean_moving_shot(tmp_path, monkeypatch):
    assert _fake_preview(tmp_path, monkeypatch, _scene) == {"why": "", "blank": False, "text": []}


def test_preview_finds_a_blank_stretch(tmp_path, monkeypatch):
    r = _fake_preview(tmp_path, monkeypatch, lambda f: np.full((270, 480), 150.0) if 20 <= f <= 60 else _scene(f))
    assert r["blank"] and "show nothing" in r["why"]


def test_preview_finds_flicker(tmp_path, monkeypatch):
    def flick(f):
        a = _scene(10)
        a[0:60, :] = 70 if f % 2 else 110   # the horizon band jumping between two brightnesses, frame to frame
        return a
    r = _fake_preview(tmp_path, monkeypatch, flick)
    assert not r["blank"] and r["why"].startswith("flicker")


def _render_flicker(tmp_path, monkeypatch, frames=90):
    """render_shot on a fake Blender run whose top band jumps between two brightnesses every frame."""
    import subprocess
    from PIL import Image
    ep = SimpleNamespace(dir=tmp_path)
    shot_dir = tmp_path / "cinema" / "s01"
    shot_dir.mkdir(parents=True)
    (shot_dir / "text_report.json").write_text('{"problems": [], "boxes": {}}')   # a shot with no text

    def run(sd, mode, out, frame=0, timeout=0, frames=(), extra=None, engine=""):
        for f in range(frames[0], frames[1] + 1):
            a = _scene(f % 40).astype(np.uint8)
            a[0:60, :] = 70 if f % 2 else 110
            Image.fromarray(a).resize((1920, 1080)).save(out.replace("####", f"{f:04d}") + ".png")
        return subprocess.CompletedProcess([], 0, "", "")
    monkeypatch.setattr(cinema, "run_blender", run)
    return ep, shot_dir, cinema.render_shot(ep, {"id": "s01", "frames": frames})


def test_smoothing_flicker_keeps_every_frame(tmp_path, monkeypatch):
    _, shot_dir, clip = _render_flicker(tmp_path, monkeypatch)
    assert clip is not None and cinema._frames(clip) == 90   # (two to four frames short, and the splice threw it away)


def test_a_flashing_shot_whose_fix_fails_keeps_its_smoothed_clip(tmp_path, monkeypatch):
    ep, shot_dir, clip = _render_flicker(tmp_path, monkeypatch)
    (shot_dir / "build.py").write_text("x = 1\n")
    (shot_dir / "render_faults.json").write_text('{"blank": [], "flicker": 0.5, "flicks": [3, 4]}')
    before = clip.read_bytes()
    monkeypatch.setattr(cinema, "_brief", lambda *a, **k: "brief")
    def limit(*a, **k):
        raise cinema._OutOfTime("usage limit")
    monkeypatch.setattr(cinema, "_call", limit)
    assert cinema._remake(ep, {"id": "s01", "frames": 90}, "", shot_dir, None, False)
    assert clip.read_bytes() == before and (shot_dir / "build.py").read_text() == "x = 1\n"


def test_visual_check_skips_punches_and_recaps(monkeypatch):
    from longform import visual_check as vc
    segs = [{"kind": "diagram", "start": 10.0, "end": 30.0, "beats": []},
            {"kind": "board", "start": 30.0, "end": 50.0,
             "beats": [("b1", {"shot": {"recap": True}}, {})]},
            {"kind": "board", "start": 50.0, "end": 60.0, "beats": [("b2", {"shot": {}}, {})]}]
    monkeypatch.setattr(vc.segments, "plan_segments", lambda ep: segs)
    monkeypatch.setattr(vc.segments, "diagram_data",
                        lambda ep, seg: {"beats": [{"punches": [{"at": 6.0, "until": 8.0}]}]})
    avoid = vc._deliberate(None)
    assert avoid == [(15.7, 18.6), (46.0, 50.0)]
    # a beat whose usual frame (17.4) lands on the punch looks just before it instead
    assert vc._check_time(10.0, 8.0, avoid) == pytest.approx(15.6)
    # the last board beat, usually looked at 0.6 s before the end, looks before the recap
    assert vc._check_time(40.0, 10.0, avoid) == pytest.approx(45.8)
    # a beat that is all recap isn't looked at
    assert vc._check_time(47.0, 3.0, avoid) is None
    # an ordinary beat is unchanged
    assert vc._check_time(50.0, 10.0, avoid) == pytest.approx(59.4)


def test_visual_check_runs_when_punch_times_fail(monkeypatch):
    from longform import visual_check as vc
    def boom(ep):
        raise FileNotFoundError("timing.json")
    monkeypatch.setattr(vc.segments, "plan_segments", boom)
    assert vc._deliberate(None) == []


def test_splice_cuts_straight_from_the_shot_to_the_next_beat(tmp_path, monkeypatch):
    """The beats under a shot are rendered empty, so the shot ends on a straight cut: no held frame, no fade."""
    import subprocess, numpy as np
    from longform import cinema, segments
    def make(path, color, secs):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=160x90:r=30:d={secs}",
                        "-pix_fmt", "yuv420p", str(path)], check=True)
    part = tmp_path / "00-diagram.mp4"
    make(part, "red", 3)
    (tmp_path / "cinema" / "s01").mkdir(parents=True)
    make(tmp_path / "cinema" / "s01" / "clip.mp4", "blue", 1)
    ep = SimpleNamespace(dir=tmp_path)
    monkeypatch.setattr(cinema, "delivered", lambda ep: [{"id": "s01", "start": 0.5, "frames": 30}])
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"start": 0.0, "end": 3.0, "frames": 90}])
    out = cinema.splice(ep, [part])[0]
    assert out != part and cinema._frames(out) == 90
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(90, 90, 160, 3).astype(int)
    blue = lambda f: a[f, ..., 2].mean() - a[f, ..., 0].mean()
    assert all(blue(f) < -100 for f in range(0, 15)) and all(blue(f) > 100 for f in range(15, 45))
    assert all(blue(f) < -100 for f in range(45, 90))


def test_flow_cards_keep_their_figure_and_id():
    from longform import segments
    before = [{"id": "vb", "label": "Value Barn"}, {"id": "buyer", "label": "1948 Holdings"}]
    shot = {"nodes": [{"id": "value_barn", "label": "Value Barn"}, {"id": "pm", "label": "Penny Market"}],
            "links": [{"from": "value_barn", "to": "pm"}], "highlight": "value_barn"}
    segments.same_ids(shot, before)
    assert [n["id"] for n in shot["nodes"]] == ["vb", "pm"]
    assert shot["links"] == [{"from": "vb", "to": "pm"}] and shot["highlight"] == "vb"


def test_text_faults_spelling_figures_and_glyphs():
    from longform import cinema
    allowed = cinema.allowed_words(["Penny Market sold Value Barn to Harbor and Meridian for $2,015.5M in 2025.",
                                    "Goodwill was written down thirty times over."])
    ok = [{"body": "Goodwill x30", "font": "Anton-Regular.ttf"}, {"body": "$2,015.5M", "font": "Anton-Regular.ttf"},
          {"body": "Meridian, 2025", "font": "Inter-Variable.ttf"}, {"body": "Private owners since July", "font": "Inter-Variable.ttf"}]
    assert cinema.text_faults(ok, allowed) == []
    bad = cinema.text_faults([{"body": "Goodwil", "font": "Anton-Regular.ttf"},
                              {"body": "$2.4B lost", "font": "Anton-Regular.ttf"},
                              {"body": "Sold ★ 2025", "font": "Anton-Regular.ttf"}], allowed)
    assert any("'Goodwil'" in b for b in bad)
    assert any("'2.4'" in b for b in bad)
    assert any("★" in b for b in bad)


def test_text_faults_text_seconds_before_its_words():
    from longform import cinema
    allowed = {"words": ["goodwill", "written", "down"], "numbers": [], "said": [["Goodwill", 150], ["written", 160]]}
    early = cinema.text_faults([{"body": "Goodwill", "font": "", "shows": 40}], allowed)
    assert early and "before its words" in early[0]
    assert cinema.text_faults([{"body": "Goodwill", "font": "", "shows": 140}], allowed) == []
    # text up in the first second (a title over the whole shot) is fine
    assert cinema.text_faults([{"body": "Goodwill", "font": "", "shows": 1}], allowed) == []


def test_looks_rotate_least_recently_used(tmp_path, monkeypatch):
    import json
    from longform import looks
    hist = [{"slug": f"e{k}", "look": n} for k, n in enumerate(["sunset", "noir", "midnight", "midnight", "neon", "midnight"])]
    (tmp_path / "episodes.json").write_text(json.dumps(hist))
    monkeypatch.setattr(looks, "STATE", tmp_path)
    # the writer asks for a look one of the last three episodes had: ignored, a never-used look is picked
    lk = looks.look_for("new", {"look": "midnight"})
    assert lk["name"] in {"teal_orange", "retro", "clean", "newsroom"}
    # a look not used lately is honoured
    assert looks.look_for("new", {"look": "sunset"})["name"] == "sunset"


def test_an_episode_made_again_keeps_its_look(tmp_path, monkeypatch):
    """A reuse run has a new slug; its earlier copy in the history made the look it had count as a recent one."""
    from longform import looks
    monkeypatch.setattr(looks, "STATE", tmp_path)
    (tmp_path / "episodes.json").write_text(json.dumps([
        {"slug": "a", "title": "One", "look": "noir"}, {"slug": "b", "title": "Two", "look": "neon"}]))
    assert looks.look_for("c", {"title": "Two", "look": "neon"})["name"] == "neon"
    assert looks.look_for("c", {"title": "Three", "look": "neon"})["name"] != "neon"
    # every look has its type and accent, and their files exist
    for name in looks.LOOKS:
        st = looks.style({"name": name})
        for f in (st["head_font"], st["hand_font"]):
            assert (looks.Path(__file__).resolve().parents[1] / "scenes" / "assets" / "fonts" / f).exists() if hasattr(looks, "Path") else True


def test_every_look_has_its_own_board_and_working_assets():
    from longform import looks
    from longform.config import ROOT
    boards = [v["board"] for v in looks.LOOKS.values()]
    assert len(set(boards)) == len(boards)   # no two looks share a board surface
    for name, lk in looks.LOOKS.items():
        assert lk["board"] in looks.SURFACE_INK
        assert (ROOT / "scenes" / "assets" / f"{lk['board']}.jpg").exists()
        st = looks.style({"name": name})
        assert (ROOT / "scenes" / "assets" / f"{st['paper']}.jpg").exists()
        for f in (st["head_font"], st["hand_font"]):
            assert (ROOT / "scenes" / "assets" / "fonts" / f).exists()
        assert st["highlight"].startswith("rgba(")


def test_copy_paper_uses_the_looks_paper(tmp_path):
    from longform import segments
    (tmp_path / "assets").mkdir()
    segments.copy_paper({"paper": "paper_news"}, tmp_path)
    assert (tmp_path / "assets" / "paper.jpg").read_bytes() == (segments.SCENES / "assets" / "paper_news.jpg").read_bytes()
    segments.copy_paper({"paper": "nonsense"}, tmp_path)   # an unknown paper falls back to the cream one
    assert (tmp_path / "assets" / "paper.jpg").read_bytes() == (segments.SCENES / "assets" / "paper.jpg").read_bytes()


def test_floorplan_is_current():
    """The committed floor plans match the set code: otherwise every render machine takes them again."""
    import json
    from longform.segments import REMOTION, floorplan_hash
    plan = json.loads((REMOTION / "src" / "lowpoly" / "floorplan.json").read_text())
    assert plan.get("hash") == floorplan_hash(), "sets changed: run `node floorplan.mjs` (see segments.remotion_bundle)"


def test_intro_shape_is_checked():
    from longform.write import intro_faults, trim_intro
    board = lambda *t: {"kind": "board", "items": [{"type": x} for x in t]}
    good = [{"say": "Penny Market makes a fortune selling nothing over a dollar.", "shot": board("number")},
            {"say": "But the strangest part is who pays for it.", "shot": board("note")},
            {"say": "So how does a dollar store get rich?", "shot": board("note")},
            {"say": "", "hold": 3.5, "shot": board("title")}]
    assert intro_faults(good) == []
    assert intro_faults([{"id": "intro", "say": "", "shot": {"kind": "scene"}}] + good) == []
    framed = good[:2] + [{"say": "So we will read the file the way an investigator would.", "shot": board("note")}] + good[2:]
    f = intro_faults(framed)
    assert any("4 spoken lines" in x for x in f) and any("framing" in x for x in f)
    assert intro_faults(trim_intro(framed)) == []
    scene = [good[0], dict(good[1], shot={"kind": "scene"})] + good[2:]
    assert any("3D scene" in x for x in intro_faults(scene))
    assert any("title" in x for x in intro_faults(good[:3]))


def test_damaged_or_missing_frames_are_found(tmp_path):
    from PIL import Image
    from longform.cinema import _bad_frames
    for f in (1, 2, 3, 5):
        Image.new("RGB", (64, 36), (f * 40, 0, 0)).save(tmp_path / f"frame_{f:04d}.png")
    data = (tmp_path / "frame_0003.png").read_bytes()
    (tmp_path / "frame_0003.png").write_bytes(data[: len(data) // 2])   # half-written
    assert _bad_frames(tmp_path, (1, 5)) == [3, 4]
    assert _bad_frames(tmp_path, (1, 2)) == []
