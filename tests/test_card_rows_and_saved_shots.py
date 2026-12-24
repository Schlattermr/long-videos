"""Plain note cards don't come in long rows, and 3D shots that were paid for outlive a failed run."""
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from longform import cinema, variety
from longform.episode import Episode

ROOT = Path(__file__).resolve().parents[1]


def _news(head, *lines):
    return {"say": head, "shot": {"kind": "broadcast", "headline": head, "lines": [{"text": t, "on": "w"} for t in lines]}}


def _items(beats):
    return [b["shot"]["items"][0] for b in beats if b["shot"]["kind"] == "board"]


def test_news_past_its_beats_keeps_its_figures_and_lines():
    beats = [_news("A", "A"), _news("B", "B"), _news("Shares plunge", "SHARES: -60.6% IN MARCH"),
             _news("All stop", "SALES: PAUSED", "BILLS: NOT PAUSED"), _news("Costs", "JUNE 18, 2020", "$650M A MONTH"),
             _news("What it means", "OUT: LOTS", "IN: NONE"), _news("Just this", "Just this")]
    variety.cap_media(beats)
    a, b, c, d, e = _items(beats)
    assert (a["type"], a["value"], a["suffix"], a["decimals"], a["label"], a["on"]) == ("number", -60.6, "%", 1, "SHARES IN MARCH", "w")
    assert b["type"] == "list" and [r["text"] for r in b["items"]] == ["SALES: PAUSED", "BILLS: NOT PAUSED"]
    assert (c["type"], c["prefix"], c["value"], c["suffix"]) == ("number", "$", 650, "M")   # not the date's 18 or 2020
    assert d["type"] == "list" and e == {"type": "note", "text": "Just this"}
    beats = [_news("A", "A"), _news("B", "B"), _news("C", "$5M LOST", "NOT FOUND")]
    variety.cap_media(beats, numbers=False)   # a format without numbers would turn one into a note again
    assert _items(beats)[0]["type"] == "list"


@pytest.mark.parametrize("text,want", [
    ("$1.3 billion lost", (1.3, " billion")), ("up 5%", (5, "%")), ("$12,500 a day", (12500, "")), ("-$40M", (-40, "M")),
    ("18 ships, 60 days", None), ("MARCH 12, 2020", None), ("$65 of $100", None), ("$5-10 each", None), ("about 40", None), ("", None)])
def test_only_one_clear_sum_or_percentage_becomes_a_number(text, want):
    n = variety._figure_item(text, "x")
    assert (n and (n["value"], n["suffix"])) == want


def test_a_row_of_note_cards_is_broken_up():
    note = lambda t: {"say": t, "shot": {"kind": "board", "items": [{"type": "note", "text": t}]}}
    beats = [note("Loses $5M a day"), note("Then $6M a day"), note("Then $7M a day"), note("Then $8M a day")]
    assert [bi for bi, _ in variety.break_note_rows(beats)] == [1, 3]
    assert [i["type"] for i in _items(beats)] == ["note", "number", "note", "number"]
    assert variety.break_note_rows(beats) == []   # a second pass changes nothing
    assert not variety.break_note_rows([note("Loses $5M"), note("Then $6M")], numbers=False)


def _episode(tmp_path, monkeypatch, slug, says, frames):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path, raising=False)
    ep = Episode(slug)
    ep.save("script.json", {"title": "T", "chapters": [{"title": "c", "beats": [{"id": f"b{k}", "say": s} for k, s in enumerate(says)]}]})
    t, start = [], 0.0
    for k, f in enumerate(frames):
        t.append({"id": f"b{k}", "start": round(start, 3), "frames": f, "seconds": f / 30, "chapter": 0})
        start += f / 30
    ep.save("timeline.json", t)
    return ep


