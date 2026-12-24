"""The full-screen graphics looked at again on Dec 23: amounts cut into other amounts, wrong sums left on screen, places
pinned in the wrong country, and what a browser really draws."""
import copy
import json
import shutil
import subprocess

import pytest

from longform import geo, llm, segments, shots, sums
from longform.config import ROOT, SCENES
from longform.episode import Episode

W = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo".split()


def fix(shot):
    return shots.fix_shot(shot, {}, {"episode": "", "chapters": [""]}, 0)[0]


def episode(tmp_path, monkeypatch, shots_, seconds):
    monkeypatch.setattr(segments, "_hidden", lambda ep: set())
    timing, bs = {}, []
    for k, shot in enumerate(shots_):
        timing[f"b{k}"] = {"seconds": seconds, "words": [[w, round(j * seconds * .9 / len(W), 2)] for j, w in enumerate(W)]}
        bs.append((f"b{k}", {"say": " ".join(W), "shot": fix(shot)}, {"start": k * seconds, "seconds": seconds}))
    ep = Episode.__new__(Episode)
    ep.dir, ep.slug = tmp_path, "t"
    ep.load = lambda name: timing if "timing" in name else {"title": "T", "look": "midnight", "chapters": []}
    ep.has = lambda name: False
    return segments.diagram_data(ep, {"beats": bs, "start": 0.0, "frames": round(len(bs) * seconds * 30)})


# ---- amounts

@pytest.mark.parametrize("amount, shown", [("$12.5 billion", "$12.5B"), ("$1,234,567.89", "$1,234,567.89"), ("about $145.01", "about $145.01"),
                                           ("$750 thousand", "$750K"), ("$4.99", "$4.99"), ("-$1.25 million", "-$1.25M"), ("FREE", "FREE")])
def test_a_long_amount_on_a_receipt_is_never_cut_into_another_amount(amount, shown):
    out = fix({"kind": "split", "items": [{"text": "x", "amount": amount}], "total": {"amount": amount}})
    assert out["items"][0]["amount"] == shown and shots._amount(out["total"]["amount"]) == shots._amount(amount)
    assert fix(copy.deepcopy(out)) == out


def test_shares_written_as_fractions_are_drawn_as_cents():
    out = fix({"kind": "split", "items": [["Milk", "$4"]], "split": {"parts": [{"label": "a", "value": .15, "text": "15¢"}, {"label": "b", "value": 1, "text": "1¢"}]}})
    assert [p["value"] for p in out["split"]["parts"]] == [15, 1]


def test_an_arrows_amount_is_read_whole():
    assert segments.num_or_none("12 thousand") == 12000 and segments.num_or_none("$20 back") == 20 and segments.num_or_none("$1.2B") == 1.2e9


def test_a_quote_cut_short_says_so():
    assert fix({"kind": "headlines", "items": [{"outlet": "A", "text": "word " * 40}]})["items"][0]["text"].endswith("word…")
    out = fix({"kind": "fineprint", "clause": "word " * 80})
    assert len(out["lines"][0]["text"]) <= 220 and out["lines"][0]["text"].endswith("…") and out["lines"][0]["clause"] and fix(copy.deepcopy(out)) == out


# ---- places

def test_a_state_is_never_a_town_abroad():
    assert geo.place("Florida")["country"] == "United States of America" and 25 < geo.place("Florida")["lat"] < 31
    assert geo.place("Montana")["lon"] < -100 and geo.place("Texas", "USA")
    assert geo.place("Florida", "Uruguay")["country"] == "Uruguay" and geo.place("Georgia")["country"] == "Georgia"
    assert geo.place("Georgia", "USA")["lon"] < -80 and geo.place("Washington")["lon"] > -78 and round(geo.place("New York")["lat"]) == 41


def test_the_nearest_city_is_in_the_sites_own_state():
    spot = lambda p: fix({"kind": "map", "places": [p]})["places"]   # noqa: E731
    assert spot({"name": "The mill", "in": "Maine", "near": "Portland"})[0]["lat"] < 44
    assert spot({"name": "The mill", "in": "Texas", "near": "Paris"}) == []   # (not in France)
    assert spot({"name": "The strait", "in": "Iran", "near": "Dubai"})


# ---- sums

def receipt(items, total="$108", **more):
    return {"kind": "split", "heading": "BILL", "items": [{"text": a, "amount": b} for a, b in items], "total": {"label": "TOTAL", "amount": total}, **more}


