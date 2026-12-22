"""Segments, archive footage and the visual check: faults found by the review of 22 December."""
import copy
import importlib
import os
import shutil
import subprocess
import tempfile

import pytest
from PIL import Image

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

from longform import episode, footage, segments, variety  # noqa: E402
from longform import visual_check as vc  # noqa: E402
from longform.episode import Episode  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def note(text):
    return {"kind": "board", "items": [{"type": "note", "text": text}, {"type": "number", "value": 3, "label": text}]}


def make_ep(name, shots, frames=60, **chapter):
    """One chapter of beats b0, b1, ... with these shots, each `frames` long."""
    ep = Episode(name)
    shutil.rmtree(ep.dir)
    ep = Episode(name)
    ep.save("script.json", {"title": "T", "look": "midnight", "cast": {}, "chapters": [
        {"title": "open", "beats": []}, {"title": "x", **chapter, "beats": [{"id": f"b{i}", "say": "one two three", "shot": s} for i, s in enumerate(shots)]}]})
    ep.save("timeline.json", [{"id": f"b{i}", "chapter": 1, "start": round(i * frames / 30, 3), "seconds": frames / 30, "frames": frames,
                               "kind": segments.seg_kind(s), "spoken": 1.0} for i, s in enumerate(shots)])
    ep.save("audio/timing.json", {})
    return ep


# ---------------------------------------------------------------- timing

def test_a_cue_lands_on_its_own_word_not_a_longer_one_before_it():
    clk = segments.Clock(0, 5, [["The", 0], ["owner", 1], ["had", 2], ["his", 3], ["own", 4]], 0)
    assert clk.word("own") == 4
    assert clk.word("ow") == 1   # nothing says it exactly: the word that starts with it


def test_rewind_and_grade_start_on_the_beats_first_frame_and_end_with_its_last():
    ep = make_ep("spans", [note("a"), note("b"), note("c")], frames=83, year=1987)
    seg = segments.plan_segments(ep)[0]
    seg["beats"][1][1]["edit"] = {"transition": "rewind"}
    start = float(segments.rewind_filter(seg).split("between(t,")[1].split(",")[0])
    assert 82 / 30 < start < 83 / 30
    (era, a, z), = segments.era_spans(ep, seg)
    assert (era, a) == ("vhs", 0.0) and 248 / 30 < z < 249 / 30


# ---------------------------------------------------------------- rendering (the raw pictures stand in for the renderers)

def fake_raw(colour, matrix, rng, pix, frames):
    def render(ep, seg, out, *a):
        raw = out.with_suffix(".raw.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=320x180:r=30,format=gbrp", "-frames:v", str(frames),
                        "-vf", f"scale=out_color_matrix={matrix}:out_range={rng},format={pix}", "-colorspace", matrix, "-color_range", rng,
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "5", str(raw)], check=True)
        return raw
    return render


@needs_ffmpeg
def test_every_kind_of_segment_comes_out_the_same_length_and_colour(monkeypatch):
    ep = make_ep("colour", [{"kind": "scene", "set": "office"}, note("a")], frames=90, year=1987)
    monkeypatch.setattr(segments, "render_scene", fake_raw("0xC82828", "bt470bg", "pc", "yuvj420p", 90))
    monkeypatch.setattr(segments, "render_board", fake_raw("0xC82828", "bt709", "tv", "yuv420p", 5))   # stops early
    monkeypatch.setattr(segments, "FADE_IN", .01)
    monkeypatch.setattr(segments, "FADE_OUT", .01)
    monkeypatch.setattr(variety, "era_filter", lambda spans: ",rgbashift=rh=0:enable='between(t,0,9)'")   # (works in RGB)
    seen = []
    for f in segments.render_all(ep):
        out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=color_space,color_range,pix_fmt,nb_read_packets",
                              "-of", "default=nw=1", str(f)], capture_output=True, text=True).stdout.split()
        px = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(f), "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709,format=rgb24",
                             "-f", "rawvideo", "-"], capture_output=True).stdout[300000:300003]
        seen.append(sorted(out))
        assert all(abs(a - b) <= 6 for a, b in zip(px, (200, 40, 40))), tuple(px)
    assert seen[0] == seen[1] == sorted(["pix_fmt=yuv420p", "color_range=tv", "color_space=bt709", "nb_read_packets=90"])


