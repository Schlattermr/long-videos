"""The per-episode variety: delivery pace stays length-neutral, era grades and the device overlay render,
the fingerprint gate sends a repeated plan back, shots are held to the format, the audio palette is stable."""
import shutil
import subprocess

import pytest

from longform import device, fingerprint, footage, variety


def script(**kw):
    base = {"title": "T", "format": "ledger", "delivery": "urgent",
            "chapters": [{"title": "a", "words": 200}, {"title": "b", "words": 200, "pace": "brisk"},
                         {"title": "c", "words": 200, "pace": "slow", "year": 1955}]}
    base.update(kw)
    return base


def test_compensation_keeps_length():
    s = script()
    before = [c["words"] for c in s["chapters"]]
    variety.compensate(s)
    for ci, (w0, ch) in enumerate(zip(before, s["chapters"])):
        rate = variety.rate_of(s, ci)[0]
        # words / speed is what the chapter takes to say; compensating makes it equal the planned time
        assert ch["words"] / variety.speed_factor(rate) == pytest.approx(w0, rel=.02)


def test_tag_is_empty_without_delivery():
    assert variety.tag_for({"chapters": [{}]}, 0) == ""
    assert variety.tag_for(script(), 0).startswith(" r")


def test_era_for_year_and_chapter_zero_is_never_graded():
    assert variety.era_for_year(1925) == "silent" and variety.era_for_year("1955") == "film"
    assert variety.era_for_year(1985) == "vhs" and variety.era_for_year(2010) == ""
    s = script()
    s["chapters"][0]["year"] = 1920
    assert variety.eras(s) == {2: "film"}


def test_era_filter_is_timed():
    f = variety.era_filter([("film", 1, 3), ("none", 0, 1), ("vhs", 5, 5)])
    assert "between(t,1.000,3.000)" in f and f.startswith(",") and "rgbashift" not in f


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
@pytest.mark.parametrize("era", ["silent", "film", "vhs"])
def test_era_filters_run(tmp_path, era):
    out = tmp_path / "o.mp4"
    chain = "null" + variety.era_filter([(era, 0.2, 0.8)])
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:d=1:r=10", "-vf", chain,
                        "-pix_fmt", "yuv420p", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert out.stat().st_size > 0


def test_enforce_moves_a_disallowed_graphic_to_the_board():
    s = {"format": "one_object"}
    fmt = variety.FORMATS["one_object"]
    bad = next((g for g in ("chart", "map", "timeline", "versus", "flow") if g not in fmt["graphics"]), None)
    if bad is None:
        pytest.skip("format allows every graphic")
    notes = []
    out = variety.enforce({"kind": bad, "say": "x"}, s, "Some narration here.", notes)
    assert out["kind"] != bad


def test_vary_scene_is_seeded():
    shot = {"kind": "scene", "actors": [{"pose": "stand"}, {"pose": "stand"}], "camera": {}}
    a = variety.vary_scene(dict(shot, actors=[dict(x) for x in shot["actors"]]), "ep", "1.1", [])
    b = variety.vary_scene(dict(shot, actors=[dict(x) for x in shot["actors"]]), "ep", "1.1", [])
    assert a == b


def test_overused_title_words():
    titles = ["Why Starbucks Actually Won", "Actually, Nobody Knew", "How Ikea Makes It Cheap", "Zara Makes Fast Fashion"]
    assert "actually" in variety.overused_title_words(titles)


def test_audio_palette_is_stable_and_varies():
    assert variety.sfx_palette("a") == variety.sfx_palette("a")
    assert len({variety.room_tone(f"ep{i}")[0] for i in range(12)}) > 1
    assert len({variety.sfx_palette(f"ep{i}")["offset"] for i in range(12)}) > 1


def test_fingerprint_gate():
    outline = {"format": "ledger", "structure": "mystery", "delivery": "urgent", "chapters": []}
    same_format = [{"title": "Last", "format": "ledger"}]
    assert "format" in fingerprint.too_close_plan(outline, same_format)
    three = [{"title": "Last", "format": "trial", "structure": "mystery", "delivery": "urgent", "hook_type": "verdict"}]
    outline2 = {**outline, "format": "countdown", "hook_type": "verdict"}
    assert fingerprint.too_close_plan(outline2, three)
    assert not fingerprint.too_close_plan({**outline2, "structure": "ladder", "delivery": "measured"}, three)


def test_fingerprint_distance_identical_is_zero():
    fp = {"choices": {"format": "ledger", "look": "midnight"}, "openers": ["a", "b"], "camera": {"wide": 1.0},
          "kinds": {"board": .8, "scene": .2}, "items": {"photo": 1.0}, "titles": {"how": 1.0}}
    assert fingerprint.distance(fp, fp) == 0
    other = {**fp, "choices": {"format": "trial", "look": "paper"}, "openers": ["c"], "kinds": {"board": .2, "scene": .8}}
    assert fingerprint.distance(fp, other) > fingerprint.TOO_CLOSE


def test_footage_public_domain_and_fallback():
    assert footage.public_domain({"collection": ["prelinger"]})
    assert not footage.public_domain({"collection": ["movies"], "licenseurl": "https://creativecommons.org/licenses/by-nc/4.0/"})
    out = footage.as_photo({"kind": "footage", "query": "1950s supermarket", "caption": "c"})
    assert out["kind"] == "board" and out["items"][0]["type"] == "photo"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_footage_fetch_cuts_a_clip(tmp_path, monkeypatch):
    src = tmp_path / "film.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:d=30:r=15", "-pix_fmt", "yuv420p", str(src)], check=True)

    class Resp:
        def __init__(self, data=None, path=None):
            self._d, self._p = data, path
        def json(self):
            return self._d
        def raise_for_status(self):
            pass
        def iter_content(self, n):
            with open(self._p, "rb") as f:
                while chunk := f.read(n):
                    yield chunk
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    meta = {"metadata": {"collection": ["prelinger"]}, "files": [{"name": "film.mp4", "format": "MPEG4", "size": str(src.stat().st_size)}]}
    monkeypatch.setattr(footage.requests, "get", lambda url, **kw: Resp(path=src) if kw.get("stream") else Resp(data=meta))
    monkeypatch.setattr(footage, "pick_file", lambda files: files[0])   # the synthetic clip is under the 1 MB floor
    got = footage.fetch({"identifier": "x", "title": "Shopping 1957"}, tmp_path / "clip.mp4")
    assert got and (tmp_path / "clip.mp4").exists() and 4 < footage.duration(tmp_path / "clip.mp4") <= footage.CLIP_SECONDS + .5
    assert "public domain" in got["credit"]


def test_device_draw_and_spans(tmp_path):
    p = device.draw("counter", "DAY", .5, "12", "#c0392b", tmp_path / "d.png")
    assert p.exists() and p.stat().st_size > 0
    s = {"device": {"kind": "counter", "stops": [{"chapter": 1, "level": .2, "text": "1"}, {"chapter": 2, "level": .8, "text": "9"}]}}
    tl = [{"chapter": 0, "start": 0, "seconds": 5}, {"chapter": 1, "start": 5, "seconds": 10},
          {"chapter": 2, "start": 15, "seconds": 10}]
    sp = device.spans(s, tl)
    assert [(a, b) for _, a, b in sp] == [(5, 15), (15, 25)]
