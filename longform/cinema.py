"""Cinema shots: 3D shots built in Blender for this episode alone, after the cinema skill's method
(agree on a picture, build to it, prove it with a test frame, then render), run unattended.

  plan       (prepare, in the cloud) one Claude call picks the stretches of narration that get
             a shot and writes each one's brief; cinema/plan.json
  references (prepare, in the cloud) a Cloudflare reference frame per shot, within a budget;
             cinema/<shot>/reference.png
  build      (the "blender" job, on the self-hosted runner with the GPU) per shot, a lean Claude
             Code session writes cinema/<shot>/build.py with blender/kit.py, renders test frames
             with `python -m longform.cinema still`, compares them with the reference and fixes
             (at most CINEMA_FIX_ROUNDS times); then the shot is rendered and finished here into
             cinema/<shot>/clip.mp4. cinema/results.json keeps what each shot cost.
  splice     (finish) each delivered clip replaces its beats' picture in the rendered segments,
             so a shot that failed or never arrived keeps the beat's normal visuals.

Settings (environment / repository variables):
  CINEMA_SHOTS       shots per episode (0 = off; default 8)
  CINEMA_MIN_S/MAX_S a shot's length in seconds (6 / 12)
  CINEMA_IMAGES      Cloudflare images per episode at most (default 12: about 1,200 of the free
                     plan's 10,000 neurons a day)
  CINEMA_MODEL       the model that builds the shots (default sonnet)
  CINEMA_MAX_TURNS   Claude Code turns per shot at most (default 40)
  CINEMA_FIX_ROUNDS  test frames after the first (default 2)
  CINEMA_SAMPLES     EEVEE samples (default 32; haze raises it to 64)
  BLENDER_EXE        Blender (blender.exe), or a Python with the bpy module
  CINEMA_SKILL_DIR   the cinema skill's copy (default private/skills/cinema-skill), for its recipes
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .config import FPS, ROOT, STATE
from .episode import Episode, beat_id

KIT = ROOT / "blender"
SKILL = Path(os.getenv("CINEMA_SKILL_DIR") or ROOT / "private" / "skills" / "cinema-skill")
SHOTS = int(os.getenv("CINEMA_SHOTS", "8"))
MIN_S, MAX_S = float(os.getenv("CINEMA_MIN_S", "6")), float(os.getenv("CINEMA_MAX_S", "12"))
IMAGES = int(os.getenv("CINEMA_IMAGES", "12"))
MODEL = os.getenv("CINEMA_MODEL", "sonnet")
MAX_TURNS = int(os.getenv("CINEMA_MAX_TURNS", "40"))
FIX_ROUNDS = int(os.getenv("CINEMA_FIX_ROUNDS", "2"))
HISTORY = STATE / "cinema_history.json"

# The house rules, short: the cinema skill's lessons as they apply to a shot built here.
RULES = """- 1920x1080, 30 fps, EEVEE. One idea per shot; reveal elements one after another, never all at once.
- The camera always moves, slowly: a push-in, a drift, or an orbit of 10-40 degrees. Parallax sells it.
- It must read as a filmed scene, not a 3D demo on black: a lit backdrop, a clear key light direction, a
  little haze or mist to sit in, a cool rim separating the subject from the background. Dark is fine;
  a subject lost in black is not.
- Texture and light over clean geometry: paper fibres, wood grain, worn metal (kit materials add surface
  noise). Very little grain; soft bloom on bright parts only; a gentle vignette.
- No flat glow halos: a thin bright edge plus haze. Light beams need haze to show.
- Callouts: a thin white leader line from a point on the subject to a label, a bold line over a lighter
  sub-line. Cards and labels stay square to the camera, readable and fully inside the frame for the whole
  move (kit.check_frame() checks first, middle and last frame).
- Fonts by role: interface text "ui"; titles "title" with "heavy" beneath; documents "type"; anything
  handwritten "hand", never a typed font.
- Floating displays are real panels at different depths, not a flat overlay. Anything that turns shows
  a designed back. A page with things on it slides away, never flips.
