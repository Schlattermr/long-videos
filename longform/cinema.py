"""Cinema shots: 3D shots built in Blender for this episode alone, after the cinema skill's method
(agree on a picture, build to it, prove it with a test frame, then render), run unattended.

  plan       (prepare, in the cloud) one Claude call picks the stretches of narration that get
             a shot and writes each one's brief; cinema/plan.json
  references (prepare, in the cloud) a Cloudflare reference frame per shot, within a budget;
             cinema/<shot>/reference.png
  build      (the "blender" jobs; Blender on a GPU at Modal) per shot, short one-turn
             Claude calls driven from here (no long agent session, so nothing re-reads a growing
             transcript): one writes cinema/<shot>/build.py with blender/kit.py; this code renders
             seven frames from the first to the last; one call looks at them (and the reference) and answers OK or
             small SEARCH/REPLACE edits (at most CINEMA_FIX_ROUNDS times); then the shot is rendered
             and finished here into cinema/<shot>/clip.mp4. cinema/results.json keeps what each cost.
  splice     (finish) each delivered clip replaces its beats' picture in the rendered segments,
             so a shot that failed or never arrived keeps the beat's normal visuals.

Settings (environment / repository variables):
  CINEMA_SHOTS       shots per episode (0 = off; default 8)
  CINEMA_OUTRO       1 (default): the outro always gets its own shot, designed for this episode; 0 = off
  CINEMA_INTRO       1 (default): the cold open gets its own shots (CINEMA_INTRO_SHOTS, 3: one per line, up to
                     CINEMA_INTRO_MAX_S, 24 s, in all) of what the episode is about, in place of the cartoon-scene
                     sting; 0 = off
  CINEMA_SHARE       or: the share of the episode to cover, 0-0.9 (e.g. 0.5); wins over CINEMA_SHOTS
                     and works out the number of shots from the episode's length
  CINEMA_MIN_S/MAX_S a shot's length in seconds (6 / 12)
  CINEMA_IMAGES      Cloudflare reference frames per episode at most (default: one per shot, up to
                     45; each is about 100 of the free plan's 10,000 neurons a day)
  CINEMA_MODEL       the model that builds the shots (default claude-sonnet-5-6)
  CINEMA_FIX_ROUNDS  fix rounds after the first test (default 3)
  CINEMA_RENDERER    intro (default): the opening's shots in Cycles, all others in EEVEE; cycles: every shot in Cycles; eevee: none.
                     A frame in Cycles takes about six times as long (and costs that much more). Previews are always in
                     EEVEE, and so is what Cycles can't deliver
  CINEMA_CYCLES_SAMPLES Cycles samples (48, with denoising)
  CINEMA_SAMPLES     EEVEE samples (default 32; haze raises it to 64)
  CINEMA_BUILDERS    shots Claude builds at once (default 3)
  CINEMA_GPUS        Blender runs at once, each on its own GPU at Modal (default 10, the Starter plan's limit). Every Blender run goes
                     to Modal (blender/modal_render.py, deployed first; needs MODAL_TOKEN_ID/MODAL_TOKEN_SECRET)
  CINEMA_MINUTES     a time budget: no new shot is started in its last 60 minutes (45 with no shot in Cycles), and a usage limit is not
                     waited out past it; shots not built are set aside ("deferred") for the next job to
                     build (GitHub's machines stop a job at 6 hours); blank = no budget
  CINEMA_SKILL_DIR   the cinema skill's copy (default private/skills/cinema-skill), for its recipes
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
import time
from pathlib import Path

from .config import FPS, ROOT, STATE
from .episode import Episode, beat_id

KIT = ROOT / "blender"
SKILL = Path(os.getenv("CINEMA_SKILL_DIR") or ROOT / "private" / "skills" / "cinema-skill")
SHOTS = int(os.getenv("CINEMA_SHOTS") or 8)
MIN_S, MAX_S = float(os.getenv("CINEMA_MIN_S") or 6), float(os.getenv("CINEMA_MAX_S") or 12)
SHARE = min(float(os.getenv("CINEMA_SHARE") or 0), 0.9)
OUTRO = (os.getenv("CINEMA_OUTRO") or "1").strip().lower() not in ("0", "false", "no", "off")
# The cold open gets shots of its own (the opening sting and the spoken lines before the title), designed around
# what the episode is about: the old 1.2 s cartoon-scene sting before the hook felt random.
INTRO = (os.getenv("CINEMA_INTRO") or "1").strip().lower() not in ("0", "false", "no", "off")
INTRO_MAX_S = float(os.getenv("CINEMA_INTRO_MAX_S") or 24)
IMAGES_SET = (os.getenv("CINEMA_IMAGES") or "").strip()
RENDER_CHUNK = 90   # frames per Blender run of the final render: chunks render side by side on their own GPUs,
                    # and each one's PNGs come back from Modal in one piece; fewer, longer runs pay fewer start-ups
RENDERER = (os.getenv("CINEMA_RENDERER") or "intro").strip().lower()
CYCLES_SAMPLES = os.getenv("CINEMA_CYCLES_SAMPLES") or "48"
LAST_START = 45 if RENDERER == "eevee" else 60   # minutes: a shot built, tested and rendered in Cycles can take most of an hour
CYCLES_CHUNK = 60   # Cycles frames are slow (about 7 s at 1080p): smaller chunks stay inside Modal's hour
BUILDERS = max(1, int(os.getenv("CINEMA_BUILDERS") or 3))
BUDGET = float(os.getenv("CINEMA_MINUTES") or 0)
STARTED = time.time()
MODEL = os.getenv("CINEMA_MODEL") or "claude-sonnet-5-6"
FIX_ROUNDS = int(os.getenv("CINEMA_FIX_ROUNDS") or 3)
HISTORY = STATE / "cinema_history.json"

# The house rules: the cinema skill (SKILL.md, the playbook, the craft and rescue guides) as it applies to a shot built
# here, plus what aired episodes taught. Left out on purpose: 4K, Higgsfield, render budgets and approvals (the
# pipeline's job), flicker-on lights (the flicker check) and numbers that count up (the invented-figure check).
RULES = """THE SHOT
- 1920x1080, 30 fps. One idea, read in the first second; one clear place for the eye to land. Reveal elements one after
  another, never all at once, and at most four things moving at a time.
- It must read as a filmed scene, not a 3D demo on black: a lit backdrop, something behind and around the subject,
  something near the lens at the picture's edge for depth (never across the subject or a text). Everything stands on something, with a contact shadow.
- Never model a person, animal or hand: it looks childish. Show a silhouette, a shadow, a faceted statue, or what they
  leave behind (a desk, a coat, a signature). But where the narration has someone there (speaking at a podium, sitting
  in the chair) a dark silhouette stands in that place: an empty podium reads as nobody turning up.
- Every logo, cover and document is an original design, never a real one. A real company's or person's name that the
  narration says may be written, in plain type (kit.text). Never draw a real coastline or border from memory.
- Build small things big: a coin 20-50 cm across, a desk several metres wide. The kit's lights, bevels, focus and
  textures suit sets 1-20 m across, seen from a metre or more away.

DETAIL AND SURFACES
- Build the hero in three levels: the big form, then its working parts (frames, panels, seams, railings, windows, handles,
  bolts, cables), then wear (kit.material's bump and roughness, scuffs, dust, a slightly crooked sheet). The outline
  still reads at a glance. Spend the detail on the hero and what is near it; the background stays simpler and softer.
- Round every hard edge a little (kit.box(bevel=...)) so it catches light; round things get 48+ sides and smooth shading.
- Vary copies in turn, size and tone so they don't look cloned. Repeat parts in loops, sharing one mesh (o.copy()
  keeps the same data), never thousands of separate meshes.
- Keep text and anything important out from behind glass. Anything that turns shows a designed back. A page with things on
  it slides away, never flips.

LIGHT AND AIR
- One key with a clear direction, a thin rim light that separates the subject from the background, just enough fill that
  shadows hold detail. Lamps, screens or windows in the picture explain the light. Dark is fine; a subject lost in black is not.
- Light raking low from the side shows texture; light from the front flattens it. Metal and gloss show what is around
  them: give them large soft lights to reflect.
- A little haze: it shows beams, and makes big things look big. Too much greys the picture out. No flat glow halos: a
  thin bright edge plus haze. Soft bloom on bright parts only, very little grain, a gentle vignette.

CAMERA
- It always moves (unless the brief has it come to rest), slowly and eased, one move with a reason: a push-in (this matters), an orbit of 10-40 degrees (form),
  sideways (a journey), up (scale). A small slow move beats a big one.
- Lens: 24-35 mm for places and scale, 50 for rooms and desks, 85-135 for objects, documents and charts. Huge things: wide
  lens, deep focus (fstop 8+), haze. Tabletop: long lens, shallow focus.
- It never passes into or behind anything: the whole move stays in open air with the subject in view, and the focus point is
  on what fills the frame (focus far from it, at a low fstop, melts everything into one colour). About 24
  frames are checked; a shot that shows nothing somewhere is sent back.

MOTION
- Pop-ins are kit.pop (half a second), items in a group follow 4-6 frames apart, a line draws on in 15-30. Ease in and out. Everything
  but the camera has settled by the last half second.
- Many small things changing (tiles going dark, boxes appearing): each over at least half a second, in waves, never
  dozens snapping at once.
- Things that travel come in from outside the frame or from behind something (a wall, a hatch, a tunnel mouth) and leave the
  same way, never appearing or vanishing in view. Any conveyor belt is kit.conveyor, never built by hand.
- No flashing: no two surfaces in the same plane (lift one a few centimetres, a tank's base off the floor too), lights
  that hold steady (no flicker, strobe or sweeping beam), no hot spot that comes and goes. Every frame is checked. One slow
  change the brief asks for (a fade up from black, a lamp warming) is fine over a second or more.

TEXT AND FIGURES
- Say only what the narration and brief support: no invented facts, figures or dates. A figure appears as its final
  value, never counting up.
- All words are real 3D text (kit.text), never painted into an image. They sit on something solid with its own backing
  colour (a card, panel, sign, page), evenly lit: never floating in open air, in a light beam or haze thick enough to pale it, or on a glossy face.
- Every third frame is measured while a text is shown, and a shot that fails is not used: wholly inside the frame (4%
  margin), nothing in front of it, letters at least 38 px high, at least 3:1 contrast with what is behind it, turned
  at most 35 degrees. Aim well past that: within 20 degrees for the whole move, a line at least a twentieth of the
  frame's height, a key figure a tenth.
- Bring text on and off only by scaling it (kit.pop), never by fading its material or the light on it.
- Fonts by role: interface "ui"; titles "title" with "heavy" beneath; figures "heavy"; documents "type"; handwriting "hand".
- Callouts are kit.callout: a thin white leader line to a small card with a bold line over a lighter one. The lighter
  line is 0.6 of `size`: make `size` at least a fifteenth of the frame's height where the card is, or it is too small. Floating displays are real
  panels at different depths, square to the camera.
- Charts: heights and lengths computed in code from the numbers, from a zero baseline, seen nearly square-on, labels on the
  data. The part the narration is about is in a strong accent colour; never white on white or pale on pale."""


def enabled() -> bool:
    return SHOTS > 0 or SHARE > 0 or OUTRO or INTRO


def target(ep: Episode, taken: float = 0.0) -> int:
    """How many shots the story gets: CINEMA_SHARE of the episode's length, less the seconds the cold open's and the
    outro's own shots already cover (taken), in average-length shots; else CINEMA_SHOTS."""
    if SHARE > 0:
        total = sum(t["seconds"] for t in ep.load("timeline.json"))
        return max(0 if taken else 1, round((SHARE * total - taken) / ((MIN_S + MAX_S) / 2)))
    return SHOTS


def image_budget(shots: int) -> int:
    return int(IMAGES_SET) if IMAGES_SET else min(shots, 45)


# ---------------------------------------------------------------- plan (cloud)

# Recipes the planner is never offered, because the house rules or the build rule them out: a person, animal or hand model
# is needed, a real map (the episode's own map graphic does those), a real logo, a real photograph or film clip (none
# reaches Blender), or it is a mood or a title card and shows no line.
NOT_OFFERED = ("astronaut", "puppet master", "detective hud", "maze searchers", "statue price band", "shark x-ray", "globe",
               "map route trace", "map scan", "war room table", "logo reveal", "lower third", "rendering a set",
               "abstract loop", "shattered glass", "photo parallax", "retro tv")


def _recipes() -> list:
    """[(name, file, use-it-for line, section text)] from the skill copy's recipe files, without NOT_OFFERED."""
    out = []
    for f in sorted((SKILL / "references").glob("recipes-*.md")):
        for sec in re.split(r"\n(?=## )", f.read_text(encoding="utf-8")):
            m = re.match(r"## (.+)\n", sec)
            if not m or m.group(1).strip().lower() == "contents" or m.group(1).lower().startswith(NOT_OFFERED):
                continue
            use = re.search(r"\*\*Use it for:\*\*\s*(.+)", sec)
            out.append((m.group(1).strip(), f.name, (use.group(1).strip() if use else "")[:200], sec.strip()))
    return out


def _recipe_name(said) -> str:
    """The menu's full name for the recipe a plan borrows from: Claude shortens it ("Case File" for "Case File: desk and
    page reveal") or adds the file it is in, and the builder then never got the recipe. "none" when it is not one."""
    short = lambda n: re.split(r"[:(]", str(n or "").lower())[0].strip()   # noqa: E731
    return next((r[0] for r in _recipes() if short(said) and short(r[0]) == short(said)), "none")


def _shots_in(reply) -> list:
    """The shots of a design reply, whichever way Claude wrapped them: {"shots": [...]}, a bare list, or one shot alone."""
    if isinstance(reply, dict):
        reply = reply.get("shots") or ([reply] if reply.get("brief") else [])
    if isinstance(reply, dict):   # {"shots": {"1": {...}}}, or {"shots": {one shot}}
        reply = [reply] if reply.get("brief") else list(reply.values())
    return [s if isinstance(s, dict) else {} for s in reply] if isinstance(reply, list) else []


def _design(ep: Episode) -> str:
    """What every shot's designer is told, so a brief never asks for what the builder's RULES forbid."""
    look = _palette(ep)
    return ((f"""- The episode's look: {look}. Take the colours of every set, light and frame_prompt from it: its walls and
  floors for the big surfaces, its accent for the one thing to notice, no other strong hue.
""" if look else "")
            + """- Never ask for these, the builder may not make them: flickering, strobing or sweeping light (one slow change over a
  second or more is fine); numbers that count up (a figure appears as its final value); text that fades in, floats
  without a solid card, sign or page behind it, or sits behind glass; real maps, coastlines or logos; real photographs
  or film clips (there are no image files to use); a camera that passes through or behind something.""")


def _eligible(ep: Episode, intro: bool = False) -> list:
    """Beats a shot may cover: spoken, not the first or last (they fade), no chapter card, title or
    rewind, and in the cold open only the hook (none of it when the intro has its own shot); in order with their
    timeline entries. "ends_ok": a shot may end on this beat, because the next beat doesn't build on its graphic."""
    from .render import is_chapter_card
    from .segments import seg_kind
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    beats = ep.beats()
    out = []
    for k, (ci, bi, b) in enumerate(beats):
        bid = beat_id(ci, bi, b)
        t = tl.get(bid)
        items = (b.get("shot") or {}).get("items") or []
        ok = (t and t["spoken"] and 0 < k < len(beats) - 1 and not is_chapter_card(b)
              and not any(isinstance(i, dict) and i.get("type") == "title" for i in items)
              and (b.get("edit") or {}).get("transition") != "rewind"
              # in the cold open only the hook gets a 3D shot: two more there made the intro jump between four places
              # before the title (one episode)
              and (ci > 0 or (not intro and not any(bb.get("say") for _, _, bb in beats[:k]))))
        # A diagram the next beat builds on (the flow gains a card, the chart a point) carries on under the shot:
        # ending the shot there came back to a board already half built (one episode's profit flow).
        nxt = (beats[k + 1][2].get("shot") or {}) if k + 1 < len(beats) else {}
        mine = b.get("shot") or {}
        builds_on = seg_kind(mine) == "diagram" and nxt.get("kind") == mine.get("kind")
        out.append({"id": bid, "chapter": ci, "seconds": t["seconds"] if t else 0, "start": t["start"] if t else 0,
                    "frames": t["frames"] if t else 0, "say": b.get("say", ""), "ok": bool(ok),
                    "ends_ok": not builds_on})
    return out


def history(n: int = 6) -> list:
    """The shots of the last n episodes, one line each, so a new episode doesn't repeat them."""
    if not HISTORY.exists():
        return []
    return json.loads(HISTORY.read_text())[-n:]


MOVES = ["slow push-in", "pull-back reveal", "orbit", "crane up", "crane down", "lateral track",
         "top-down drift", "slow push with a rack focus", "tilt up", "dolly forward"]
STOP = {"a", "an", "the", "of", "on", "in", "and", "with", "at", "by", "to", "from", "old", "small", "large"}


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z]+", str(text).lower()) if w not in STOP and len(w) > 2}


def _clashes(shots: list, max_move: int) -> set:
    """Indexes of shots that repeat an earlier shot's set (most of the same words) or overuse a move."""
    bad, seen_moves = set(), {}
    for k, s in enumerate(shots):
        mine = _words(s.get("set", ""))
        for j in range(k):
            other = _words(shots[j].get("set", ""))
            if mine and other and len(mine & other) / min(len(mine), len(other)) >= 0.6:
                bad.add(k)
        mv = str(s.get("move", "")).strip().lower()
        seen_moves[mv] = seen_moves.get(mv, 0) + 1
        if mv and seen_moves[mv] > max_move:
            bad.add(k)
    return bad


def plan(ep: Episode) -> dict:
    """cinema/plan.json: which stretches of narration become a shot, and each shot's brief; the outro's shot
    (made for every episode, whatever the shot count) comes last."""
    if ep.has("cinema/plan.json"):
        return ep.load("cinema/plan.json")
    kept = _restore(ep)
    if kept:
        return kept
    first = _intro(ep) if INTRO else []
    last = next((t for t in ep.load("timeline.json") if t["id"] == "outro"), None) if OUTRO else None
    n = target(ep, (sum(s["frames"] for s in first) + (last["frames"] if last else 0)) / FPS)
    out = {"shots": [], "model": MODEL, "target": n}
    try:
        if n > 0:
            out = _plan_story(ep, n, intro=bool(first))
    except Exception as e:   # the opening's and the outro's shots don't depend on it
        print(f"Cinema: the story's shots could not be planned ({str(e)[:160]})", flush=True)
    if first:
        end = first[-1]["start"] + first[-1]["frames"] / FPS
        out["shots"] = first + [s for s in out["shots"] if s["start"] >= end - 1e-3]
        print(f"Cinema: the cold open gets {len(first)} shots of its own ("
              + ", ".join(f"{s['title']} {s['frames'] / FPS:.1f}s" for s in first) + ")", flush=True)
    end = _outro(ep) if OUTRO else None
    if end:
        out["shots"] = [s for s in out["shots"] if s["start"] + s["frames"] / FPS <= end["start"] + 1e-3] + [end]
        print(f"Cinema: the outro gets its own shot ({end['title']})", flush=True)
    out["look"] = _look(ep)
    ep.save("cinema/plan.json", out)
    try:
        ep.save("cinema/made-for.json", _made_for(ep))
    except (OSError, ValueError, KeyError) as e:   # only a later run needs it: never a reason to lose this one's shots
        print(f"Cinema: a later run won't be able to use these shots again ({type(e).__name__}: {str(e)[:120]})", flush=True)
    return out


