"""A shot whose text can't be read in its finished render is rendered in full twice at most: it went
through both renderers with the bad text, was mended, then went through both again."""
import json
import subprocess

import pytest

from longform import cinema

BAD = ['"$5M" (Text.001): too close in tone to what is behind it to read (contrast 1.9:1, at least 3:1) in 2 of 9 checked frames']


def _build(tmp_path, monkeypatch, sid, results, mended=(), late=False, renderer="cycles"):
    """cinema.build of one shot whose full renders end as `results` say. Returns the entry and what happened, in order."""
    files = {"cinema/plan.json": {"shots": [{"id": sid, "title": "T", "frames": 90, "beats": []}]}}
    ep = type("Ep", (), {"dir": tmp_path, "has": lambda s, n: n in files, "load": lambda s, n: files[n],
                         "save": lambda s, n, d: files.__setitem__(n, json.loads(json.dumps(d))),
                         "path": lambda s, *p: (tmp_path.joinpath(*p).parent.mkdir(parents=True, exist_ok=True), tmp_path.joinpath(*p))[1]})()
    log, left = [], iter(results)

    def render(ep, s, engine):
        log.append(engine)
        got, faults = next(left), tmp_path / "cinema" / sid / "text_faults.json"
        faults.unlink(missing_ok=True)
        if got == "bad text":
            faults.write_text(json.dumps(BAD))
        if got == "timeout":
            raise subprocess.TimeoutExpired("modal", 1)
        return tmp_path / "clip.mp4" if got == "ok" else None

    def rescue(shot_dir, s, bad, entry):
        assert bad == BAD
        log.append("mend")
        return list(mended)
    monkeypatch.setattr(cinema.shutil, "which", lambda n: n)
    monkeypatch.setattr(cinema, "_modal_ready", lambda: True)
    monkeypatch.setattr(cinema, "_recipes", lambda: [])
    monkeypatch.setattr(cinema, "RENDERER", renderer)
    monkeypatch.setattr(cinema, "_build_one", lambda *a: (True, "", 1))
    monkeypatch.setattr(cinema, "text_gate", lambda *a: [])
    monkeypatch.setattr(cinema, "pop_gate", lambda *a: [])
    monkeypatch.setattr(cinema, "_render_shot", render)
    monkeypatch.setattr(cinema, "_rescue_text", rescue)
    monkeypatch.setattr(cinema, "_past", lambda m: late and bool(log))
    cinema.build(ep)
    return files["cinema/results.json"][sid], log


@pytest.mark.parametrize("sid", ["intro1", "s01", "outro"])
def test_bad_text_is_mended_before_the_second_render(tmp_path, monkeypatch, sid):
    """In Cycles again: that is where the mended text was tested."""
    entry, log = _build(tmp_path, monkeypatch, sid, ["bad text", "ok"])
    assert log == ["cycles", "mend", "cycles"] and entry["ok"]


def test_never_more_than_two_full_renders_for_bad_text(tmp_path, monkeypatch):
    entry, log = _build(tmp_path, monkeypatch, "s01", ["bad text", "bad text"])
    assert log == ["cycles", "mend", "cycles"] and not entry["ok"]
    entry, log = _build(tmp_path, monkeypatch, "s01", ["bad text", "bad text"], renderer="eevee")
    assert log == ["eevee", "mend", "eevee"] and not entry["ok"]


def test_text_that_could_not_be_mended_still_gets_the_eevee_render(tmp_path, monkeypatch):
    """Its light is another: the text may well read there."""
    entry, log = _build(tmp_path, monkeypatch, "outro", ["bad text", "ok"], mended=BAD)
    assert log == ["cycles", "mend", "eevee"] and entry["ok"]
    entry, log = _build(tmp_path, monkeypatch, "outro", ["bad text", "ok"], late=True)   # (no time left to mend it)
    assert log == ["cycles", "eevee"] and entry["ok"]


def test_a_shot_cycles_could_not_render_is_mended_in_eevee(tmp_path, monkeypatch):
    entry, log = _build(tmp_path, monkeypatch, "outro", ["timeout", "bad text", "ok"])
    assert log == ["cycles", "eevee", "mend", "eevee"] and entry["ok"]   # (not through Cycles again)
