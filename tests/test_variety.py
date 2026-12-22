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


def test_compensation_keeps_length(monkeypatch):
    from longform import config
    monkeypatch.setattr(config, "TTS_PROVIDER", "edge")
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
    if "chart" in fmt["graphics"]:
        pytest.skip("format allows charts")
    notes = []
    chart = {"kind": "chart", "title": "Fuel", "points": [{"label": "2012", "value": 3}, {"label": "2013", "value": 4}]}
    out = variety.enforce(chart, s, "Some narration here.", notes)
    assert out["kind"] == "board" and out["items"][0]["type"] == "chart" and len(out["items"][0]["points"]) == 2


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


def test_compensation_leaves_elevenlabs_alone(monkeypatch):
    from longform import config
    monkeypatch.setattr(config, "TTS_PROVIDER", "elevenlabs")
    s = script()
    variety.compensate(s)
    assert [c["words"] for c in s["chapters"]] == [200, 200, 200]


def test_device_only_where_the_corner_is_empty():
    # a card from 10 to 14 s, quiet corner 0-8 and 9-30 s: the device fades in/out around both, never over them
    parts = device._shown(5, 30, [(10, 14)], [(0, 8), (9, 30)])
    for a, b in parts:
        assert b - a >= 2.5
        assert not (a < 14 + device.FADE and b > 10 - device.FADE)   # clear of the card, fades included
        assert a >= 5 and b <= 30 - device.FADE
        assert not (a < 8 and b > 8 - device.FADE)                   # gone before the corner gets busy
    assert parts and parts[0][0] == 5


def test_quiet_corner_detects_text(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    v = tmp_path / "v.mp4"
    # plain grey for 2 s, then a white box with black text in the top-left corner
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=1920x1080:d=4:r=30", "-vf",
                    "drawbox=x=80:y=80:w=300:h=150:c=white:t=fill:enable='gte(t,2)',"
                    "drawtext=text=HELLO:x=100:y=120:fontsize=60:fontcolor=black:enable='gte(t,2)'",
                    "-pix_fmt", "yuv420p", str(v)], check=True)
    q = device.quiet_spans(v, 48, 48, 440, 250)
    assert q and q[0][0] == 0 and 1.5 <= q[0][1] < 2.0 and len(q) == 1


def test_recent_picks_are_replaced(monkeypatch):
    from longform import write
    monkeypatch.setattr(variety, "recent_values", lambda key, n, slug="": ["ledger"] if key == "format" else [])
    out = {"format": "ledger", "chapters": [{}]}
    write.choose_variety(out, "x")
    assert out["format"] in variety.FORMATS and out["format"] != "ledger"


def test_vary_scene_keeps_walkers_and_calm_poses():
    shot = {"kind": "scene", "cast": [{"who": "a", "pose": "walk"}, {"who": "b"}]}
    out = variety.vary_scene(shot, "slug", "b1", [])
    assert out["cast"][0]["pose"] == "walk"
    assert out["cast"][1]["pose"] in variety.POSES_MORE
    assert not {"shocked", "head_in_hands", "arms_up", "shrug", "hands_hips"} & set(variety.POSES_MORE)


