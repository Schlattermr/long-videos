#!/usr/bin/env python3
"""The checks git runs here (pre-commit, commit-msg and pre-push link to this file). Turned on once per clone:

    git config core.hooksPath .githooks

1. Nothing that names the channel goes into this public repository. The words themselves are read from the private
   repository checked out beside this one (or in private/), never written here: the channel's name and niche
   (settings.env) and every episode's title, topic and slug (state/episodes.json).
2. The Python files of a commit pass Ruff, and Remotion's TypeScript passes the type check."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = next((p for p in (ROOT.parent / f"{ROOT.name}-private", ROOT / "private") if (p / "settings.env").exists()), None)
TSC = ROOT / "remotion" / "node_modules" / ".bin" / "tsc"
TSC_FLAGS = "--noEmit --jsx react-jsx --module esnext --moduleResolution bundler --target es2022 --skipLibCheck --strict".split()


def git(*args) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, errors="replace")
    if r.returncode:
        sys.exit(f"Stopped: git {args[0]} failed, so nothing could be checked: {r.stderr.strip()}")
    return r.stdout


def private_words() -> list:
    env = dict(re.findall(r"^([A-Z_]+)=(.*)$", (PRIVATE / "settings.env").read_text(), re.M))
    words = [env.get("CHANNEL_HASHTAG", "").strip("# "), env.get("NICHE", ""), env.get("BREAKOUT_SEARCHES", "")]
    episodes = PRIVATE / "state" / "episodes.json"
    for e in json.loads(episodes.read_text()) if episodes.exists() else []:
        words += [e.get("title", ""), e.get("topic", ""), e.get("slug", "")]
    return [w.strip().lower() for w in words if len(w.strip()) > 4]


def keep_private(what: str, text: str):
    if not PRIVATE:
        print(f"Not checked for private words ({what}): the private repository isn't checked out beside this one.", file=sys.stderr)
        return
    hit = next((w for w in private_words() if w in text.lower()), None)
    if hit:
        sys.exit(f"Blocked: {what} would put \"{hit}\" in the public repository. Use a neutral example here.")


def added(diff: str) -> str:
    """The lines a diff adds, the names of its files included."""
    return "\n".join(line for line in diff.splitlines() if line.startswith("+"))


def check_code(files: list):
    bad = ""
    if shutil.which("ruff"):
        for f in files:
            if f.endswith(".py"):   # as it is staged, which may not be what is on the disk
                r = subprocess.run(["ruff", "check", "--no-cache", "--output-format", "concise", "--stdin-filename", f, "-"],
                                   cwd=ROOT, input=git("show", f":{f}"), capture_output=True, text=True)
                bad += r.stdout + r.stderr if r.returncode else ""
    if TSC.exists() and any(re.match(r"remotion/src/.*\.tsx?$", f) for f in files):
        r = subprocess.run([str(TSC), *TSC_FLAGS, *map(str, sorted((ROOT / "remotion" / "src").rglob("*.ts*")))],
                           cwd=ROOT / "remotion", capture_output=True, text=True)
        bad += r.stdout + r.stderr if r.returncode else ""
    if bad:
        sys.exit("Blocked: the code check failed.\n" + bad[-3000:])


def main():
    hook = Path(sys.argv[0]).name
    if hook == "pre-commit":
        keep_private("this commit", git("diff", "--cached", "--name-only") + added(git("diff", "--cached")))
        check_code(git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines())
    elif hook == "commit-msg":
        keep_private("the commit message", Path(sys.argv[1]).read_text(errors="replace"))
    elif hook == "pre-push":   # what the two above didn't see: commits made without them
        for line in sys.stdin.read().splitlines():
            ref, sha, *_ = line.split()
            if set(sha) != {"0"}:   # (all zeros: a branch being deleted)
                new = [sha, "--not", f"--remotes={sys.argv[1]}"]
                keep_private("this push", ref + git("log", "--format=%B", *new) + added(git("log", "-p", "--format=", *new)))


main()