def test_a_subtotal_and_money_off_are_right_sums():
    assert not sums.faults(receipt([("Shoes", "$60"), ("Shirt", "$40"), ("Subtotal", "$100"), ("Tax", "$8")]))
    assert not sums.faults(receipt([("Shoes", "$118"), ("Discount", "$10")]))
    assert sums.faults(receipt([("Shoes", "$118"), ("Socks", "$10")]))


def test_a_sum_a_thousand_times_out_is_found():
    sheet = lambda *rows, **k: {"kind": "sheet", "rows": [dict(zip(("label", "value", "formula"), r)) for r in rows], **k}   # noqa: E731
    assert sums.faults(sheet(("Stores", "8,000"), ("Cost of each", "$1.2 million"), ("All of them", "$9.6M", "=B1*B2")))
    assert sums.faults(sheet(("Price", "$100"), ("Kept", "$3"), ("Kept of it", "300%", "=B2/B1")))
    assert not sums.faults(sheet(("Guests, in millions", "13.5"), ("Spend", "$683"), ("Sales", "$9.2B", "=B1*B2")))
    assert not sums.faults(sheet(("Tax rate", "8"), ("Price", "$100"), ("To pay", "$8", "=B1*B2")))


def test_dropping_a_receipt_beat_does_not_leave_the_next_one_wrong(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    monkeypatch.setattr(llm, "available", lambda: False)
    bad = {"title": "x", "parts": [{"label": "a", "value": 60, "text": "60¢"}, {"label": "b", "value": 80, "text": "80¢"}]}
    def run(*shots_):   # noqa: E306
        ep = Episode("e")
        ep.save("script.json", {"title": "T", "chapters": [{"title": "C", "beats": [{"id": f"c00b00{i}", "say": "One two.", "shot": s} for i, s in enumerate(shots_)]}]})
        sums.check(ep)
        assert not sums.wrong(ep.load("script.json"))
        return [b["shot"]["kind"] for b in ep.load("script.json")["chapters"][0]["beats"]]
    assert run(receipt([("A", "$60")], "$100", split=bad), receipt([("B", "$20"), ("C", "$20")], "$100")) == ["board", "board"]
    assert run(receipt([("A", "$90"), ("B", "$30")], "$100"), receipt([("A", "$90"), ("C", "$10")], "$100")) == ["board", "split"]   # right on its own


def test_words_written_on_the_board_can_be_read_on_every_look():
    from PIL import Image
    from longform import looks
    lum = lambda c: sum(w * (v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), (x / 255 for x in c)))   # noqa: E731
    html = (SCENES / "diagram.html").read_text()
    inked = json.loads(html.split("PALEMARK = ")[1].split(".includes")[0])
    for name, look in looks.LOOKS.items():
        ink, st = looks.SURFACE_INK[look["board"]], looks.style(look)
        pen = ink if look["board"] in inked else st.get("accent_dark") if int(ink[1:3], 16) > 128 else st.get("accent")
        with Image.open(SCENES / "assets" / f"{look['board']}.jpg") as im:
            a, b = lum(im.convert("RGB").resize((1, 1)).getpixel((0, 0))), lum([int(pen[i:i + 2], 16) for i in (1, 3, 5)])
        assert (max(a, b) + .05) / (min(a, b) + .05) > 3, name
        if look["board"] in inked:   # arrows and rings there: the same darker shade as on the boards
            b = lum([int(st["accent"][i:i + 2], 16) * .55 for i in (1, 3, 5)])
            assert (max(a, b) + .05) / (min(a, b) + .05) > 3, name
    assert html.count("color:${PEN}") == 2
    assert "* .55).toString" in html and "* .55).toString" in (SCENES / "board.html").read_text()   # one shade on both


# ---- runs of beats

