"""A 3D shot laid over its beats covers every frame from its first to its last and then holds, with no frame of the
graphic underneath showing between (the Delta refinery episode: a shot placed between two frames left one frame of the
chart it replaced flashing before the shot's held last frame came back, after nearly every shot)."""
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from longform import cinema, segments

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
FPS = cinema.FPS


def _solid(path: Path, color: str, frames: int):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=64x36:r={FPS}",
                    "-frames:v", str(frames), "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)], check=True)


def _blue_share(mp4: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    px = np.frombuffer(raw, np.uint8).reshape(-1, 36, 64, 3).astype(float)
    b, r = px[..., 2].mean(axis=(1, 2)), px[..., 0].mean(axis=(1, 2))
    return b / (b + r + 1e-9)   # 1: the shot, 0: the red graphic underneath


@pytest.mark.parametrize("start", [1.0, 1.013, 1.021, 0.99])
def test_a_shot_between_frames_leaves_no_frame_of_the_graphic(tmp_path, monkeypatch, start):
    seg_frames, shot_frames = 120, 45
    part = tmp_path / "01-board.mp4"
    _solid(part, "red", seg_frames)
    (tmp_path / "cinema" / "s01").mkdir(parents=True)
    _solid(tmp_path / "cinema" / "s01" / "clip.mp4", "blue", shot_frames)

    class Ep:
        dir = tmp_path
    shot = {"id": "s01", "start": start, "frames": shot_frames}
    monkeypatch.setattr(cinema, "delivered", lambda ep: [shot])
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"start": 0.0, "end": seg_frames / FPS, "frames": seg_frames}])
    out = cinema.splice(Ep(), [str(part)])
    assert Path(out[0]).name == "01-board.cinema.mp4"
    blue = _blue_share(Path(out[0]))
    assert len(blue) == seg_frames
    lo = round(start * FPS)
    assert (blue[:lo] < 0.1).all()                         # the graphic before the shot
    assert (blue[lo:lo + shot_frames] > 0.9).all()         # every frame of the shot: never a frame of red between
    assert (blue[lo + shot_frames:] < 0.1).all()           # a straight cut to the next beat


def test_a_shot_that_ends_with_its_segment_is_not_held(tmp_path, monkeypatch):
    part = tmp_path / "02-diagram.mp4"
    _solid(part, "red", 60)
    (tmp_path / "cinema" / "s02").mkdir(parents=True)
    _solid(tmp_path / "cinema" / "s02" / "clip.mp4", "blue", 30)

    class Ep:
        dir = tmp_path
    monkeypatch.setattr(cinema, "delivered", lambda ep: [{"id": "s02", "start": 1.004, "frames": 30}])
    monkeypatch.setattr(segments, "plan_segments", lambda ep: [{"start": 0.0, "end": 2.0, "frames": 60}])
    blue = _blue_share(Path(cinema.splice(Ep(), [str(part)])[0]))
    assert len(blue) == 60 and (blue[:30] < 0.1).all() and (blue[30:] > 0.9).all()


def test_a_card_written_another_way_stays_the_same_card():
    """The Delta episode's swap flow: "BP and Phillips 66" became "BP, Phillips 66" and "gasoline and diesel" became
    "gasoline, diesel" in the next beat, and the cards faded out and back in."""
    before = [{"id": "bp", "label": "BP and Phillips 66"}, {"id": "plant", "label": "Trainer plant"},
              {"id": "delta", "label": "Delta"}]
    shot = {"nodes": [{"id": "plant", "label": "Trainer plant"}, {"id": "bp66", "label": "BP, Phillips 66"},
                      {"id": "delta", "label": "Delta", "value": "about 80%"}, {"id": "x", "label": "Delta's fuel bill"}],
            "links": [{"from": "plant", "to": "bp66"}, {"from": "bp66", "to": "delta"}]}
    segments.same_ids(shot, before)
    assert [(n["id"], n["label"]) for n in shot["nodes"]] == [
        ("plant", "Trainer plant"), ("bp", "BP and Phillips 66"), ("delta", "Delta"), ("x", "Delta's fuel bill")]
    # a card already placed keeps its label, whatever a later beat calls it (its figure may still come)
    again = {"nodes": [{"id": "delta", "label": "Delta's fuel bill", "value": "23c off a gallon"}], "links": []}
    segments.same_ids(again, before)
    assert again["nodes"] == [{"id": "delta", "label": "Delta", "value": "23c off a gallon"}]
    assert shot["links"] == [{"from": "plant", "to": "bp"}, {"from": "bp", "to": "delta"}]


