"""The last steps of a run: the thumbnail and description as published, the release, the post (no network: gh and Zernio are stubbed)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from longform import llm, package, photos, zernio_post
from longform.episode import Episode
from test_review_packaging_posting import _step, runner  # noqa: F401  (runner: a fixture)

ROOT = Path(__file__).resolve().parent.parent
TITLE = """The "Free" Shop: $HOME, `id` & 9 It's 💸"""


# ------------------------------------------------------------ thumbnail and description

def _box(th):
    side = {"side": th["side"], "text": "."}
    diff = ImageChops.difference(package.compose(None, th, "t", "#e8b04a", "#808080"), package.compose(None, side, "t", "#e8b04a", "#808080"))
    return diff.convert("L").point(lambda v: 255 * (v > 60)).getbbox()


@pytest.mark.parametrize("number", ["$4.2 BILLION", "1,200,000", "$12B TO $0"])
def test_a_long_number_leaves_the_subjects_side_of_the_thumbnail_free(number):
    assert _box({"number": number, "text": "GONE", "side": "left"})[2] < 720
    assert _box({"number": number, "text": "GONE", "side": "right"})[0] > 560


def test_the_episodes_own_photo_is_looked_at_before_it_goes_on_the_thumbnail(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("x")
    for n in ("a", "b"):
        Image.new("RGB", (64, 36)).save(ep.path("media", f"{n}.jpg"))
    ep.save("media/index.json", {"1": None, "2": {"file": "media/a.jpg", "query": "a harbour"}, "3": {"file": "media/b.jpg", "query": "the shop"}})
    monkeypatch.setattr(photos, "search", lambda *a, **k: [])
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "image_block", lambda f: {"type": "text", "text": str(f)})
    said = []
    monkeypatch.setattr(llm, "ask_json", lambda s, blocks, **k: (said.append(str(blocks)), answer)[1])
    answer = {"pick": 2, "fits": True}
    assert package._background(ep, {"title": "T"}, {"photo_query": "shop"}, 1) == ep.dir / "media/b.jpg" and "a harbour" in said[0]
    answer = {"pick": 1, "fits": False}
    assert package._background(ep, {"title": "T"}, {"photo_query": "shop"}, 1) is None
    monkeypatch.setattr(llm, "available", lambda: False)
    assert package._background(ep, {"title": "T"}, {"photo_query": "shop"}, 1) == ep.dir / "media/a.jpg"


