"""Packaging, posting, Claude calls, settings and the workflows' shell steps (no network: everything is stubbed)."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import requests
from PIL import Image, ImageChops

from longform import config, llm, package, photos, zernio_post
from longform.episode import Episode

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------ thumbnails

def _changed(th):
    """The box the words and number cover, on a plain background."""
    img = package.compose(None, th, "Why Did a Shop Sell for $1 Billion?", "#e8b04a", "#808080")
    plain = package.compose(None, {"text": ".", "side": th.get("side")}, "x", "#e8b04a", "#808080")
    diff = ImageChops.difference(img, plain).convert("L").point(lambda v: 255 * (v > 60))
    return diff


@pytest.mark.parametrize("style", list(package.STYLES))
@pytest.mark.parametrize("side", ["left", "right"])
def test_words_stay_in_the_frame_and_off_the_duration_badge(style, side):
    th = {"number": "$12B", "text": "SUPERMARKET BANKRUPTCIES EXPLAINED", "side": side, "style": style}
    diff = _changed(th)
    x0, y0, x1, y1 = diff.getbbox()
    assert y1 < 712 and x0 > 8 and x1 < 1272
    if side == "right":   # YouTube draws the video's length in the bottom right corner
        assert diff.crop((1120, 645, 1280, 720)).getbbox() is None


def test_long_number_shrinks_to_the_frame():
    x0, _, x1, _ = _changed({"number": "$1,400,000,000,000", "text": "GONE", "style": "yellow_text"}).getbbox()
    assert x0 > 8 and x1 < 1272


def test_blank_words_fall_back_to_the_title():
    package.compose(None, {"number": "$1", "text": "   "}, "A Title", "#fff")   # used to crash


def test_a_photo_only_on_the_thumbnail_is_credited(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("x")
    ep.save("script.json", {"title": "T", "description_hook": "H", "thumbnail": {"kind": "photo", "text": "GONE"},
                            "chapters": [{"title": "", "beats": [{"id": "a", "say": "hi", "facts": []}]}]})
    ep.save("research.json", {"facts": []})
    ep.save("timeline.json", [{"id": "a", "chapter": 0, "start": 0, "seconds": 20}])
    pic = tmp_path / "p.jpg"
    Image.new("RGB", (640, 360), "red").save(pic)
    cand = {"title": "A shop", "creator": "Ann", "license": "CC BY 2.0", "landing": "https://example.org/shop"}
    monkeypatch.setattr(photos, "search", lambda *a, **k: [cand])
    monkeypatch.setattr(photos, "download", lambda c, d: pic)
    monkeypatch.setattr(llm, "available", lambda: False)
    for _ in range(2):   # the second time from the saved thumbnails, as a reuse run does
        package.thumbnail(ep, {})
        assert "by Ann, CC BY 2.0: https://example.org/shop" in package.description(ep, "music")


# ------------------------------------------------------------ description

def test_chapters_last_at_least_ten_seconds_the_last_one_too(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("x")
    ep.save("script.json", {"chapters": [{"title": ""}, {"title": "One\nline"}, {"title": "Two"}, {"title": "End"}]})
    ep.save("timeline.json", [{"chapter": c, "start": s, "seconds": d} for c, s, d in
                              [(0, 0, 12), (1, 12, 30), (2, 42, 20), (3, 62, 6)]])
    assert package.chapters(ep) == [(0.0, "Intro"), (12, "One line"), (42, "Two")]


def test_hashtags_keep_accented_letters():
    assert package.hashtags({"hashtags": ["Nestlé", "Citroën story"]})[:2] == ["Nestlé", "CitroënStory"]
    assert package.hashtags({"tags": None}) is not None


def test_description_is_cut_by_bytes_at_a_line():
    text = "\n".join(["é" * 100] * 40)
    cut = zernio_post._fit(text)
    assert len(cut.encode()) <= 5000 and set(cut.split("\n")) == {"é" * 100}


# ------------------------------------------------------------ posting

class _Reply:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.headers, self.text = status, body, {}, "page"

    def json(self):
        if self._body is None:
            raise ValueError
        return self._body


def test_a_timeout_or_gateway_page_is_retried_with_the_same_key(monkeypatch):
    seen, answers = [], [requests.Timeout("slow"), _Reply(502), _Reply(201, {"id": "p1"})]

    def request(method, url, headers=None, **kw):
        seen.append(headers["Idempotency-Key"])
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(zernio_post.requests, "request", request)
    monkeypatch.setattr(zernio_post.time, "sleep", lambda s: None)
    assert zernio_post._call("POST", "/posts", "k", headers={"Idempotency-Key": "one"}) == {"id": "p1"}
    assert seen == ["one"] * 3


def test_a_dropped_upload_starts_again(tmp_path, monkeypatch):
    f, sent = tmp_path / "v.mp4", []
    f.write_bytes(b"video")
    monkeypatch.setattr(zernio_post, "_call", lambda *a, **k: {"uploadUrl": "u", "id": "1", "url": "public"})
    monkeypatch.setattr(zernio_post.time, "sleep", lambda s: None)

    def put(url, data=None, **kw):
        sent.append(data.read())
        if len(sent) == 1:
            raise requests.ConnectionError("dropped")
        return _Reply(200, {})
    monkeypatch.setattr(zernio_post.requests, "put", put)
    assert zernio_post.upload(f, "video/mp4", "k") == "public" and sent == [b"video"] * 2


def test_a_failed_publish_can_be_posted_again_and_a_good_one_cannot(tmp_path, monkeypatch):
    (tmp_path / "meta.json").write_text(json.dumps({"title": "T", "seconds": 1}))
    (tmp_path / "episode.mp4").write_bytes(b"v")
    for k, v in {"ZERNIO_API_KEY": "k", "EPISODE_DIR": str(tmp_path), "POST_AT": "now"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("POSTED_FILE", raising=False)
    monkeypatch.setattr(zernio_post, "youtube_account", lambda *a: {"id": "a", "displayName": "C"})
    monkeypatch.setattr(zernio_post, "upload", lambda *a: "url")
    monkeypatch.setattr(zernio_post, "already_there", lambda *a: None)
    keys, ends = [], ["failed", "failed", "succeeded"]
    monkeypatch.setattr(zernio_post, "create_post", lambda key, body, idem: (keys.append(idem), ("p", "job"))[1])
    monkeypatch.setattr(zernio_post, "wait_for_job", lambda *a: ends.pop(0))
    assert [zernio_post.main() for _ in range(4)] == [1, 1, 0, 0]
    assert len(keys) == 3 == len(set(keys))   # a new key each time, and nothing sent once it is up


def test_review_hours_are_real_hours_when_the_clocks_change():
    tz = ZoneInfo("America/Chicago")
    now = datetime(2026, 3, 7, 21, 0, tzinfo=tz)   # the clocks go forward that night
    t = zernio_post.when("15:00", tz, 18, now)
    assert (t.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds() >= 18 * 3600


# ------------------------------------------------------------ Claude calls

def test_parse_json_takes_the_answer_not_a_piece_of_it():
    assert llm.parse_json('2 problems found:\n{"a": 1}') == {"a": 1}
    assert llm.parse_json('[1] says so. {"x": [1, 2]}') == {"x": [1, 2]}
    assert llm.parse_json('Here: [{"a": 1}, {"b": 2}]') == [{"a": 1}, {"b": 2}]
    assert llm.parse_json('{"a": 1}\nA note.') == {"a": 1}
    for cut in ('{"chapters": [{"a": 1}, {"b": 2}, {"c": "x', 'Sure:\n[{"a": 1}, {"b":', "null"):
        with pytest.raises(ValueError):
            llm.parse_json(cut)


def test_two_failures_do_not_give_up_on_claude_code_without_an_api_key(monkeypatch):
    monkeypatch.setattr(llm, "LLM_BACKEND", "auto")
    monkeypatch.setattr(llm, "_claude_bin", lambda: "/bin/claude")
    monkeypatch.setattr(llm, "_cc_failures", 2)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "t")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert [n for n, _ in llm._backends()] == ["Claude Code"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert [n for n, _ in llm._backends()] == ["API"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(llm, "LLM_BACKEND", "api")   # forced to a way that isn't set up
    assert not llm.available()


def test_blank_settings_count_as_unset():
    import re
    names = re.findall(r'getenv\("(\w+)"', Path(config.__file__).read_text())
    r = subprocess.run([sys.executable, "-c", "from longform import config as c; print(c.TARGET_MINUTES, c.CLAUDE_MODEL_PLAN, c.VOICE)"],
                       cwd=ROOT, env={**os.environ, **{n: "" for n in names}}, capture_output=True, text=True)
    assert r.stdout.split() == ["14.0", "claude-opus-5-6", "en-US-ChristopherNeural"], r.stderr


# ------------------------------------------------------------ the workflows' shell

def _step(workflow, name):
    yaml = pytest.importorskip("yaml")
    jobs = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())["jobs"]
    return next(s["run"] for j in jobs.values() for s in j.get("steps", []) if s.get("name") == name)


@pytest.fixture
def runner(tmp_path):
    """A runner's folder: private/ cloned from a local 'GitHub', and python stubbed to log its arguments."""
    env = {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / "cfg"), "GITHUB_RUN_ID": "7", "PATH": f"{tmp_path}/bin:{os.environ['PATH']}",
           "GITHUB_OUTPUT": str(tmp_path / "out"), "TOPIC": "", "MACHINES": "2", "REUSE": "", "PART": "all"}
    (tmp_path / "bin").mkdir()

    def script(name, body):
        p = tmp_path / "bin" / name
        p.write_text("#!/bin/bash\n" + body)
        p.chmod(0o755)
    script("sleep", "exit 0\n")
    script("python", 'echo "$@" >> "%s/calls"\n[ "$1" = -c ] && { echo "[0]"; exit 0; }\n'
           '[ "$3" = takes ] && { echo "${HAVE-whole}"; exit 0; }\necho "no_new=$VOICE_NO_NEW" >> "%s/calls"\n'
           'mkdir -p "episodes/$6"; echo new > private/state/channel-stats.json; exit 0\n' % (tmp_path, tmp_path))

    def sh(cmd, cwd=tmp_path, **extra):
        return subprocess.run(["bash", "-e", "-c", cmd], cwd=cwd, env={**env, **extra}, capture_output=True, text=True)
    r = sh("""git config --global user.name t; git config --global user.email t@t; git config --global init.defaultBranch main
        git config --global commit.gpgsign false
        git init -q --bare hub.git; git clone -q hub.git seed; cd seed
        mkdir -p state work/planned takes/old/audio; echo old > state/channel-stats.json; echo planned > work/next
        echo plan > work/planned/script.json; echo take > takes/old/script.json; echo x > takes/old/audio/a.raw.mp3
        git add .; git commit -qm seed; git push -q; cd ..; git clone -q hub.git private""")
    assert r.returncode == 0, r.stderr
    sh.dir = tmp_path
    return sh