def test_what_a_run_has_put_up_stays_up(tmp_path, monkeypatch):
    ev = lambda *ys: {"kind": "timeline", "title": "T", "events": [{"date": y, "text": "x " + y} for y in ys]}   # noqa: E731
    b = episode(tmp_path, monkeypatch, [ev("1985", "1990"), dict(ev("1990", "2000"), focus=1)], 6)["beats"][1]
    assert [e["date"] for e in b["events"]] == ["1985", "1990", "2000"] and b["focus"]["i"] == 2 and b["events"][0]["at"] < 6
    ch = lambda *ys, **k: {"kind": "chart", "style": "bars", "points": [{"label": y, "value": int(y)} for y in ys], **k}   # noqa: E731
    b = episode(tmp_path, monkeypatch, [ch("1985", "1990"), ch("1990", "2000", highlight="2000", notes=[{"point": "2000", "text": "n"}])], 6)["beats"][1]
    assert [p["label"] for p in b["points"]] == ["1985", "1990", "2000"] and b["highlight"]["i"] == 2 and b["notes"][0]["point"] == 2
    web = lambda *ids: {"kind": "web", "nodes": [{"id": i, "label": i} for i in ids], "links": [{"from": ids[0], "to": ids[1]}]}   # noqa: E731
    b = episode(tmp_path, monkeypatch, [web("ann", "bob"), web("bob", "cid")], 6)["beats"][1]
    assert [n["id"] for n in b["nodes"]] == ["ann", "bob", "cid"] and len(b["strings"]) == 2


def test_a_receipts_total_and_shares_stay_on_it(tmp_path, monkeypatch):
    part = lambda n, v: {"split": {"parts": [{"label": n, "value": v, "text": f"{v}¢"}]}}   # noqa: E731
    items = [("Milk", "$4"), ("Eggs", "$6")]
    b = episode(tmp_path, monkeypatch, [receipt(items, "$10", **part("Farm", 15)), dict(receipt(items[:1], "$10", **part("Shop", 85)), total=None)], 6)["beats"][1]
    assert [x["text"] for x in b["items"]] == ["Milk", "Eggs"] and b["total"]["amount"] == "$10"
    assert [p["label"] for p in b["split"]["parts"]] == ["Farm", "Shop"]


def test_a_scale_gets_to_its_amount_and_climbs_once(tmp_path, monkeypatch):
    s = {"kind": "scale", "amounts": [{"value": 282.8e9, "text": "$282.8B"}]}
    a, b = episode(tmp_path, monkeypatch, [s, s], 2.4)["beats"]
    assert a["amount"]["at"] <= 1.8 and b["cut"] and b["amount"]["at"] < 2.4 and b["rungs"][0]["at"] < 2.4


# ---- in the browser

JS = r"""
const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch({ args: ["--allow-file-access-from-files"] }), p = await b.newPage({ viewport: { width: 1920, height: 1080 } }), errors = [];
  p.on("pageerror", e => errors.push(e.message));
  await p.goto("file://" + process.argv[1]);
  await p.waitForFunction(() => !!(window.__timelines && window.__timelines.main), null, { timeout: 40000 });
  const out = [];
  for (const t of JSON.parse(process.argv[2])) out.push(await p.evaluate(t => {
    const m = window.__timelines.main; m.seek(t > .5 ? t - .4 : t + .4, false); m.seek(t, false);
    const r = [], seen = e => { let o = 1; for (; e && e.id !== "stage"; e = e.parentElement) { const s = getComputedStyle(e); o *= +s.opacity; if (s.visibility === "hidden") return 0; } return o; };
    const w = document.createTreeWalker(document.getElementById("stage"), NodeFilter.SHOW_TEXT);
    for (let n; (n = w.nextNode());) {
      if (!n.textContent.trim() || n.parentElement.closest("svg")) continue;
      const g = document.createRange(); g.selectNodeContents(n); const q = g.getBoundingClientRect();
      if (q.width) r.push({ text: n.textContent.trim(), x: q.left, y: q.top, r: q.right, b: q.bottom, o: seen(n.parentElement), cut: n.parentElement.scrollWidth > n.parentElement.clientWidth + 2 });
    }
    const pins = [...document.querySelectorAll('circle[r="14"][cx="-4"][fill^="#"]')].filter(c => +c.parentNode.getAttribute("opacity") > .9).map(c => c.getBoundingClientRect()).map(q => [q.x + q.width / 2, q.y + q.height / 2]);
    return { texts: r, pins };
  }, t));
  await b.close(); console.log(JSON.stringify({ out, errors }));
})();
"""


def has_browser():
    return shutil.which("node") and (ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js").exists() and \
        subprocess.run(["node", "-e", "const c = require('playwright').chromium.executablePath(); process.exit(require('fs').existsSync(c) ? 0 : 1)"],
                       capture_output=True).returncode == 0


browser = pytest.mark.skipif(not has_browser(), reason="no Playwright browser")