@needs_ffmpeg
def test_new_years_eve_does_not_make_a_segment_stale(monkeypatch):
    import datetime
    ep = make_ep("newyear", [note("a")], frames=60)
    sc = ep.load("script.json")
    sc["chapters"][1]["beats"][0].update(say="back in 1987", edit={"transition": "rewind"})
    ep.save("script.json", sc)
    calls = []
    raw = fake_raw("gray", "bt709", "tv", "yuv420p", 60)
    monkeypatch.setattr(segments, "render_board", lambda *a: calls.append(1) or raw(*a))
    segments.render_all(ep)

    class Next(datetime.date):
        @classmethod
        def today(cls):
            return cls(2031, 1, 1)
    monkeypatch.setattr(datetime, "date", Next)
    segments.render_all(ep)
    assert len(calls) == 1


def test_a_segment_under_3d_shots_counts_for_nothing_when_the_work_is_split():
    scene = lambda s: {"kind": "scene", "set": s}   # noqa: E731
    ep = make_ep("split", [scene("office"), note("a"), scene("bank"), note("b"), scene("street"), note("c")], frames=300)
    assert segments.shards(ep, 2) in ([[0, 1], [2, 3, 4, 5]], [[0, 1, 2, 3], [4, 5]])
    ep.save("cinema/plan.json", {"shots": [{"id": "s1", "beats": ["b0", "b1", "b2", "b3"], "start": 0, "frames": 1200}]})
    assert len(segments.shards(ep, 2)) == 2
    ep.save("cinema/plan.json", {"shots": [{"id": "s1", "beats": ["b0"], "start": 0, "frames": 300}]})
    assert segments.shards(ep, 2) == [[0, 1, 2, 3], [4, 5]]


def test_blank_settings_count_as_unset(monkeypatch):
    monkeypatch.setenv("REMOTION_CONCURRENCY", "")
    monkeypatch.setenv("VISUAL_REPAIR_MINUTES", "")
    try:
        assert importlib.reload(segments).REMOTION_CONCURRENCY == "2"
        assert importlib.reload(vc).REPAIR_MINUTES == 45
    finally:
        monkeypatch.undo()
        importlib.reload(segments)
        importlib.reload(vc)


# ---------------------------------------------------------------- episode

def test_two_beats_with_one_id_are_told_apart_and_a_chapter_without_beats_is_fine():
    sc = {"chapters": [{"beats": [{"id": "x", "say": "a"}, {"id": "x", "say": "b"}]}, {"title": "empty"}]}
    assert episode.ensure_ids(sc)
    a, b = (x["id"] for x in sc["chapters"][0]["beats"])
    assert a == "x" and b != "x"
    assert not episode.ensure_ids(copy.deepcopy(sc))


def test_numbers_with_commas_and_bare_decimals():
    assert [episode.num(x) for x in ("1,200 words", ".5", "about 300", "-2.5", "10, 20", None)] == [1200, .5, 300, -2.5, 10, 0]


# ---------------------------------------------------------------- footage

def test_a_non_free_film_in_a_free_collection_is_not_used():
    assert not footage.public_domain({"collection": ["nasa"], "licenseurl": "http://creativecommons.org/licenses/by-nc-nd/3.0/"})
    assert footage.public_domain({"collection": ["prelinger"]})
    assert footage.public_domain({"licenseurl": "http://creativecommons.org/publicdomain/zero/1.0/"})


def test_the_sharp_copy_of_a_film_is_taken_not_the_240_line_one():
    f = lambda name, size, h: {"name": name, "size": str(size), "height": h}   # noqa: E731
    small, good, big = f("a_512kb.mp4", 60_000_000, "240"), f("a.mp4", 90_000_000, "480"), f("a_hd.mp4", 110_000_000, "1080")
    assert footage.pick_file([small, big, good]) == good
    assert footage.pick_file([small, {"name": "b.mp4", "size": "?"}]) == small
    assert footage.pick_file([f("a.mp4", 500_000_000, "480")]) is None