@pytest.mark.parametrize("part", ["auto", "make", "plan"])
def test_a_reuse_run_leaves_the_planned_episode_alone(runner, part):
    r = runner(_step("make-episode.yml", "Script, voice, photos, timeline"), PART=part, REUSE="old")
    assert r.returncode == 0, r.stderr
    calls = (runner.dir / "calls").read_text()
    assert "longform prepare" in calls and "longform plan" not in calls and "planned" not in calls
    assert not (runner.dir / "episodes/planned").exists()


def test_only_an_unfinished_episode_may_be_voiced_further(runner):
    step = _step("make-episode.yml", "Script, voice, photos, timeline")
    last = lambda: (runner.dir / "calls").read_text().split("no_new=")[-1].splitlines()[0]
    assert runner(step, REUSE="old", HAVE="part").returncode == 0 and last() == ""
    assert runner(step, REUSE="old", HAVE="whole").returncode == 0 and last() == "1"
    runner("mkdir -p private/state/scripts; echo {} > private/state/scripts/old.json")   # it was finished once
    assert runner(step, REUSE="old", HAVE="part").returncode == 0 and last() == "1"
    r = runner(step, REUSE="old", HAVE="")   # the takes don't fit
    assert r.returncode == 1 and "nothing was voiced" in r.stdout