def draw(tmp_path, monkeypatch, shots_, times, seconds=8.0):
    data = episode(tmp_path, monkeypatch, shots_, seconds)
    a = tmp_path / "page" / "assets"
    a.mkdir(parents=True)
    shutil.copytree(SCENES / "assets" / "fonts", a / "fonts")
    shutil.copy(SCENES / "assets" / f"{data['surface']}.jpg", a)
    segments.copy_paper(data, tmp_path / "page")
    for f in ("gsap/dist/gsap", "d3-array/dist/d3-array", "d3-geo/dist/d3-geo", "topojson-client/dist/topojson-client"):
        shutil.copy(ROOT / "node_modules" / f"{f}.min.js", a)
    if any(b["kind"] == "map" for b in data["beats"]):
        data["world"] = json.loads(segments.WORLD.read_text())
    page = tmp_path / "page" / "index.html"
    page.write_text((SCENES / "diagram.html").read_text().replace("__DURATION__", str(data["duration"])).replace("__DATA__", json.dumps(data)))
    r = subprocess.run(["node", "-e", JS, str(page), json.dumps(times)], capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert not out["errors"]
    return out["out"]


def of(frame, text):
    return [x for x in frame["texts"] if x["text"] == text and x["o"] > .5]


def over(a, b):
    return min(a["r"], b["r"]) - max(a["x"], b["x"]) > 4 and min(a["b"], b["b"]) - max(a["y"], b["y"]) > 10


@browser
def test_a_tall_piles_price_stays_clear_of_the_title(tmp_path, monkeypatch):
    title = "What the whole price was booked as in the end"
    for f in draw(tmp_path, monkeypatch, [{"kind": "stack", "title": title, "stacks": [
            {"label": "A name on two lines of its own here", "value": 9e9, "text": "$9B", "on": "bravo"}, {"label": "A second name on two lines as well", "value": 1e6, "text": "$1M", "on": "foxtrot"}]}], [4.5, 5.5]):
        assert min(x["y"] for x in of(f, "$9B")) > max(x["b"] for x in f["texts"] if x["text"] in title)
        for note in of(f, "(drawn bigger than scale, or you couldn't see it)"):
            assert note["b"] < 1080 and not any(over(note, x) for x in f["texts"] if x["o"] > .5 and x["text"].startswith("A second"))


@browser
def test_six_boxes_in_a_row_keep_their_words(tmp_path, monkeypatch):
    f, = draw(tmp_path, monkeypatch, [{"kind": "flow", "title": "Six", "nodes": [{"id": f"n{i}", "label": f"Company {i}", "value": "$1,007,500,000"} for i in range(6)],
                                       "links": [{"from": f"n{i}", "to": f"n{i + 1}", "label": f"${i} in fees and more"} for i in range(5)]}], [7.9])
    tags, names = [x for x in f["texts"] if "in fees" in x["text"]], [x for x in f["texts"] if x["text"].startswith(("Company", "$1,007"))]
    assert len(tags) == 5 and len(names) == 12 and not any(over(a, b) for a in tags for b in names)
    values = sorted((x for x in names if x["text"][0] == "$"), key=lambda x: x["x"])
    assert max(x["r"] - x["x"] for x in values) < 185 and not any(over(a, b) for a, b in zip(values, values[1:]))


@browser
def test_a_note_on_the_circled_point_is_beside_it(tmp_path, monkeypatch):
    f, = draw(tmp_path, monkeypatch, [{"kind": "chart", "title": "16 points", "style": "line", "suffix": "%", "highlight": "2009", "notes": [{"point": "2009", "text": "up"}],
                                       "points": [{"label": str(2008 + i), "value": v} for i, v in enumerate([1, 5, 2, 8, 3, 9, 4, 7, 2, 6, 1, 5, 3, 8, 9, 30])]}], [7.9])
    note, value = of(f, "up")[0], of(f, "5%")[0]
    assert abs(note["x"] - value["x"]) < 350


@browser
def test_a_receipt_does_not_jump_and_long_share_names_are_whole(tmp_path, monkeypatch):
    r = {"kind": "split", "heading": "BILL", "items": [["Milk", "$4"], ["Eggs", "$6"]], "total": "$10"}
    parts = {"split": {"parts": [{"label": "Warehousing, shipping, commissions"[:32], "value": 60, "text": "60¢"}, {"label": "Shop", "value": 40, "text": "40¢"}]}}
    a, b, c = draw(tmp_path, monkeypatch, [r, dict(r, **parts)], [7.95, 8.05, 15.9])
    assert abs(of(a, "MILK")[0]["x"] - of(b, "MILK")[0]["x"]) < 25 and abs(of(a, "MILK")[0]["y"] - of(b, "MILK")[0]["y"]) < 25
    name = next(x for x in c["texts"] if x["text"].startswith("Warehousing"))
    assert not name["cut"] and name["r"] < of(c, "60¢")[0]["x"]


@browser
def test_the_last_of_eight_rows_and_the_scales_ladder_are_in_the_frame(tmp_path, monkeypatch):
    rows = [{"label": f"Row {i}", "value": f"${i}"} for i in range(1, 8)] + [{"label": "All", "value": "$28", "formula": "=SUM(B1:B7)"}]
    out = draw(tmp_path, monkeypatch, [{"kind": "sheet", "title": "Eight", "rows": rows}, {"kind": "scale", "amounts": [{"value": 5e6, "text": "$5M"}]}], [5.0, 5.4, 9.5, 10.5])
    assert all(of(f, "All")[0]["b"] < 1080 for f in out[:2])
    assert all(of(f, "one $100 bill")[0]["x"] > 160 for f in out[2:])   # (its picture, 108 px, is left of it)


@browser
def test_pins_are_not_covered_and_a_tiny_country_is_named(tmp_path, monkeypatch):
    a, b = draw(tmp_path, monkeypatch, [{"kind": "map", "places": [{"name": "Tokyo"}, {"name": "Los Angeles"}, {"name": "Sydney"}, {"name": "Auckland"}]},
                                        {"kind": "map", "countries": ["Singapore", "Bermuda"]}], [7.6, 15.6])
    names = [x for n in ("Tokyo", "Los Angeles", "Sydney", "Auckland") for x in of(a, n)]
    assert len(names) == 4 and len(a["pins"]) == 4
    assert not any(x["x"] - 10 < px < x["r"] + 10 and x["y"] < py < x["b"] for x in names for px, py in a["pins"])
    assert of(b, "Singapore") and of(b, "Bermuda")


def test_a_ring_that_goes_at_the_next_line_is_drawn_whole_first(tmp_path, monkeypatch):
    nodes = [{"id": "a", "label": "Banks"}, {"id": "b", "label": "Acme"}, {"id": "c", "label": "Fund"}]
    flow = {"kind": "flow", "title": "Money", "nodes": nodes, "links": [{"from": "a", "to": "b", "on": "papa"}], "highlight": "b"}
    on = [flow, dict(flow, links=[{"from": "a", "to": "b"}, {"from": "b", "to": "c"}], highlight="c")]
    first, second = episode(tmp_path, monkeypatch, on, 8.0)["beats"]
    assert second["cut"] and first["start"] <= first["highlight"]["at"] <= first["end"] - .45 - .6 - .5   # (wiped from .45 s before the cut, .6 s to draw)
    stays = episode(tmp_path, monkeypatch, [flow, dict(flow)], 8.0)["beats"]
    assert stays[0]["highlight"]["at"] > first["highlight"]["at"] and stays[1]["highlight"]["at"] < 8   # (one that stays is not hurried)


@browser
def test_the_dollar_sign_goes_when_the_dollar_is_cut_up(tmp_path, monkeypatch):
    r = {"kind": "split", "heading": "BILL", "items": [["Milk", "$4"]], "total": "$4",
         "split": {"parts": [{"label": "Farmer", "value": 60, "text": "60¢", "on": "lima"}, {"label": "Shop", "value": 40, "text": "40¢", "on": "november"}]}}
    before, after = draw(tmp_path, monkeypatch, [r], [3.8, 7.9])
    assert of(before, "$1") and not of(after, "$1")


@browser
def test_a_photos_long_credit_stays_on_the_photo(tmp_path, monkeypatch):
    real = segments.diagram_data

    def with_photo(ep, seg):
        data = real(ep, seg)
        data["beats"][0]["nodes"][0].update(src="data:image/gif;base64,R0lGODlhAQABAAAAACw=", credit="A Photographer With A Long Name Indeed / Wikimedia Commons, CC BY-SA 4.0, cropped")
        return data
    monkeypatch.setattr(segments, "diagram_data", with_photo)
    f, = draw(tmp_path, monkeypatch, [{"kind": "web", "title": "People", "nodes": [{"id": "a", "label": "Ann"}, {"id": "b", "label": "Bo"}], "links": [{"from": "a", "to": "b"}]}], [7.9])
    credit, name = next(x for x in f["texts"] if x["text"].startswith("A Photographer")), of(f, "Ann")[0]
    assert credit["b"] - credit["y"] > 20 and credit["b"] < name["y"]
