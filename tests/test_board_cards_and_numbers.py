"""Numbers written out on cards, the cards that stand in for photos, and the board's marks."""
import json
import re
import shutil
import subprocess

import pytest

from longform import cinema, device, segments
from longform.config import ROOT, SCENES
from longform.device import _spoken, figures
from longform.episode import Episode
from test_review_board_layout import has_browser


@pytest.mark.parametrize("said, shown", [
    ("It was nineteen ninety-nine.", "It was 1999."),
    ("In nineteen oh five it opened.", "In 1905 it opened."),
    ("In two thousand and eight it fell.", "In 2008 it fell."),
    ("In eighteen ninety two he was born.", "In 1892 he was born."),
    ("In twenty twenty two hundred stores closed.", "In 2020 200 stores closed."),
    ("It cost forty-one point three billion dollars.", "It cost $41.3 billion."),
    ("one million and a half dollars", "$1.5 million"),
    ("nine hundred ninety nine point nine six million dollars", "$999.96 million"),
    ("one hundred twenty eight point seven five million", "128.75 million"),
    ("between two hundred and three hundred dollars", "between 200 and $300"),
    ("between one hundred and fifty and two hundred million dollars", "between 150 and $200 million"),
    ("two hundred and one of them left", "200 and one of them left"),
    ("Two to three hundred dollars.", "Two to three hundred dollars."),
    ("Seven thirty in the morning.", "Seven thirty in the morning."),
    ("A Boeing seven thirty seven.", "A Boeing seven thirty seven."),
    ("The two hundred and first store.", "The two hundred and first store."),
    ("One hundred twentieth.", "One hundred twentieth."),
    ("He said “eighty dollars” and left", "He said “$80” and left"),
    ("fifteen companies in thirty cities", "15 companies in 30 cities"),
    ("The nineteen eighties.", "The nineteen eighties."),
    ("Six hundred and forty million dollars.", "$640 million."),
])
def test_a_card_never_shows_another_number_than_the_voice(said, shown):
    assert figures(said) == shown


def test_the_badge_hears_a_figure_after_a_pause_and_with_a_hyphen():
    said = "In twenty twenty, five hundred million dollars. In twenty fifteen it was forty-one point three billion."
    values = [v for v, _ in _spoken(said.split())]
    assert 5e8 in values and 41.3e9 in values and 35 not in values


def test_a_cards_small_line_is_the_sentence_about_its_headline():
    say = "Now for the odd part. Alpha and Beta, its two bakeries, briefly opened again that spring. So the ovens were never all cold."
    assert segments._sentence_with(say, "Alpha and Beta briefly open again").startswith("Alpha and Beta, its two bakeries")
    line = "So how much does a corner bakery really earn in a day, and who gets to keep it?"
    assert segments._sentence_with(line, "Who keeps it?") == line


def test_a_cards_icon_fits_its_words():
    icon = segments._panel_icon
    assert icon("Sales growth plunges after the year of crashes") == "chart_down"
    assert icon("Growth by the year") == "chart"
    assert icon("Dollar Corner CEO, 2015") == "person"
    assert icon("Jet fuel by summer: the fuel bill") == "oil"
    drawn = re.findall(r"^  (\w+): '", (SCENES / "board.html").read_text(), re.M)
    assert {*segments.PANEL_ICONS, "chart_down"} <= set(drawn)


def test_a_missing_portrait_names_the_person_only_when_the_line_does():
    it = {"query": "Ann Marlow", "caption": "Acme Foods CEO, 2015"}
    assert segments._no_photo_note(it, "The boss of Acme, Ann Marlow, was blunt.") == "Ann Marlow, Acme Foods CEO, 2015"
    assert segments._no_photo_note(it, "The man who lost ended up in charge.") == "Acme Foods CEO, 2015"


def _episode(tmp_path, monkeypatch, beats):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("x")
    ep.save("script.json", {"title": "T", "look": "midnight", "chapters": [{"title": "", "beats": []}, {"title": "A", "beats": beats}],
                            "device": {"kind": "counter", "label": "DEBT", "stops": [{"chapter": 1, "level": .5, "text": "$5B"}]}})
    ep.save("timeline.json", [{"id": b["id"], "chapter": 1, "start": 20.0 * k, "seconds": 20.0, "frames": 600} for k, b in enumerate(beats)])
    ep.save("audio/timing.json", {})
    return ep


def test_a_missing_first_photo_leaves_no_bare_board(tmp_path, monkeypatch):
    shot = {"kind": "board", "items": [{"type": "photo", "query": "a shop", "caption": "the shop"}, {"type": "number", "value": 5, "label": "x"}]}
    ep = _episode(tmp_path, monkeypatch, [{"id": "b0", "say": "Something happened.", "shot": shot}])
    data, _ = segments.board_data(ep, segments.plan_segments(ep)[0], None)
    assert [(i["type"], i["at"]) for i in data["beats"][0]["items"]] == [("number", .15)] and "_free" not in json.dumps(data)