- Never model a person, animal or hand from scratch: it looks childish. Show people as silhouettes,
  shadows, faceted statues, or by what they leave behind (a desk, a coat, a signature).
- Every logo, name, cover and document is an original design; no real logos or brands.
- On-screen text must say only what the narration and brief support: no invented facts, figures or
  dates."""


def enabled() -> bool:
    return SHOTS > 0


# ---------------------------------------------------------------- plan (cloud)

def _recipes() -> list:
    """[(name, file, use-it-for line, section text)] from the skill copy's recipe files."""
    out = []
    for f in sorted((SKILL / "references").glob("recipes-*.md")):
        for sec in re.split(r"\n(?=## )", f.read_text(encoding="utf-8")):
            m = re.match(r"## (.+)\n", sec)
            if not m or m.group(1).strip().lower() == "contents":
                continue
            use = re.search(r"\*\*Use it for:\*\*\s*(.+)", sec)
            out.append((m.group(1).strip(), f.name, (use.group(1).strip() if use else "")[:200], sec.strip()))
    return out


def _eligible(ep: Episode) -> list:
    """Beats a shot may cover: spoken, not the first or last (they fade), no chapter card, title or
    rewind, in order with their timeline entries."""
    from .render import is_chapter_card
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    beats = ep.beats()
    out = []
    for k, (ci, bi, b) in enumerate(beats):
        bid = beat_id(ci, bi, b)
        t = tl.get(bid)
        items = (b.get("shot") or {}).get("items") or []
        ok = (t and t["spoken"] and 0 < k < len(beats) - 1 and not is_chapter_card(b)
              and not any(isinstance(i, dict) and i.get("type") == "title" for i in items)
              and (b.get("edit") or {}).get("transition") != "rewind")
        out.append({"id": bid, "chapter": ci, "seconds": t["seconds"] if t else 0, "start": t["start"] if t else 0,
                    "frames": t["frames"] if t else 0, "say": b.get("say", ""), "ok": bool(ok)})
    return out


def history(n: int = 6) -> list:
    """The shots of the last n episodes, one line each, so a new episode doesn't repeat them."""
    if not HISTORY.exists():
        return []
    return json.loads(HISTORY.read_text())[-n:]


def plan(ep: Episode) -> dict:
    """cinema/plan.json: which stretches of narration become a shot, and each shot's brief."""
    if ep.has("cinema/plan.json"):
        return ep.load("cinema/plan.json")
    from . import llm
    beats = _eligible(ep)
    script = ep.load("script.json")
    recipes = _recipes()
    lines = [f"{b['id']} | ch{b['chapter']} | {b['seconds']:.1f}s | {'' if b['ok'] else '(not eligible) '}{b['say']}"
             for b in beats]
    menu = "\n".join(f"- {r[0]}: {r[2]}" for r in recipes) or "(none available)"
    past = "\n".join(f"- {h['episode']}: " + "; ".join(h["shots"]) for h in history()) or "(none yet)"
    system = ("You design the 3D cinematic shots for one episode of a documentary YouTube channel. Each shot "
              "is built new in Blender for this episode only, so the channel never repeats itself.")
    user = f"""Episode: {script.get('title', '')}
Topic: {ep.load('topic.json').get('topic', '') if ep.has('topic.json') else ''}

Pick {SHOTS} stretches of narration to show as a 3D shot each. A stretch is one or more consecutive
beats in the same chapter, {MIN_S:.0f}-{MAX_S:.0f} seconds long in total, all eligible. Spread them across the
episode. Choose lines with a concrete picture in them (a place, an object, a document, a moment, a
number that can become a physical thing), not abstract linking lines.

Beats (id | chapter | length | narration):
{chr(10).join(lines)}

Shots already used on this channel in earlier episodes: make yours clearly different in subject, set
and look (never the same set, object or composition):
{past}

Recipe menu (proven structures; pick the closest for each shot, or "none"):
{menu}

For each shot write:
- "beats": the beat ids, in order
- "title": a few words naming the shot
- "brief": the shot brief, 80-150 words: what is in frame and where; every piece of on-screen text in
  quotes (short, and only what the narration supports); each move with its timing in seconds; the
  lighting (key, rim, fill, practicals, haze); the finish (palette, bloom, grain, vignette). One idea.
  No people, animals or hands modelled: silhouettes, shadows or what they leave behind instead.
- "frame_prompt": a prompt for an image model to paint the hero moment of the shot as a reference
  frame: the composition, lighting, materials and palette, photographic and cinematic. No text, letters,
  numbers or logos in it (the image model garbles them).
- "recipe": the menu name it borrows from, or "none".

Reply with JSON only: {{"shots": [{{"beats": [...], "title": "...", "brief": "...", "frame_prompt": "...", "recipe": "..."}}]}}"""
    llm.STAGE["name"] = "cinema plan"
    reply = llm.ask_json(system, user, max_tokens=12000)
    shots = _validate(reply.get("shots") or [], beats)
    out = {"shots": shots, "model": MODEL}
    ep.save("cinema/plan.json", out)
    print(f"Cinema: {len(shots)} shots planned, {sum(s['frames'] for s in shots) / FPS:.0f}s in all", flush=True)
    return out


