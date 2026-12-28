"""Before an edit, a commit, a push or a gh call: nothing that names the channel goes into this public repository.

The words themselves are read from the private repository checked out beside this one (or in private/), never
written here: the channel's name and niche (settings.env) and every episode's title, topic and slug (state/episodes.json)."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = next((p for p in (ROOT.parent / f"{ROOT.name}-private", ROOT / "private") if (p / "settings.env").exists()), None)


def private_words() -> list:
    env = dict(re.findall(r"^([A-Z_]+)=(.*)$", (PRIVATE / "settings.env").read_text(), re.M))
    words = [env.get("CHANNEL_HASHTAG", "").strip("# "), env.get("NICHE", ""), env.get("BREAKOUT_SEARCHES", "")]
    episodes = PRIVATE / "state" / "episodes.json"
    for e in json.loads(episodes.read_text()) if episodes.exists() else []:
        words += [e.get("title", ""), e.get("topic", ""), e.get("slug", "")]
    return [w.strip().lower() for w in words if len(w.strip()) > 4]


def git(*args) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, errors="replace").stdout


def added(diff: str) -> str:
    return "\n".join(line for line in diff.splitlines() if line.startswith("+"))


def main():
    data = json.load(sys.stdin)
    args = data.get("tool_input") or {}
    command = args.get("command") or ""
    if command:
        if not re.search(r"\bgit\b.*\b(commit|push)\b|\bgh\b", command, re.S):
            return
        where = [("uncommitted changes", added(git("diff", "HEAD")))]
        where += [(f, f + "\n" + (ROOT / f).read_text(errors="ignore")) for f in git("ls-files", "-o", "--exclude-standard").splitlines()
                  if (ROOT / f).is_file()]
        where.append(("commits not on main yet", git("log", "--format=%B", "origin/main..HEAD") + added(git("log", "-p", "--format=", "origin/main..HEAD"))))
        # the command's own words (a commit message, a comment), unless it is about the private repository
        cwd = Path(data.get("cwd") or ROOT).resolve()
        if f"{ROOT.name}-private" not in command and not (PRIVATE and cwd.is_relative_to(PRIVATE.resolve())):
            where.append(("the command", command))
    else:
        file = Path(args.get("file_path") or "").resolve()
        if not file.is_relative_to(ROOT) or (PRIVATE and file.is_relative_to(PRIVATE.resolve())):
            return
        where = [("the edit", f"{file.name}\n{args.get('content') or ''}\n{args.get('new_string') or ''}")]
    if not PRIVATE:
        if command:
            print(json.dumps({"systemMessage": "Private-words check skipped: the private repository isn't checked out beside this one."}))
        return
    words = private_words()
    for name, text in where:
        hit = next((w for w in words if w in text.lower()), None)
        if hit:
            print(f"Blocked: {name} would put \"{hit}\" in the public repository {ROOT.name}. It belongs in the private one; "
                  "use a neutral example here.", file=sys.stderr)
            sys.exit(2)


main()