@needs_ffmpeg
def test_films_are_cut_in_their_true_shape_and_unusable_ones_refused(tmp_path, monkeypatch):
    def film(name, size, secs, sar="1"):
        p = tmp_path / name
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:d={secs}:r=24", "-vf", f"setsar={sar}",
                        "-pix_fmt", "yuv420p", str(p)], check=True)
        return p

    def fetch(src, need=4.0):
        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def raise_for_status(self): pass
            def iter_content(self, n): yield src.read_bytes()
            def json(self): return {"metadata": {"collection": "prelinger"}, "files": [{"name": "x.mp4"}]}
        monkeypatch.setattr(footage.requests, "get", lambda *a, **k: R())
        monkeypatch.setattr(footage, "pick_file", lambda files: files[0])
        return footage.fetch({"identifier": "x"}, tmp_path / "clip.mp4", need)
    assert fetch(film("wide.mp4", "720x480", 6, "8/9"))   # a 4:3 film on 720x480
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,sample_aspect_ratio", "-of", "csv=p=0",
                          str(tmp_path / "clip.mp4")], capture_output=True, text=True).stdout.strip()
    assert out == "960,720,1:1"
    assert fetch(film("tall.mp4", "360x640", 6)) is None
    assert fetch(tmp_path / "wide.mp4", need=8) is None   # it would start over under the line
    assert not list(tmp_path.glob("*.src.mp4"))


def test_one_film_that_cannot_be_downloaded_does_not_end_the_search(monkeypatch):
    ep = make_ep("search", [{"kind": "footage", "query": "ship"}])
    monkeypatch.setattr(footage, "search", lambda q: [{"identifier": "gone"}, {"identifier": "good"}])

    def fetch(item, dest, need):
        if item["identifier"] == "gone":
            raise OSError("403")
        dest.write_bytes(b"x")
        return {"credit": "Good", "landing": "https://archive.org/details/good", "seconds": 9}
    monkeypatch.setattr(footage, "fetch", fetch)
    monkeypatch.setattr(footage, "fits", lambda *a: True)
    assert footage.gather(ep)["b0"]["credit"] == "Good"


# ---------------------------------------------------------------- the visual check and its repairs

def problem(bid, severity="serious", what="broken"):
    return {"id": bid, "time": 1.0, "at": "0:01", "severity": severity, "what": what, "say": "", "file": str(PIC), "kind": "other", "scene": "board"}


PIC = tempfile.mkdtemp() + "/f.jpg"
Image.new("RGB", (64, 36), "gray").save(PIC)


@pytest.fixture
def bench(monkeypatch):
    """Repairs with the renderer, the frames and Claude played by the test."""
    monkeypatch.delenv("VISUAL_REPAIR", raising=False)
    monkeypatch.setattr(vc, "_ask_fix", lambda beat, *a: note("a rewrite"))
    monkeypatch.setattr(vc, "frames", lambda ep, only=None, **k: [{"id": b, "file": PIC} for b in sorted(only)])
    monkeypatch.setattr(vc, "scan", lambda *a, **k: [])
    monkeypatch.setattr(vc, "_rerender", lambda ep, group: None)

    def look(found):   # found(script) -> problems
        def _look(frs, seen):
            seen |= {f["id"] for f in frs}
            return found()
        monkeypatch.setattr(vc, "_look", _look)
    return look


def shot_of(ep, i):
    return ep.load("script.json")["chapters"][1]["beats"][i]["shot"]


def test_a_repair_is_kept_when_it_looks_better(bench):
    ep = make_ep("better", [note("a"), note("b")])
    bench(lambda: [])
    r = vc.repair(ep, {"checked": 2, "problems": [problem("b0")]})
    assert r["repairs"][0]["rank"] == 0 and not r["problems"] and "rewrite" in str(shot_of(ep, 0))


def test_a_repair_nobody_could_look_at_is_taken_back(bench, monkeypatch):
    ep = make_ep("unseen", [note("a"), note("b")])
    monkeypatch.setattr(vc, "_judge", lambda batch: 1 / 0)   # Claude gives no answer
    r = vc.repair(ep, {"checked": 2, "problems": [problem("b0")]})
    assert r["repairs"][0]["rank"] == 2 and r["problems"] and shot_of(ep, 0) == note("a")


def test_a_repair_the_renderer_cannot_draw_is_taken_back(bench, monkeypatch):
    ep = make_ep("undrawn", [note("a"), note("b")])

    def rerender(ep, group):
        if "rewrite" in str(shot_of(ep, 0)):
            raise RuntimeError("hyperframes failed")
    monkeypatch.setattr(vc, "_rerender", rerender)
    monkeypatch.setattr(vc.shots, "fallback", lambda *a: note("a rewrite of last resort"))
    bench(lambda: [])
    r = vc.repair(ep, {"checked": 2, "problems": [problem("b0")]})
    assert shot_of(ep, 0) == note("a") and [p["severity"] for p in r["problems"]] == ["serious"]