def _validate(shots: list, beats: list) -> list:
    """Keep shots whose beats are eligible, consecutive, in one chapter, not taken by another shot,
    and the right length; number them and add their place in the timeline."""
    pos = {b["id"]: k for k, b in enumerate(beats)}
    taken, out = set(), []
    for s in shots:
        ids = [i for i in (s.get("beats") or []) if i in pos]
        if not ids:
            continue
        ks = sorted(pos[i] for i in ids)
        run = [beats[k] for k in range(ks[0], ks[-1] + 1)]
        secs = sum(b["seconds"] for b in run)
        if (not all(b["ok"] for b in run) or len({b["chapter"] for b in run}) > 1 or taken & {b["id"] for b in run}
                or not MIN_S - 1 <= secs <= MAX_S + 2 or not s.get("brief")):
            print(f"Cinema: dropped a planned shot ({s.get('title', '')!r}: {secs:.1f}s over {len(run)} beats)", flush=True)
            continue
        taken |= {b["id"] for b in run}
        out.append({"beats": [b["id"] for b in run], "start": run[0]["start"], "frames": sum(b["frames"] for b in run),
                    "say": " ".join(b["say"] for b in run), "title": str(s.get("title", ""))[:80],
                    "brief": str(s["brief"]), "frame_prompt": str(s.get("frame_prompt", "")), "recipe": str(s.get("recipe", ""))})
    out.sort(key=lambda s: s["start"])
    for n, s in enumerate(out[:SHOTS]):
        s["id"] = f"s{n + 1:02d}"
    return out[:SHOTS]


def references(ep: Episode):
    """A reference frame per shot from Cloudflare, within CINEMA_IMAGES for the episode."""
    from . import imagegen
    if not imagegen.available():
        print("Cinema: no Cloudflare image model set up; the shots are built from their briefs alone", flush=True)
        return
    used = _images_used(ep)
    for s in ep.load("cinema/plan.json")["shots"]:
        out = ep.path("cinema", s["id"], "reference.png")
        if out.exists() or not s.get("frame_prompt"):
            continue
        if used >= IMAGES:
            print(f"Cinema: image budget ({IMAGES}) reached; {s['id']} has no reference frame", flush=True)
            continue
        try:
            imagegen.generate(s["frame_prompt"] + ". Cinematic film still, 16:9, " + imagegen.NEVER, out)
            used += 1
        except Exception as e:
            print(f"Cinema: no reference frame for {s['id']} ({str(e)[:160]})", flush=True)
    ep.save("cinema/images.json", {"used": used})


def _images_used(ep: Episode) -> int:
    return ep.load("cinema/images.json")["used"] if ep.has("cinema/images.json") else 0


# ---------------------------------------------------------------- build (the PC)