def test_different_cards_are_not_merged():
    assert not segments.same_label("Lower fuel bill", "Delta's fuel bill")
    assert not segments.same_label("Trainer plant", "Trainer refinery")
    assert segments.same_label("Gasoline & diesel", "gasoline, diesel")


def _ep_with(tmp_path, beats):
    """A stand-in episode: chapter, beat and timeline entries for _eligible / _validate."""
    import json
    from longform.episode import Episode
    ep = Episode.__new__(Episode)
    ep.dir = tmp_path
    tl, t0, chs = [], 0.0, {}
    for k, (ci, say, shot, secs) in enumerate(beats):
        chs.setdefault(ci, []).append({"id": f"b{k}", "say": say, "shot": shot})
        tl.append({"id": f"b{k}", "start": t0, "seconds": secs, "frames": round(secs * FPS), "spoken": bool(say)})
        t0 += secs
    (tmp_path / "timeline.json").write_text(json.dumps(tl))
    ep.beats = lambda: [(ci, bi, b) for ci in sorted(chs) for bi, b in enumerate(chs[ci])]
    ep.load = lambda name: json.loads((tmp_path / name).read_text())
    return ep


def test_a_shot_never_ends_on_a_flow_the_next_beat_keeps_building(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.beat_id", lambda ci, bi, b: b["id"])
    monkeypatch.setattr(cinema, "beat_id", lambda ci, bi, b: b["id"])
    flow = {"kind": "flow", "nodes": []}
    ep = _ep_with(tmp_path, [(1, "", {"kind": "board"}, 1), (1, "one", flow, 4), (1, "two", flow, 4),
                             (1, "three", flow, 4), (1, "four", {"kind": "board"}, 4), (1, "end", {"kind": "board"}, 4)])
    beats = cinema._eligible(ep)
    assert [b["ends_ok"] for b in beats] == [True, False, False, True, True, True]
    raw = [{"beats": ["b1", "b2"], "brief": "x"}, {"beats": ["b2", "b3"], "brief": "y"}]
    kept = cinema._validate(raw, beats, 5)
    assert [s["beats"] for s in kept] == [["b2", "b3"]]   # the first would hand back to the flow half built


def test_the_intro_is_three_shots_one_per_line_from_the_first_frame(tmp_path, monkeypatch):
    from longform import llm
    monkeypatch.setattr(cinema, "beat_id", lambda ci, bi, b: b["id"])
    monkeypatch.setattr(cinema, "history", lambda n=6: [])
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"shots": [
        {"title": f"View {k}", "brief": "the refinery", "move": "crane up"} for k in range(3)]})
    title = {"kind": "board", "items": [{"type": "title", "title": "T"}]}
    ep = _ep_with(tmp_path, [(0, "", {"kind": "scene"}, 1.2), (0, "Delta owns a refinery.", {"kind": "board"}, 5),
                             (0, "It made $1.4 billion.", {"kind": "board"}, 6), (0, "So how?", {"kind": "board"}, 4),
                             (0, "", title, 3), (1, "Chapter one starts.", {"kind": "board"}, 5)])
    (tmp_path / "script.json").write_text('{"title": "T"}')
    ep.has = lambda name: (tmp_path / name).exists()
    shots = cinema._intro(ep)
    assert [s["id"] for s in shots] == ["intro1", "intro2", "intro3"]
    assert [s["beats"] for s in shots] == [["b0", "b1"], ["b2"], ["b3"]]
    assert shots[0]["start"] == 0 and shots[0]["frames"] == round(1.2 * FPS) + 5 * FPS
    assert [s["say"] for s in shots] == ["Delta owns a refinery.", "It made $1.4 billion.", "So how?"]
    assert not any(b["ok"] for b in cinema._eligible(ep, intro=True) if b["chapter"] == 0)


def test_intro_groups_with_fewer_or_more_lines():
    B = lambda say, secs: ({"say": say}, {"seconds": secs})
    two = cinema._intro_groups([B("", 1), B("a", 5), B("b", 5)], 3)
    assert [len(g) for g in two] == [2, 1]
    five = cinema._intro_groups([B("a", 3), B("b", 3), B("c", 3), B("d", 3), B("e", 3)], 3)
    assert len(five) == 3 and sum(len(g) for g in five) == 5 and all(g[-1][0]["say"] for g in five)