def test_a_plain_version_that_breaks_its_neighbour_is_not_kept(bench, monkeypatch):
    ep = make_ep("neighbour", [note("a"), note("b")])
    monkeypatch.setattr(vc, "_ask_fix", lambda *a: None)
    bench(lambda: [problem("b1")])
    r = vc.repair(ep, {"checked": 2, "problems": [problem("b0")]})
    assert shot_of(ep, 0) == note("a")
    assert [p["id"] for p in r["problems"]] == ["b0"]   # still in the report, so the post is still held


def test_taking_a_repair_back_restores_the_beat_exactly(bench):
    # a photo that was never found and a second one with the same search: a rewrite of them would come back changed
    shot = {"kind": "board", "items": [{"type": "photo", "query": "q"}, {"type": "photo", "query": "none"}, {"type": "photo", "query": "q"},
                                       {"type": "number", "value": 3, "label": "x"}]}
    ep = make_ep("exact", [shot, note("b")])
    media = {"b0:0": {"file": "1.jpg"}, "b0:1": None, "b0:2": {"file": "2.jpg"}}
    ep.save("media/index.json", media)
    bench(lambda: [problem("b0")])
    vc.repair(ep, {"checked": 2, "problems": [problem("b0", "minor")]})
    assert shot_of(ep, 0) == shot and ep.load("media/index.json") == media


def test_an_archive_clip_is_never_turned_into_a_board(bench):
    clip = {"kind": "footage", "query": "ship", "clip": "media/a.mp4"}
    ep = make_ep("clip", [note("a"), clip, note("b")])
    bench(lambda: [])
    r = vc.repair(ep, {"checked": 3, "problems": [problem("b1")]})
    assert shot_of(ep, 1) == clip and [s["kind"] for s in segments.plan_segments(ep)] == ["board", "footage", "board"]
    assert r["problems"]


def test_an_answer_without_a_verdict_is_not_a_clean_one(monkeypatch):
    fr = {"id": "b0", "file": PIC, "time": 1.0, "say": "", "meant": ""}
    monkeypatch.setattr(vc.llm, "ask_json", lambda *a, **k: {"error": "?"})
    seen = set()
    assert vc._look([fr], seen) == [] and not seen
    monkeypatch.setattr(vc.llm, "ask_json", lambda *a, **k: [{"frame": 1, "severity": "serious", "what": "x"}, "junk"])
    assert len(vc._look([fr], seen)) == 1 and seen == {"b0"}


def test_beats_whose_3d_shot_never_came_are_looked_at_on_the_finishing_machine(monkeypatch):
    ep = make_ep("late", [note("a"), {"kind": "scene", "set": "office"}, note("b")])
    ep.save("cinema/plan.json", {"shots": [{"id": "s1", "beats": ["b2"], "start": 4.0, "frames": 60}]})
    ep.save("repairs/shard-0.json", {"shard": 0, "shots": {}, "report": {"checked": 2, "problems": []}})
    rendered = []
    monkeypatch.setattr(segments, "render_all", lambda ep, only=None: rendered.append(only))
    monkeypatch.setattr(vc, "HISTORY", ep.dir / "history.json")
    monkeypatch.setattr(vc.llm, "available", lambda: True)
    monkeypatch.setattr(vc, "scan", lambda *a, **k: [])
    monkeypatch.setattr(vc, "frames", lambda ep, only=None, **k: [{"id": b, "file": PIC} for b in only])
    monkeypatch.setattr(vc, "_judge", lambda batch: [problem(f["id"]) for f in batch])
    monkeypatch.setenv("VISUAL_REPAIR", "0")
    r = vc.merge(ep)
    assert rendered == [{2}] and r["checked"] == 3 and [p["id"] for p in r["problems"]] == ["b2"] and vc.serious(ep) == 1


def test_a_check_that_could_not_run_says_so():
    ep = make_ep("norun", [note("a")])
    assert vc.summary(ep) == ""
    ep.save("final/visual-check.json", {"checked": 0, "problems": []})
    assert "could not run" in vc.summary(ep)
    ep.save("final/visual-check.json", {"checked": 5, "unseen": 2, "problems": []})
    assert "2 frame(s) could not be looked at" in vc.summary(ep)