def _kit_api() -> str:
    """The toolkit's functions, one line each: the signature and the first sentence of its docstring."""
    import ast
    tree = ast.parse((KIT / "kit.py").read_text(encoding="utf-8"))
    lines = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            args = ast.unparse(node.args)
            doc = (ast.get_docstring(node) or "").replace("\n", " ").split(". ")[0].rstrip(".")   # lean: one sentence
            lines.append(f"kit.{node.name}({args})  # {doc}")
        elif (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id.isupper()
              and isinstance(node.value, ast.Call) and getattr(node.value.func, "id", "") == "dict"):
            lines.append(f"kit.{node.targets[0].id} = {ast.unparse(node.value)}")
    return "\n".join(lines)


SYSTEM = """You build one cinematic 3D shot in Blender by writing a Python script, working alone in this
folder. Be economical: no exploring, no reading other files, no long explanations. Write the script,
test it, look, fix, finish."""


def _prompt(ep: Episode, s: dict, recipe: str) -> str:
    ref = (ep.dir / "cinema" / s["id"] / "reference.png").exists()
    frames = s["frames"]
    return f"""Build this shot. It runs {frames} frames ({frames / FPS:.1f} s) at 30 fps, under this narration:
"{s['say']}"

BRIEF
{s['brief']}

{"reference.png in this folder is the agreed look (made by an image model, so it has no text): match its composition, light and palette, and add the brief's text yourself." if ref else "There is no reference image: build to the brief."}

HOUSE RULES
{RULES}

HOW
1. Write build.py here. It must start:
     import os, sys; sys.path.insert(0, os.environ["CINEMA_KIT"]); import kit
     s = kit.start()
   and end with kit.done(bloom=..., grain=..., vignette=..., warmth=...). In between, build the set, lights,
   camera move and text, with the toolkit below where it fits and plain bpy (Blender 5) where it doesn't.
   Keep it under ~250 lines. Use kit.FRAMES for the shot's length. Put every move on keyframes.
2. Test: run  python -m longform.cinema still . <frame>  (the hero moment; it prints the render time,
   the in-frame check and the path of a small preview JPEG). Read the preview and compare it with
   {"reference.png and " if ref else ""}the brief: layout, every word spelled right and readable, light direction,
   haze, nothing missing, nothing lost in black. Also look at frame 1 and the last frame once, as the
   camera move can push things out of shot.
3. Fix and test again. You have {FIX_ROUNDS + 1} test runs in all; the command tells you how many are left.
4. Finish by replying with one line of JSON: {{"ok": true, "notes": "..."}} when the shot is right, or
   {{"ok": false, "notes": "why"}} if it can't be made to work (the beat then keeps its normal visuals).
Do not render the animation yourself: that happens after you finish.
The episode's photos are in {ep.dir / 'media'} if the brief needs a real photo on a print or screen
(kit.image_plane / kit.sheet(image=...)).

TOOLKIT (blender/kit.py)
{_kit_api()}
Font roles for kit.text(font=...): title, serif, ui, display, heavy, tall, hand, type.

{"RECIPE IT BORROWS FROM (a proven shot from the cinema skill, written for Cycles and 4K: take its structure and its warnings, not its render settings)" + chr(10) + recipe if recipe else ""}"""


def blender_cmd(script: Path) -> list:
    exe = os.getenv("BLENDER_EXE") or shutil.which("blender") or "blender"
    if Path(exe).stem.lower().startswith("python"):   # a Python with the bpy module (tests, Linux)
        return [exe, str(script)]
    return [exe, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script)]