def test_the_description_has_links_only_and_no_working_notes(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("x")
    ep.save("script.json", {"title": "T", "description_hook": "A shop **lost** it all (f3). Here is how.", "tags": "one shop, a loss",
                            "chapters": [{"title": "", "beats": [{"id": "a", "say": "hi", "facts": []}]}]})
    ep.save("timeline.json", [{"id": "a", "chapter": 0, "start": 0, "seconds": 20}])
    urls = ["not available", "https://example.org/a_(b)", "https://example.org/a_(b) (paywalled)", "www.example.org/c", None, 5]
    ep.save("research.json", {"facts": [{"id": f"f{i}", "source": f"S{i}", "url": u} for i, u in enumerate(urls)]})
    text = package.description(ep, "music")
    assert text.startswith("A shop lost it all. Here is how.\n")
    assert text.split("Sources:\n")[1].split("\n\n")[0] == "- S1: https://example.org/a_(b)\n- S3: www.example.org/c"
    assert text.endswith("#OneShop #ALoss")
    assert package._listed("#One #Two") == ["One", "Two"] and package._listed(None) == []


# ------------------------------------------------------------ posting

@pytest.mark.parametrize("status,ends", [("scheduled", "kept"), ("published", "kept"), ("failed", "posted"), ("cancelled", "posted"), (404, "stopped")])
def test_a_scheduled_post_that_never_went_out_can_be_posted_again(tmp_path, monkeypatch, status, ends):
    (tmp_path / "meta.json").write_text(json.dumps({"episode": "e", "title": "T", "seconds": 1}))
    (tmp_path / "episode.mp4").write_bytes(b"v")
    record = tmp_path / "zernio-post.json"
    record.write_text(json.dumps({"postId": "p1", "scheduledFor": "2027-01-01T15:00:00-06:00"}))
    for k, v in {"ZERNIO_API_KEY": "k", "EPISODE_DIR": str(tmp_path), "POST_AT": "now"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("POSTED_FILE", raising=False)
    monkeypatch.setattr(zernio_post, "youtube_account", lambda *a: {"id": "a", "displayName": "C"})
    monkeypatch.setattr(zernio_post, "upload", lambda *a: "url")
    ids, sent = [], []

    def call(method, path, key, **kw):
        if path == "/posts/p1":
            if status == 404:
                raise zernio_post.ZernioError("gone", 404, "post_not_found")
            return {"id": "p1", "status": status}
        if method == "GET":
            ids.append(kw["params"]["externalId"])
            return {"data": [{"id": "p1", "status": status, "externalId": ids[0]}] if ids[-1] == ids[0] else []}
        sent.append(kw["json"])
        return 201, {}, {"id": "p2"}
    monkeypatch.setattr(zernio_post, "_call", call)
    if ends == "stopped":
        with pytest.raises(SystemExit, match="no longer has"):
            zernio_post.main()
    else:
        assert zernio_post.main() == 0
    assert len(sent) == (ends == "posted") and json.loads(record.read_text())["postId"] == ("p2" if sent else "p1")


# ------------------------------------------------------------ the workflow's last steps, run with a stand-in gh

@pytest.fixture
def finish(tmp_path):
    """The finish job's folder: a finished episode, private/ cloned from a local 'GitHub', and gh keeping releases in a folder."""
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin/gh"
    gh.write_text(f"""#!{sys.executable}
import json, os, pathlib, shutil, sys
a, home = sys.argv[1:], pathlib.Path({str(tmp_path)!r})
rel, log = home / "releases" / a[2], home / "gh.log"
with log.open("a") as f: f.write(json.dumps(a) + "\\n")
opt = lambda n: a[a.index(n) + 1] if n in a else None
if a[1] == "view":
    if not rel.exists(): sys.exit("release not found")
    if "body" in a: print((rel / "body").read_text())
    sys.exit()
if a[1] == "create": rel.mkdir(parents=True)
if a[1] in ("create", "upload"):
    fails = home / "drop"
    for x in a[3:]:
        if x.startswith("--"): break
        if fails.exists() and "episode.mp4" in x:
            n = int(fails.read_text()) - 1
            fails.write_text(str(n)) if n else fails.unlink()
            sys.exit("connection reset")
        shutil.copy(x, rel)
if opt("--title"): (rel / "title").write_text(opt("--title"))
if opt("--notes-file"): (rel / "body").write_text(pathlib.Path(opt("--notes-file")).read_text())
""")
    (tmp_path / "bin/sleep").write_text("#!/bin/bash\nexit 0\n")
    (tmp_path / "bin/python").write_text(f'#!/bin/bash\nif [ "$3" = longform.zernio_post ]; then echo "$POST_AT" > {tmp_path}/posted; exit ${{POST_RC:-0}}; fi\nexec {sys.executable} "$@"\n')
    for f in (tmp_path / "bin").iterdir():
        f.chmod(0o755)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": str(tmp_path / "cfg"), "PATH": f"{tmp_path}/bin:{os.environ['PATH']}", "PYTHONPATH": str(ROOT),
           "EPISODES_DIR": str(tmp_path / "episodes"), "STATE_DIR": str(tmp_path / "private/state"), "SLUG": "e1", "GITHUB_STEP_SUMMARY": str(tmp_path / "sum"),
           "MODE": "schedule", "AUTO_POST": "", "ZERNIO_API_KEY": "k", "POST_TIME": "15:00", "HOLD_ON_VISUAL_PROBLEMS": "true", "VISUAL_CHECK": ""}
    final = tmp_path / "episodes/e1/final"
    final.mkdir(parents=True)
    for n in ("episode.mp4", "thumbnail.png", "thumbnail-2.png", "captions.srt", "script.md"):
        (final / n).write_text(n)
    (final / "description.txt").write_text("Costs $5 `x`")
    (final / "thumbs.json").write_text("{}")
    (final / "meta.json").write_text(json.dumps({"title": TITLE, "title_options": ["B"], "tags": ["a b", "c"]}))
    (tmp_path / "episodes/e1/script.json").write_text(json.dumps({"title": TITLE, "chapters": []}))
    (final / "visual-check.json").write_text(json.dumps({"checked": 9, "problems": []}))

    def sh(cmd, **extra):
        return subprocess.run(["bash", "-e", "-c", cmd], cwd=tmp_path, env={**env, **extra}, capture_output=True, text=True)
    r = sh("""git config --global user.name t; git config --global user.email t@t; git config --global init.defaultBranch main
        git config --global commit.gpgsign false; git init -q --bare hub.git; git clone -q hub.git private; cd private
        mkdir -p state work/e1 takes/e1; echo e1 > work/next; echo p > work/e1/script.json; echo t > takes/e1/script.json
        git add .; git commit -qm seed; git push -q; echo new > state/episodes.json""")
    assert r.returncode == 0, r.stderr
    sh.dir, sh.final, sh.release = tmp_path, final, tmp_path / "releases/episode-e1"
    return sh


@pytest.mark.parametrize("drops,ok", [(0, True), (2, True), (3, False)])
def test_a_dropped_upload_does_not_lose_the_finished_video(finish, drops, ok):
    if drops:
        (finish.dir / "drop").write_text(str(drops))
    r = finish(_step("make-episode.yml", "Publish for review"))
    kept = finish("git -C hub.git ls-tree -r --name-only main").stdout
    if not ok:   # the plan stays, so part = make goes on with this episode
        assert r.returncode == 1 and "::error::" in r.stdout and "work/next" in kept
        return
    assert r.returncode == 0, r.stdout + r.stderr
    assert (finish.release / "title").read_text() == TITLE and (finish.release / "episode.mp4").exists()
    notes = (finish.release / "body").read_text()
    assert TITLE in notes and "Costs $5 `x`" in notes and "a b, c" in notes
    assert "work/" not in kept and "takes/e1/final/thumbs.json" in kept and "state/episodes.json" in kept
    assert sum('"create"' in x for x in (finish.dir / "gh.log").read_text().splitlines()) == 1   # one draft, filled up


@pytest.mark.parametrize("mode,auto,posted", [("schedule", "", "15:00"), ("now", "", "now"), ("auto", "true", "15:00"), ("auto", "", None), ("no", "true", None)])
def test_when_the_run_posts(finish, mode, auto, posted):
    finish("mkdir -p releases/episode-e1; echo notes > releases/episode-e1/body")
    (finish.final / "zernio-post.json").write_text(json.dumps({"scheduledFor": "2026-12-31T15:00:00-06:00"}))
    r = finish(_step("make-episode.yml", "Post to YouTube (Zernio)"), MODE=mode, AUTO_POST=auto)
    assert r.returncode == 0, r.stdout + r.stderr
    p = finish.dir / "posted"
    assert (p.read_text().strip() if p.exists() else None) == posted
    body = (finish.release / "body").read_text()
    assert body.startswith("notes") and ("scheduled for" in body) == bool(posted)


@pytest.mark.parametrize("check", [None, {"checked": 0}, {"checked": 9, "failed": "x"}, {"checked": 9, "problems": [{"severity": "serious"}]}])
def test_a_video_nobody_could_check_is_held(finish, check):
    finish("mkdir -p releases/episode-e1; echo notes > releases/episode-e1/body")
    (finish.final / "visual-check.json").unlink() if check is None else (finish.final / "visual-check.json").write_text(json.dumps(check))
    r = finish(_step("make-episode.yml", "Post to YouTube (Zernio)"))
    assert r.returncode == 0 and not (finish.dir / "posted").exists() and "held." in (finish.release / "body").read_text()


def test_the_record_is_kept_when_the_post_ends_in_an_error(finish):
    finish("mkdir -p releases/episode-e1; echo notes > releases/episode-e1/body")
    (finish.final / "zernio-post.json").write_text(json.dumps({"scheduledFor": "now"}))
    r = finish(_step("make-episode.yml", "Post to YouTube (Zernio)"), POST_RC="1")
    assert r.returncode == 1 and (finish.release / "zernio-post.json").exists()


# ------------------------------------------------------------ going on after a failure

def test_the_same_run_on_a_later_day_goes_on_with_its_takes(runner):  # noqa: F811
    runner("mkdir -p private/takes/2020-01-01-7/audio; echo s > private/takes/2020-01-01-7/script.json")
    r = runner(_step("make-episode.yml", "Script, voice, photos, timeline"))
    assert r.returncode == 0 and "Going on with 2020-01-01-7" in r.stdout and "slug=2020-01-01-7" in (runner.dir / "out").read_text()


def test_paid_3d_shots_are_found_after_a_second_failure(runner):  # noqa: F811
    """old failed with its shots saved; its redo failed before any Blender job: the redo of that one still gets old's shots."""
    fetch, keep = (_step("make-episode.yml", n) for n in ("Fetch the 3D shots an earlier run paid for", "Keep the voice takes privately"))
    gh = runner.dir / "bin/gh"
    gh.write_text("""#!/bin/bash
        if [ "$3" != shots-old ]; then echo "release not found" >&2; exit 1; fi
        [ "$2" = view ] || cp shots.tar "$RUNNER_TEMP/shots.tar"\n""")
    gh.chmod(0o755)
    runner("mkdir -p s01; echo clip > s01/clip.mp4; tar -cf shots.tar s01")
    env = {"RUNNER_TEMP": str(runner.dir / "tmp"), "PRIVATE": "p", "PART": "all"}
    (runner.dir / "tmp").mkdir()
    for prev, now in (("old", "redo-1"), ("redo-1", "redo-2"), ("redo-2", "redo-3")):
        r = runner(fetch, REUSE=prev, **env)
        assert r.returncode == 0 and "Found 1 finished 3D shots of old" in r.stdout, (prev, r.stdout + r.stderr)
        made = f"mkdir -p episodes/{now}/audio; echo s > episodes/{now}/script.json; echo a > episodes/{now}/audio/take-00.raw.mp3\n"
        r = runner(made + keep.replace("${{ steps.prep.outputs.slug }}", now).replace("${{ steps.prep.outcome }}", "failure"))
        assert r.returncode == 0 and f"reuse = {now}" in r.stdout, r.stdout + r.stderr
        runner("rm -rf saved-shots")
    r = runner(fetch, **env)   # a whole new episode is not given the planned one's shots, nor stopped for them
    assert r.returncode == 0 and "new episode" in r.stdout and not (runner.dir / "saved-shots").exists()


@pytest.mark.parametrize("beats,used", [(["b1"], True), (["b2"], False)])
def test_the_finish_takes_paid_shots_from_their_saved_copy(finish, beats, used):
    plan = lambda b: json.dumps({"shots": [{"id": "s01", "beats": b}]})  # noqa: E731
    d = finish.dir / "episodes/e1/cinema"
    d.mkdir()
    (d / "plan.json").write_text(plan(["b1"]))
    save = finish.dir / "save/s01"
    save.mkdir(parents=True)
    (save / "clip.mp4").write_text("clip")
    (save.parent / "plan.json").write_text(plan(beats))
    (finish.dir / "bin/gh").write_text('#!/bin/bash\ntar -cf "$RUNNER_TEMP/shots.tar" -C save .\n')
    (finish.dir / "tmp").mkdir()
    r = finish(_step("make-episode.yml", "Fetch the finished 3D shots from their saved copy"), RUNNER_TEMP=str(finish.dir / "tmp"), PRIVATE="p")
    assert r.returncode == 0 and (d / "s01/clip.mp4").exists() == used and ("::warning::" in r.stdout) != used, r.stdout + r.stderr
