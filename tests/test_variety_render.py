"""The device overlay and the archival-footage segment, on a tiny synthetic episode (ffmpeg only)."""
import os
import shutil
import subprocess
import tempfile

import pytest

os.environ.setdefault("EPISODES_DIR", tempfile.mkdtemp(prefix="eps-"))

from longform import device, segments  # noqa: E402
from longform.episode import Episode  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def make(ep, name, src, extra=()):
    out = ep.path(name)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *src, *extra, str(out)], check=True)
    return out


def probe(path, entry="format=duration"):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", entry, "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return r.stdout.strip()


def test_device_overlay_renders_over_the_video():
    ep = Episode("device-test")
    script = {"title": "T", "look": "midnight", "device": {"kind": "counter", "label": "DAY", "stops": [
        {"chapter": 1, "level": .2, "text": "1"}, {"chapter": 2, "level": .8, "text": "9"}]},
        "chapters": [{"title": "x", "beats": [{"id": "0.0", "say": "a", "shot": {}}]},
                     {"title": "y", "beats": [{"id": "1.0", "say": "b", "shot": {}}]},
                     {"title": "z", "beats": [{"id": "2.0", "say": "c", "shot": {}}]}]}
    ep.save("script.json", script)
    ep.save("timeline.json", [{"id": "0.0", "chapter": 0, "start": 0, "seconds": 2},
                              {"id": "1.0", "chapter": 1, "start": 2, "seconds": 6},
                              {"id": "2.0", "chapter": 2, "start": 8, "seconds": 6}])
    video = make(ep, "v.mp4", ["-f", "lavfi", "-i", "color=c=gray:s=1920x1080:d=14:r=24"], ["-pix_fmt", "yuv420p"])
    audio = make(ep, "a.wav", ["-f", "lavfi", "-i", "sine=f=220:d=14"])
    final = ep.path("final.mp4")
    from longform import segments
    assert device.apply(ep, video, audio, final, segments.ENC)   # the real encoder settings, -an included
    assert abs(float(probe(final)) - 14) < .3
    assert subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type",
                           "-of", "csv=p=0", str(final)], capture_output=True, text=True).stdout.strip() == "audio"
    # it is on screen in its corner mid-chapter (the plain grey corner is empty, so it may sit there)
    where = device.corner(ep.slug)
    x = 1920 - device.SIZE[0] - device.MARGIN if where.endswith("right") else device.MARGIN
    y = device.MARGIN if where.startswith("top") else 1080 - device.SIZE[1] - device.MARGIN
    assert not device.quiet_spans(final, x, y, *device.SIZE, step=1) or \
        all(not (a <= 5 <= b) for a, b in device.quiet_spans(final, x, y, *device.SIZE, step=1))
    # without a device the overlay steps aside
    script.pop("device")
    ep.save("script.json", script)
    assert device.apply(ep, video, audio, ep.path("none.mp4"), []) is False


def test_footage_segment_is_cut_to_its_beat_length():
    ep = Episode("footage-test")
    clip = make(ep, "media/clip.mp4", ["-f", "lavfi", "-i", "testsrc=s=640x360:d=3:r=30"], ["-pix_fmt", "yuv420p"])
    ep.save("script.json", {"title": "T", "look": "midnight", "chapters": [{"title": "x", "beats": []}]})
    seg = {"beats": [("1.0", {"shot": {"kind": "footage", "clip": "media/clip.mp4", "caption": "A supermarket, 1957"}},
                      {"frames": 60, "start": 0, "seconds": 2})], "frames": 60}
    out = segments.render_footage(ep, seg, ep.path("segments", "00-footage.mp4"))
    assert out.exists()
    assert 1.8 < float(probe(out)) < 2.3
    assert probe(out, "stream=width,height").replace("\n", ",") in ("1920,1080", "1920,1080,")


def test_a_file_without_sound_is_never_passed_as_finished():
    from longform import render
    ep = Episode("sound-test")
    silent = make(ep, "silent.mp4", ["-f", "lavfi", "-i", "color=c=gray:s=320x240:d=3:r=24"], ["-pix_fmt", "yuv420p"])
    assert not render._sound_ok(silent)
    voiced = make(ep, "voiced.mp4", ["-f", "lavfi", "-i", "color=c=gray:s=320x240:d=3:r=24", "-f", "lavfi", "-i",
                                     "sine=d=3"], ["-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"])
    assert render._sound_ok(voiced)


def test_the_picture_is_made_before_the_mix(monkeypatch):
    """A 3D shot that won't splice is dropped while the picture is made; the mix after it then keeps that beat's
    own sound effects (the mix used to run first and played the dropped shot's cues over the board)."""
    from longform import render
    order = []
    class Ep:
        def load(self, name): return [{"seconds": 1.0}]
    monkeypatch.setattr(render, "narration", lambda ep, tl: "v.wav")
    monkeypatch.setattr(render, "check_narration", lambda *a: None)
    monkeypatch.setattr(render, "_picture", lambda ep: order.append("picture") or ["p.mp4"])
    monkeypatch.setattr(render, "mix", lambda ep, v, t: order.append("mix") or ("a.wav", ""))
    monkeypatch.setattr(render, "_join", lambda ep, a, parts: order.append(("join", parts)) or "f.mp4")
    monkeypatch.setattr(render, "captions", lambda *a: None)
    render.assemble(Ep())
    assert order == ["picture", "mix", ("join", ["p.mp4"])]


def test_a_reuse_keeps_the_saved_thumbnails_and_a_new_title_makes_new_ones(tmp_path, monkeypatch):
    from longform import episode, package
    monkeypatch.setattr(episode, "EPISODES", tmp_path)
    ep = episode.Episode("t")
    ep.save("script.json", {"title": "One", "thumbnail": {"text": "X"}})
    monkeypatch.setattr(package, "_background", lambda *a: None)
    monkeypatch.setattr(package, "compose", lambda *a: __import__("PIL.Image").Image.new("RGB", (8, 8)))
    monkeypatch.setattr(package, "_rank", lambda ep, sc, files: files)
    first = package.thumbnail(ep, {})
    assert first and ep.has("final/thumbs.json")
    monkeypatch.setattr(package, "_rank", lambda *a: (_ for _ in ()).throw(AssertionError("made again")))
    assert package.thumbnail(ep, {}) == first   # same script: the saved ones, nothing made or ranked
    ep.save("script.json", {"title": "Two", "thumbnail": {"text": "X"}})
    with pytest.raises(AssertionError):
        package.thumbnail(ep, {})               # a new title: made again


def test_a_receipt_with_a_reworded_heading_keeps_printing_where_it_was():
    from longform import segments
    prev = {"heading": "$100 of Carnival sales, 2025", "items": [{"text": "Fares", "amount": "$65", "at": 1.0}]}
    b = {"heading": "$100 of Carnival sales", "items": [{"text": "Spent on board", "amount": "$35", "at": 12.0}]}
    assert segments.same_receipt(prev, b)
    assert not segments.same_receipt(prev, {"heading": "What a $10 drink costs", "items": []})