def run_blender(shot_dir: Path, mode: str, out: str, frame: int = 0, timeout: int = 3600) -> subprocess.CompletedProcess:
    meta = json.loads((shot_dir / "shot.json").read_text())
    env = {**os.environ, "CINEMA_KIT": str(KIT), "CINEMA_SHOT": str(shot_dir), "CINEMA_MODE": mode,
           "CINEMA_FRAMES": str(meta["frames"]), "CINEMA_FRAME": str(frame or meta["frames"] // 2), "CINEMA_OUT": out}
    return subprocess.run(blender_cmd(shot_dir / "build.py"), env=env, cwd=shot_dir, capture_output=True,
                          text=True, timeout=timeout)


def still(shot_dir: Path, frame: int | None):
    """A test frame (the command Claude runs): renders, prints the time, the in-frame check and a
    small preview to look at, and counts the test runs."""
    shot_dir = shot_dir.resolve()
    meta = json.loads((shot_dir / "shot.json").read_text())
    used = meta.get("tests", 0)
    if used > FIX_ROUNDS:
        print("No test runs left. Finish now with your JSON line.")
        return
    frame = frame or meta["frames"] // 2
    out = shot_dir / "tests" / f"t{used + 1}_f{frame:04d}.png"
    out.parent.mkdir(exist_ok=True)
    t0 = time.time()
    r = run_blender(shot_dir, "still", str(out), frame, timeout=900)
    secs = time.time() - t0
    meta["tests"] = used + 1
    (shot_dir / "shot.json").write_text(json.dumps(meta, indent=1))
    log = r.stdout + r.stderr
    check = next((ln.split(" ", 1)[1] for ln in log.splitlines() if ln.startswith("IN_FRAME_CHECK")), "not run")
    if r.returncode or not out.exists():
        err = "\n".join(ln for ln in log.splitlines() if "Error" in ln or "Traceback" in ln or ln.startswith("  "))[-2500:]
        print(f"build.py failed (exit {r.returncode}):\n{err or log[-2500:]}")
    else:
        prev = out.with_suffix(".jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-vf", "scale=960:-2", "-q:v", "4", str(prev)], check=False)
        print(f"Frame {frame} rendered in {secs:.0f}s (Blender start-up included).\nIn-frame check: {check}\nPreview: {prev}")
    print(f"Test runs left: {FIX_ROUNDS + 1 - meta['tests']}")


def _claude(prompt: str, cwd: Path) -> dict:
    """One shot's Claude Code session on the subscription (never the API key): lean system prompt,
    four tools, a turn cap. Returns the result event."""
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    tools = "Bash,Read,Write,Edit"
    cmd = [shutil.which("claude") or "claude", "-p", "--output-format", "json", "--model", MODEL,
           "--system-prompt", SYSTEM, "--tools", tools, "--allowedTools", tools,
           "--max-turns", str(MAX_TURNS), "--no-session-persistence", "--strict-mcp-config"]
    r = subprocess.run(cmd, input=prompt, cwd=cwd, env=env, capture_output=True, text=True, timeout=3600,
                       encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"is_error": True, "result": (r.stderr or r.stdout)[-800:] or f"exit {r.returncode}"}


def _limited(res: dict) -> bool:
    text = str(res.get("result", "")) + str(res.get("errors", ""))
    return bool(res.get("is_error")) and bool(re.search(r"usage limit|rate limit|limit reached|resets? at", text, re.I))


def _verdict(res: dict) -> dict:
    m = re.findall(r"\{[^{}]*\"ok\"[^{}]*\}", str(res.get("result", "")))
    try:
        return json.loads(m[-1]) if m else {"ok": False, "notes": "no verdict"}
    except ValueError:
        return {"ok": False, "notes": "unreadable verdict"}


def finish_filter(shot_dir: Path) -> str:
    """The shot's finish as ffmpeg filters: warmth, soft bloom on bright parts, vignette, grain."""
    f = json.loads((shot_dir / "finish.json").read_text()) if (shot_dir / "finish.json").exists() else {}
    bloom, grain = max(0.0, min(float(f.get("bloom", .25)), 1.0)), max(0.0, min(float(f.get("grain", .02)), .06))
    vig, warm = max(0.0, min(float(f.get("vignette", .3)), 1.0)), max(-1.0, min(float(f.get("warmth", 0)), 1.0))
    # in RGB: blending YUV planes would shift the colours (a pink cast)
    chain = "format=gbrp" + (f",colortemperature=temperature={6500 - warm * 1500:.0f}" if warm else "")
    if bloom:
        chain += (f",split[a][b];[b]curves=all='0/0 0.72/0 1/1',gblur=sigma=24[g];"
                  f"[a][g]blend=all_mode=screen:all_opacity={bloom * .6:.2f}")
    if vig:
        chain += f",vignette=angle={0.25 + vig * 0.45:.2f}"
    if grain:
        chain += f",noise=alls={grain * 100:.0f}:allf=t"
    return chain


def render_shot(ep: Episode, s: dict) -> Path | None:
    """The whole animation rendered on this machine, finished and encoded to exactly the shot's frames."""
    from .segments import ENC
    shot_dir = ep.dir / "cinema" / s["id"]
    frames_dir = shot_dir / "frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir()
    t0 = time.time()
    r = run_blender(shot_dir, "render", str(frames_dir / "frame_####"), timeout=max(1800, s["frames"] * 30))
    n = len(list(frames_dir.glob("frame_*.png")))
    if r.returncode or n < s["frames"]:
        print(f"  {s['id']}: render failed ({n}/{s['frames']} frames): {(r.stderr or r.stdout)[-400:]}", flush=True)
        return None
    clip = shot_dir / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(frames_dir / "frame_%04d.png"),
                    "-filter_complex", f"[0:v]{finish_filter(shot_dir)},scale=1920:1080,setsar=1,format=yuv420p",
                    "-frames:v", str(s["frames"]), *ENC, str(clip)], check=True)
    shutil.rmtree(frames_dir, ignore_errors=True)
    print(f"  {s['id']}: rendered {s['frames']} frames in {time.time() - t0:.0f}s "
          f"({(time.time() - t0) / s['frames']:.1f}s a frame)", flush=True)
    return clip