def test_the_badge_keeps_off_the_3d_shots(tmp_path, monkeypatch):
    ep = _episode(tmp_path, monkeypatch, [{"id": "b0", "say": "It owed five billion.", "shot": {"kind": "board", "items": []}},
                                          {"id": "b1", "say": "And then.", "shot": {"kind": "board", "items": []}}])
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=1920x1080:r=2:d=40", str(video)], check=True)
    shows = []
    monkeypatch.setattr(device, "badge_track", lambda s, *a: shows.extend(s) or tmp_path / "t.mov")
    monkeypatch.setattr(cinema, "covered", lambda ep: [(0.0, 20.0)])
    assert device.overlay_args(ep, video) and shows[0][1] >= 20


JS = r"""
const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
  await p.goto("file://" + process.argv[1]);
  await p.waitForFunction(() => !!(window.__timelines && window.__timelines.main), null, { timeout: 20000 });
  const out = await p.evaluate(() => {
    const tl = window.__timelines.main, world = document.getElementById("world"), stage = document.getElementById("stage");
    tl.seek(7.95, false);
    const whip = stage.getBoundingClientRect().right;
    tl.seek(6, false); world.style.transform = "none";
    document.querySelectorAll(".item").forEach(e => { e.style.transform = "none"; });
    const q = e => { const r = e.getBoundingClientRect(); return { x: r.left, y: r.top, r: r.right, b: r.bottom }; };
    const paper = document.querySelector("canvas").closest(".item");
    const row = [...document.querySelectorAll(".item.item")].find(e => e.textContent === "crossed row");
    return { whip, paper: q(paper), rings: [...paper.querySelectorAll("svg.ink")].map(q), row: q(row), strike: q(row.nextElementSibling.querySelector("path")) };
  });
  await b.close(); console.log(JSON.stringify(out));
})();
"""


@pytest.mark.skipif(not has_browser(), reason="no Playwright browser")
def test_board_marks_land_where_they_belong(tmp_path):
    """A crossed row is struck through its words, the ring round the last dots is on the paper, and the whip out of a
    board leaves no bare strip at the side of the frame."""
    items = [{"type": "list", "at": .2, "items": [{"text": "crossed row", "at": .5, "mark": "cross"}]},
             {"type": "dots", "at": .6, "count": 9000, "to": 1, "label": "9,000 shops"}]
    data = {"duration": 8, "beats": [{"start": 0, "end": 8, "items": items}], "surface": "slate", "surface_ink": "#f0ece0", "exit_whip": True}
    (tmp_path / "assets").mkdir()
    shutil.copytree(SCENES / "assets" / "fonts", tmp_path / "assets" / "fonts")
    shutil.copy(ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js", tmp_path / "assets" / "gsap.min.js")
    page = tmp_path / "index.html"
    page.write_text((SCENES / "board.html").read_text().replace("__DURATION__", "8").replace("__DATA__", json.dumps(data)))
    r = subprocess.run(["node", "-e", JS, str(page)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["whip"] >= 1920
    assert out["rings"] and all(q["x"] >= out["paper"]["x"] + 15 for q in out["rings"])
    middle, h = (out["strike"]["y"] + out["strike"]["b"]) / 2, out["row"]["b"] - out["row"]["y"]
    assert out["row"]["y"] + .3 * h < middle < out["row"]["y"] + .7 * h


def test_a_row_marked_none_gets_no_tick_in_a_scene_either():
    src = (ROOT / "remotion" / "src" / "Paper.tsx").read_text()
    assert "it.mark !== 'none' ? <Marker" in src and 'row.mark !== "none"' in (SCENES / "board.html").read_text()


def test_a_stray_value_where_a_list_belongs_does_not_stop_the_render(tmp_path, monkeypatch):
    junk = [{"type": "note", "text": "a", "events": 7}, {"type": "list", "title": "L", "items": 3}, {"type": "note", "text": "b", "events": ["x", ["2020", "y"]]}]
    scene = {"kind": "scene", "set": "office", "camera": {"preset": "wide"}, "cast": [], "paper": [{"type": "checklist", "text": "c", "items": 5}]}
    ep = _episode(tmp_path, monkeypatch, [{"id": "b0", "say": "Something happened.", "shot": {"kind": "board", "items": junk}},
                                          {"id": "b1", "say": "Something else did.", "shot": scene}])
    board, room = segments.plan_segments(ep)[:2]
    items = segments.board_data(ep, board, None)[0]["beats"][0]["items"]
    assert [i.get("events") for i in items] == [[], None, [["2020", "y"]]] and items[1]["items"] == []
    assert segments.scene_props(ep, room)["paper"][0]["items"] == []
    assert segments.sound_events(ep)


def test_a_set_without_words_shows_no_invented_figures():
    from longform.segments import REMOTION
    for f in ("Sets.tsx", "MoreSets.tsx"):
        for words in re.findall(r"o\.(?:ticker|screen|sign) \?\? '([^']*)'", (REMOTION / "src" / "lowpoly" / f).read_text()):
            assert "%" not in words and "$" not in words, words
