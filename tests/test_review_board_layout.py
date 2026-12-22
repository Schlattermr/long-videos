"""The investigation board (scenes/board.html) laid out in a real browser: nothing overlaps, runs off its paper or is
still counting when the camera leaves. Skipped where Node has no Playwright."""
import json
import shutil
import subprocess

import pytest

from longform.config import ROOT, SCENES

JS = r"""
const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1920, height: 1080 } }), errors = [];
  p.on("pageerror", e => errors.push(e.message));
  await p.goto("file://" + process.argv[1]);
  await p.waitForFunction(() => !!(window.__timelines && window.__timelines.main), null, { timeout: 20000 });
  const out = await p.evaluate(t => {
    window.__timelines.main.seek(t, false);
    document.getElementById("world").style.transform = "none";   // board pixels
    document.querySelectorAll(".item").forEach(e => { e.style.transform = "none"; });
    const texts = [];
    for (const it of document.querySelectorAll(".item")) {
      const w = document.createTreeWalker(it, NodeFilter.SHOW_TEXT);
      for (let n; (n = w.nextNode());) {
        const r = document.createRange(); r.selectNodeContents(n);
        const q = r.getBoundingClientRect(), box = it.getBoundingClientRect();
        if (q.width) texts.push({ text: n.textContent, x: q.left, y: q.top, r: q.right, b: q.bottom, in: q.left >= box.left - 1 && q.right <= box.right + 1 && q.top >= box.top - 1 && q.bottom <= box.bottom + 1 });
      }
    }
    return { texts, wide: document.getElementById("world").offsetWidth, far: Math.max(...[...document.querySelectorAll(".item")].map(e => e.offsetLeft + e.offsetWidth)), inks: document.querySelectorAll(".item svg.ink path").length };
  }, +process.argv[2]);
  await b.close();
  console.log(JSON.stringify({ ...out, errors }));
})();
"""


def has_browser():
    return shutil.which("node") and (ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js").exists() and \
        subprocess.run(["node", "-e", "const c = require('playwright').chromium.executablePath(); process.exit(require('fs').existsSync(c) ? 0 : 1)"],
                       capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not has_browser(), reason="no Playwright browser")


def lay_out(tmp_path, items, seconds=6.0, t=None, beats=1):
    data = {"duration": seconds * beats, "beats": [{"start": k * seconds, "end": (k + 1) * seconds,
                                                    "items": [{"at": k * seconds + .3 + .3 * i, **it} for i, it in enumerate(items)]} for k in range(beats)],
            "surface": "slate", "surface_ink": "#f0ece0", "print_style": "none"}
    (tmp_path / "assets").mkdir(parents=True)
    shutil.copytree(SCENES / "assets" / "fonts", tmp_path / "assets" / "fonts")
    shutil.copy(ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js", tmp_path / "assets" / "gsap.min.js")
    page = tmp_path / "index.html"
    page.write_text((SCENES / "board.html").read_text().replace("__DURATION__", str(seconds)).replace("__DATA__", json.dumps(data)))
    r = subprocess.run(["node", "-e", JS, str(page), str(seconds - .1 if t is None else t)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert not out["errors"]
    return out


def clear(texts, slack=12):
    """No two pieces of text on top of each other (their boxes hold some empty line height: slack)."""
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            w, h = min(a["r"], b["r"]) - max(a["x"], b["x"]), min(a["b"], b["b"]) - max(a["y"], b["y"])
            assert w <= 2 or h <= slack, (a["text"], b["text"])


def test_a_full_timeline_and_long_dates_stay_apart(tmp_path):
    out = lay_out(tmp_path, [{"type": "timeline", "focus": 3, "events": [[str(1985 + 3 * i), "something happened to the company that year"] for i in range(8)]}])
    assert len(out["texts"]) == 16 and all(x["in"] for x in out["texts"])
    clear(out["texts"], 30)


def test_long_dates_keep_to_one_line(tmp_path):
    out = lay_out(tmp_path, [{"type": "timeline", "events": [["September 14, 2008", "one"], ["September 16, 2008", "two"], ["October 3, 2008", "three"]]}])
    assert all(x["in"] and x["b"] - x["y"] < 130 for x in out["texts"])
    clear(out["texts"], 30)


def test_chart_labels_stay_on_the_paper(tmp_path):
    out = lay_out(tmp_path, [{"type": "chart", "title": "A long title for a chart that goes on for quite a while, onto a second line of it", "prefix": "$",
                              "points": [["before the merger", 100000000], ["after the merger", 250000000]]}])
    assert {"$100,000,000", "$250,000,000", "before the merger", "after the merger"} <= {x["text"] for x in out["texts"]}
    assert all(x["in"] for x in out["texts"])
    clear(out["texts"])


def test_counts_are_done_when_a_short_beat_ends(tmp_path):
    out = lay_out(tmp_path, [{"type": "number", "value": 8.5, "prefix": "$", "suffix": "B", "label": "paid", "at": .8},
                             {"type": "compare", "at": .4, "left": {"label": "a", "value": 100}, "right": {"label": "b", "value": 250}}], seconds=2.0)
    assert {"$8.5B", "100", "250"} <= {x["text"] for x in out["texts"]}


def test_a_year_and_a_small_rate_are_shown_as_given(tmp_path):
    out = lay_out(tmp_path, [{"type": "number", "value": 2008, "year": True}, {"type": "number", "value": .125, "suffix": "%"}])
    assert {"2008", "0.125%"} <= {x["text"] for x in out["texts"]}


def test_a_strike_crosses_out_a_cards_headline(tmp_path):
    card = {"type": "panel", "title": "They found cheap fuel", "sub": "On paper it looks like it.", "icon": "oil"}
    without = lay_out(tmp_path / "a", [card])
    struck = lay_out(tmp_path / "b", [card, {"type": "strike", "text": "not quite."}])
    assert struck["inks"] > without["inks"] and "not quite." in {x["text"] for x in struck["texts"]}


def test_a_long_list_title_keeps_off_the_first_row(tmp_path):
    out = lay_out(tmp_path, [{"type": "list", "title": "A long title for the list that goes on and on and on past the edge", "items": ["one", "two"]}])
    clear(out["texts"], 20)


def test_more_things_than_dots_still_fall_and_say_how_many_are_left(tmp_path):
    out = lay_out(tmp_path, [{"type": "dots", "count": 60000, "to": 20000, "label": "60,000 people"}], seconds=8)
    assert "20,000" in {x["text"] for x in out["texts"]}


def test_a_long_run_of_beats_never_reaches_the_end_of_the_surface(tmp_path):
    out = lay_out(tmp_path, [{"type": "title", "title": "T"}], seconds=2, beats=16)
    assert out["far"] > 26000 and out["wide"] > out["far"]


def test_words_in_a_comparison_are_big_enough_to_read(tmp_path):
    out = lay_out(tmp_path, [{"type": "compare", "left": {"label": "If it works", "value": "smartest kid on the block"},
                              "right": {"label": "If it doesn't", "value": "dumbest thing they could have ever done"}}])
    words = next(x for x in out["texts"] if x["text"].startswith("dumbest"))
    assert words["b"] - words["y"] > 160 and words["in"]   # on two lines or more