def build(ep: Episode, only: list | None = None, wait_for_limits: bool = True):
    """Every planned shot that has no clip yet: Claude builds and tests it, then it is rendered.
    A usage limit pauses here until it resets (checked every 30 minutes), rather than failing."""
    plan_ = ep.load("cinema/plan.json")
    recipes = {r[0].lower(): r[3] for r in _recipes()}
    results = ep.load("cinema/results.json") if ep.has("cinema/results.json") else {}
    for s in plan_["shots"]:
        if only and s["id"] not in only:
            continue
        shot_dir = ep.path("cinema", s["id"], "shot.json").parent
        if (shot_dir / "clip.mp4").exists() or results.get(s["id"], {}).get("ok") is False:
            continue
        (shot_dir / "shot.json").write_text(json.dumps({"frames": s["frames"], "tests": 0}, indent=1))
        prompt = _prompt(ep, s, recipes.get(s.get("recipe", "").lower(), ""))
        print(f"== {s['id']} {s['title']} ({s['frames'] / FPS:.1f}s)", flush=True)
        while True:
            t0 = time.time()
            res = _claude(prompt, shot_dir)
            if _limited(res) and wait_for_limits:
                print(f"  usage limit reached ({str(res.get('result', ''))[:160]}); waiting 30 minutes", flush=True)
                time.sleep(1800)
                (shot_dir / "shot.json").write_text(json.dumps({"frames": s["frames"], "tests": 0}, indent=1))
                continue
            break
        verdict = _verdict(res)
        usage = res.get("usage") or {}
        entry = {"title": s["title"], "ok": bool(verdict.get("ok")), "notes": str(verdict.get("notes", ""))[:400],
                 "turns": res.get("num_turns"), "minutes": round((time.time() - t0) / 60, 1),
                 "cost_usd_equivalent": res.get("total_cost_usd"),
                 "tokens": {k: usage.get(k) for k in ("input_tokens", "cache_read_input_tokens",
                                                      "cache_creation_input_tokens", "output_tokens")},
                 "tests": json.loads((shot_dir / "shot.json").read_text()).get("tests", 0)}
        print(f"  Claude: {entry['ok']} in {entry['turns']} turns, {entry['minutes']} min, {entry['tests']} test runs, "
              f"~${entry['cost_usd_equivalent'] or 0:.2f} API-equivalent: {entry['notes'][:200]}", flush=True)
        if entry["ok"] and (shot_dir / "build.py").exists():
            clip = render_shot(ep, s)
            entry["ok"] = bool(clip)
        results[s["id"]] = entry
        ep.save("cinema/results.json", results)
    done = [k for k, v in results.items() if v.get("ok")]
    total = sum(v.get("cost_usd_equivalent") or 0 for v in results.values())
    print(f"Cinema: {len(done)}/{len(plan_['shots'])} shots delivered; Claude usage ~${total:.2f} API-equivalent", flush=True)


