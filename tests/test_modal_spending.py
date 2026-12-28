"""The log tells about how much Modal credit the 3D shots used."""
import importlib.util
import json
import subprocess
import sys
import types

import pytest

from longform import cinema
from longform.config import ROOT


class _Modal:
    def __init__(self, **res):
        self.res = {"returncode": 0, "stdout": "", "stderr": "", "timeout": False, "outputs": {}, **res}

    def remote(self, *a):
        return self.res


def _shot(tmp_path, name="s01"):
    d = tmp_path / "cinema" / name
    d.mkdir(parents=True)
    (d / "shot.json").write_text('{"frames": 90}')
    return d


def test_every_run_is_counted_by_shot_and_kind(tmp_path, monkeypatch):
    a, b = _shot(tmp_path), _shot(tmp_path, "s02")
    monkeypatch.setattr(cinema, "_modal_blender", lambda: _Modal(seconds=360, usd=.10))
    cinema.run_blender(a, "still", "x")
    cinema.run_blender(a, "render", "x", extra={"CINEMA_SCALE": "25"})
    cinema.run_blender(a, "render", "x")
    cinema.run_blender(b, "render", "x")
    folder = tmp_path / "cinema"
    usd, hours, parts = cinema.spending(folder)
    assert round(usd, 2) == .40 and round(hours, 2) == .40 and parts.startswith("final renders $0.20")
    assert round(cinema.spending(folder, "s01")[0], 2) == .30 and "previews $0.10" in cinema.spending(folder, "s01")[2]
    assert round(cinema.spending(folder, skip=3)[0], 2) == .10
    with open(folder / cinema.SPEND, "a") as f:
        f.write('{"shot": "s0')   # a job stopped mid-line
    assert round(cinema.spending(folder)[0], 2) == .40


def test_a_run_that_ran_out_its_time_was_paid_for_too(tmp_path, monkeypatch):
    d = _shot(tmp_path)
    monkeypatch.setattr(cinema, "_modal_blender", lambda: _Modal(seconds=1500, usd=.37, timeout=True))
    with pytest.raises(subprocess.TimeoutExpired):
        cinema.run_blender(d, "render", "x")
    assert round(cinema.spending(tmp_path / "cinema")[0], 2) == .37


def test_no_price_told_says_nothing(tmp_path, monkeypatch):
    d = _shot(tmp_path)
    monkeypatch.setattr(cinema, "_modal_blender", lambda: _Modal())
    cinema.run_blender(d, "render", "x")
    assert cinema.spending(tmp_path / "cinema") == (0, 0, "")


def test_the_machine_reports_its_time_and_price(tmp_path, monkeypatch):
    class Any:
        def __getattr__(self, k):
            return lambda *a, **kw: (lambda f: f) if k == "function" else self
    monkeypatch.setitem(sys.modules, "modal", types.SimpleNamespace(Image=Any(), App=lambda *a, **k: Any(), Retries=lambda **k: None))
    monkeypatch.delenv("CINEMA_MODAL_GPU", raising=False)
    spec = importlib.util.spec_from_file_location("modal_render", ROOT / "blender" / "modal_render.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert .85 < m.USD_PER_S * 3600 < .95   # an L4 machine, about 90 cents an hour
    m._since -= 100   # it has been up for 100 s
    d = tmp_path / "run"
    r = m.blender({str(d / "b.py"): b"print('hi')"}, str(d / "b.py"), str(d), {}, 60)
    assert r["returncode"] == 0 and 102 <= r["seconds"] < 115 and abs(r["usd"] - r["seconds"] * m.USD_PER_S) < 1e-3
    again = m.blender({str(d / "b.py"): b"print('hi')"}, str(d / "b.py"), str(d), {}, 60)
    assert again["seconds"] < 15   # the same machine's next run doesn't pay for the first again
    json.dumps(again["usd"])


def test_the_count_goes_on_from_job_to_job():
    assert "episodes/*/cinema/modal.jsonl" in (ROOT / ".github" / "workflows" / "cinema.yml").read_text()


def test_the_log_tells_each_shot_and_the_total(tmp_path, monkeypatch, capsys):
    files = {"cinema/plan.json": {"shots": [{"id": f"s{k:02d}", "title": "T", "frames": 90, "beats": []} for k in (1, 2)]}}
    ep = type("Ep", (), {"dir": tmp_path, "has": lambda s, n: n in files, "load": lambda s, n: files[n],
                         "save": lambda s, n, d: files.__setitem__(n, json.loads(json.dumps(d))),
                         "path": lambda s, *p: (tmp_path.joinpath(*p).parent.mkdir(parents=True, exist_ok=True), tmp_path.joinpath(*p))[1]})()
    monkeypatch.setattr(cinema.shutil, "which", lambda n: n)
    monkeypatch.setattr(cinema, "_modal_ready", lambda: True)
    monkeypatch.setattr(cinema, "_recipes", lambda: [])
    monkeypatch.setattr(cinema, "BUILDERS", 1)
    monkeypatch.setattr(cinema, "_modal_blender", lambda: _Modal(seconds=900, usd=.25))
    (tmp_path / "cinema").mkdir()
    (tmp_path / "cinema" / cinema.SPEND).write_text('{"shot": "intro1", "kind": "previews", "seconds": 3600, "usd": 1.0}\n')   # an earlier job's

    def built(ep, s, recipe, shot_dir, usage, wait):
        cinema.run_blender(shot_dir, "still", "x")
        return False, "not good enough", 1   # a shot that comes to nothing cost something too
    monkeypatch.setattr(cinema, "_build_one", built)
    cinema.build(ep)
    out = capsys.readouterr().out
    assert "s01: Modal about $0.25 (tests $0.25); the episode so far about $1.25" in out
    assert "have used about $1.50 of Modal credit: 1.5 machine hours, previews $1.00, tests $0.50. This job: about $0.50" in out