def test_saved_3d_shots_are_used_again_only_where_they_still_fit(tmp_path, monkeypatch):
    from longform import episode
    if hasattr(episode, "EPISODES"):
        monkeypatch.setattr(episode, "EPISODES", tmp_path)
    old = _episode(tmp_path, monkeypatch, "card-rows-old", ["one", "two", "three"], [90, 60, 120])
    new = _episode(tmp_path, monkeypatch, "card-rows-new", ["one", "two", "three!"], [120, 60, 120])
    try:
        shots = [{"id": "s1", "beats": ["b0"], "start": 0.0, "frames": 90}, {"id": "s2", "beats": ["b1"], "start": 3.0, "frames": 60},
                 {"id": "s3", "beats": ["b2"], "start": 5.0, "frames": 120}]
        src = new.dir / "cinema-saved"
        for s in shots:
            (src / s["id"]).mkdir(parents=True)
            (src / s["id"] / "clip.mp4").write_bytes(b"x")
        (src / "plan.json").write_text(json.dumps({"shots": shots}))
        (src / "made-for.json").write_text(json.dumps(cinema._made_for(old)))
        (src / "results.json").write_text(json.dumps({"s1": {"ok": True}, "s2": {"ok": True}}))
        monkeypatch.setattr(cinema, "_frames", lambda p: 60)
        monkeypatch.setattr(cinema, "_intro", lambda ep: pytest.fail("planned again"))
        got = cinema.plan(new)["shots"]
        assert [(s["id"], s["start"]) for s in got] == [("s2", 4.0)]   # b0 is longer now, b2 says something else
        assert (new.dir / "cinema/s2/clip.mp4").exists() and not (new.dir / "cinema/s1").exists()
        assert cinema.todo(new) == [] and list(new.load("cinema/results.json")) == ["s2"]
        (src / "plan.json").write_text("{broken")
        import shutil
        shutil.rmtree(new.dir / "cinema")
        assert cinema._restore(new) is None and not (new.dir / "cinema").exists()
    finally:
        import shutil
        for e in (old, new):
            shutil.rmtree(e.dir, ignore_errors=True)


FAKE_GH = r'''#!/bin/bash
echo "$*" >> "$STORE/calls"
case "$1 $2" in
 "release view") [ -d "$STORE/$3" ];;
 "release create") mkdir -p "$STORE/$3";;
 "release upload") [ -z "$FAIL" ] && cp "$4" "$STORE/$3/";;
 "release list") (cd "$STORE" && ls -d shots-*);;
 "release delete") rm -r "${STORE:?}/$3";;
 "release download") [ -z "$FAIL" ] || { echo "HTTP 502" >&2; exit 1; }
   [ -f "$STORE/$3/shots.tar" ] || { echo "release not found" >&2; exit 1; }
   while [ $# -gt 0 ]; do [ "$1" = "-D" ] && D="$2"; shift; done; cp "$STORE"/$FROMTAG/shots.tar "$D/";;
esac
'''


def _step(workflow, job, name):
    steps = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())["jobs"][job]["steps"]
    return next(s for s in steps if s.get("name") == name)["run"]


def test_the_workflow_saves_the_clips_and_puts_them_back(tmp_path):
    store, bin_, run, ci = (tmp_path / d for d in ("store", "bin", "temp", "ci"))
    for d in (store, bin_, run, ci):
        d.mkdir()
    (bin_ / "gh").write_text(FAKE_GH)
    (bin_ / "sleep").write_text("#!/bin/bash\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    for k in range(1, 6):
        (store / f"shots-2026-01-0{k}-1").mkdir()
    slug = "2026-02-01-9"
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "STORE": str(store), "RUNNER_TEMP": str(run), "PRIVATE": "o/r-private",
           "SLUG": slug, "REUSE": slug, "FROMTAG": f"shots-{slug}", "FAIL": ""}
    sh = lambda script, **more: subprocess.run(["bash", "-e", "-c", script.replace("${{ inputs.slug }}", slug)], cwd=ci, env={**env, **more},
                                               capture_output=True, text=True)
    save, fetch = _step("cinema.yml", "shots", "Keep the finished 3D shots privately"), \
        _step("make-episode.yml", "prepare", "Fetch the 3D shots an earlier run paid for")
    d = ci / "episodes" / slug / "cinema"
    (d / "s1").mkdir(parents=True)
    (d / "plan.json").write_text("{}")
    assert sh(save).returncode == 0 and not (store / f"shots-{slug}").exists()   # nothing finished yet
    (d / "s1" / "clip.mp4").write_text("clip")
    r = sh(save)
    assert r.returncode == 0 and "1 finished" in r.stdout, r
    assert sorted(p.name for p in store.glob("shots-*")) == [f"shots-2026-01-0{k}-1" for k in (3, 4, 5)] + [f"shots-{slug}"]
    assert "::warning::" in sh(save, FAIL="1").stdout
    r = sh(fetch)
    assert r.returncode == 0 and not (ci / "saved-shots").exists()   # never started before: nothing to look for
    (ci / "private" / "takes" / slug).mkdir(parents=True)
    assert sh(fetch, FAIL="1").returncode == 1   # can't tell: stop before paying again
    r = sh(fetch)
    assert r.returncode == 0 and (ci / "saved-shots/s1/clip.mp4").read_text() == "clip", r
    (store / f"shots-{slug}" / "shots.tar").unlink()
    assert "no saved 3D shots" in sh(fetch).stdout
    (ci / "private/work").mkdir()
    (ci / "private/work/next").write_text(slug)
    assert "no saved 3D shots" in sh(fetch, REUSE="", PART="make").stdout   # the planned episode, made again after a failure