# ---------------------------------------------------------------- splice (finish)

def delivered(ep: Episode) -> list:
    """Planned shots whose clip arrived with exactly the right length."""
    if not ep.has("cinema/plan.json"):
        return []
    out = []
    for s in ep.load("cinema/plan.json")["shots"]:
        clip = ep.dir / "cinema" / s["id"] / "clip.mp4"
        if clip.exists() and _frames(clip) == s["frames"]:
            out.append(s)
        elif clip.exists():
            print(f"Cinema: {s['id']} has the wrong length; its beats keep their normal visuals", flush=True)
    return out


def _frames(mp4: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return -1


def covered(ep: Episode) -> list:
    """[(start, end)] seconds of the episode that cinema shots replace (their sound effects go too)."""
    return [(s["start"], s["start"] + s["frames"] / FPS) for s in delivered(ep)]


def splice(ep: Episode, parts: list) -> list:
    """The segment files with each delivered shot laid over its stretch of the timeline (the
    originals are kept; the spliced copies are what gets joined)."""
    from .segments import ENC, plan_segments
    shots = delivered(ep)
    if not shots:
        return parts
    segs = plan_segments(ep)
    out = []
    for seg, part in zip(segs, parts):
        a0, a1 = seg["start"], seg["end"]
        hits = [s for s in shots if s["start"] < a1 - 1e-3 and s["start"] + s["frames"] / FPS > a0 + 1e-3]
        if not hits:
            out.append(part)
            continue
        inputs, graph, last = ["-i", str(part)], [], "0:v"
        for k, s in enumerate(hits, 1):
            s0, s1 = s["start"], s["start"] + s["frames"] / FPS
            lo, hi = max(a0, s0), min(a1, s1)
            off, at = lo - s0, lo - a0
            inputs += ["-i", str(ep.dir / "cinema" / s["id"] / "clip.mp4")]
            graph.append(f"[{k}:v]trim=start={off:.4f}:duration={hi - lo:.4f},setpts=PTS-STARTPTS+{at:.4f}/TB[c{k}]")
            graph.append(f"[{last}][c{k}]overlay=eof_action=pass:enable='between(t,{at - .001:.4f},{at + hi - lo - .001:.4f})'[o{k}]")
            last = f"o{k}"
        spliced = Path(part).with_name(Path(part).stem + ".cinema.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", f"[{last}]",
                        "-frames:v", str(seg["frames"]), *ENC, str(spliced)], check=True)
        print(f"Cinema: {', '.join(s['id'] for s in hits)} spliced into {Path(part).name}", flush=True)
        out.append(spliced)
    return out


def remember(ep: Episode):
    """Add this episode's delivered shots to the channel's history (the next plans avoid them)."""
    shots = [f"{s['title']} ({s.get('recipe') or 'own design'})" for s in delivered(ep)]
    if not shots:
        return
    hist = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    hist = [h for h in hist if h["episode"] != ep.slug] + [{"episode": ep.slug, "shots": shots}]
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False))


def main(argv=None):
    """python -m longform.cinema plan <slug> | references <slug> | build <slug> [shot ids] | still <shot folder> [frame]"""
    a = (argv or sys.argv[1:])
    if not a:
        sys.exit(main.__doc__)
    cmd = a[0]
    if cmd == "still":
        still(Path(a[1] if len(a) > 1 else "."), int(a[2]) if len(a) > 2 else None)
    elif cmd == "plan":
        plan(Episode(a[1]))
    elif cmd == "references":
        references(Episode(a[1]))
    elif cmd == "build":
        build(Episode(a[1]), only=a[2:] or None)
    else:
        sys.exit(main.__doc__)


if __name__ == "__main__":
    main()