def _look(ep: Episode) -> str:
    """The name of the episode's look ("" when it can't be told)."""
    try:
        from .looks import look_for
        return look_for(ep.slug, ep.load("script.json"))["name"]
    except Exception:
        return ""


def _made_for(ep: Episode) -> dict:
    """{beat id: [its words, its frames, its start]}: what the shots are made for, kept with them, so another run of
    the episode can tell which still fit. The outro says nothing, but its shot has the episode's title in it: every
    episode's outro is as long, and one was laid over another's."""
    at = {t["id"]: t for t in ep.load("timeline.json")}
    title = str(ep.load("script.json").get("title") or "")
    return {i: [title if i == "outro" else str(b.get("say") or ""), at[i]["frames"], at[i]["start"]]
            for i, b in ((beat_id(ci, bi, b), b) for ci, bi, b in ep.beats()) if i in at}


def _restore(ep: Episode) -> dict | None:
    """The plan and paid clips an earlier run of this episode saved (cinema-saved/, put there by the workflow): used again
    where every beat of a shot still has the same words and the same length, moved with them if they start elsewhere.
    A shot that no longer fits is left out. None when there is nothing to use."""
    src = ep.dir / "cinema-saved"
    try:
        plan_, was = (json.loads((src / f).read_text()) for f in ("plan.json", "made-for.json"))
        now, fit = _made_for(ep), []
        for s in plan_["shots"]:
            ids = s["beats"]
            if ids and all(i in was and i in now and was[i][:2] == now[i][:2] for i in ids) \
                    and all(abs((now[i][2] - now[ids[0]][2]) - (was[i][2] - was[ids[0]][2])) < 1e-2 for i in ids):
                fit.append(dict(s, start=round(s["start"] - was[ids[0]][2] + now[ids[0]][2], 3)))
        if not fit:
            print("Cinema: the saved 3D shots don't fit this version of the episode; planning new ones", flush=True)
            return None
        dst = ep.path("cinema", "plan.json").parent
        keep = {s["id"] for s in fit}
        for s in fit:
            if (src / s["id"]).is_dir():
                shutil.copytree(src / s["id"], dst / s["id"], dirs_exist_ok=True)
            clip = dst / s["id"] / "clip.mp4"
            if clip.exists() and _frames(clip) != s["frames"]:   # damaged: built again, not left without a shot
                print(f"Cinema: the saved clip of {s['id']} is damaged; it is built again", flush=True)
                clip.unlink()
                keep.discard(s["id"])
        results = json.loads((src / "results.json").read_text()) if (src / "results.json").exists() else {}
        ep.save("cinema/results.json", {k: v for k, v in results.items() if k in keep})
        ep.save("cinema/made-for.json", now)
        out = {**plan_, "shots": fit}
        if plan_.get("look") and plan_["look"] != _look(ep):
            # A new run draws its own look when the script's was used lately: the shots kept theirs, and the episode around
            # them came out in other colours. The look they were made in is the episode's.
            script = ep.load("script.json")
            ep.save("script.json", {**script, "look": plan_["look"]})
            if _look(ep) != plan_["look"]:
                print(f"Cinema: the saved 3D shots were made in the look '{plan_['look']}', the episode is now '{_look(ep)}'", flush=True)
        ep.save("cinema/plan.json", out)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        if src.exists():
            print(f"Cinema: the saved 3D shots could not be used ({type(e).__name__}: {str(e)[:160]}); planning new ones", flush=True)
            shutil.rmtree(ep.dir / "cinema", ignore_errors=True)
        return None
    print(f"Cinema: {len(delivered(ep))} of {len(plan_['shots'])} 3D shots saved by an earlier run are used again; "
          f"{len(todo(ep))} still to build", flush=True)
    return out


INTRO_SHOTS = int(os.getenv("CINEMA_INTRO_SHOTS") or 3)


def _intro_groups(run: list, n: int) -> list:
    """The cold open's beats [(beat, timeline entry)] in up to n consecutive groups, each ending on a spoken line
    (the silent opening goes with the hook): one shot per line when there are n lines or fewer, else the cuts go
    after the spoken lines nearest each nth of the length. (One episode's three lines, of 7.7, 9.6 and 6.4 s,
    came out as one 24 s shot: the first line ended short of a third, and the old rule then had no line to spare.)"""
    spoken = [k for k, (b, _) in enumerate(run) if str(b.get("say") or "").strip()]
    if not spoken:
        return []
    n = max(1, min(n, len(spoken)))
    if n == len(spoken):
        ends = spoken
    else:
        at, acc = {}, 0.0
        for k, (_, t) in enumerate(run):
            acc += t["seconds"]
            at[k] = acc
        total, ends = acc, []
        for want in range(1, n):
            # a line after the last cut, leaving one line for each shot still to come
            pool = [k for k in spoken[:len(spoken) - (n - want)] if not ends or k > ends[-1]]
            ends.append(min(pool, key=lambda k: abs(at[k] - total * want / n)))
        ends.append(spoken[-1])
    out, a = [], 0
    for e in ends:
        out.append(run[a:e + 1])
        a = e + 1
    return out


def _intro(ep: Episode) -> list:
    """The cold open's shots: from the first frame (the fade up) through the spoken lines before the title, up to
    INTRO_MAX_S, at whole beats, as INTRO_SHOTS shots (one per line: the hook, the extra, the question), each a
    different view of the thing the episode is about, so the viewer knows at once what they clicked into (a 1.2 s
    cartoon scene before the hook, then a 3D shot of a side detail, felt random). [] when there is no cold open."""
    from . import llm
    from .render import is_chapter_card
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    run, secs = [], 0.0
    for ci, bi, b in ep.beats():
        if ci > 0 or is_chapter_card(b) or any(isinstance(i, dict) and i.get("type") == "title"
                                                for i in (b.get("shot") or {}).get("items") or []):
            break
        t = tl.get(beat_id(ci, bi, b))
        if not t or (run and secs + t["seconds"] > INTRO_MAX_S):
            break
        run.append((b, t))
        secs += t["seconds"]
    while run and not str(run[-1][0].get("say") or "").strip():   # end on a spoken line
        run.pop()
    groups = _intro_groups(run, INTRO_SHOTS)
    if not groups:
        return []
    script = ep.load("script.json")
    title = str(script.get("title", "")).strip()
    topic = ep.load("topic.json").get("topic", "") if ep.has("topic.json") else ""
    past = "\n".join(f"- {h['episode']}: " + "; ".join(h["shots"]) for h in history()) or "(none yet)"
    says = [" ".join(str(b.get("say") or "").strip() for b, _ in g if str(b.get("say") or "").strip()) for g in groups]
    listing = "\n".join(f"Shot {k + 1}: {sum(t['frames'] for _, t in g)} frames ({sum(t['frames'] for _, t in g) / FPS:.1f} s) "
                        f"under: \"{say}\"" for k, (g, say) in enumerate(zip(groups, says)))
    system = ("You design the opening shots of a documentary YouTube channel's episode, built new in Blender for that "
              "episode alone. They are the first thing the viewer sees, under the episode's opening lines.")
    user = f"""Episode title: {title}
Topic: {topic}

Design the episode's {len(groups)} OPENING shot(s), at 30 fps, one after another with a cut between them:
{listing}

- All of them show the thing the episode is about, the one the title names (the company's plant, the product, the
  place, the document), so plainly that a viewer knows at once what the video is about: no side detail, no mood
  piece, no metaphor. Together they are one sequence in one world (the same subject, light and palette), each from
  a clearly different view (wide establishing, then closer on what its line names, then the detail the question is
  about), each showing what its own line says.
- The first fades up from black over its first second (lights coming on, or the camera rising out of darkness),
  and is fully lit by 1 s: a picture still dark after that is checked and thrown away (one episode's
  opening stayed dark for 3.4 s and was lost). The others start fully lit.
  Each has one slow, continuous camera move.
- On-screen text: only the key figures and names its line says (at most two pieces a shot, each short), each coming
  on as its words are said, on a solid card or panel with its own backing, large and readable. No invented facts.
- Subjects with an outline that reads at a glance (buildings, tanks, pipes, planes, ships, documents, screens), built
  with real detail: name the parts, materials and wear that make each one look filmed.
- No people, animals or hands modelled: silhouettes, shadows or what they leave behind instead.
{_design(ep)}
Shots already used on this channel (make these clearly different in set and look):
{past}

Reply with JSON only: {{"shots": [{{"title": "a few words naming the shot", "brief": "80-150 words: what is in frame and where; every piece of on-screen text in quotes; each move with its timing in seconds; the lighting; the finish", "frame_prompt": "an image-model prompt painting the shot's hero moment as a cinematic reference frame: composition, light, materials, palette; no text, letters, numbers or logos", "set": "the set and hero object in a few words", "move": "the camera move"}}]}} with exactly {len(groups)} shots, in order."""
    llm.STAGE["name"] = "cinema intro"
    try:
        got = _shots_in(llm.ask_json(system, user, max_tokens=2000 + 1200 * len(groups)))
    except Exception as e:
        print(f"Cinema: the cold open's shots failed ({str(e)[:160]}); it keeps its board", flush=True)
        return []
    out = []
    for k, (g, say) in enumerate(zip(groups, says)):
        r = got[k] if k < len(got) else {}
        if not str(r.get("brief") or "").strip():
            continue   # that line keeps its board
        out.append({"id": f"intro{k + 1}", "beats": [t["id"] for _, t in g], "start": g[0][1]["start"],
                    "frames": sum(t["frames"] for _, t in g), "say": say, "title": str(r.get("title") or "Opening")[:80],
                    "brief": str(r["brief"]).strip(), "frame_prompt": str(r.get("frame_prompt") or ""), "recipe": "none",
                    "set": str(r.get("set") or "")[:120], "move": str(r.get("move") or "slow push-in").strip().lower()[:40]})
    return out


def _outro(ep: Episode) -> dict | None:
    """The outro's shot: the picture under the episode's last seconds, designed for this episode (what the story
    was about, its title, a closing line), so every video ends on its own closing image rather than a stock card."""
    from . import llm
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    t = tl.get("outro")
    if not t or t["frames"] < 2 * FPS:
        return None
    script = ep.load("script.json")
    title = str(script.get("title", "")).strip()
    spoken = [b.get("say", "") for _, _, b in ep.beats() if b.get("say")]
    ending = " ".join(spoken[-3:])[-600:]
    topic = ep.load("topic.json").get("topic", "") if ep.has("topic.json") else ""
    past = "\n".join(f"- {h['episode']}: " + "; ".join(h["shots"]) for h in history()) or "(none yet)"
    secs = t["frames"] / FPS
    early, readable = min(1.5, secs * .2), min(3.0, secs * .35)
    system = ("You design the closing shot of a documentary YouTube channel's episode, built new in Blender for that "
              "episode alone. It is the last thing the viewer sees.")
    user = f"""Episode title: {title}
Topic: {topic}
The last lines of the narration: "{ending}"

Design the OUTRO shot: {t['frames']} frames ({secs:.1f} s) at 30 fps, with only music under it (the narration is over).
It is the story's last image, so it must feel like an ending, not a menu:
- One hero subject that is the story itself (the object, place, document or symbol the episode was about),
  seen in a calm, beautiful composition. Slow camera that comes to rest: a pull-back, a settle, a gentle orbit
  that stops; the last second is nearly still.
- Elements arrive one after another, then everything settles. The episode title is the end card ("{title}",
  large, readable, fully inside the frame) with the small line "Thanks for watching" beneath it: it starts to
  appear by {early:.1f} s and is fully readable by {readable:.1f} s, then held to the last frame (in the last
  third it came too late to read). Nothing else written, no invented facts or figures.
- Light that resolves: dusk, a lamp going warm, haze settling. Dark is fine; a subject lost in black is not.
- Do not fade to black yourself (the edit does that after your last frame).
- No people, animals or hands modelled: silhouettes, shadows or what they leave behind instead.
{_design(ep)}
Shots already used on this channel (make this one clearly different in set and look):
{past}

Reply with JSON only: {{"title": "a few words naming the shot", "brief": "80-150 words: what is in frame and where; every piece of on-screen text in quotes; each move with its timing in seconds; the lighting; the finish", "frame_prompt": "an image-model prompt painting the final end-card moment as a cinematic reference frame: composition, light, materials, palette; no text, letters, numbers or logos", "set": "the set and hero object in a few words", "move": "the camera move"}}"""
    llm.STAGE["name"] = "cinema outro"
    try:
        r = (_shots_in(llm.ask_json(system, user, max_tokens=3000)) or [{}])[0]
        brief = str(r.get("brief") or "").strip()
    except Exception as e:
        print(f"Cinema: the outro's design failed ({str(e)[:160]}); using a plain closing shot", flush=True)
        r, brief = {}, ""
    if not brief:
        brief = (f"A quiet closing shot for \"{title}\": the story's main object on a dark wooden table in warm lamplight, "
                 f"haze drifting through the beam. The camera pulls back slowly for {secs - 2:.0f} seconds and comes to rest. "
                 f"From {early:.1f} s the title \"{title}\" pops up large and centred in clean type, on a solid card, fully readable by "
                 f"{readable:.1f} s, with the small line \"Thanks for watching\" beneath it, held to the last frame.")
    return {"id": "outro", "beats": ["outro"], "start": t["start"], "frames": t["frames"], "say": "(music only: the end of the episode)",
            "title": str(r.get("title") or "Outro")[:80], "brief": brief,
            "frame_prompt": str(r.get("frame_prompt") or ""), "recipe": "none", "set": str(r.get("set") or "")[:120],
            "move": str(r.get("move") or "slow pull-back").strip().lower()[:40]}


# What a line of narration is about, so the planner is shown which recipes fit it (and doesn't reach for a
# generic room-and-object shot where the story has a figure that moves, a document, a collapse or a spread).
_TAGS = [
    ("figure", re.compile(r"\$|\d|\b(?:million|billion|trillion|percent|per cent|double[sd]?|tripl\w+|halved|soared|plunged|"
                          r"jumped|dropped|grew|shrank)\b", re.I), "recipes-maps-and-data"),
    ("document", re.compile(r"\b(?:letter|memo|headline|newspaper|front page|filing|filed|contract|report|lawsuit|indict\w+|"
                            r"statement|receipt|ledger|invoice|cheque|check|subpoena|email|wrote|signed|press release)\b", re.I),
     "recipes-archive-and-history, recipes-case-file-series"),
    ("collapse", re.compile(r"\b(?:collaps\w+|crash\w*|wiped out|bankrupt\w*|default\w*|domino|chain reaction|fell apart|"
                            r"unravel\w*|cascad\w+|spread|contagion|run on the bank|panic)\b", re.I), "recipes-worlds-and-metaphors"),
    ("reach", re.compile(r"\b(?:stores|branches|locations|offices|countries|cities|states|markets|customers|route|shipped|"
                         r"spread across|network|across the (?:country|world))\b", re.I),
     "recipes-worlds-and-metaphors"),
]


def _tags(say: str) -> str:
    """'[figure; document]' for the kinds of picture a line suggests, '' for none."""
    hit = [name for name, rx, _ in _TAGS if rx.search(say or "")]
    return f"[{'; '.join(hit)}] " if hit else ""