@pytest.mark.parametrize("outcome", ["failure", "cancelled"])
def test_a_stopped_run_saves_its_takes_and_says_how_to_go_on(runner, outcome):
    keep = _step("make-episode.yml", "Keep the voice takes privately").replace("${{ steps.prep.outcome }}", outcome)
    made = """mkdir -p episodes/%s/audio; cd episodes/%s; echo s > script.json; echo a > audio/take-00.raw.mp3
        echo n > audio/take-01.raw.lost.json; cd ../..
        """   # one chapter voiced, one asked for when the run stopped
    r = runner(made % ("new", "new") + keep.replace("${{ steps.prep.outputs.slug }}", ""))   # (the slug not handed over)
    assert r.returncode == 0 and "::error::" in r.stdout and "reuse = new" in r.stdout, r.stdout + r.stderr
    assert "take-01.raw.lost.json" in runner("git -C hub.git ls-tree -r --name-only main takes/new").stdout
    assert "reuse = new" in runner("git -C hub.git log -1 --format=%b main").stdout
    assert runner("git -C hub.git show main:work/next").stdout == "planned\n"
    r = runner(_step("make-episode.yml", "Script, voice, photos, timeline"), REUSE="new", HAVE="part", GITHUB_RUN_ID="9")
    assert r.returncode == 0 and list(runner.dir.glob("episodes/*-9/audio/take-01.raw.lost.json"))
    r = runner(made % ("planned", "planned") + keep.replace("${{ steps.prep.outputs.slug }}", "planned"))
    assert "part = make" in r.stdout and "reuse =" not in r.stdout