def test_format_never_loses_content():
    s = {"format": "case_file", "chapters": [{}]}   # case_file has no number items and no flow/stack graphics
    notes = []
    shot = {"kind": "board", "items": [{"type": "number", "value": 4.56, "prefix": "$", "decimals": 2, "label": "a gallon"},
                                       {"type": "list", "title": "x", "items": ["a", "b"]}]}
    out = variety.enforce(shot, s, "", notes)
    assert out["items"][0] == {"type": "note", "text": "$4.56: a gallon"}
    assert out["items"][1]["type"] == "list"   # rows would be lost in a note: kept
    flow = {"kind": "flow", "title": "How", "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "links": []}
    if "flow" not in variety.FORMATS["case_file"]["graphics"]:
        assert variety.enforce(flow, s, "", []) is flow
    long_chart = {"kind": "chart", "title": "t", "points": [{"label": str(y), "value": y} for y in range(10)]}
    noted = {"kind": "chart", "title": "t", "points": [{"label": "a", "value": 1}, {"label": "b", "value": 2}], "notes": [{"point": 1, "text": "x"}]}
    if "chart" not in variety.FORMATS["case_file"]["graphics"]:
        assert variety.enforce(long_chart, s, "", []) is long_chart
        assert variety.enforce(noted, s, "", []) is noted


def test_badge_text_is_never_cut_mid_word():
    from longform.write import _badge_text
    assert _badge_text("$12.75 billion dollars", 14) == "$12.75B dollars"[:14].rsplit(" ", 1)[0] or len(_badge_text("$12.75 billion dollars", 14)) <= 14
    for t in ("REFINERY LOSSES SO FAR AND MORE", "a very long label of words here"):
        out = _badge_text(t, 22)
        assert len(out) <= 22 and t.startswith(out)


def test_media_beats_keep_what_is_on_screen():
    from types import SimpleNamespace
    from longform import segments as sg
    clk = SimpleNamespace(start=10.0, end=18.0, word=lambda w: None)
    late = lambda t, need: t
    prev = {"kind": "thread", "contact": "Ed", "messages": [{"from": "CFO", "me": False, "text": "one", "at": 5.0}]}
    b = {"kind": "thread"}
    sg._thread_data(None, "x", {"contact": "Ed", "messages": [{"from": "Ed", "me": True, "text": "two", "_at": 11}]}, b, clk, late, prev, {})
    assert [m["text"] for m in b["messages"]] == ["one", "two"] and b["messages"][0]["at"] < 10 and b["cut"]
    other = {"kind": "thread"}   # someone else's phone: a new screen
    sg._thread_data(None, "x", {"contact": "Ann", "messages": [{"text": "hi"}]}, other, clk, late, prev, {})
    assert [m["text"] for m in other["messages"]] == ["hi"] and not other.get("cut")
    pb = {"kind": "broadcast", "channel": "NEWS", "headline": "H", "ticker": ["t"], "anchor": "", "lines": [{"text": "a", "at": 3}]}
    nb = {"kind": "broadcast"}
    sg._broadcast_data(None, "x", {"lines": [{"text": "b"}]}, nb, clk, late, pb, {})
    assert [x["text"] for x in nb["lines"]] == ["a", "b"] and nb["headline"] == "H" and nb["ticker"] == ["t"]
    pc = {"kind": "comic", "panels": [{"caption": "1", "balloon": "", "icon": "", "at": 2}] * 1}
    nc = {"kind": "comic"}
    sg._comic_data(None, "x", {"panels": [{"caption": "2"}]}, nc, clk, late, pc, {})
    assert [p["caption"] for p in nc["panels"]] == ["1", "2"]


def test_a_redo_still_avoids_the_last_two_other_episodes(monkeypatch):
    hist = [{"slug": "a", "format": "ledger"}, {"slug": "b", "format": "trial", "media": ["comic"]},
            {"slug": "c", "format": "countdown", "media": ["thread"]}]
    monkeypatch.setattr(variety, "history", lambda: hist)
    assert variety.recent_values("format", 2, "c") == ["ledger", "trial"]   # redoing c: a and b, not just b
    assert "comic" not in variety.allowed_media("c") and "thread" in variety.allowed_media("c")   # b's, not its own


def test_device_stop_for_a_missing_chapter_never_overlaps():
    s = {"device": {"kind": "counter", "stops": [{"chapter": 1, "text": "1"}, {"chapter": 2, "text": "2"},
                                                 {"chapter": 3, "text": "3"}]}}
    tl = [{"chapter": 1, "start": 0, "seconds": 10}, {"chapter": 3, "start": 10, "seconds": 10}]   # chapter 2 has no beats
    assert [(st["text"], a, b) for st, a, b in device.spans(s, tl)] == [("1", 0, 10), ("3", 10, 20)]


def test_desktop_screen_holds_four_windows_then_starts_clean():
    from types import SimpleNamespace
    from longform import segments as sg
    clk, late = SimpleNamespace(start=10.0, end=20.0, word=lambda w: None), (lambda t, need: t)
    win = lambda n: {"title": f"W{n}", "lines": ["x"]}
    prev = {"kind": "desktop", "windows": [dict(win(k), button="", at=1) for k in range(3)]}
    b = {}
    sg._desktop_data(None, "x", {"windows": [win(3)]}, b, clk, late, prev, {})
    assert len(b["windows"]) == 4 and b["cut"]
    nb = {}
    sg._desktop_data(None, "x", {"windows": [win(4)]}, nb, clk, late, b, {})
    assert [w["title"] for w in nb["windows"]] == ["W4"] and not nb.get("cut")


def test_a_medium_is_one_or_two_beats_never_a_chapter():
    from longform import variety
    bc = lambda h: {"kind": "broadcast", "headline": h, "lines": [{"text": h}]}
    beats = [{"say": "a", "shot": {"kind": "board", "items": []}}, {"say": "b", "shot": bc("One")}, {"say": "c", "shot": bc("Two")},
             {"say": "d", "shot": bc("Three")}, {"say": "e", "shot": {"kind": "board", "items": []}}, {"say": "f", "shot": bc("Four")}]
    changed = variety.cap_media(beats)
    assert [b["shot"]["kind"] for b in beats] == ["board", "broadcast", "broadcast", "board", "board", "board"]
    assert [bi for bi, _ in changed] == [3, 5]
    assert beats[3]["shot"]["items"][0]["text"] == "Three"   # the moment's words stay on screen as a note


def test_the_receipt_is_not_printed_again_on_the_next_line():
    from types import SimpleNamespace
    from longform import segments
    shot = {"kind": "split", "heading": "$100", "items": [{"text": "Fares", "amount": "$65", "_at": 0}, {"text": "Spent", "amount": "$35", "_at": 0}],
            "total": {"label": "TOTAL", "amount": "$100", "_at": 0}, "split": {"title": "Where", "parts": [{"label": "Fare", "value": 65, "_at": 0}]}}
    late = lambda at, need: at
    first = {}
    segments._split_data(None, "a", shot, first, SimpleNamespace(start=0.0, end=10.0, word=lambda w: None), late, None, None)
    second = {}
    segments._split_data(None, "b", shot, second, SimpleNamespace(start=10.0, end=20.0, word=lambda w: None), late, dict(first, kind="split"), None)
    assert second.get("cut") and all(x["at"] < 10 for x in second["items"])
    assert second["total"]["at"] < 10 and second["split"]["at"] < 10 and second["split"]["parts"][0]["at"] < 10


def test_choose_variety_takes_a_list_or_object_where_a_word_belongs():
    from longform import write
    out = {"format": ["ledger"], "delivery": {"x": 1}, "device": {"kind": ["meter"], "stops": []},
           "chapters": [{}, {"medium": ["broadcast"], "pace": ["slow"]}, {"medium": "thread"}]}
    write.choose_variety(out, "x")   # raised TypeError: unhashable type
    assert out["format"] in variety.FORMATS and out["delivery"] in variety.DELIVERY
    assert "device" not in out and "medium" not in out["chapters"][1] and "pace" not in out["chapters"][1]


def test_a_redo_replaces_its_episode_in_the_history(tmp_path, monkeypatch):
    import json as js
    from longform import __main__ as m, episode
    monkeypatch.setattr(m, "STATE", tmp_path)
    monkeypatch.setattr(episode, "EPISODES", tmp_path / "eps")
    monkeypatch.setattr(m.looks, "look_for", lambda slug, sc: {"name": "paper"})
    monkeypatch.setattr(m.fingerprint, "of", lambda sc: {"choices": {}})
    monkeypatch.setattr(m.cinema, "remember", lambda ep: None)
    old = [{"slug": "a", "title": "Delta"}, {"slug": "b", "title": "Delta"}, {"slug": "c", "title": "Carnival"}]
    (tmp_path / "episodes.json").write_text(js.dumps(old))
    ep = episode.Episode("d")
    ep.save("script.json", {"chapters": []})
    ep.save("timeline.json", [])
    m.record(ep, {"title": "Carnival", "seconds": 1})
    assert [e["slug"] for e in js.loads((tmp_path / "episodes.json").read_text())] == ["b", "d"]


def test_a_badge_waits_for_its_figure_to_be_said():
    from longform import device
    tl = [{"id": "a", "start": 10, "seconds": 5}, {"id": "b", "start": 15, "seconds": 6}]
    beats = {"a": {"say": "Debt kept piling up."}, "b": {"say": "By 2020 it owed $27 billion."}}
    timing = {"b": {"words": [["By", 0], ["2020", .3], ["it", .8], ["owed", 1.0], ["$27", 1.4], ["billion", 1.8]]}}
    assert device.reveal("$27.0B '20", 10, 21, tl, beats, timing) == 16.4   # when "$27" is said, not the chapter start
    assert 10 < device.reveal("$99B", 10, 21, tl, beats, timing) < 21        # never said: late in the chapter
    beats["b"]["say"] = "In 2020 it owed $20 billion."
    timing["b"]["words"] = [["In", 0], ["2020", .3], ["it", .8], ["owed", 1.0], ["$20", 1.4], ["billion", 1.8]]
    assert device.reveal("$20B", 10, 21, tl, beats, timing) == 16.4         # the figure, not the year before it
    # spelled out, as the narration writes figures for the voice
    beats["b"]["say"] = "Add up the debt and the pile came to about twenty seven billion."
    timing["b"]["words"] = [[w, .2 * k] for k, w in enumerate(beats["b"]["say"].split())]
    assert abs(device.reveal("$27.0B '20", 10, 21, tl, beats, timing) - (15 + .2 * 10)) < 1e-9
    assert device._spoken("thirty four and a half billion".split())[0][0] == 34.5e9
    assert device.reveal("$27.0B", 21, 30, tl, beats, timing) == 21   # said a chapter before: up from the start
    beats["a"]["say"] = "Sales hit twenty seven billion."   # the same figure, but not the debt
    assert device.reveal("$27.0B", 10, 21, tl, beats, timing, "DEBT") == 15 + .2 * 10