def _plan_story(ep: Episode, n: int, intro: bool = False) -> dict:
    """The shots for the story's own stretches of narration (one Claude call, one repair round)."""
    from . import llm
    beats = _eligible(ep, intro)
    if not any(b["ok"] for b in beats):
        print("Cinema: no line of the story can carry a 3D shot", flush=True)
        return {"shots": [], "model": MODEL, "target": n}
    max_move = max(2, -(-n // len(MOVES)) + 1)
    moves = ", ".join(MOVES)
    script = ep.load("script.json")
    recipes = _recipes()
    lines = [f"{b['id']} | ch{b['chapter']} | {b['seconds']:.1f}s | {'' if b['ok'] else '(not eligible) '}"
             f"{'' if b['ends_ok'] or not b['ok'] else '(can start or continue a stretch, not end one) '}{_tags(b['say'])}{b['say']}"
             for b in beats]
    menu = "\n".join(f"- {r[0]} ({r[1].removesuffix('.md')}): {r[2]}" for r in recipes) or "(none available)"
    past = "\n".join(f"- {h['episode']}: " + "; ".join(h["shots"]) for h in history()) or "(none yet)"
    system = ("You design the 3D cinematic shots for one episode of a documentary YouTube channel. Each shot "
              "is built new in Blender for this episode only, so the channel never repeats itself.")
    user = f"""Episode: {script.get('title', '')}
Topic: {ep.load('topic.json').get('topic', '') if ep.has('topic.json') else ''}

Pick {n} stretches of narration to show as a 3D shot each. A stretch is one or more consecutive
beats in the same chapter, {MIN_S:.0f}-{MAX_S:.0f} seconds long in total, all eligible. Spread them across the
episode. Choose lines with a concrete picture in them (a place, an object, a document, a moment, a
number that can become a physical thing), not abstract linking lines. A beat marked "not end one" is a diagram the
next beat keeps building: a stretch must not end on it.

The picture is modelled by script in Blender, with real detail, so pick hard-edged things that read at a glance: buildings, tanks,
pipes, barrels, ships, planes, trucks, signs, documents, screens, coins, stacks of cash, a lit window at night. Not
things that need fine or organic detail to be recognised (hard hats, food, clothes, faces, animals, plants close up):
in one episode a crowd of hard hats came out as rows of white eggs on shelves.

The shot shows what the line says, literally: a viewer hearing the line must see the connection within a second,
without being told. Show the thing, the place, the document or the number the line names, not a metaphor or a
mood for it. An empty white hallway under "the rival in the chair" and a sheet-draped shape under a line about a
sale meant nothing to viewers. If a line has no concrete picture, don't pick it. This comes before variety.

Some beats carry a tag in square brackets for the kind of picture the line suggests, and each recipe in the menu
below names its file. Where a tag fits, prefer that kind of recipe over a generic room-and-object shot, because those
recipes have been rendered and fixed until they work:
- [figure] a number that grows, falls or is compared: the chart, bar, line or stack-of-money recipes
  (recipes-maps-and-data, the money stacks in recipes-worlds-and-metaphors)
- [document] a paper that mattered: the newspaper headline, page reveal, evidence-board and case-file recipes
  (recipes-archive-and-history, recipes-case-file-series)
- [collapse] something falling apart or spreading through a system: the domino chain and other consequence-chain
  recipes (recipes-worlds-and-metaphors)
- [reach] how far something spread: the network-of-nodes recipe, or its places as signs, buildings or pins on a plain
  board (recipes-worlds-and-metaphors)
A tag is a hint, not an order: the "shows what the line says" rule above still comes first, and a line with no tag
may still be the best one. Don't give every shot of the episode the same kind of recipe.

Beats (id | chapter | length | narration):
{chr(10).join(lines)}

Shots already used on this channel in earlier episodes: make yours clearly different in subject, set
and look (never the same set, object or composition):
{past}

Variety inside this episode matters as much: no two of your shots may share a set or hero object, and
they must not feel like one template filled in again. Vary the scale (macro detail, tabletop, room,
landscape), the light (time of day, bright or dark, hard or soft) and the camera move from shot to shot;
the colours stay the episode's. Use any one camera move at most {max_move} times.

For every brief and frame_prompt:
{_design(ep)}

Recipe menu (proven structures; pick the closest for each shot, or "none"):
{menu}

For each shot write:
- "beats": the beat ids, in order
- "title": a few words naming the shot
- "brief": the shot brief, 80-150 words: what is in frame and where; every piece of on-screen text in
  quotes (short, and only what the narration supports); each move with its timing in seconds; the
  lighting (key, rim, fill, practicals, haze); the finish (palette, bloom, grain, vignette). One idea. Name the parts,
  materials and wear that make the hero object look real.
  No people, animals or hands modelled: silhouettes, shadows or what they leave behind instead (where the line
  has someone speaking or acting, a silhouette stands there: never the empty podium). Text and the shapes that
  carry the point in colours that stand out from what is behind them.
- "frame_prompt": a prompt for an image model to paint the hero moment of the shot as a reference
  frame: the composition, lighting, materials and palette, photographic and cinematic. No text, letters,
  numbers or logos in it (the image model garbles them).
- "recipe": the menu name it borrows from, or "none".
- "set": the set and hero object in a few words (e.g. "rain-streaked telegraph office, brass key")
- "move": the camera move, one of: {moves}

Reply with JSON only: {{"shots": [{{"beats": [...], "title": "...", "brief": "...", "frame_prompt": "...", "recipe": "...", "set": "...", "move": "..."}}]}}"""
    llm.STAGE["name"] = "cinema plan"
    budget = min(4000 + 500 * n, 64000)   # each shot's brief and frame prompt are ~350-450 tokens
    reply = llm.ask_json(system, user, max_tokens=budget)
    raw = [s for s in _shots_in(reply) if s]
    clashes = _clashes(raw, max_move)
    if clashes:   # one repair round: rewrite only the shots that repeat another
        print(f"Cinema: {len(clashes)} planned shots too alike; asking for new designs", flush=True)
        listing = "\n".join(f"{k}: {s.get('title')} | set: {s.get('set')} | move: {s.get('move')}" for k, s in enumerate(raw))
        ask = f"""These shots were planned for one episode:
{listing}

Shots {", ".join(str(k) for k in sorted(clashes))} repeat another shot's set or hero object, or overuse a camera move
(at most {max_move} uses each). Redesign each of those: same "beats", a clearly different set, object, scale,
light and move. Keep the rules of the original request:

{user}

Reply with JSON only: {{"shots": [{{"index": <number>, "beats": [...], "title": "...", "brief": "...", "frame_prompt": "...", "recipe": "...", "set": "...", "move": "..."}}]}}"""
        try:
            fix = _shots_in(llm.ask_json(system, ask, max_tokens=min(4000 + 500 * len(clashes), 64000)))
        except Exception as e:   # the shots that are fine stay: a failed repair threw the whole plan away
            print(f"Cinema: the redesign failed ({str(e)[:160]})", flush=True)
            fix = []
        for s in fix:
            k = str(s.get("index", "")).strip()
            if k.isdigit() and int(k) in clashes:   # (its beats stay, as asked, whether or not the reply repeats them)
                raw[int(k)] = {**raw[int(k)], **s, "beats": raw[int(k)].get("beats")}
        left = _clashes(raw, max_move)
        if left:
            print(f"Cinema: {len(left)} shots still alike after the repair; dropping them", flush=True)
            raw = [s for k, s in enumerate(raw) if k not in left]
    shots = _validate(raw, beats, n)
    out = {"shots": shots, "model": MODEL, "target": n}
    print(f"Cinema: {len(shots)} shots planned, {sum(s['frames'] for s in shots) / FPS:.0f}s in all", flush=True)
    return out


def _validate(shots: list, beats: list, n: int) -> list:
    """Keep shots whose beats are eligible, consecutive, in one chapter, not taken by another shot,
    and the right length; number them and add their place in the timeline."""
    pos = {b["id"]: k for k, b in enumerate(beats)}
    taken, out = set(), []
    for s in shots:
        ids = s.get("beats") or []
        ids = [str(i) for i in (ids if isinstance(ids, list) else re.split(r"[\s,]+", str(ids))) if str(i) in pos]
        if not ids:
            continue
        ks = sorted(pos[i] for i in ids)
        run = [beats[k] for k in range(ks[0], ks[-1] + 1)]
        secs = sum(b["seconds"] for b in run)
        if (not all(b["ok"] for b in run) or not run[-1]["ends_ok"] or len({b["chapter"] for b in run}) > 1
                or taken & {b["id"] for b in run}
                or not MIN_S - 1 <= secs <= MAX_S + 2 or not s.get("brief")):
            print(f"Cinema: dropped a planned shot ({s.get('title', '')!r}: {secs:.1f}s over {len(run)} beats)", flush=True)
            continue
        taken |= {b["id"] for b in run}
        out.append({"beats": [b["id"] for b in run], "start": run[0]["start"], "frames": sum(b["frames"] for b in run),
                    "say": " ".join(b["say"] for b in run), "title": str(s.get("title") or "")[:80],
                    "brief": str(s["brief"]), "frame_prompt": str(s.get("frame_prompt") or ""), "recipe": _recipe_name(s.get("recipe")),
                    "set": str(s.get("set") or "")[:120], "move": str(s.get("move") or "").strip().lower()[:40]})
    out.sort(key=lambda s: s["start"])
    for k, s in enumerate(out[:n]):
        s["id"] = f"s{k + 1:02d}"
    return out[:n]


def references(ep: Episode):
    """A reference frame per shot from Cloudflare, within CINEMA_IMAGES for the episode."""
    from . import imagegen
    if not imagegen.available():
        print("Cinema: no Cloudflare image model set up; the shots are built from their briefs alone", flush=True)
        return
    used = _images_used(ep)
    shots = ep.load("cinema/plan.json")["shots"]
    budget = image_budget(len(shots))
    for s in shots:
        out = ep.path("cinema", s["id"], "reference.png")
        if out.exists() or not s.get("frame_prompt") or (out.parent / "clip.mp4").exists():   # (a clip saved by an earlier run)
            continue
        if used >= budget:
            print(f"Cinema: image budget ({budget}) reached; {s['id']} has no reference frame", flush=True)
            continue
        try:
            # (cut at 1,700 characters: the model takes 2,048, and a long prompt pushed the "no text" ending past them)
            imagegen.generate(s["frame_prompt"][:1700] + ". Cinematic film still, 16:9, " + imagegen.NEVER, out)
            used += 1
        except Exception as e:
            print(f"Cinema: no reference frame for {s['id']} ({str(e)[:160]})", flush=True)
    ep.save("cinema/images.json", {"used": used})


def _images_used(ep: Episode) -> int:
    return ep.load("cinema/images.json")["used"] if ep.has("cinema/images.json") else 0


# ---------------------------------------------------------------- build (the PC)

# kit functions Claude isn't shown: the ones the pipeline adds, the checks kit.done runs, and flicker (the rules forbid it)
PIPELINE_ONLY = {"drop_texts", "back_texts", "cover_pops", "drop_objects", "check_frame", "text_report", "check_camera", "check_pops", "flicker",
                 "image_plane", "image_material"}   # a shot has no image files to load


def _kit_api() -> str:
    """The toolkit's functions, one line each: the signature and the first sentence of its docstring."""
    import ast
    tree = ast.parse((KIT / "kit.py").read_text(encoding="utf-8"))
    lines = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_") and node.name not in PIPELINE_ONLY:
            args = ast.unparse(node.args).replace(", image=None", "")   # (no image files: see PIPELINE_ONLY)
            doc = (ast.get_docstring(node) or "").replace("\n", " ").split(". ")[0].rstrip(".")   # lean: one sentence
            lines.append(f"kit.{node.name}({args})  # {doc}")
        elif (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id.isupper()
              and isinstance(node.value, ast.Call) and getattr(node.value.func, "id", "") == "dict"):
            lines.append(f"kit.{node.targets[0].id} = {ast.unparse(node.value)}")
    return "\n".join(lines)


def engine_for(sid: str) -> str:
    """The renderer a shot airs in, and is tested in. The same shots in both, side by side: gold, glass and big detailed
    sets are clearly better in Cycles, a card on a desk hardly differs. So the opening, where viewers decide, gets it."""
    return "cycles" if RENDERER == "cycles" or RENDERER != "eevee" and sid.startswith("intro") else "eevee"


def _system() -> str:
    """The part of every call that never changes (rules and toolkit), first and identical each time, so
    every call after the first reads it from the prompt cache."""
    return f"""You write and repair Blender 5 Python scripts (build.py) that build one cinematic 3D shot each,
rendered with {"Cycles" if RENDERER == "cycles" else "EEVEE" if RENDERER == "eevee" else "EEVEE (the episode's opening shots with Cycles)"}. Answer only in the format asked, with no explanation around it.

A build.py starts:
    import os, sys; sys.path.insert(0, os.environ["CINEMA_KIT"]); import kit
    s = kit.start()
and ends with kit.done(bloom=..., grain=..., vignette=..., warmth=...). In between it builds the set, lights,
camera move and text, with the toolkit where it fits and plain bpy where it doesn't. Under ~350 lines.
Move things with kit.move or keyframe_insert (Blender 5 actions have no .fcurves), read shader inputs by their Blender 5
names ("Emission Color", "Transmission Weight"), and leave the render settings and compositor alone. kit.done runs every check.
kit.FRAMES is the shot's length; every move is on keyframes. Never render in the script: kit.done does it.

Where two instructions disagree, the one earlier in this list wins: the house rules, the frames the words are said at, the
episode's look (its colours), the shot's brief, the reference image, the recipe.

HOUSE RULES
{RULES}

TOOLKIT (blender/kit.py)
{_kit_api()}
Font roles for kit.text(font=...): title, serif, ui, display, heavy, tall, hand, type."""


def _word_frames(ep: Episode, s: dict) -> str:
    """When each word of the shot's narration is said, as a frame of the shot ("The 1, bank 8, ...")."""
    try:
        timing = ep.load("audio/timing.json")
        starts = {t["id"]: t["start"] for t in ep.load("timeline.json")}
    except Exception:
        return ""
    out = []
    for bid in s.get("beats") or []:
        for w, at in (timing.get(bid) or {}).get("words") or []:
            if bid in starts:
                f = round((starts[bid] + at - s["start"]) * FPS) + 1
                w = str(w).rstrip(",")   # ("third," broke this list where it is read back: one word in twenty was lost)
                if w and 1 <= f <= s["frames"]:
                    out.append(f"{w} {f}")
    return ", ".join(out)


def _palette(ep: Episode) -> str:
    """The episode's look, as a suggestion for the shot's palette."""
    try:
        from .looks import look_for, style
        lk = look_for(ep.slug, ep.load("script.json"))
        lk = {**lk, **style(lk)}
    except Exception:
        return ""
    bits = [f"the boards are {lk['board']}", f"walls {', '.join(lk['walls'][:3])}"]
    if lk.get("floors"):
        bits.append(f"floors {', '.join(lk['floors'][:2])}")
    if lk.get("tint"):
        bits.append(f"light tint {lk['tint']}")
    if lk.get("accent"):
        # (one accent can't stand out from both a pale and a dark ground at the 3:1 the text check asks for)
        bits.append(f"accent {lk['accent']} on a pale card or surface, {lk['accent_dark']} on a dark one")
    if lk.get("brand"):
        bits.append(f"the company's own colours, main one first, are {', '.join(lk['brand'])}: its signs, cards and products are in them")
    return f"'{lk['name']}': " + "; ".join(bits)


def _brief(ep: Episode, s: dict, recipe: str) -> str:
    frames = s["frames"]
    words = _word_frames(ep, s)
    palette = _palette(ep)
    ref = ep.dir / "cinema" / s["id"] / "reference.png"
    return f"""SHOT: {frames} frames ({frames / FPS:.1f} s) at 30 fps, under this narration:
"{s['say']}"

BRIEF
{s['brief']}
{f"""
WHEN EACH WORD IS SAID (word, then the frame of this shot):
{words}
Bring each piece of text on as its words are said (up to half a second before, never seconds early), so the
viewer reads what they hear; anything the narration doesn't say comes on in the first second. A text whose words
are said in the last second comes on by frame {max(1, frames - FPS)}, so it has settled before the cut.""" if words else ""}
{f"""
THE CHANNEL'S LOOK for this episode: {palette}. These colours win over the brief's, the reference's and the recipe's, so the 3D shots cut
with the rest of the episode (paper cards, the investigation board, stylised scenes):
- Colour the set's walls, floors and big surfaces from the walls/floors listed; the accent colour goes on the one thing
  the viewer must notice (the key figure, a stamp, a highlight, or the hero's edge light). No other saturated hue.
- These shots are the episode's detailed, filmed-looking moments: they share its colours, not its low-poly shapes.
- The look's colour tint is added to the finished clip for you (do not grade the shot toward it twice): keep
  kit.done's warmth near 0.""" if palette else ""}

{f"REFERENCE: {ref} is the agreed look (made by an image model, so it has no text). Read it, then match its composition and light, add the brief's text yourself, and leave out anything in it the house rules forbid." if ref.exists() else "No reference image: build to the brief."}
There are no photos or other image files to load: a picture in the brief is modelled, or a print with a few simple shapes on it.
{"RECIPE IT BORROWS FROM (written for Cycles and 4K: take its structure and its warnings only. Skip its render settings, files, supplied models, saving and approval steps, and anything the house rules forbid, such as flicker or counting numbers)" + chr(10) + recipe if recipe else ""}"""


WRITE = """Write build.py for this shot. Reply with the whole script in one ```python block and nothing else."""

REVIEW = """Here is build.py and its test: {sheet} shows the hero frame {mid} on top, and frames {rest} below it in
order (left to right, top row first), so you can see how the shot moves.{refline} In-frame check (text it lists as
cut off, hidden, coming on too late or seconds early, misspelled, with an invented figure or a character its font lacks is a fault to
fix): {check}

This is look {look} of {looks}. The aim is a shot good enough to air, not a perfect one. Only a fault a viewer would
notice and mind is worth an edit: a word misspelled or unreadable, the subject missing, cut off or tiny, a black or
empty frame (unless the brief fades up from black there), something clipping through something else, something popping in or out between frames that should move
smoothly, a light or surface flashing, the camera showing nothing of the story, light so dark that
the picture is lost, a word or a shape too close in colour to what is behind it to read at a glance (a white chart on
a white table, pale text on a pale wall), a place where someone acts (a podium, a desk, a chair) standing empty when
the narration has someone there. Taste is not a fault: the amount of haze, a slightly different angle, colours a little off the
brief, small spacing. Leave all of that alone.{earlier}
- No such fault: reply with exactly: OK
- The shot doesn't show what the narration says, and no edit could make it (it shows another thing altogether,
  or a mood where the line names a thing): reply with exactly OFF TOPIC, then one line saying why. The shot is
  dropped and the episode's own picture stays: better than a shot that leaves the viewer wondering why it's there.
  (Never for a shot with no narration, only music.)
- Otherwise reply with edits to build.py, as one or more blocks of
<<<<<<< SEARCH
(lines copied exactly from build.py)
=======
(their replacement)
>>>>>>> REPLACE
  and nothing else. Fix only those faults and change nothing else.

build.py:
```python
{script}
```"""

BLANK = """build.py runs, but the camera sees nothing in part of the shot, so it would render as a flat, empty colour:
{why}
Usual causes: the camera (or a push, orbit or move) ends up inside or right against an object or the floor; the focus point
is far from what fills the frame (with a low fstop everything melts into one colour); a big object sits between the
camera and the subject; the lights are far too weak, or the haze far too thick. Fix it so the subject is in view, and in focus, in every frame."""

FIX = """build.py failed in Blender:
{error}

Reply with edits to build.py that fix it, as one or more blocks of
<<<<<<< SEARCH
(lines copied exactly from build.py)
=======
(their replacement)
>>>>>>> REPLACE
and nothing else.

build.py:
```python
{script}
```"""


LOOK = """The test render is in {sheet}: frame {mid} on top, frames {rest} below it in order (left to right, top row first).
Read it first, to see what is wrong.

"""

FRESH = """

Patching it hasn't worked. Reply instead with the whole script, written again more simply, in one ```python block: the same
idea with fewer objects, the subject in the open, and a camera path that starts and ends a clear distance from everything."""


def _code(text: str) -> str:
    m = re.findall(r"```[ \t]*(?:python|py)?[ \t]*\n(.*?)```", text, re.S | re.I)
    if not m:   # a whole script sent without its fence, or with only the opening one
        m = re.findall(r"^(?:import|from) .*^kit\.done\([^\n]*", text, re.S | re.M)
    return max(m, key=len).strip() + "\n" if m else ""


def _compiles(script: str) -> bool:
    try:
        compile(script, "build.py", "exec")
        return True
    except (SyntaxError, ValueError):
        return False


def _apply_edits(script: str, text: str) -> str | None:
    """Apply SEARCH/REPLACE blocks; None if a block's SEARCH text isn't in the script exactly once, a block is
    malformed, or the edits break the script's syntax (a full script in a code block is taken as a rewrite)."""
    text = text.replace("\r\n", "\n")
    blocks = re.findall(r"<{7,} SEARCH[ \t]*\n(.*?)\n={7,}[ \t]*\n(.*?)\n?>{7,} REPLACE", text, re.S)
    if len(blocks) != len(re.findall(r"^<<<<<<<", text, re.M)):
        return None   # (never half of the edits, nor the markers themselves as the script)
    if not blocks:
        new = _code(text)
        return None if "kit.done(" in script and "kit.done(" not in new else new or None   # (a snippet is not the script)
    was = script
    for old, new in blocks:
        at = script.find(old)
        before, after = script[:at], script[at + len(old):]
        lead = before[before.rfind("\n") + 1:]
        # found once, and not inside a longer word or number ("power=30" in "power=300")
        if script.count(old) == 1 and not (re.search(r"\w$", before) and re.match(r"\w", old)
                                           or re.search(r"\w$", old) and re.match(r"\w", after)):
            if lead and not lead.strip() and not all(x.startswith(lead) for x in new.split("\n")[1:] if x.strip()):
                new = new.replace("\n", "\n" + lead)   # copied without its indent: every line of the new text gets it
            script = before + new + after
            continue
        # the same lines but for spaces at their ends or blank lines around them
        have, want = script.split("\n"), [x.rstrip() for x in old.strip("\n").split("\n")]
        at = [i for i in range(len(have) - len(want) + 1) if [x.rstrip() for x in have[i:i + len(want)]] == want]
        if len(at) != 1 or not any(want):
            return None
        script = "\n".join(have[:at[0]] + new.strip("\n").split("\n") + have[at[0] + len(want):])
    return script if _compiles(script) or not _compiles(was) else None


# Each Blender run gets its own GPU at Modal, CINEMA_GPUS at once.
GPU = threading.Semaphore(max(1, int(os.getenv("CINEMA_GPUS") or 10)))


class _OutOfTime(Exception):
    """A usage limit that would outlast the time budget: the shot is set aside for the next job."""


class _ModalDown(_OutOfTime):
    """Modal can't run anything now (an outage, its spending limit): nothing wrong with the shot, so it waits too."""


class _ModalOff(_ModalDown):
    """Modal has switched the workspace off (its credit or spending limit is used up): no wait and no later job brings
    it back within this run."""


MODAL_OFF = re.compile(r"workspace\b.*\bis disabled|spend(ing)? limit|billing|payment (method|required)", re.I | re.S)
OFF_NOTE = "modal-off"   # beside the shots, in the job that found out: `remaining` then asks for no other job


def _past(margin_min: float = 0) -> bool:
    """Whether the time budget (CINEMA_MINUTES) is used up, keeping margin_min minutes in hand."""
    return bool(BUDGET) and time.time() - STARTED > (BUDGET - margin_min) * 60


def _modal_blender():
    import modal
    return modal.Function.from_name("long-videos-blender", "blender")


SPEND = "modal.jsonl"   # cinema/modal.jsonl: a line for each Blender run at Modal, what it took and about what it cost
_SPEND_LOCK = threading.Lock()


def _spent(shot_dir: Path, env: dict, res: dict) -> None:
    """Notes one run's machine time and estimated price (its files' transfer is free)."""
    if not res.get("usd"):   # (a renderer deployed before it told)
        return
    kind = "tests" if env.get("CINEMA_MODE") != "render" else "previews" if env.get("CINEMA_SCALE") else "final renders"
    try:
        with _SPEND_LOCK, open(shot_dir.parent / SPEND, "a", encoding="utf-8") as f:
            f.write(json.dumps({"shot": shot_dir.name, "kind": kind, "seconds": res.get("seconds") or 0, "usd": res["usd"]}) + "\n")
    except OSError as e:   # never a reason to lose a render
        print(f"  Modal cost not noted ({e})", flush=True)


def spending(folder: Path, shot: str = "", skip: int = 0) -> tuple:
    """(dollars, machine hours, "final renders $0.44, previews $0.15, tests $0.03") of an episode's 3D shots or one of them,
    from its cinema folder; skip: leave out that many lines, the earlier jobs'. An estimate from machine time: the real
    bill is at modal.com, Usage and Billing."""
    f, rows = folder / SPEND, []
    for ln in f.read_text(encoding="utf-8").splitlines()[skip:] if f.exists() else []:
        try:
            r = json.loads(ln)
            rows.append((r["shot"], r["kind"], float(r["usd"]), float(r["seconds"])))
        except (ValueError, KeyError, TypeError):   # (a job stopped in the middle of a line)
            continue
    kinds = {}
    for _, kind, usd, _ in (rows := [r for r in rows if not shot or r[0] == shot]):
        kinds[kind] = kinds.get(kind, 0) + usd
    return (sum(r[2] for r in rows), sum(r[3] for r in rows) / 3600,
            ", ".join(f"{k} ${v:.2f}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))


def _run_modal(shot_dir: Path, env: dict, timeout: int) -> subprocess.CompletedProcess:
    """One Blender run at Modal: the shot folder and the kit go up, the files the run wrote come back."""
    files = {}
    for p in [KIT / "kit.py", *(KIT / "fonts").glob("*"), *(ROOT / "scenes" / "assets" / "fonts").glob("*"),
              *shot_dir.rglob("*")]:
        rel = p.relative_to(shot_dir).parts if p.is_relative_to(shot_dir) else ()
        if p.is_file() and not (rel and rel[0] in ("tests", "frames")) and p.suffix not in (".blend", ".blend1", ".mp4"):
            files[str(p)] = p.read_bytes()
    keep = {k: v for k, v in env.items() if k.startswith("CINEMA_")}
    cmd = ["modal:blender", str(shot_dir / "build.py")]
    for attempt in range(3):   # Modal itself failing (a lost connection, no GPU free) is tried again
        try:
            res = _modal_blender().remote(files, str(shot_dir / "build.py"), str(shot_dir), keep, timeout)
            break
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:500]}"
            if MODAL_OFF.search(err):   # (one run spent an hour and two more jobs asking a workspace out of credit again)
                raise _ModalOff(f"Modal has switched the workspace off: {err[:200]}") from e
            print(f"  Modal error ({err[:200]}); {'trying again in a minute' if attempt < 2 else 'giving up'}", flush=True)
            time.sleep(60 if attempt < 2 else 0)
    else:
        # Modal itself, or this scene (too heavy for the machine's memory, say)? A run of nothing tells: Claude can't
        # fix an outage, and one shot too big for the machine must not set the others aside.
        try:
            hello = shot_dir / "hello.py"
            alive = _modal_blender().remote({str(hello): b"print('hello')"}, str(hello), str(shot_dir), {}, 60)["returncode"] == 0
        except Exception as e:
            if MODAL_OFF.search(str(e)):
                raise _ModalOff(f"Modal has switched the workspace off: {str(e)[:200]}") from e
            alive = False
        if not alive:
            raise _ModalDown(f"Modal is not answering: {err[:200]}")
        return subprocess.CompletedProcess(cmd, 1, "", f"Error: Blender was stopped before it finished, three times ({err}): "
                                                       "the scene is probably too heavy for its machine (8 GB of memory)")
    _spent(shot_dir, env, res)
    if res["timeout"]:
        raise subprocess.TimeoutExpired(cmd, timeout, res["stdout"], res["stderr"])
    for path, data in res["outputs"].items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data)
    return subprocess.CompletedProcess(cmd, res["returncode"], res["stdout"], res["stderr"])


NO_GPU = "CYCLES needs a GPU"   # (blender/kit.py's words)


def run_blender(shot_dir: Path, mode: str, out: str, frame=0, timeout: int = 3600,
                frames: tuple = (), extra: dict | None = None, engine: str = "") -> subprocess.CompletedProcess:
    """One Blender run in the shot's renderer (or `engine`). Where Cycles finds no GPU it can use, the run is done in EEVEE."""
    engine = engine or engine_for(shot_dir.name)
    if engine == "cycles":
        extra = {"CINEMA_ENGINE": "CYCLES", "CINEMA_SAMPLES": CYCLES_SAMPLES, **(extra or {})}
    meta = json.loads((shot_dir / "shot.json").read_text())
    env = {**{k: v for k, v in os.environ.items() if k.startswith("CINEMA_")}, "CINEMA_KIT": str(KIT), "CINEMA_SHOT": str(shot_dir), "CINEMA_MODE": mode,
           "CINEMA_FRAMES": str(meta["frames"]), "CINEMA_FRAME": str(frame or meta["frames"] // 2), "CINEMA_OUT": out,
           "CINEMA_RANGE": f"{frames[0]}-{frames[1]}" if frames else "", **(extra or {})}
    with GPU:
        r = _run_modal(shot_dir, env, timeout)
    if engine == "cycles" and r.returncode and NO_GPU in (r.stderr or "") + (r.stdout or ""):
        print(f"  {shot_dir.name}: Cycles found no GPU it can use at Modal; this run is done in EEVEE", flush=True)
        return run_blender(shot_dir, mode, out, frame, timeout, frames,
                           {k: v for k, v in (extra or {}).items() if k not in ("CINEMA_ENGINE", "CINEMA_SAMPLES")}, "eevee")
    return r


def _test_frames(shot_dir: Path, frames: list, pattern: Path) -> tuple:
    """Test frames in one Blender run (one turn on the GPU): (ok, in-frame check, error text)."""
    for f in frames:   # a frame left over from an earlier run must not pass for a new one
        Path(str(pattern).replace("####", f"{f:04d}")).unlink(missing_ok=True)
    try:
        r = run_blender(shot_dir, "still", str(pattern), ",".join(str(f) for f in frames), timeout=1200)
    except subprocess.TimeoutExpired:
        return False, "not run", f"Blender took over 20 minutes for {len(frames)} test frames: the scene is far too heavy."
    log = (r.stdout or "") + (r.stderr or "")
    check = next((ln.split(" ", 1)[1] for ln in log.splitlines() if ln.startswith("IN_FRAME_CHECK")), "not run")
    cam = next((ln.split(" ", 1)[1] for ln in log.splitlines() if ln.startswith("CAMERA_CHECK ")), "")
    if cam.startswith("["):   # stretches where the camera sees nothing: the shot would render as a flat colour
        check += "\nCAMERA: " + "; ".join(f"frames {p['from']}-{p['to']}: {p['why']}" for p in json.loads(cam))
    pops = next((ln.split(" ", 1)[1] for ln in log.splitlines() if ln.startswith("POP_CHECK ")), "")
    if pops.startswith("["):   # boxes appearing and vanishing at the ends of a conveyor belt
        check += ("\nPOPS (moving things must come from and go into something: a machine housing, a chute, a doorway, "
                  "a tunnel, or out of frame): " + "; ".join(f"{p['object']} {p['why']} at frame {p['frame']}" for p in json.loads(pops)))
    texts = next((ln.split(" ", 1)[1] for ln in log.splitlines() if ln.startswith("TEXTS_ON_SCREEN ")), "")
    if texts and (shot_dir / "words.json").exists():
        try:
            faults = text_faults(json.loads(texts), json.loads((shot_dir / "words.json").read_text()))
        except Exception as e:   # a check that can't run never fails the shot
            faults = []
            print(f"  text check not run ({type(e).__name__}: {e})", flush=True)
        if faults:
            check += "\nTEXT: " + "; ".join(faults)
    missing = [f for f in frames if not Path(str(pattern).replace("####", f"{f:04d}")).exists()]
    if r.returncode or missing:
        err = "\n".join(ln for ln in log.splitlines() if "Error" in ln or "Traceback" in ln or ln.startswith("  "))
        return False, check, (err or log)[-2500:]
    return True, check, ""


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def _num(tok: str) -> str:
    """A figure as bare digits ("$1,007.5M" -> "1007.5", "8.50" -> "8.5")."""
    t = re.sub(r"[^\d.]", "", tok).strip(".")
    return t.rstrip("0").rstrip(".") if "." in t else t.lstrip("0") or "0"


_SCALES = {"thousand": 10 ** 3, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}


def _spoken(toks: list) -> set:
    """The figures the narration spells out, as bare digits: "three hundred" 300, "two thousand twelve" 2012,
    "nineteen ninety four" 1994, "six fifty" 650, "one point four billion" 1.4 (and 1400000000)."""
    nums, total, cur, last, k = set(), 0, 0, None, 0   # last: the number under 100 just read, if nothing came after it

    def add(v):
        nums.add(_num(f"{v:.4f}"))
    while k < len(toks):
        w, nxt = toks[k], toks[k + 1] if k + 1 < len(toks) else ""
        k += 1
        if w in _ONES or w in _TENS:
            v = _ONES.index(w) if w in _ONES else _TENS[w]
            if w in _TENS and nxt in _ONES[1:10]:
                add(v)
                v, k = v + _ONES.index(nxt), k + 1
            add(v)
            if last is not None:   # two in a row: a year or a price ("nineteen ninety four", "six fifty"), or a new number
                if v >= 10:
                    add(last * 100 + v)
                total = cur = 0
            elif cur % 100:
                total = cur = 0
            cur, last = cur + v, v
            add(total + cur)
        elif w == "hundred":
            cur, last = max(cur, 1) * 100, None
            add(total + cur)
        elif w in _SCALES:
            add(total + cur)
            total, cur, last = (total + (cur or (0 if total else 1))) * _SCALES[w], 0, None
            add(total)
        elif w == "point" and (total or cur) and nxt in _ONES + list(_TENS) + ["oh"]:
            digits = ""
            while k < len(toks) and (toks[k] in _ONES or toks[k] in _TENS or toks[k] == "oh"):
                v = 0 if toks[k] == "oh" else _ONES.index(toks[k]) if toks[k] in _ONES else _TENS[toks[k]]
                if toks[k] in _TENS and k + 1 < len(toks) and toks[k + 1] in _ONES[1:10]:
                    v, k = v + _ONES.index(toks[k + 1]), k + 1
                digits, k = digits + str(v), k + 1
            cur, last = float(f"{int(total + cur)}.{digits}"), None
            total = 0
            add(cur)
        elif w != "and" or not (total or cur >= 100):
            total, cur, last = 0, 0, None
        else:
            last = None
    return nums


def allowed_words(texts: list) -> dict:
    """What on-screen text may say: every word and figure in these texts (the episode's script, the shot's
    brief and narration), with the numbers the narration spells out ("thirty", "two thousand twelve") as figures too."""
    blob = " ".join(texts)
    words = {w.lower().strip("'’-") for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", blob)}
    nums = {_num(n) for n in re.findall(r"\d[\d,.]*", blob)}
    nums |= _spoken(re.findall(r"[a-z]+", blob.lower()))
    return {"words": sorted(words), "numbers": sorted(nums)}


def _font_file(name: str) -> Path | None:
    for d in (KIT / "fonts", ROOT / "scenes" / "assets" / "fonts"):
        if (d / name).exists():
            return d / name
    return None


def text_faults(texts: list, allowed: dict) -> list:
    """What is wrong with the shot's on-screen text, found without looking: a word that is in no dictionary and
    nowhere in the episode's script (a typo: "Goodwil"), a figure of two or more digits that is nowhere in the
    script (an invented number), a character the font can't draw (it shows as an empty box). Each a line."""
    out, words, nums = [], set(allowed.get("words", [])), set(allowed.get("numbers", []))
    try:
        from spellchecker import SpellChecker
        spell = SpellChecker()
    except Exception:   # no word list: only the script's own words and figures are checked
        spell = None
    for t in texts:
        body = t.get("body", "")
        for w in re.findall(r"[A-Za-z][A-Za-z'’]*", body):
            low = w.lower().removesuffix("'s").removesuffix("’s").strip("'’")
            if len(low) > 2 and low not in words and spell is not None and spell.unknown([low]):
                out.append(f"text {body!r}: {w!r} is not a word and not in the script: a typo? Spell it as the script does")
        for n in re.findall(r"\d[\d,.]*\d|\d", body):
            if len(re.sub(r"\D", "", n)) >= 2 and _num(n) not in nums:
                out.append(f"text {body!r}: the figure {n!r} is not in the script or the narration: use the script's "
                           "figure or take it out (no invented numbers)")
        f = _font_file(t.get("font", ""))
        if f is not None and f.suffix.lower() in (".ttf", ".otf"):
            try:
                from PIL import Image, ImageDraw, ImageFont
                font = ImageFont.truetype(str(f), 40)

                def ink(c):
                    im = Image.new("L", (90, 90))
                    ImageDraw.Draw(im).text((20, 10), c, font=font, fill=255)
                    return im.tobytes()
                box = ink(chr(0x10FFFD))   # what a missing character draws
                gone = sorted({c for c in body if not c.isspace() and ink(c) == box})
                if gone:
                    out.append(f"text {body!r}: the font {f.name} has no {' '.join(gone)} (they show as empty "
                               "boxes): use another font role for this text, or other characters")
            except Exception:
                pass
    said = allowed.get("said") or []   # [word, frame] of the shot's narration
    small = {"the", "a", "an", "of", "and", "to", "in", "on", "for", "at", "by", "it", "its", "is", "was", "with"}
    for t in texts:
        shows = t.get("shows")
        keys = [w.lower() for w in re.findall(r"[A-Za-z]+", t.get("body", "")) if w.lower() not in small and len(w) > 2]
        if not shows or not keys or not said:
            continue
        hit = next((f for w, f in said if re.sub(r"[^a-z]", "", str(w).lower()) in keys), None)
        if hit is not None and shows < hit - FPS and shows > FPS // 2:
            out.append(f"text {t['body']!r}: comes on at frame {shows}, {(hit - shows) / FPS:.1f} s before its words are "
                       f"said (frame {hit}): bring it on with them")
    return list(dict.fromkeys(out))


TEST_FRAMES = 7   # frames rendered in each test: the first, the last and five between (the middle is the hero)


def test_frames(frames: int) -> list:
    """The frames a test renders, in order: spread evenly from the first to the last."""
    return sorted({max(1, round(1 + k * (frames - 1) / (TEST_FRAMES - 1))) for k in range(TEST_FRAMES)})


# ---------------------------------------------------------------- text readability (a hard gate)

TEXT_CONTRAST = 3.0     # the text's ink against what is right behind it (as WCAG's 3:1 for large text)
TEXT_FADE_S = 1.5       # the picture fading up or down at a shot's ends: text frames there that are far darker
TEXT_FADE_DIM = 0.4     # (under this share of the shot's typical brightness) are a fade, not unreadable text


def _rgb(src, frames: list | None = None, width: int = 1920, finish: str = ""):
    """Frames as RGB arrays: from a PNG (frames None; with the shot's finish_filter, as it will air) or the given frame
    numbers (from 1) of a video."""
    import tempfile
    import numpy as np
    h = width * 9 // 16
    if frames is None:
        cmd = ["ffmpeg", "-v", "error", "-i", str(src)]
    else:
        sel = "+".join(f"eq(n\\,{f - 1})" for f in frames)
        cmd = ["ffmpeg", "-v", "error", "-i", str(src), "-vf", f"select='{sel}'", "-fps_mode", "passthrough"]
    with tempfile.TemporaryFile() as f:   # (on disk: a long shot's frames at full size are over a gigabyte)
        subprocess.run(cmd + ["-vf" if frames is None else "-s", (f"{finish}," if finish else "") + f"scale={width}:{h}" if frames is None
                              else f"{width}x{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=f, stderr=subprocess.DEVNULL)
        raw = np.memmap(f, np.uint8, "r") if os.fstat(f.fileno()).st_size else np.zeros(0, np.uint8)
    return raw.reshape(-1, h, width, 3)


def text_contrast(rgb, box: list, scale: float = 1.0) -> float | None:
    """How far a text stands out from what is right behind it: the box it fills on screen split into its two
    tones (Otsu), as a contrast ratio of their luminance (1 = invisible, 21 = black on white). None: too small
    to measure (the size check covers that)."""
    import numpy as np
    x0, y0, x1, y1 = [int(round(v * scale)) for v in box[1:5]]
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 <= x0 or y1 <= y0 or (x1 - x0) * (y1 - y0) < 60 * min(1.0, scale / 0.5) ** 2:   # (the preview's quarter size measures smaller boxes)
        return None
    c = rgb[y0:y1, x0:x1].reshape(-1, 3).astype(float) / 255
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lum = lin @ np.array([0.2126, 0.7152, 0.0722])
    g = np.clip((lum ** (1 / 2.2)) * 255, 0, 255).astype(int)
    hist = np.bincount(g, minlength=256).astype(float)
    total, best, cut = hist.sum(), -1.0, 128
    cum, mu = np.cumsum(hist), np.cumsum(hist * np.arange(256))
    for k in range(1, 255):   # Otsu: the split with the most between-class variance
        w0, w1 = cum[k], total - cum[k]
        if w0 < 1 or w1 < 1:
            continue
        m0, m1 = mu[k] / w0, (mu[-1] - mu[k]) / w1
        v = w0 * w1 * (m0 - m1) ** 2
        if v > best:
            best, cut = v, k
    lo, hi = lum[g <= cut], lum[g > cut]
    if min(len(lo), len(hi)) < 0.02 * len(lum):   # one flat tone: the words don't show at all
        return 1.0
    return float((hi.mean() + 0.05) / (lo.mean() + 0.05))


def _fading(report: dict, rgb_by_frame: dict) -> set:
    """Frames given that are part of the whole picture fading up from or down to dark at the shot's ends (the
    lights coming on): much darker than the shot's typical frame, and within TEXT_FADE_S of an end."""
    import numpy as np
    total = int(report.get("frames") or 0)
    if not total or len(rgb_by_frame) < 3:
        return set()
    lum = {f: float(np.asarray(rgb).mean()) for f, rgb in rgb_by_frame.items()}
    typical = float(np.median(list(lum.values())))
    edge = TEXT_FADE_S * FPS
    return {f for f, v in lum.items() if (int(f) <= edge or int(f) > total - edge) and v < TEXT_FADE_DIM * typical}


def _contrasts(report: dict, rgb_by_frame: dict, scale: float = 1.0) -> dict:
    """{text object: [(frame, contrast)]} in the rendered frames given, the picture's own fades left out."""
    seen, fade = {}, _fading(report, rgb_by_frame)
    for f, rgb in rgb_by_frame.items():
        if f in fade:
            continue
        for box in report.get("boxes", {}).get(str(f), []):
            r = text_contrast(rgb, box, scale)
            if r is not None:
                seen.setdefault(box[0], []).append((f, r))
    return seen


def _still_contrasts(shot_dir: Path) -> dict:
    """What the test stills of this very build.py measured ({} when it has not been tested)."""
    try:
        return json.loads((shot_dir / "tests" / f"contrast_{_script_hash(shot_dir)}.json").read_text())
    except (OSError, ValueError):
        return {}


def _as_full_size(seen: dict, stills: dict) -> dict:
    """Contrasts measured in the small preview as they would be at full size. Letters a few pixels high blur into what is
    behind them: a text of 7:1 measured 2.7:1 in the preview, so nearly every label was sent back, then taken out. How
    much a text loses is read off the test stills (full size) nearest in time; one they never saw, or that all but
    vanishes at the preview's size, is left to the check of the finished render."""
    import math
    out = {}
    for name, rs in seen.items():
        loss = []
        for f, r in stills.get(name, []):
            g, small = min(rs, key=lambda x: abs(x[0] - f))
            if abs(g - f) <= 2 and r > 1.5:
                loss.append((f, min(1.0, math.log(small) / math.log(r))))
        for f, r in rs if loss else []:
            k = min(loss, key=lambda x: abs(x[0] - f))[1]
            if k >= .1:
                out.setdefault(name, []).append((f, math.exp(math.log(r) / k)))
    return out


def text_unreadable(report: dict, rgb_by_frame: dict, scale: float = 1.0, stills: dict | None = None) -> list:
    """Every text fault of a shot: the geometry faults Blender found (cut off, turned away, too small, hidden), and
    texts too close in tone to what is behind them in any rendered frame given ({frame: rgb}) where the text is
    fully shown (Blender leaves out a text growing, shrinking, hidden or faded; a fade of the whole picture at the
    shot's ends is left out here). No share of frames is allowed to fail: one unreadable frame fails the shot.
    stills: the frames are the small preview's, read against these contrasts of the full-size test stills."""
    if not report or report.get("error"):
        return ["the text check could not run" + (f": {report['problems'][0]['problem']}" if report and report.get("problems") else "")]
    out = [f"\"{p.get('body', '')}\" ({p['object']}), frames {p['frames']}: {p['problem']}" for p in report.get("problems") or []]
    seen = _contrasts(report, rgb_by_frame, scale)
    if stills is not None:
        seen = _as_full_size(seen, stills)
    least = TEXT_CONTRAST * (1 if stills is None else .8)   # (worked out from the small preview, it is only roughly right)
    for name, rs in seen.items():
        low = [(f, r) for f, r in rs if r < least]
        if low:
            body = report.get("bodies", {}).get(name, name)
            worst = min(r for _, r in low)
            out.append(f"\"{body}\" ({name}): too close in tone to what is behind it to read (contrast {worst:.1f}:1, at least "
                       f"{TEXT_CONTRAST:.0f}:1) in {len(low)} of {len(rs)} checked frames, e.g. frame {low[0][0]}: give it a "
                       f"solid card or panel of a clearly different tone behind it, out of any beam, glare or haze")
    return out


def _script_hash(shot_dir: Path) -> str:
    import hashlib
    return hashlib.sha1((shot_dir / "build.py").read_bytes()).hexdigest()[:16]


TEXTFIX = """build.py's shot has text a viewer can't read (measured in the rendered test frames; none of it may stay):
{why}

Fix every one: text wholly inside the frame for the whole time it is shown, facing the camera, large, on a solid
backing of a clearly different tone, with nothing ever passing in front of it. Reply with edits to build.py, as one
or more blocks of
<<<<<<< SEARCH
(lines copied exactly from build.py)
=======
(their replacement)
>>>>>>> REPLACE
and nothing else.

build.py:
```python
{script}
```"""


def text_gate(shot_dir: Path, frames: int) -> list:
    """The text faults of the build.py as it is now ([] = every text readable): from its last test when that test
    was of this very script, else from a new test."""
    v = shot_dir / "tests" / "text_verdict.json"
    got = json.loads(v.read_text()) if v.exists() else {}
    if got.get("hash") != _script_hash(shot_dir):
        t = test(shot_dir, frames, 95)
        if not t["ok"]:
            return [f"the shot no longer renders its test frames ({str(t.get('error') or '')[-300:].strip()})"]
        got = json.loads(v.read_text()) if v.exists() else {}
    return got.get("unreadable", ["the text check did not run"]) + _preview_text(shot_dir)


_ADDED = re.compile(r"^[ \t]*kit\.(?:drop_texts|cover_pops|drop_objects)\(.*\)\n", re.M)   # lines the gates add before kit.done


def _preview_text(shot_dir: Path) -> list:
    """The text faults the last whole-shot preview found between the test stills, while build.py is that script
    (give or take the lines the gates add), less the texts kit.drop_texts takes out. Without this, a text unreadable
    only between the stills passed every gate and the shot was thrown away after its full render."""
    try:
        got = json.loads((shot_dir / "tests" / "preview_text.json").read_text())
        script = (shot_dir / "build.py").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return []
    import hashlib
    if got.get("hash") != hashlib.sha1(_ADDED.sub("", script).encode()).hexdigest()[:16]:
        return []
    import ast
    gone = {n for names in re.findall(r"kit\.drop_texts\((\[.*\])\)", script) for n in ast.literal_eval(names)}
    return [t for t in got.get("text") or [] if not ((m := FAULT_OBJECT.match(t)) and m.group(1) in gone)]


def pop_gate(shot_dir: Path, frames: int) -> list:
    """What still pops in or out of view in the build.py as it is now ([] = nothing): from its last test when that
    test was of this very script, else from a new test."""
    v = shot_dir / "tests" / "text_verdict.json"
    got = json.loads(v.read_text()) if v.exists() else {}
    if got.get("hash") != _script_hash(shot_dir):
        t = test(shot_dir, frames, 96)
        if not t["ok"]:   # (Blender's error kept, so a fix that breaks the build can be traced)
            return [{"object": "", "why": f"the shot no longer renders its test frames ({str(t.get('error') or '')[-300:].strip()})"}]
        got = json.loads(v.read_text()) if v.exists() else {}
    return got.get("pops", [{"object": "", "why": "the pop check did not run"}])


def _before_done(script: str, line: str) -> str | None:
    """The script with a line added just before kit.done, or None if kit.done isn't on a line of its own."""
    cut = script.rfind("kit.done(")
    start = script.rfind("\n", 0, cut) + 1
    if cut < 0 or script[start:cut].strip():
        return None
    return f"{script[:start]}{script[start:cut]}{line}\n{script[start:]}"


def cover_pops(shot_dir: Path, frames: int, pops: list) -> list:
    """Things still popping in or out of view after every fix: build.py gets kit.cover_pops (a tunnel housing
    built around each spot, or the thing taken out if it pops in mid-air) and is tested again; where that doesn't do and
    they are all flat cards or sheets, not what the shot is about, they are taken out (two of an episode's three opening
    shots were lost to a housing round a card). Returns what still pops ([] = fixed); build.py is put back unless it is
    fixed with its text still readable."""
    script = (shot_dir / "build.py").read_text(encoding="utf-8")
    if not pops or not all(p.get("object") and p.get("at") for p in pops):
        return pops or []
    keep = [{k: p[k] for k in ("object", "at", "way", "size", "on") if k in p} for p in pops]
    lines = [f"kit.cover_pops({keep!r})"]
    if all(p.get("size") and min(p["size"]) < .15 * max(p["size"]) for p in pops):
        lines.append(f"kit.drop_objects({sorted({p['object'] for p in pops})!r})")
    left = pops
    for line in lines:
        new = _before_done(script, line)
        if not new:
            break
        (shot_dir / "build.py").write_text(new, encoding="utf-8")
        left = pop_gate(shot_dir, frames)
        if not left and not text_gate(shot_dir, frames):
            return []
        left = left or [{"object": "", "why": "covering them made text unreadable"}]
    (shot_dir / "build.py").write_text(script, encoding="utf-8")
    return left


FAULT_OBJECT = re.compile(r'^".*?" \(([^()]+)\)(?:, frames|:)', re.S)   # (the text itself may have quotes in it)


def back_texts(shot_dir: Path, frames: int, bad: list) -> list:
    """Texts still too close in tone to what is behind them after every fix get a dark card of their own (kit.back_texts)
    and are measured again, in the stills and in every frame of a new preview: ten of one episode's shots
    aired with their labels taken out. Returns what is still unreadable; build.py is put back unless that is less."""
    names = list(dict.fromkeys(m.group(1) for b in bad if "too close in tone" in b and (m := FAULT_OBJECT.match(b))))
    script = (shot_dir / "build.py").read_text(encoding="utf-8")
    names = [n for n in names if not re.search(rf"kit\.back_texts\(.*{re.escape(repr(n))}", script)]   # (one card each: a second changes nothing)
    new = names and _before_done(script, f"kit.back_texts({names!r})")
    if not new:
        return bad
    seen = shot_dir / "tests" / "preview_text.json"   # what the preview found belongs to the script it was made of
    before = seen.read_bytes() if seen.exists() else None
    left = None
    try:
        (shot_dir / "build.py").write_text(new, encoding="utf-8")
        runs = all(FAULT_OBJECT.match(b) for b in text_gate(shot_dir, frames))   # (the stills first: the preview is read against them)
        m = preview(shot_dir, frames, 97) if runs else None
        left = text_gate(shot_dir, frames) if m and not m["blank"] else None
        if left is not None:   # (a fault only the finished render showed, such as a text cut off, is not mended by a card)
            still = {x.group(1) for b in left if (x := FAULT_OBJECT.match(b))} | set(names)
            left += [b for b in bad if not ((x := FAULT_OBJECT.match(b)) and x.group(1) in still)]
    finally:
        if left is None or len(left) >= len(bad) or any(not FAULT_OBJECT.match(b) for b in left):
            (shot_dir / "build.py").write_text(script, encoding="utf-8")
            if before is not None:
                seen.write_bytes(before)
            left = bad
    return left


def leave_out_texts(shot_dir: Path, frames: int, bad: list, tries: int = 2) -> tuple:
    """The texts still unreadable after every fix, taken out of build.py (kit.drop_texts, with each one's card)
    and checked again: (faults left, objects left out). Eight of one episode's 21 shots were dropped over
    one unreadable label each. Nothing is changed unless every fault names its text and the result reads clean."""
    script = (shot_dir / "build.py").read_text(encoding="utf-8")
    names = []
    for _ in range(tries):
        got = [FAULT_OBJECT.match(b) for b in bad]
        if not got or not all(got):
            break
        names = list(dict.fromkeys(names + [m.group(1) for m in got]))
        new = _before_done(script, f"kit.drop_texts({names!r})")
        if not new:
            break
        (shot_dir / "build.py").write_text(new, encoding="utf-8")
        bad = text_gate(shot_dir, frames)
        if not bad:
            return [], names
    (shot_dir / "build.py").write_text(script, encoding="utf-8")
    return bad, []


def _rescue_text(shot_dir: Path, s: dict, bad: list, entry: dict) -> list:
    """Texts still unreadable after every fix: on a dark card of their own, else left out of the shot. Returns what
    is still wrong ([] = the shot can be rendered); what was done goes in the shot's notes."""
    left = []
    try:
        n = len(bad)
        bad = back_texts(shot_dir, s["frames"], bad)
        if len(bad) < n:
            entry["notes"] = (entry.get("notes") or "") + f"; {n - len(bad)} unreadable text(s) put on a dark card"
            print(f"  {s['id']}: {n - len(bad)} unreadable text(s) put on a dark card", flush=True)
    except _OutOfTime:
        raise
    except Exception as e:
        print(f"  {s['id']}: backing its text failed ({type(e).__name__}: {str(e)[:160]})", flush=True)
    try:
        if bad:
            bad, left = leave_out_texts(shot_dir, s["frames"], bad)
    except _OutOfTime:
        raise
    except Exception as e:
        left = []
        print(f"  {s['id']}: leaving its text out failed ({type(e).__name__}: {str(e)[:160]})", flush=True)
    if not bad and left:
        entry["notes"] = (entry.get("notes") or "") + "; text left out: " + ", ".join(left)[:200]
        print(f"  {s['id']}: text that stayed unreadable is left out ({', '.join(left)[:200]}); rendering", flush=True)
    return bad


def test(shot_dir: Path, frames: int, n: int) -> dict:
    """Test round n: seven frames spread through the shot, and one contact sheet of them to look at: the
    middle one large (so text can be read), the other six small below it in order. (Three frames let a
    light flashing or a thing popping in between them through.)"""
    shot_dir = shot_dir.resolve()
    tdir = shot_dir / "tests"
    tdir.mkdir(exist_ok=True)
    fs = test_frames(frames)
    mid = fs[len(fs) // 2]
    last = fs[-1]
    rest = [f for f in fs if f != mid]
    pattern = tdir / f"t{n}_f####.png"
    (shot_dir / "text_report.json").unlink(missing_ok=True)   # only this run's report counts
    (shot_dir / "pops.json").unlink(missing_ok=True)
    ok, check, err = _test_frames(shot_dir, fs, pattern)
    if not ok:
        return {"ok": False, "error": err}
    png = {f: Path(str(pattern).replace("####", f"{f:04d}")) for f in fs}
    sheet = tdir / f"t{n}_sheet.jpg"
    sheet.unlink(missing_ok=True)
    row = len(rest) // 2 or 1   # two rows of small frames under the hero
    w = 1344 // row   # (large enough for the reviewer to read the text)
    h = w * 9 // 16
    graph = [f"[{i + 1}]scale={w}:{h}[s{i}]" for i in range(len(rest))]
    rows = [rest[i:i + row] for i in range(0, len(rest), row)]
    k = 0
    for r, frames_ in enumerate(rows):
        ins = "".join(f"[s{k + j}]" for j in range(len(frames_)))
        k += len(frames_)
        graph.append(f"{ins}hstack=inputs={len(frames_)}[r{r}]" if len(frames_) > 1 else f"{ins}null[r{r}]")
    graph.append("[0]scale=1344:756[m];[m]" + "".join(f"[r{r}]" for r in range(len(rows))) + f"vstack=inputs={len(rows) + 1}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(png[mid]), *[a for f in rest for a in ("-i", str(png[f]))],
                    "-filter_complex", ";".join(graph), "-q:v", "4", str(sheet)], capture_output=True)
    if not sheet.exists():
        return {"ok": False, "error": "the test frames could not be read (empty or broken images)"}
    seen = {"sheet": sheet, "mid": mid, "rest": rest}
    # A shot that shows nothing is never passed on to the review (one episode's opening shot rendered
    # 9 s of flat, out-of-focus tan: the camera was staring at the desk): its build gets fixed first.
    empty = [f for f in fs[1:-1] if _flat(png[f])]   # (frame 1 and the last may fade from or to black)
    if "\nCAMERA: " in check or empty:
        why = check.split("\nCAMERA: ", 1)[1] if "\nCAMERA: " in check else ""
        why += ("; " if why else "") + (f"test frame(s) {', '.join(map(str, empty))} show nothing: a flat colour" if empty else "")
        return {"ok": False, "blank": True, "error": BLANK.format(why=why), **seen}
    # A shot too dark (or washed out, or all one tone) to make out is never passed on either: one episode's
    # padlock-and-desk shot aired as a black screen with a lamp in it
    # (not in a fade at either end: a short first shot's second test frame can fall in its fade up from black)
    steady = [f for f in fs[1:-1] if f >= TEXT_FADE_S * FPS and frames - f >= TEXT_FADE_S * FPS]
    murky = [f"test frame {f}: {w}" for f in steady for w in [exposure(png[f])] if w]
    if murky:
        return {"ok": False, "error": MURKY.format(why="; ".join(murky)), **seen}
    report = json.loads((shot_dir / "text_report.json").read_text()) if (shot_dir / "text_report.json").exists() else {}
    try:   # (with the finish on: its bloom and grain take a tenth to a quarter off a text's contrast)
        rgb = {f: _rgb(png[f], finish=finish_filter(shot_dir))[0] for f in fs}
        unreadable = text_unreadable(report, rgb)
        (tdir / f"contrast_{_script_hash(shot_dir)}.json").write_text(json.dumps(_contrasts(report, rgb)))   # for preview()
    except Exception as e:   # the measurement itself failed: never counted as readable
        unreadable = [f"the text check could not be measured ({type(e).__name__}: {e})"]
    try:   # every moving thing that pops in or out in view (kit.check_pops); no file means the check didn't run
        pops = json.loads((shot_dir / "pops.json").read_text())
    except (OSError, ValueError):
        pops = [{"object": "", "why": "the pop check did not run"}]
    (tdir / "text_verdict.json").write_text(json.dumps({"hash": _script_hash(shot_dir), "unreadable": unreadable, "pops": pops}))
    if unreadable:
        check += "\nTEXT UNREADABLE (the shot is not used while any of this remains): " + "; ".join(unreadable)
    return {"ok": True, "check": check, "sheet": sheet, "mid": mid, "last": last, "rest": rest, "unreadable": unreadable}


PREVIEW_SCALE, PREVIEW_SAMPLES = 25, 16   # the whole-shot preview: 480x270, few samples (a minute or two at Modal)
PREVIEW_CHUNK = 120   # frames of it per machine


def _runs(frames: list) -> str:
    """[3, 4, 5, 9] -> "3-5, 9"."""
    out, a, b = [], None, None
    for f in sorted(frames):
        if a is not None and f == b + 1:
            b = f
            continue
        if a is not None:
            out.append(f"{a}-{b}" if b > a else str(a))
        a = b = f
    if a is not None:
        out.append(f"{a}-{b}" if b > a else str(a))
    return ", ".join(out)


def preview(shot_dir: Path, frames: int, n: int) -> dict | None:
    """Every frame of the shot at low resolution, checked the way the final clip is: stretches with nothing in
    the picture, and flicker. Test frames are stills, so neither shows in them (one episode's tan shot
    and its flashing outro both passed their tests). {"why": what is wrong, or "", "blank": bool}, or None when
    the preview could not be made (the shot then goes on as it was)."""
    shot_dir = shot_dir.resolve()
    pdir = shot_dir / "tests" / f"p{n}"
    shutil.rmtree(pdir, ignore_errors=True)
    pdir.mkdir(parents=True)
    # In parts side by side: on one machine a 238-frame preview ran out its 24 minutes, was paid for and thrown away.
    ranges = [(a, min(a + PREVIEW_CHUNK - 1, frames)) for a in range(1, frames + 1, PREVIEW_CHUNK)]

    def part(rng):
        # (always in EEVEE: it is looked at for movement, blank stretches and flicker, not for its light; its texts are
        # read against the test stills, which are in the renderer the shot airs in)
        return run_blender(shot_dir, "render", str(pdir / "frame_####"), timeout=1500, frames=rng, engine="eevee",
                           extra={"CINEMA_SCALE": str(PREVIEW_SCALE), "CINEMA_SAMPLES": str(PREVIEW_SAMPLES)})

    try:
        with ThreadPoolExecutor(len(ranges)) as ex:
            runs = list(ex.map(part, ranges))
    except subprocess.TimeoutExpired:
        return None
    if any(r.returncode for r in runs) or len(list(pdir.glob("frame_*.png"))) < frames:
        return None
    mp4 = pdir / "preview.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(pdir / "frame_%04d.png"),
                    "-vf", "scale=480:270,format=yuv420p", "-c:v", "libx264", "-crf", "14", str(mp4)], capture_output=True)
    if not mp4.exists():
        return None
    f = clip_faults(mp4)
    for png in pdir.glob("frame_*.png"):
        png.unlink()
    try:   # every text in every measured frame (the stills see 7): fixed now, not found after the full render
        report = json.loads((shot_dir / "text_report.json").read_text())
        at = sorted({int(k) for k in report.get("boxes", {})})
        text = text_unreadable(report, dict(zip(at, _rgb(mp4, at, 480))) if at else {}, scale=0.25,
                               stills=_still_contrasts(shot_dir))
    except Exception as e:
        text = [f"the text check could not run on the preview ({type(e).__name__}: {str(e)[:160]})"]
    import hashlib
    try:   # kept for text_gate: the shot is not rendered in full while any of it stands
        (shot_dir / "tests" / "preview_text.json").write_text(json.dumps({
            "hash": hashlib.sha1(_ADDED.sub("", (shot_dir / "build.py").read_text(encoding="utf-8")).encode()).hexdigest()[:16],
            "text": [t for t in text if FAULT_OBJECT.match(t)]}))
    except OSError:
        pass
    why = []
    for start, secs in f["blank"]:
        a = round(start * FPS) + 1   # (seconds kept to two decimals: cut down to a whole number they lost a frame)
        why.append(f"frames {a}-{a + round(secs * FPS) - 1} show nothing: one flat colour, nothing in focus or in view")
    if f["flicker"] > FLICKER:
        why.append(f"flicker: a patch of the picture jumps bright and straight back, again and again, in frames "
                   f"{_runs(f['flicks'])[:300]}{f['where']} (surfaces at the same depth fighting, a light or emission changing frame "
                   f"to frame, a hot spot that comes and goes as the camera moves)")
    return {"why": "\n".join(why), "blank": bool(f["blank"]), "text": text}


MOTION = """Every frame of build.py's shot was rendered at low resolution, and the motion has a fault the still test
frames can't show:
{why}
Fix that (and change nothing else), so every frame shows the subject and nothing flashes.
Reply with edits to build.py, as one or more blocks of
<<<<<<< SEARCH
(lines copied exactly from build.py)
=======
(their replacement)
>>>>>>> REPLACE
and nothing else.

build.py:
```python
{script}
```"""


def still(shot_dir: Path, frame: int | None):
    """By hand: one test frame of a shot folder, with its in-frame check."""
    shot_dir = shot_dir.resolve()
    meta = json.loads((shot_dir / "shot.json").read_text())
    frame = frame or meta["frames"] // 2
    out = shot_dir / "tests" / "manual_f####.png"
    out.parent.mkdir(exist_ok=True)
    ok, check, err = _test_frames(shot_dir, [frame], out)
    print(f"{str(out).replace('####', f'{frame:04d}')}\nIn-frame check: {check}" if ok else f"build.py failed:\n{err}")


def _ask(prompt: str, cwd: Path, images: bool) -> dict:
    """One short Claude Code call on the subscription (never the API key): a fresh, small context each
    time, the fixed system prompt first (so it's cached across calls), and only the Read tool, to look
    at images. Returns the result event."""
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    # The system prompt goes in a file: on Windows claude is often claude.cmd, and cmd.exe breaks long,
    # multi-line arguments. Same text every time, so it is still cached.
    sp = Path(cwd) / "_system.txt"
    sp.write_text(_system(), encoding="utf-8")
    cmd = [shutil.which("claude") or "claude", "-p", "--output-format", "json", "--model", MODEL,
           "--system-prompt-file", str(sp), "--tools", "Read", "--allowedTools", "Read",
           "--max-turns", "6", "--no-session-persistence", "--strict-mcp-config"]
    try:
        r = subprocess.run(cmd, input=prompt, cwd=cwd, env=env, capture_output=True, text=True, timeout=1800,
                           encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return {"is_error": True, "result": "the claude command was not found on this machine"}
    except subprocess.TimeoutExpired:
        return {"is_error": True, "result": "the Claude call took over 30 minutes"}
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"is_error": True, "result": (r.stderr or r.stdout)[-800:] or f"exit {r.returncode}"}


def _limited(res: dict) -> bool:
    text = re.sub(r"not your usage limit", "", str(res.get("result", "")) + str(res.get("errors", "")), flags=re.I)
    # ("You've hit your session limit · resets 3:45pm", or weekly, Sonnet, monthly spend: any "hit your ..." is a limit)
    return bool(res.get("is_error")) and bool(re.search(r"usage limit|rate limit|limit reached|hit your |resets? at", text, re.I))


def _passing(res: dict) -> bool:
    """A failed call that a few minutes may mend: Claude's servers busy or not answering, or a lost connection."""
    text = str(res.get("result", "")) + str(res.get("errors", ""))
    return bool(res.get("is_error")) and bool(re.search(
        r"API Error: 5\d\d|overloaded|high load|temporar|connection|connect to|timed out|no response|stalled|stopped arriving"
        r"|status\.claude\.com", text, re.I))


def tint_filter(tint: str = "", k: float = 0.0) -> str:
    """ffmpeg colorbalance that leans the picture toward `tint` ('#rrggbb') by about k/2 (the look's own tintK,
    halved: the 3D shots are already lit in the look's colours). '' for no tint. Needs RGB (gbrp) input."""
    if not tint or not re.fullmatch(r"#[0-9a-fA-F]{6}", tint) or k <= 0:
        return ""
    r, g, b = (int(tint[i:i + 2], 16) / 255 for i in (1, 3, 5))
    m = (r + g + b) / 3
    d = [max(-1.0, min(1.0, (c - m) * k * .5)) for c in (r, g, b)]   # how far each channel sits from grey
    mid = ":".join(f"{ch}m={v:.3f}" for ch, v in zip("rgb", d))
    sh = ":".join(f"{ch}s={v * .5:.3f}" for ch, v in zip("rgb", d))   # shadows take half of it, highlights stay clean
    return f",colorbalance={sh}:{mid}"


def write_look(ep: Episode, shot_dir: Path):
    """look.json beside the shot: the episode's tint for finish_filter (nothing when the look has none)."""
    try:
        from .looks import look_for
        lk = look_for(ep.slug, ep.load("script.json"))
        data = {"tint": lk.get("tint") or "", "k": float(lk.get("tintK") or 0)}
    except Exception:
        data = {}
    (shot_dir / "look.json").write_text(json.dumps(data))


def finish_filter(shot_dir: Path) -> str:
    """The shot's finish as ffmpeg filters: warmth, soft bloom on bright parts, vignette, grain."""
    f = json.loads((shot_dir / "finish.json").read_text()) if (shot_dir / "finish.json").exists() else {}
    bloom, grain = max(0.0, min(float(f.get("bloom", .25)), 1.0)), max(0.0, min(float(f.get("grain", .02)), .06))
    vig, warm = max(0.0, min(float(f.get("vignette", .3)), 1.0)), max(-1.0, min(float(f.get("warmth", 0)), 1.0))
    # in RGB: blending YUV planes would shift the colours (a pink cast)
    chain = "format=gbrp" + (f",colortemperature=temperature={6500 - warm * 1500:.0f}" if warm else "")
    try:   # the episode's colour tint (look.json, written by render_shot), so the shots sit with its other scenes
        chain += tint_filter(**json.loads((shot_dir / "look.json").read_text()))
    except (OSError, ValueError, TypeError):
        pass
    if bloom:
        chain += (f",split[a][b];[b]curves=all='0/0 0.72/0 1/1',gblur=sigma=24[g];"
                  f"[a][g]blend=all_mode=screen:all_opacity={bloom * .6:.2f}")
    if vig:
        chain += f",vignette=angle={0.25 + vig * 0.45:.2f}"
    if grain:
        chain += f",noise=alls={grain * 100:.0f}:allf=t"
    return chain


# The finished clip, looked at frame by frame (the build's review only ever sees frames 1, middle and last):
BLANK_S = 1.0     # this long with nothing in the picture (one flat colour, or black) and the shot is not used
EMPTY = 0.0005    # a frame with sharp edges on fewer than this share of its pixels shows nothing
FLICKER = 0.04    # this share of frames with a patch of the picture flicking bright-dark-bright: smoothed
FINE_JUMP = 12      # a small patch (a 64th of the width) counts as flicking at this jump
STILL = 0.6        # a frame whose picture (of 255, small and grey) changes less than this from the last one is holding still
FLICKER_BAD = 0.08   # still this much after smoothing: the shot gets one fix and one more render, if there's time


def _edges(a):
    """Per frame, the share of pixels on a sharp edge (a 480x270 grey picture). Anything that can be made out
    (an object, a line of text, a coin) has edges; a flat colour or an out-of-focus surface has none
    (the tan shot: 0.0%; a page with a few lines of type: 0.8%; an ordinary shot: 2-5%)."""
    import numpy as np
    g = np.maximum(np.abs(np.diff(a, axis=-1))[..., :-1, :], np.abs(np.diff(a, axis=-2))[..., :, :-1])
    return (g > 12).mean(axis=(-2, -1))


def exposure(png: Path) -> str:
    """'' for a frame a viewer can make out, else what is wrong: nine tenths of it near black (one episode's
    dark shot: 90% of its pixels under 26 of 255, where a night trading floor with its screens lit had 66), near
    white, or all one tone."""
    return _murky(_gray(png, 160, 90)[0])


def _murky(g) -> str:
    """The same for a frame already read (a 160x90 grey picture)."""
    import numpy as np
    p5, p10, p90, p95 = np.percentile(g, (5, 10, 90, 95))
    if p90 < 30:
        return "too dark to make out (nine tenths of the picture is near black)"
    if p10 > 215:
        return "washed out (nine tenths of the picture is near white)"
    if p95 - p5 < 22:
        return "all one tone (no light and dark to tell things apart)"
    return ""


MURKY = """build.py runs, but the picture is hard to make out:
{why}
Light the subject so it reads at a glance on a phone: a key light on it, a fill so the shadows aren't black, a rim to
separate it from the background, and a background a few steps lighter or darker than the subject. Too dark: raise the lights'
power (or the world's), not the exposure of a few pixels. Washed out: lower it, or thin the haze. Either way keep the look's mood but never let the shot go black,
white or one flat tone."""


def _flat(png: Path) -> bool:
    """A frame with nothing in it: the same test as a blank stretch of a rendered clip."""
    return bool(_edges(_gray(png, 480, 270)[0]) < EMPTY)


def _gray(mp4: Path, w: int = 160, h: int = 90):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)


def clip_faults(mp4: Path) -> dict:
    """What is wrong with a rendered clip that three test frames can't show:
    blank: [(start, seconds)] stretches with nothing in the picture (one episode's opening shot went to a flat tan
           for 8.5 s: the camera was staring at an out-of-focus desk; the tests now catch that before the render);
    flicker: the share of frames where some patch of the picture jumps bright and straight back (a band of the
           outro's horizon flickered between two brightnesses frame to frame: surfaces fighting for the same depth,
           or noisy lighting)."""
    import numpy as np
    a = _gray(mp4)
    n, h, w = a.shape
    if n < 3:
        return {"blank": [], "flicker": 0.0, "flicks": [], "where": "", "still": [True] * n}
    empty = _edges(_gray(mp4, 480, 270)) < EMPTY
    edge = FPS // 2   # (a shot may open on dark or settle at its end)
    blank, k = [], edge
    while k < n - edge:
        if not empty[k]:
            k += 1
            continue
        j = k
        while j < n - edge and empty[j]:
            j += 1
        if (j - k) / FPS >= BLANK_S:
            blank.append((round(k / FPS, 2), round((j - k) / FPS, 2)))
        k = j
    # a flick: a patch jumps (by `jump` of 255) and comes straight back to about where it was; flicker is a patch
    # that does it again and again (a page turning or a word being written moves once, and on). Looked for in
    # big patches and in small ones (one episode's tank base flickered in a strip a 9x16 grid averaged away)
    def flicks(a, gy, gx, jump):
        n, h, w = a.shape
        a = a[:, :h - h % gy, :w - w % gx]
        cell = lambda x: x.reshape(len(x), gy, a.shape[1] // gy, gx, a.shape[2] // gx).mean(axis=(2, 4))
        d = np.diff(cell(a), axis=0)
        lo = np.minimum(np.abs(d[:-1]), np.abs(d[1:]))
        flick = (d[:-1] * d[1:] < 0) & (lo > jump) & (np.abs(d[:-1] + d[1:]) < .5 * lo)
        # and the patch must look as it did before, point by point, not only be as bright on the whole: the threads of a
        # cloth or the holes of a pegboard sliding past the camera make a small patch jump up and down with nothing
        # wrong, and the "smoothing" of that then smeared the words of a shot while the camera moved
        moved = cell(np.abs(np.diff(a, axis=0)))
        flick &= cell(np.abs(a[2:] - a[:-2])) < .6 * np.minimum(moved[:-1], moved[1:])
        again = flick.sum(axis=0) >= 4
        return flick & again
    small = _gray(mp4, 320, 180)
    big, fine = flicks(a, 9, 16, 10), flicks(small, 36, 64, FINE_JUMP)
    bad = big.any(axis=(1, 2)) | fine.any(axis=(1, 2))
    cells = (fine if fine.any() else big).sum(axis=0)
    y, x = np.unravel_index(int(cells.argmax()), cells.shape)
    where = (f", worst {(x + .5) / cells.shape[1]:.0%} of the way across the picture and {(y + .5) / cells.shape[0]:.0%} of the way down"
             if cells.any() else "")
    # the frames where the picture holds still, the flickering patches aside: only those can be smoothed
    d = np.abs(np.diff(small, axis=0)).reshape(n - 1, 36, 5, 64, 5).mean(axis=(2, 4))
    calm = ~(fine.any(axis=0) | big.any(axis=0).repeat(4, axis=0).repeat(4, axis=1))
    change = np.concatenate([[0], d[:, calm].mean(axis=1) if calm.any() else np.zeros(n - 1)])
    still = [bool(max(change[max(0, i - 1):i + 3]) < STILL) for i in range(n)]
    return {"blank": blank, "flicker": round(float(bad.mean()), 3), "still": still,
            "where": where, "flicks": [int(i) + 2 for i in np.flatnonzero(bad)]}   # (frame numbers, from 1, of the frames that flick)


# The rest of the episode is BT.709 (as HD is, and as players take it): the clips, made from RGB without saying so, came
# out in BT.601, and spliced in their reds and greens were off beside the scenes around them.
BT709 = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def _stretches(flags: list) -> list:
    """[(first, last)]: the unbroken stretches of True."""
    out = []
    for i, x in enumerate(flags):
        if x and out and out[-1][1] == i - 1:
            out[-1] = (out[-1][0], i)
        elif x:
            out.append((i, i))
    return out


def _bad_frames(frames_dir: Path, rng: tuple) -> list:
    """Frame numbers in rng that are missing or don't decode."""
    from PIL import Image
    bad = []
    for f in range(rng[0], rng[1] + 1):
        try:
            with Image.open(frames_dir / f"frame_{f:04d}.png") as im:
                im.load()
        except Exception:
            bad.append(f)
    return bad


def render_shot(ep: Episode, s: dict, mend=None) -> Path | None:
    """The shot's final render. In Cycles (better light, true haze and depth of field than EEVEE), if that doesn't
    deliver (a timeout, a bad frame), the same shot is rendered again in EEVEE, so the episode never loses a shot to
    the nicer renderer. mend: called with the faults when the Cycles render has text that can't be read, to put it
    right; it returns what is still wrong. The second render is then in Cycles again, in which the mended text was
    tested (two full renders at most)."""
    if engine_for(s["id"]) == "cycles":
        print(f"  {s['id']}: final render in Cycles ({CYCLES_SAMPLES} samples)", flush=True)
        try:
            clip = _render_shot(ep, s, "cycles")
        except subprocess.TimeoutExpired:
            clip = None
        if clip:
            return clip
        if mend and (faults := ep.dir / "cinema" / s["id"] / "text_faults.json").exists() and not mend(json.loads(faults.read_text())):
            return _render_shot(ep, s, "cycles")
        print(f"  {s['id']}: the Cycles render did not deliver; rendering it again in EEVEE", flush=True)
    return _render_shot(ep, s, "eevee")


def _render_shot(ep: Episode, s: dict, engine: str) -> Path | None:
    """The whole animation rendered at Modal in cycles or eevee, finished and encoded to exactly the shot's frames."""
    from .segments import ENC
    shot_dir = ep.dir / "cinema" / s["id"]
    frames_dir = shot_dir / "frames"
    (shot_dir / "text_faults.json").unlink(missing_ok=True)   # (an earlier render's must not pass for this one's)
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir()
    t0, chunk = time.time(), CYCLES_CHUNK if engine == "cycles" else RENDER_CHUNK
    ranges = [(a, min(a + chunk - 1, s["frames"])) for a in range(1, s["frames"] + 1, chunk)]

    def one(rng):
        return run_blender(shot_dir, "render", str(frames_dir / "frame_####"),
                           timeout=max(1800, (rng[1] - rng[0] + 1) * 60), frames=rng, engine=engine)

    with ThreadPoolExecutor(len(ranges)) as ex:   # each chunk on its own GPU, side by side
        runs = list(ex.map(one, ranges))
    for i, rng in enumerate(ranges):   # a chunk that failed gets one more go (the script rendered in its tests)
        if runs[i].returncode:
            print(f"  {s['id']}: frames {rng[0]}-{rng[1]} failed; rendering them again", flush=True)
            runs[i] = one(rng)
    for i, rng in enumerate(ranges):   # a frame that came back damaged would stop the encode there: its chunk again
        if not runs[i].returncode and _bad_frames(frames_dir, rng):
            print(f"  {s['id']}: frames {rng[0]}-{rng[1]} came back damaged; rendering them again", flush=True)
            runs[i] = one(rng)
    r = next((x for x in runs if x.returncode), runs[-1])
    gpu = next((ln for ln in (r.stdout or "").splitlines() if ln.startswith("CYCLES on ")), "")
    if gpu:   # (the README says to look for it)
        print(f"  {s['id']}: {gpu}", flush=True)
    n = len(list(frames_dir.glob("frame_*.png")))
    if not r.returncode and _bad_frames(frames_dir, (1, s["frames"])):
        print(f"  {s['id']}: render failed: frames {_runs(_bad_frames(frames_dir, (1, s['frames'])))[:200]} are damaged", flush=True)
        return None
    if r.returncode or n < s["frames"]:
        print(f"  {s['id']}: render failed ({n}/{s['frames']} frames): {(r.stderr or r.stdout)[-400:]}", flush=True)
        return None
    # made under another name: a job stopped here (its time was up) must not leave half a clip that counts as delivered
    done, clip = shot_dir / "clip.mp4", shot_dir / "clip.part.mp4"
    write_look(ep, shot_dir)
    encode = lambda extra: subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(frames_dir / "frame_%04d.png"),
         "-filter_complex", f"[0:v]{extra}{finish_filter(shot_dir)},scale=1920:1080:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p",
         "-frames:v", str(s["frames"]), *ENC, *BT709, str(clip)], check=True)
    (shot_dir / "clip.blank.mp4").unlink(missing_ok=True)
    (shot_dir / "render_faults.json").unlink(missing_ok=True)
    encode("")
    faults = clip_faults(clip)
    if faults["blank"]:
        where = ", ".join(f"{d:.1f}s from {t:.1f}s" for t, d in faults["blank"])
        print(f"  {s['id']}: the render goes blank ({where}); not used as it is", flush=True)
        clip.rename(shot_dir / "clip.blank.mp4")
        (shot_dir / "render_faults.json").write_text(json.dumps(faults))
        shutil.rmtree(frames_dir, ignore_errors=True)
        return None
    # Cycles can light a shot far darker than EEVEE (a sky seen through haze): one that can't be made out at the
    # test frames is rendered in EEVEE instead (render_shot)
    edge = TEXT_FADE_S * FPS
    steady = [f for f in test_frames(s["frames"]) if edge <= f <= s["frames"] - edge] if engine == "cycles" else []
    grey = _gray(clip) if steady else []
    murky = [f"frame {f}: {w}" for f in steady if f <= len(grey) for w in [_murky(grey[f - 1])] if w]
    if murky:
        print(f"  {s['id']}: the render is hard to make out ({'; '.join(murky)[:200]}); not used as it is", flush=True)
        clip.unlink()
        shutil.rmtree(frames_dir, ignore_errors=True)
        return None
    if faults["flicker"] > FLICKER:   # a temporal median takes out a flick that lasts a frame or two
        # Only where the picture holds still: a median of frames that differ by a camera move doubles or smears whatever
        # is in them (two shots of one episode aired with their words torn).
        after, quiet = faults, _stretches(faults["still"])
        for radius in (1, 2) if quiet else ():
            # (tmedian drops `radius` frames at each end: the ends are held first, or the clip comes out short and
            # is thrown away at the splice, as three shots of one episode were)
            encode(f"split[raw][in];[in]tpad=start={radius}:start_mode=clone:stop={radius}:stop_mode=clone,tmedian=radius={radius}[med];"
                   "[raw][med]overlay=format=gbrp:enable='" + "+".join(f"between(n,{i},{j})" for i, j in quiet) + "',")
            if _frames(clip) != s["frames"]:   # never trade the shot for the smoothing
                print(f"  {s['id']}: smoothing changed the clip's length; used without it", flush=True)
                encode("")
                after = faults
                break
            after = clip_faults(clip)
            print(f"  {s['id']}: flicker in {faults['flicker']:.0%} of frames; smoothed where the camera is still (radius {radius}): {after['flicker']:.0%}", flush=True)
            if after["flicker"] <= FLICKER:
                break
        if not quiet:
            print(f"  {s['id']}: flicker in {faults['flicker']:.0%} of frames; not smoothed, the camera never holds still", flush=True)
        if after["flicker"] > FLICKER_BAD:   # still flashing: worth one fix (the clip is kept meanwhile)
            (shot_dir / "render_faults.json").write_text(json.dumps({"blank": [], "flicker": after["flicker"], "flicks": after["flicks"], "where": after["where"]}))
    shutil.rmtree(frames_dir, ignore_errors=True)
    # the hard text gate on the clip itself, as it will air: every text Blender reports, in every 6th frame it shows
    try:
        report = json.loads((shot_dir / "text_report.json").read_text())
        check_at = sorted({int(f) for f in report.get("boxes", {})})   # every frame Blender measured (every third)
        got = _rgb(clip, check_at) if check_at else []   # (at full size: at half, a readable 4.7:1 measured 2.8:1)
        bad = text_unreadable(report, dict(zip(check_at, got)))
    except Exception as e:
        bad = [f"the text check could not run on the render ({type(e).__name__}: {str(e)[:200]})"]
    if bad:
        print(f"  {s['id']}: not used, text unreadable in the render: {'; '.join(bad)[:300]}", flush=True)
        clip.rename(shot_dir / "clip.unreadable.mp4")
        (shot_dir / "text_faults.json").write_text(json.dumps(bad))
        return None
    if _frames(clip) != s["frames"]:   # never report a shot delivered that the splice will throw away
        print(f"  {s['id']}: the clip came out {_frames(clip)} frames long, not {s['frames']}; not used", flush=True)
        clip.unlink(missing_ok=True)
        return None
    print(f"  {s['id']}: rendered {s['frames']} frames in {time.time() - t0:.0f}s "
          f"({(time.time() - t0) / s['frames']:.1f}s a frame)", flush=True)
    clip.replace(done)
    return done


RENDERED = MOTION.replace("Every frame of build.py's shot was rendered at low resolution, and the motion has a fault the still test\nframes can't show:",
                          "build.py's shot was rendered in full, and it has a fault:")


def _remake(ep: Episode, s: dict, recipe: str, shot_dir: Path, usage, wait: bool) -> bool:
    """A full render that came out blank, or still flashing after smoothing, gets one more go: Claude is shown
    which frames are wrong and fixes build.py; the fix is tested (stills and the whole-shot preview) and rendered
    again. A flashing shot keeps its smoothed clip unless the new one is better. True: there is a clip to use."""
    faults = json.loads((shot_dir / "render_faults.json").read_text())
    blank = bool(faults["blank"])
    why = "\n".join(f"frames {round(t * FPS) + 1}-{round((t + d) * FPS)} ({d:.1f} s) show nothing: one flat colour"
                    for t, d in faults["blank"])
    if not blank:
        why = (f"flicker: a patch of the picture jumps bright and straight back, again and again, in {faults['flicker']:.0%} "
               f"of frames ({_runs(faults['flicks'])[:300]}){faults.get('where', '')}, even after smoothing (surfaces at the same depth fighting, "
               f"a light or emission changing frame to frame, a hot spot that comes and goes as the camera moves)")
    clip, kept = shot_dir / "clip.mp4", shot_dir / "clip.kept.mp4"
    cues = shot_dir / "sound.json"   # the clip's own sounds: every Blender run of the fix writes its own over them
    sounds = cues.read_bytes() if cues.exists() else b"[]"
    if not blank:
        shutil.copy(clip, kept)
    script = (shot_dir / "build.py").read_text(encoding="utf-8")
    print(f"  {s['id']}: asking for a fix of the {'blank' if blank else 'flashing'} render", flush=True)
    new = None
    try:
        reply = _call(f"{_brief(ep, s, recipe)}\n\n" + RENDERED.format(why=why, script=script), shot_dir, False, usage, wait)
        fixed = _apply_edits(script, reply or "")
        if fixed:
            (shot_dir / "build.py").write_text(fixed, encoding="utf-8")
            # the fix must pass the same gates as the first build: every text readable, nothing popping
            if test(shot_dir, s["frames"], 90)["ok"] and not text_gate(shot_dir, s["frames"]) and not pop_gate(shot_dir, s["frames"]):
                m = preview(shot_dir, s["frames"], 90)
                if m is None or not m["blank"]:
                    new = render_shot(ep, s)
    except Exception as e:   # (a usage limit or a failed run included: the shot is no worse off than before)
        print(f"  {s['id']}: the fix could not be made ({type(e).__name__}: {str(e)[:200]})", flush=True)
    finally:
        better = new is not None and (blank or clip_faults(new)["flicker"] < faults["flicker"])
        if better:
            print(f"  {s['id']}: fixed and rendered again", flush=True)
        else:
            (shot_dir / "build.py").write_text(script, encoding="utf-8")
            if not blank:   # the smoothed clip from before stays
                shutil.copy(kept, clip)
                cues.write_bytes(sounds)
            print(f"  {s['id']}: the fix didn't help; " + ("its beats keep their normal visuals" if blank
                                                            else "the smoothed clip from before is used"), flush=True)
        kept.unlink(missing_ok=True)
    return better or not blank


class _Usage:
    """Adds up the calls of one shot."""
    KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")

    def __init__(self):
        self.calls, self.cost, self.tokens = 0, 0.0, dict.fromkeys(self.KEYS, 0)

    def add(self, res: dict):
        self.calls += 1
        self.cost += res.get("total_cost_usd") or 0
        for k in self.KEYS:
            self.tokens[k] += (res.get("usage") or {}).get(k) or 0


def _call(prompt: str, cwd: Path, images: bool, usage: _Usage, wait_for_limits: bool) -> str | None:
    """A call, waiting out usage limits (checked every 30 minutes) and short outages. The reply text, or None."""
    tries = 0
    while True:
        res = _ask(prompt, cwd, images)
        usage.add(res)
        if _limited(res) and wait_for_limits and _past(30):
            raise _OutOfTime(str(res.get("result", ""))[:160])
        if _limited(res) and wait_for_limits:
            print(f"  usage limit reached ({str(res.get('result', ''))[:160]}); waiting 30 minutes", flush=True)
            time.sleep(1800)
            continue
        if _passing(res) and tries < 4 and not _past():   # (a shot whose first call failed was given up for good)
            tries += 1
            print(f"  Claude is not answering ({str(res.get('result', ''))[:160]}); trying again in {2 * tries} minutes", flush=True)
            time.sleep(120 * tries)
            continue
        if res.get("is_error"):
            print(f"  Claude call failed: {str(res.get('result') or res.get('subtype') or '')[:300]}", flush=True)
            return None
        return str(res.get("result") or "")


def _build_one(ep: Episode, s: dict, recipe: str, shot_dir: Path, usage: _Usage, wait: bool) -> tuple:
    """Write, test, review/fix, up to FIX_ROUNDS fixes. Returns (ok, notes, test rounds)."""
    brief = _brief(ep, s, recipe)
    ref = shot_dir / "reference.png"
    # what the shot's text may say, for the text check of each test (the script's words and figures)
    try:
        story = ep.load("script.json") if ep.has("script.json") else {}
        allowed = allowed_words([json.dumps(story, ensure_ascii=False), s.get("brief", ""), s.get("say", ""), s.get("title", "")])
        allowed["said"] = [[w, int(f)] for w, f in (x.rsplit(" ", 1) for x in _word_frames(ep, s).split(", ") if " " in x)]
        (shot_dir / "words.json").write_text(json.dumps(allowed))
    except Exception as e:   # no word list: the text check is skipped, the shot is still built
        print(f"  {s.get('id', '')} text check off ({type(e).__name__}: {e})", flush=True)
    reply = _call(f"{brief}\n\n{WRITE}", shot_dir, ref.exists(), usage, wait)
    script = _code(reply or "")
    if reply and not script:   # cut off, or no code in it: asked once more (the shot was given up for good)
        script = _code(_call(f"{brief}\n\n{WRITE}", shot_dir, ref.exists(), usage, wait) or "")
    if not script:
        return False, "no script written", 0
    good = None   # the last script that rendered its test frames: a shot is never dropped while one exists
    seen = []     # what earlier looks asked for, so a later look doesn't undo it

    def edited(reply):
        """build.py with the reply's edits; when they don't match it, the whole script is asked for once. None: no fix."""
        if not reply:
            return None
        return _apply_edits(script, reply) or _code(_call(
            f"{brief}\n\nYour edits did not match build.py. Reply with the whole corrected script "
            f"in one ```python block.\n\nYour edits:\n{reply}\n\nbuild.py:\n```python\n{script}```", shot_dir, False, usage, wait) or "") or None

    for n in range(1, FIX_ROUNDS + 2):
        (shot_dir / "build.py").write_text(script, encoding="utf-8")
        t = test(shot_dir, s["frames"], n)
        last_round = n > FIX_ROUNDS
        look = LOOK.format(sheet=t["sheet"], mid=t["mid"], rest=", ".join(map(str, t["rest"]))) if t.get("sheet") else ""
        if not t["ok"]:
            if last_round:
                if good:   # the fixes broke it: ship the last version that rendered
                    (shot_dir / "build.py").write_text(good, encoding="utf-8")
                    return True, "the last fixes broke the render; the last good version is used", n
                return False, ("the camera still sees nothing in part of the shot" if t.get("blank")
                               else "still fails in Blender: " + t["error"][-200:]), n
            fix = (FIX.replace("build.py failed in Blender:\n", "") if t["error"].startswith("build.py runs") else FIX).format(error=t["error"], script=script)
            if t.get("blank"):   # it ran: what is wrong is what the camera sees
                print(f"  {s['id']} test {n}: the camera sees nothing in part of the shot ({t['error'].split(chr(10))[1][:160]}); fixing", flush=True)
            if n == FIX_ROUNDS and not good:   # the last try at a shot that never worked
                fix += FRESH
            reply = _call(f"{brief}\n\n{look}{fix}", shot_dir, bool(look), usage, wait)
        else:
            good = script
            refline = f" {ref} is the reference." if ref.exists() else ""
            earlier = ("\nEarlier looks already asked for: " + " | ".join(seen[-3:])
                       + "\nDon't ask for those again, and don't undo them.") if seen else ""
            reply = _call(f"{brief}\n\n" + REVIEW.format(
                sheet=t["sheet"], mid=t["mid"], rest=", ".join(map(str, t["rest"])), refline=refline, check=t["check"], script=script,
                look=n, looks=FIX_ROUNDS + 1, earlier=earlier),
                shot_dir, True, usage, wait)
            if reply is None:
                return True, "review failed; the shot as it was is used", n
            print(f"  {s['id']} look {n}: {reply.strip().splitlines()[0][:160] if reply.strip() else '(empty)'}", flush=True)
            # ("**OK**" is an OK; "OK, but ..." with edits under it is not: they were thrown away)
            passed = bool(re.match(r"[\W_]*OK", reply, re.I)) and "<<<<<<<" not in reply
            if re.match(r"[\W_]*OFF TOPIC", reply, re.I):
                return False, "off topic: " + re.sub(r"\s+", " ", re.split("off topic", reply, maxsplit=1, flags=re.I)[1]).strip(" :-*")[:200], n
            if passed and t.get("unreadable"):
                # the look passed it, the measurement didn't: the text is fixed first
                print(f"  {s['id']} text {n}: {t['unreadable'][0][:160]}", flush=True)
                seen.append("text: " + "; ".join(t["unreadable"])[:200])
                reply = _call(f"{brief}\n\n{look}" + TEXTFIX.format(why="\n".join("- " + u for u in t["unreadable"]), script=script),
                              shot_dir, True, usage, wait)
            elif passed and "\nPOPS" in t["check"] and not last_round:
                # things popping in and out of view as they travel (the conveyor's boxes): fixed before the motion check
                why = t["check"].split("\nPOPS", 1)[1].split("\n", 1)[0]
                print(f"  {s['id']} pops {n}: {why[:160]}", flush=True)
                seen.append("pops: " + why[:200])
                reply = _call(f"{brief}\n\n{look}" + MOTION.format(why="Moving things pop in or out in plain view" + why
                              + "\nGive each a way in and out: a machine housing, chute or tunnel mouth it rides into and "
                              "out of, or start and end its path outside the frame.", script=script), shot_dir, True, usage, wait)
            elif passed:
                # the stills look right: now the motion, every frame at low resolution
                m = preview(shot_dir, s["frames"], n)
                if m is not None and m.get("text") and not last_round:
                    # a text unreadable somewhere between the test frames: fixed now (the full render is checked
                    # again at full size, every third frame, and dropped if any is left)
                    print(f"  {s['id']} preview text {n}: {m['text'][0][:160]}", flush=True)
                    seen.append("text: " + "; ".join(m["text"])[:200])
                    reply = _call(f"{brief}\n\n{look}" + TEXTFIX.format(why="\n".join("- " + u for u in m["text"]), script=script),
                                  shot_dir, True, usage, wait)
                    m = {"why": "", "fixing": True}
                if m is not None and m.get("fixing"):
                    pass
                elif m is None or not m["why"]:
                    return True, "" if m is not None else "preview could not be made; the shot as it was is used", n
                else:
                    print(f"  {s['id']} preview {n}: {m['why'].splitlines()[0][:160]}", flush=True)
                    seen.append("motion: " + m["why"][:200])
                    if last_round:
                        if m["blank"]:
                            return False, "the shot still goes blank in its preview", n
                        return True, "flicker left in its preview (smoothed after the render)", n
                    reply = _call(f"{brief}\n\n{look}" + MOTION.format(why=m["why"], script=script), shot_dir, True, usage, wait)
            else:
                seen.append(re.sub(r"\s+", " ", reply.strip())[:200])
            if last_round:   # the last look: its edits are used if the shot still renders, else the last good one
                fixed, new = edited(reply), None
                why = "none came, or they didn't match build.py"
                if fixed:
                    (shot_dir / "build.py").write_text(fixed, encoding="utf-8")
                    t2 = test(shot_dir, s["frames"], n + 1)
                    why = "they broke the render" if not t2["ok"] else "they made text unreadable"
                    if t2["ok"] and len(t2.get("unreadable") or []) <= len(t.get("unreadable") or []):   # never trade readable text away
                        new = preview(shot_dir, s["frames"], n + 1)
                        if new is None or not (new["blank"] or new.get("text")):
                            return True, "last fixes applied without another look", n + 1
                        why = "their preview went blank" if new["blank"] else "they left more text unreadable in their preview"
                        found = shot_dir / "tests" / "preview_text.json"
                        kept = found.read_bytes() if found.exists() else b"{}"
                (shot_dir / "build.py").write_text(script, encoding="utf-8")
                m = preview(shot_dir, s["frames"], n)
                if new and not new["blank"] and m and (m["blank"] or len(new["text"]) <= len(m.get("text") or [])):
                    # not perfect, but no worse than the shot without them (its text faults are dealt with next)
                    (shot_dir / "build.py").write_text(fixed, encoding="utf-8")
                    found.write_bytes(kept)
                    return True, "last fixes applied without another look", n + 1
                if m is not None and m["blank"]:
                    return False, "the shot goes blank in its preview", n
                return True, f"last look's fixes not used ({why}); the shot as it was is used", n
        if reply is None:
            if good:
                (shot_dir / "build.py").write_text(good, encoding="utf-8")
                return True, "a fix call failed; the last good version is used", n
            return False, "fix failed", n
        fixed = edited(reply)
        if not fixed:
            if good:
                (shot_dir / "build.py").write_text(good, encoding="utf-8")
                return True, "edits could not be applied; the last good version is used", n
            return False, "edits could not be applied", n
        script = fixed
    return False, "out of rounds", FIX_ROUNDS + 1


def todo(ep: Episode, only: list | None = None) -> list:
    """The planned shots still to build: no clip yet, and not given up on. A shot set aside for time or a
    usage limit ("deferred"), or approved but never rendered, is built again."""
    results = ep.load("cinema/results.json") if ep.has("cinema/results.json") else {}
    left = []
    for s in ep.load("cinema/plan.json")["shots"]:
        r = results.get(s["id"], {})
        if (only and s["id"] not in only) or (ep.dir / "cinema" / s["id"] / "clip.mp4").exists():
            continue
        if r.get("ok") is False and not r.get("deferred"):
            continue
        left.append(s)
    return left


def build(ep: Episode, only: list | None = None, wait_for_limits: bool = True):
    """Every planned shot still to build, CINEMA_BUILDERS at once: Claude writes it, the code tests it and
    shows Claude the frames, Claude approves or sends edits; then it is rendered at Modal. Each Claude call
    is short and starts fresh, so no call re-reads a long session. With a time budget (CINEMA_MINUTES),
    shots it can't fit are set aside for the next job (`remaining` counts them)."""
    missing = [name for name, ok in (
        ("claude (npm install -g @anthropic-ai/claude-code)", shutil.which("claude")),
        ("ffmpeg", shutil.which("ffmpeg") and shutil.which("ffprobe")),
        ("Modal (pip install modal, and the MODAL_TOKEN_ID / MODAL_TOKEN_SECRET secrets)", _modal_ready()))
        if not ok]
    if missing:
        sys.exit("Cinema: can't build shots on this machine; missing: " + "; ".join(missing))
    if not os.getenv("CLAUDE_CODE_OAUTH_TOKEN"):
        print("Cinema: no CLAUDE_CODE_OAUTH_TOKEN; Claude uses this machine's own login", flush=True)
    if not SKILL.exists():
        print(f"Cinema: no cinema skill at {SKILL}; shots are built without its recipes", flush=True)
    plan_ = ep.load("cinema/plan.json")
    recipes = {r[0].lower(): r[3] for r in _recipes()}
    results = ep.load("cinema/results.json") if ep.has("cinema/results.json") else {}
    lock, stop = threading.Lock(), threading.Event()
    shots = todo(ep, only)
    print(f"Cinema: {len(shots)} of {len(plan_['shots'])} shots to build, {BUILDERS} at once", flush=True)

    def save(sid, entry):
        with lock:
            results[sid] = entry
            ep.save("cinema/results.json", results)

    def aside(e):
        stop.set()
        if isinstance(e, _ModalOff):
            with lock:
                note = ep.path("cinema", OFF_NOTE)
                first = not note.exists()
                note.write_text(str(e))
            if first:
                print("::warning::Modal has switched the workspace off, usually because its monthly credit or spending limit is used "
                      "up (modal.com, Usage and Billing). No more 3D shots are made in this run: the rest use their normal graphics", flush=True)
            return f"not made: Modal is switched off ({e})"
        return f"set aside for the next job: {'Modal' if isinstance(e, _ModalDown) else 'usage limit'} ({e})"

    def set_aside(entry, s, e):
        entry.update(ok=False, deferred=True, notes=aside(e))
        print(f"  {s['id']}: {entry['notes'][:300]}", flush=True)
        save(s["id"], entry)

    def work(s):
        if stop.is_set() or _past(LAST_START):   # out of time, or a usage limit hit: the next job builds it
            with lock:
                first = not stop.is_set()
                stop.set()
            if first:
                print(f"Cinema: time budget ({BUDGET:.0f} min) nearly used; no more shots are started", flush=True)
            save(s["id"], {"title": s["title"], "ok": False, "deferred": True, "notes": "not started: no more shots in this job"})
            return
        shot_dir = ep.path("cinema", s["id"], "shot.json").parent
        (shot_dir / "shot.json").write_text(json.dumps({"frames": s["frames"]}, indent=1))
        print(f"== {s['id']} {s['title']} ({s['frames'] / FPS:.1f}s)", flush=True)
        t0, usage, deferred = time.time(), _Usage(), False
        try:
            ok, notes, rounds = _build_one(ep, s, recipes.get(s.get("recipe", "").lower(), ""), shot_dir.resolve(),
                                           usage, wait_for_limits)
        except _OutOfTime as e:   # a usage limit outlasting this job, or Modal down: no use starting other shots either
            ok, notes, rounds, deferred = False, aside(e), 0, True
        except Exception as e:   # one shot going wrong never stops the others
            ok, notes, rounds = False, f"crashed: {type(e).__name__}: {str(e)[:300]}", 0
        entry = {"title": s["title"], "ok": ok, "notes": notes, "calls": usage.calls, "tests": rounds,
                 "minutes": round((time.time() - t0) / 60, 1), "cost_usd_equivalent": round(usage.cost, 3),
                 "tokens": usage.tokens, "rendered": False, **({"deferred": True} if deferred else {})}
        print(f"  {s['id']} Claude: {ok} after {rounds} test rounds, {usage.calls} calls, {entry['minutes']} min, "
              f"{usage.tokens['input_tokens'] + usage.tokens['cache_read_input_tokens'] + usage.tokens['cache_creation_input_tokens']} "
              f"tokens read, {usage.tokens['output_tokens']} written, ~${usage.cost:.2f} API-equivalent"
              + (f": {notes[:200]}" if notes else "") + ("; rendering" if ok else ""), flush=True)
        if ok:   # hard gate: no shot is rendered while any of its text can't be read
            try:
                try:
                    bad = text_gate(shot_dir.resolve(), s["frames"])
                except _OutOfTime:
                    raise
                except Exception as e:
                    bad = [f"the text check failed ({type(e).__name__}: {str(e)[:200]})"]
                if bad:   # the shot airs without the texts that stay unreadable, rather than not at all
                    bad = _rescue_text(shot_dir.resolve(), s, bad, entry)
            except _OutOfTime as e:
                return set_aside(entry, s, e)
            if bad:
                ok, entry["ok"] = False, False
                entry["notes"] = "text unreadable: " + "; ".join(bad)[:400]
                print(f"  {s['id']}: dropped, text unreadable: {'; '.join(bad)[:300]}", flush=True)
        if ok:   # hard gate: nothing travelling may pop in or out of view (the conveyor's boxes)
            try:
                pops = pop_gate(shot_dir.resolve(), s["frames"])
                if pops:
                    names = sorted({p.get("object", "") for p in pops})
                    print(f"  {s['id']}: still pops in or out of view ({', '.join(names)[:200]}); building housings around it", flush=True)
                    pops = cover_pops(shot_dir.resolve(), s["frames"], pops)
                    if not pops:
                        entry["notes"] = (entry.get("notes") or "") + "; housings built where things popped: " + ", ".join(names)[:200]
            except _OutOfTime as e:
                return set_aside(entry, s, e)
            except Exception as e:
                pops = [{"object": "", "why": f"the pop check failed ({type(e).__name__}: {str(e)[:200]})"}]
            if pops:
                ok, entry["ok"] = False, False
                why = "; ".join(f"{p.get('object', '')} {p.get('why', '')}".strip() for p in pops)[:400]
                entry["notes"] = "things pop in or out of view: " + why
                print(f"  {s['id']}: dropped, things pop in or out of view: {why[:300]}", flush=True)
        save(s["id"], entry)
        if not ok:
            return
        t0 = time.time()
        try:
            # text that read in every test but not in the finished render (its light and haze differ a little): its own
            # card, or left out, and one more render, never two (ten shots were thrown away whole over one label each)
            mended = []

            def mend(bad):
                mended.append(1)
                return bad if stop.is_set() or _past(45) else _rescue_text(shot_dir.resolve(), s, bad, entry)
            entry["ok"] = bool(render_shot(ep, s, mend))
            faults = shot_dir / "text_faults.json"
            if not entry["ok"] and not mended and faults.exists() and not mend(json.loads(faults.read_text())):
                entry["ok"] = bool(_render_shot(ep, s, "eevee"))   # (Cycles, if it is on, has failed this shot already)
            # a render that went blank anyway, or still flashes after smoothing: one fix and one more render, if there's time
            if (shot_dir / "render_faults.json").exists() and not faults.exists() and not stop.is_set() and not _past(45):
                entry["remade"] = True
                entry["ok"] = _remake(ep, s, recipes.get(s.get("recipe", "").lower(), ""), shot_dir.resolve(), usage, wait_for_limits)
                entry["cost_usd_equivalent"] = round(usage.cost, 3)
        except _OutOfTime as e:
            return set_aside(entry, s, e)
        except Exception as e:
            print(f"  {s['id']}: render failed ({str(e)[:300]})", flush=True)
            entry["ok"] = False
        entry["render_minutes"], entry["rendered"] = round((time.time() - t0) / 60, 1), True
        save(s["id"], entry)

    folder = ep.path("cinema", SPEND).parent
    before = len((folder / SPEND).read_text(encoding="utf-8").splitlines()) if (folder / SPEND).exists() else 0   # the earlier jobs' runs

    def counted(s):
        try:
            work(s)
        finally:
            usd, _, parts = spending(folder, s["id"])
            if usd:
                print(f"  {s['id']}: Modal about ${usd:.2f} ({parts}); the episode so far about ${spending(folder)[0]:.2f}", flush=True)

    if shots:   # a workspace that is off already: found out before Claude writes a single shot for it
        try:
            _modal_blender().remote({"hello.py": b"print('hello')"}, "hello.py", ".", {}, 60)
        except Exception as e:   # (anything else is dealt with shot by shot)
            if MODAL_OFF.search(str(e)):
                aside(_ModalOff(str(e)[:200]))
    with ThreadPoolExecutor(BUILDERS) as ex:
        list(ex.map(counted, shots))
    done = [k for k, v in results.items() if v.get("ok")]
    later = [k for k, v in results.items() if v.get("deferred")]
    total = sum(v.get("cost_usd_equivalent") or 0 for v in results.values())
    print(f"Cinema: {len(done)}/{len(plan_['shots'])} shots delivered"
          + (f", {len(later)} set aside for the next job" if later else "")
          + f"; Claude usage ~${total:.2f} API-equivalent", flush=True)
    (usd, hours, parts), job = spending(folder), spending(folder, skip=before)
    if usd:   # (as a notice: it is shown on the run's own page too)
        print(f"::notice title=Modal::This episode's 3D shots have used about ${usd:.2f} of Modal credit: {hours:.1f} machine hours, {parts}. "
              f"This job: about ${job[0]:.2f}. Estimated from machine time; the exact bill is at modal.com, Usage and Billing", flush=True)


def _modal_ready() -> bool:
    try:
        import modal  # noqa: F401
    except ImportError:
        return False
    return bool(os.getenv("MODAL_TOKEN_ID") or (Path.home() / ".modal.toml").exists())


# ---------------------------------------------------------------- splice (finish)

def delivered(ep: Episode, quiet: bool = False) -> list:
    """Planned shots whose clip arrived with exactly the right length."""
    if not ep.has("cinema/plan.json"):
        return []
    out = []
    for s in ep.load("cinema/plan.json")["shots"]:
        clip = ep.dir / "cinema" / s["id"] / "clip.mp4"
        if clip.exists() and _frames(clip) == s["frames"]:
            out.append(s)
        elif clip.exists() and not quiet:
            print(f"Cinema: {s['id']} has the wrong length; its beats keep their normal visuals", flush=True)
    return out


# The render machines run beside the Blender jobs, so they can't know which shots will arrive: they take the planned
# ones as delivered and leave those beats empty. The finish then knows; a segment whose shot didn't arrive (or
# wouldn't splice: DROPPED) differs from what was rendered, so it is rendered again there with its own graphic.
ASSUME_PLANNED = False
DROPPED: set = set()


def shots_over(ep: Episode) -> list:
    """The shots laid over the picture: the planned ones on a render machine, else the delivered ones."""
    if not ep.has("cinema/plan.json"):
        return []
    shots = ep.load("cinema/plan.json")["shots"] if ASSUME_PLANNED else delivered(ep, quiet=True)
    return [s for s in shots if s["id"] not in DROPPED]


def hidden_beats(ep: Episode) -> set:
    """The beats under a 3D shot: nothing of their own graphic is drawn (it would only show around the shot's
    edges, a frame before it or ghosting after it), and the beat after a shot starts its graphic afresh."""
    try:
        return {b for s in shots_over(ep) for b in s["beats"]}
    except Exception as e:   # never lose the episode's own picture over this
        print(f"Cinema: shots not read ({e}); every beat keeps its graphic", flush=True)
        return set()


def _frames(mp4: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True)
    # The count is the first number: a video with side data (Remotion's scenes carry an ICC profile) prints "307,",
    # which int() refused, so every shot laid over a 3D-character scene was thrown away as a failed splice.
    m = re.match(r"\s*(\d+)", r.stdout)
    return int(m.group(1)) if m else -1


def _probe(mp4: Path) -> str:
    """What a failed splice needs to be understood: the file's frames, rate, clock and start."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets,r_frame_rate,avg_frame_rate,time_base,start_time,duration",
                        "-of", "compact=p=0", str(mp4)], capture_output=True, text=True)
    return f"{mp4.name} {r.stdout.strip() or r.stderr.strip()[-200:]}"


def covered(ep: Episode) -> list:
    """[(start, end)] seconds of the episode that cinema shots replace (their sound effects go too)."""
    return [(s["start"], s["start"] + s["frames"] / FPS) for s in shots_over(ep)]


def sound_events(ep: Episode) -> list:
    """[(seconds from the episode start, effect)] for what pops in during the 3D shots (the shots themselves are
    silent): a click for a label, a till for a dollar figure, a paper slap for a card or object. Read from each
    shot's sound.json (kit.done), kept to a few accents the way segments.sound_events does."""
    from .segments import _thin
    ev = []
    for s in shots_over(ep):
        f = ep.dir / "cinema" / s["id"] / "sound.json"
        try:
            cues = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        for frame, kind in cues:
            if 1 < frame <= s["frames"]:
                ev.append((s["start"] + (frame - 1) / FPS - .04, kind))   # a hair early: the sound leads the picture
    return _thin(ev)


def _shot_frames(seg_start: float, seg_frames: int, shot_start: float, shot_frames: int) -> tuple:
    """(first, last + 1, offset into the clip) in frames of the segment's own 30 fps grid. Times in seconds from
    the timeline are rounded to whole frames once, here, so the shot covers whole frames with no frame between its
    last frame and what follows (a shot placed between two frames used to leave the frame after its last one
    uncovered: one frame of the graphic underneath flashed before the hold came back)."""
    first = round((shot_start - seg_start) * FPS)
    lo, hi = max(0, first), min(seg_frames, first + shot_frames)
    return lo, hi, lo - first


def splice(ep: Episode, parts: list) -> list:
    """The segment files with each delivered shot laid over its stretch of the timeline (the
    originals are kept; the spliced copies are what gets joined)."""
    from .segments import ENC, FADE_OUT, plan_segments
    shots = [s for s in delivered(ep) if s["id"] not in DROPPED]
    if not shots:
        return parts
    segs = plan_segments(ep)
    out = []
    for idx, (seg, part) in enumerate(zip(segs, parts)):
        a0, a1 = seg["start"], seg["end"]
        hits = [s for s in shots if s["start"] < a1 - 1e-3 and s["start"] + s["frames"] / FPS > a0 + 1e-3]
        if not hits:
            out.append(part)
            continue
        # Everything on one exact 30 fps clock, and every window in whole frames. The beats under the shot were
        # rendered empty, so the shot cuts straight to the next beat: nothing of what it replaced shows either side.
        inputs, graph, last = ["-i", str(part)], [f"[0:v]setpts=N/({FPS}*TB)[m]"], "m"
        # the episode's fade to black at its very end is in the segment underneath: the shot over it fades too
        fade = f",fade=t=out:st={max(0.0, seg['frames'] / FPS - FADE_OUT):.3f}:d={FADE_OUT}" if idx == len(segs) - 1 else ""
        for s in hits:
            lo, hi, off = _shot_frames(a0, seg["frames"], s["start"], s["frames"])
            if hi <= lo:
                continue
            k = len(inputs) // 2   # (this clip's input number: a shot skipped above has none)
            inputs += ["-i", str(ep.dir / "cinema" / s["id"] / "clip.mp4")]
            graph.append(f"[{k}:v]setpts=N/({FPS}*TB),trim=start_frame={off}:end_frame={off + hi - lo},"
                         f"setpts=N/({FPS}*TB),tpad=stop_mode=clone:stop=2,setpts=PTS+{lo}/({FPS}*TB){fade}[c{k}]")
            # the main frames sit exactly on k/30 s: half a frame either side picks frames lo .. hi - 1
            graph.append(f"[{last}][c{k}]overlay=eof_action=repeat:"
                         f"enable='between(t,{(lo - .5) / FPS:.5f},{(hi - .5) / FPS:.5f})'[o{k}]")
            last = f"o{k}"
        spliced = Path(part).with_name(Path(part).stem + ".cinema.mp4")
        def run(pad: bool):
            g = graph + ([f"[{last}]tpad=stop_mode=clone:stop_duration=0.2[p]"] if pad else [])
            return subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(g),
                                   "-map", "[p]" if pad else f"[{last}]", "-frames:v", str(seg["frames"]), *ENC, *BT709,
                                   str(spliced)], capture_output=True, text=True)

        r = run(False)
        got = _frames(spliced) if not r.returncode else -1
        if 0 < seg["frames"] - got <= 3:   # a frame or three short: hold the last frame, as segments do
            print(f"Cinema: splicing into {Path(part).name} gave {got} of {seg['frames']} frames; "
                  f"holding the last frame", flush=True)
            r = run(True)
            got = _frames(spliced) if not r.returncode else -1
        if r.returncode or got != seg["frames"]:   # never lose the episode over a 3D shot
            print(f"Cinema: splicing into {Path(part).name} failed ({got} of {seg['frames']} frames); its beats get "
                  f"their own graphic: {r.stderr[-300:]}\n  segment: {_probe(Path(part))}\n  shot(s): "
                  + "; ".join(_probe(ep.dir / "cinema" / s["id"] / "clip.mp4") for s in hits), flush=True)
            # Their beats were left empty for the shot, in the segments either side too when it runs over the border:
            # drawn now, looked at as those of a shot that never came are, and the other shots spliced afresh.
            from . import visual_check
            from .segments import render_all
            DROPPED.update(s["id"] for s in hits)
            visual_check.check_dropped(ep, {b for s in hits for b in s.get("beats") or []})
            return splice(ep, render_all(ep))
        print(f"Cinema: {', '.join(s['id'] for s in hits)} spliced into {Path(part).name}", flush=True)
        out.append(spliced)
    return out


