"""Charts, maps and full-screen graphics: values, places and timing that were drawn wrong (the review of Dec 22)."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from longform import device, geo, segments  # noqa: E402
from longform.episode import Episode  # noqa: E402

HTML = (ROOT / "scenes/diagram.html").read_text()
node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def beats(tmp_path, monkeypatch, shots_, seconds=8.0, say="one two three four five six seven eight"):
    monkeypatch.setattr(segments, "_hidden", lambda ep: set())
    timing, bs, ws = {}, [], say.split()
    for k, shot in enumerate(shots_):
        timing[f"b{k}"] = {"seconds": seconds, "words": [[w, round(j * seconds * .9 / len(ws), 2)] for j, w in enumerate(ws)]}
        bs.append((f"b{k}", {"say": say, "shot": shot}, {"start": k * seconds, "seconds": seconds}))
    ep = Episode.__new__(Episode)
    ep.dir, ep.slug = tmp_path, "t"
    ep.load = lambda name: timing if "timing" in name else {"title": "T", "chapters": []}
    ep.has = lambda name: False
    return segments.diagram_data(ep, {"beats": bs, "start": 0.0, "frames": round(len(bs) * seconds * 30)})["beats"]


def js(expr, *names):
    """expr run with functions taken from diagram.html as they are."""
    src = "\n".join(re.search(rf"^(?:const {n} = .*?;$|function {n}\(.*?^}})", HTML, re.M | re.S).group(0) for n in names)
    return json.loads(subprocess.run(["node", "-e", f"{src}\nconsole.log(JSON.stringify({expr}))"], capture_output=True, text=True, check=True).stdout)


@node
def test_small_amounts_and_word_units_are_written_right():
    assert js('[money(.003,"$"),money(.0125,"$"),money(.025,"$"),money(.05,"$"),money(0,"$"),money(500,"$"," a month".trim()),money(9094,"","stores"),money(5,"$","B"),money(23,"","¢")]',
              "places", "money") == ["$0.003", "$0.0125", "$0.025", "$0.05", "$0", "$500 a month", "9,094 stores", "$5B", "23¢"]


@node
def test_a_figure_counts_its_amount_not_the_year_before_it():
    assert js('["in 2012: $180M", "Q3 $5M", "2024: 40%", "$1.1B a year"].map(s => counter(s)(.5))', "counter") == \
        ["in 2012: $90M", "Q3 $2.5M", "2024: 20%", "$0.6B a year"]


@node
def test_a_piece_a_later_beat_puts_in_the_middle_goes_in_the_middle():
    run = "const runOf = () => [{e: [1990, 2010]}, {e: [1990, 2000, 2010]}, {e: [1990, 2020]}];"
    src = re.search(r"^function union\(.*?^}", HTML, re.M | re.S).group(0)
    out = subprocess.run(["node", "-e", f"{run}{src}console.log(JSON.stringify(union(0, 'e', x => x)))"], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [1990, 2000, 2010, 2020]


def test_a_new_row_lands_on_its_word_not_after_the_rows_already_up(tmp_path, monkeypatch):
    rows = [{"label": f"r{k}", "value": f"${k}"} for k in range(4)]
    a, b = beats(tmp_path, monkeypatch, [{"kind": "sheet", "rows": [dict(r) for r in rows]},
                                         {"kind": "sheet", "rows": [dict(r) for r in rows] + [{"label": "sum", "value": "$6", "formula": "=B1+B2", "on": "three"}]}])
    assert all(r["at"] < 8 for r in b["rows"][:4]) and b["rows"][4]["at"] == pytest.approx(8 + 1.8, abs=.05)


@pytest.mark.parametrize("shot, key", [
    ({"kind": "split", "items": [{"text": f"i{k}", "amount": "$1", "on": "eight"} for k in range(8)], "total": {"label": "T", "amount": "$8"},
      "split": {"title": "x", "parts": [{"label": f"p{k}", "value": 20} for k in range(5)]}}, "items"),
    ({"kind": "sheet", "rows": [{"label": f"r{k}", "value": "1", "on": "eight"} for k in range(8)]}, "rows"),
    ({"kind": "headlines", "items": [{"outlet": "o", "text": f"t{k}", "on": "eight"} for k in range(6)]}, "items"),
    ({"kind": "versus", "points": [{"side": "left", "text": f"t{k}", "on": "eight"} for k in range(8)], "verdict": {"text": "NO", "on": "eight"}}, "points"),
    ({"kind": "chart", "style": "line", "points": [{"label": str(2000 + k), "value": k, "on": "eight"} for k in range(16)]}, "points"),
    ({"kind": "thread", "messages": [{"text": f"t{k}", "on": "eight"} for k in range(6)]}, "messages"),
    ({"kind": "broadcast", "lines": [{"text": f"t{k}", "on": "eight"} for k in range(4)]}, "lines")])
def test_every_piece_is_seen_before_its_beat_ends_and_in_order(tmp_path, monkeypatch, shot, key):
    b = beats(tmp_path, monkeypatch, [shot], seconds=6.0)[0]
    ats = [x["at"] for x in b[key]] + ([b["total"]["at"]] if b.get("total") else []) + [p["at"] for p in (b.get("split") or {}).get("parts", [])]
    assert ats == sorted(ats) and len(set(ats)) == len(ats) and 0 <= ats[0] and ats[-1] <= 6 - .85


def test_what_was_drawn_stays_drawn_on_the_next_line(tmp_path, monkeypatch):
    up = lambda shot: beats(tmp_path, monkeypatch, [shot, json.loads(json.dumps(shot))])[1]   # noqa: E731
    assert up({"kind": "map", "places": [{"name": "a", "lat": 35.7, "lon": 139.7}, {"name": "b", "lat": 34.0, "lon": -118.2}],
               "routes": [{"from": "a", "to": "b"}], "countries": []})["routes"][0]["at"] < 8
    d = up({"kind": "document", "heading": "H", "lines": [{"text": "x"}], "total": {"amount": "$5"}, "stamp": "PAID"})
    assert d["lines"][0]["at"] < 8 and d["total"]["at"] < 8 and d["stamp"]["at"] < 8
    assert up({"kind": "timeline", "events": [{"date": "1", "text": "x"}], "focus": 0})["focus"]["at"] < 8
    assert up({"kind": "versus", "points": [{"side": "left", "text": "x"}], "verdict": {"text": "NO"}})["verdict"]["at"] < 8
    p = up({"kind": "blueprint", "zones": [{"id": k, "label": k, "x": 1, "y": 1, "w": 9, "h": 9} for k in "ab"],
            "arrows": [{"from": "a", "to": "b"}], "notes": [{"zone": "a", "text": "n"}], "highlight": "b"})
    assert p["arrows"][0]["at"] < 8 and p["notes"][0]["at"] < 8 and p["highlight"]["at"] < 8


def test_an_arrow_does_not_wait_for_cards_already_up_or_never_timed(tmp_path, monkeypatch):
    nodes = [{"id": k, "label": "Card " + k * 3} for k in "abcd"]
    link = {"from": "c", "to": "d", "on": "two"}
    alone = beats(tmp_path, monkeypatch, [{"kind": "flow", "nodes": nodes, "links": [dict(link)]}])[0]
    assert alone["links"][0]["at"] < 1.6
    built = beats(tmp_path, monkeypatch, [{"kind": "flow", "nodes": nodes, "links": []}, {"kind": "flow", "nodes": nodes, "links": [dict(link)]}])[1]
    assert built["links"][0]["at"] == pytest.approx(8.9, abs=.05)


@pytest.mark.parametrize("name, within, near", [
    ("Hong Kong", "Hong Kong", (22.3, 114.2)), ("Hong Kong", "China", (22.3, 114.2)), ("Nassau", "Bahamas", (25.1, -77.4)),
    ("Kinshasa", "DRC", (-4.3, 15.3)), ("New York City", "", (40.8, -74.0)), ("Washington", "", (38.9, -77.0)),
    ("Washington", "DC", (38.9, -77.0)), ("Chicago, IL", "", (41.8, -87.8)), ("Portland", "ME", (43.7, -70.2)), ("Belfast", "Northern Ireland", (54.6, -6.0)),
    ("Columbus", "Georgia", (32.5, -85.0)), ("Tbilisi", "Georgia", (41.7, 44.8))])
def test_places_are_found_by_their_usual_names(name, within, near):
    p = geo.place(name, within)
    assert p and abs(p["lat"] - near[0]) < .3 and abs(p["lon"] - near[1]) < .3


def test_countries_are_known_by_their_usual_names():
    assert geo.country("Cayman Islands") == "Cayman Is." and geo.country("Bosnia & Herzegovina") == "Bosnia and Herz."
    assert geo.country("British Virgin Islands") and geo.country("North Macedonia") and geo.country("Vatican City")
    assert set(geo.COUNTRY_ALIASES.values()) <= set(geo.countries())
    assert geo.place("Paris", "Texas") is None   # still never a namesake elsewhere


def test_amounts_said_in_two_scales_are_one_amount():
    assert [v for v, _ in device._spoken("one million two hundred thousand".split())] == [1.2e6]
    assert [v for v, _ in device._spoken("four thousand two hundred stores in two thousand nineteen".split())] == [4200, 2019]


def test_an_empty_counter_lights_nothing(tmp_path):
    from PIL import Image
    lit = lambda lv: Image.open(device.draw("counter", "L", lv, "0", "#ff0000", tmp_path / "d.png")).getpixel((34, 200))[:3]   # noqa: E731
    assert lit(0) != (255, 0, 0) and lit(.05) == (255, 0, 0)