def test_a_plan_that_cannot_be_saved_fails_the_run(runner):
    step = _step("make-episode.yml", "Script, voice, photos, timeline")
    assert runner(step, PART="plan").returncode == 0
    assert "go=false" in (runner.dir / "out").read_text()
    runner("git -C private remote set-url origin /nowhere")
    r = runner(step, PART="plan", GITHUB_RUN_ID="8")
    assert r.returncode == 1 and "Could not save the plan" in r.stdout


def test_voice_takes_are_saved_though_the_run_changed_the_state(runner):
    step = _step("make-episode.yml", "Keep the voice takes privately").replace("${{ steps.prep.outputs.slug }}", "new").replace("${{ steps.prep.outcome }}", "success")
    r = runner("""mkdir -p episodes/new/audio; cd episodes/new; echo s > script.json
        echo a > audio/take-00.raw.mp3; echo j > audio/take-00.raw.json; cd ../..
        echo changed > private/state/channel-stats.json   # what refresh_stats does
        cd seed; echo other > logs; git add logs; git commit -qm other; git push -q; cd ..   # and another run pushed
        """ + step)
    assert r.returncode == 0 and "::warning::" not in r.stdout, r.stdout + r.stderr
    assert "takes/new/audio/take-00.raw.mp3" in runner("git -C hub.git ls-tree -r --name-only main").stdout


def test_private_settings_with_a_digit_in_the_name_are_loaded():
    for name in ("make-episode.yml",):
        line = _step(name, "Load the private settings")
        pattern = line.split("'")[1]
        r = subprocess.run(["grep", "-E", pattern], input="X264_PRESET=fast\nNICHE=a b\n# note\n", capture_output=True, text=True)
        assert r.stdout == "X264_PRESET=fast\nNICHE=a b\n"