def remember(ep: Episode):
    """Add this episode's delivered shots to the channel's history (the next plans avoid them)."""
    shots = [f"{s['title']}" + (f" [{s['set']}]" if s.get("set") else "") + f" ({s.get('recipe') or 'own design'})"
             for s in delivered(ep)]
    if not shots:
        return
    hist = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    # an episode made again (a new slug, the same title) replaces its earlier copy, as in episodes.json: three copies of
    # one story filled half of the six episodes the next plan is told to stay away from
    title = str(ep.load("script.json").get("title") or "") if ep.has("script.json") else ""
    hist = [h for h in hist if h["episode"] != ep.slug and not (title and h.get("title") == title)]
    hist.append({"episode": ep.slug, "title": title, "shots": shots})
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False))


def main(argv=None):
    """python -m longform.cinema plan <slug> | references <slug> | build <slug> [shot ids] | remaining <slug>
    | still <shot folder> [frame]"""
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
    elif cmd == "remaining":   # shots still to build (for the workflow: is another job needed?)
        ep = Episode(a[1])
        off = (ep.dir / "cinema" / OFF_NOTE).exists()   # (Modal switched off: another job could make nothing)
        print(len(todo(ep)) if ep.has("cinema/plan.json") and not off else 0)
    else:
        sys.exit(main.__doc__)


if __name__ == "__main__":
    main()
