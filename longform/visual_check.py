"""Look at the finished video before anyone else does: one frame from late in every beat (when its
pictures have landed), shown to Claude with the line being said and what the shot was meant to
show, in batches. Claude flags what looks broken.

  serious  a blank or black frame; the shot's main content missing; a visibly broken render
           (glitches, stretched or garbled picture); a figure badly cut off or inside a wall;
           text running off the screen or unreadable on top of other text
  minor    awkward but watchable (a small overlap, a cramped label)

Then the flagged beats are repaired (repair): Claude sees the frame, the problem, the line and the
shot, and writes a corrected shot; only the segments with a changed shot are rendered again, the
video is joined again with the same narration, and the repaired frames are looked at again. A
repair is kept only if it looks better. After REPAIR_ROUNDS tries a beat that is still broken gets
the plain version of its shot (shots.fallback: one person in the same set, or one clean note),
which always renders. When most of the video is broken the cause is not in the shots (a renderer
fault), so nothing is repaired and the episode is held.

It runs on the render machines (check_shard): each looks at its own segments as soon as they are
rendered, repairs them there, and hands its changed shots back in repairs/shard-K.json; the finishing
machine only puts those into script.json and joins (merge), so it re-renders nothing, except the beats
whose planned 3D shot never came: their own graphic is rendered and looked at there. (check, on the
whole joined video, is for a run on one machine.)

Writes final/visual-check.json, final/visual-check.jpg (what is still flagged) and
final/visual-repairs.jpg (each repaired frame before and after). The release notes list both;
with HOLD_ON_VISUAL_PROBLEMS (on by default) a serious problem left after the repairs stops the
automatic YouTube post, so the episode waits as a draft for a look. A failed check never stops the episode.
"""
import copy
import json
import os
import re
import shutil
import subprocess
import time

from PIL import Image, ImageDraw, ImageFont

from . import footage, llm, segments, shots, sums
from .config import SCENES, STATE
from .episode import Episode, beat_id

BATCH = 20          # frames per Claude call
WIDTH = 640         # frame width shown to Claude (enough to read on-screen text)
REPAIR_ROUNDS = 2   # Claude's tries at a broken beat before it gets the plain version of its shot
MAX_REPAIRS = 30    # beats repaired per round
SYSTEMIC = 0.4      # this share of frames seriously broken means a renderer fault: nothing is repaired
# Repairs get a time budget (on a render machine, on top of its first render): each round takes the
# beats (serious first) whose segments fit what is left.
REPAIR_MINUTES = float(os.getenv("VISUAL_REPAIR_MINUTES") or 45)
LATE_MINUTES = 10.0   # the same on the finishing machine, for beats whose 3D shot never came (merge)
RENDER_COST = {"scene": 60.0, "board": 3.0, "diagram": 3.0, "footage": 2.0}   # render seconds per second of video on a 4-core runner (scenes: ~28 flat, ~2.4x that with shallow focus on most shots)
RANK = {None: 0, "minor": 1, "serious": 2}
# What kind of fault a finding is, so the faults that keep coming back can be counted across episodes
# (state/repair_history.json) and fixed once in the renderers instead of repaired every run.
KINDS = {
    "stamp_over_text": "a stamp covering text",
    "cut_off": "something cut off by the edge of the frame",
    "text_overflow": "text wider than its card, paper or box",
    "labels_collide": "labels, values or notes on top of each other or of the data",
    "overlap": "items covering each other (cards, notes, photos)",
    "missing_photo": "an empty spot or a caption where a photo should be",
    "wrong_photo": "a photo that doesn't show what the line is about",
    "figure_clipping": "a 3D figure inside a wall or object, or badly cut",
    "framing": "a 3D shot whose subject is off-frame, tiny or hidden",
    "missing_content": "the shot's main content not there",
    "blank_or_broken": "a blank, black, frozen or glitched picture",
    "other": "anything else",
}
CONTENT_KINDS = {"wrong_photo", "missing_content", "other"}   # a matter of what the script asked for, not of layout code
HISTORY = STATE / "repair_history.json"
HISTORY_EPISODES = 40   # episodes kept in the history
SYSTEM = "You are the last check on a documentary video before it goes to YouTube. You spot broken visuals."
FIXER = ("You fix shots in an automated documentary video: each shot is JSON that a renderer draws. You see a frame "
         "that came out wrong and write a corrected shot that shows the same idea and will draw cleanly.")


def _frame(video, t: float, out) -> bool:
    out.unlink(missing_ok=True)   # (past the video's end ffmpeg writes nothing and says all is well: an earlier run's frame stood in)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={WIDTH}:-2", "-q:v", "4", str(out)], capture_output=True)
    return r.returncode == 0 and out.exists()


def _clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def _sources(ep: Episode, group: list | None) -> list:
    """[(start, end, video file)] covering what is looked at, in episode time: the joined episode,
    or (group: segment numbers) just those rendered segments, each its own file."""
    if group is None:
        total = sum(t["seconds"] for t in ep.load("timeline.json"))
        return [(0.0, total, ep.dir / "final" / "episode.mp4")]
    segs = segments.plan_segments(ep)
    return [(segs[n]["start"], segs[n]["end"], ep.path("segments", f"{n:02d}-{segs[n]['kind']}.mp4"))
            for n in sorted(group) if n < len(segs)]


def _at(srcs: list, t: float):
    """(file, time in it) for episode time t, or (None, 0)."""
    for a, b, f in srcs:
        if a <= t < b:
            return f, t - a
    return None, 0.0


def _in_group(ep: Episode, group: list | None) -> set | None:
    """The beat ids in these segments (None: all)."""
    if group is None:
        return None
    segs = segments.plan_segments(ep)
    return {bid for n in group if n < len(segs) for bid, _, _ in segs[n]["beats"]}


PUNCH_PAD = (0.3, 0.6)   # a punch line fades in a little before its word and out after it
RECAP_S = 4.0            # the board's recap pull-back takes up at most the segment's last 4 s
RING_S = 0.65            # the marker ring round a graphic's main thing takes up to 0.6 s to draw


def _deliberate(ep: Episode) -> list:
    """[(start, end)] in episode time where the picture is meant to look odd: a punch line in big type
    over a dimmed graphic, a ring being drawn, the board pulling back to a recap of tiny cards, or the rewind screen. A frame taken there reads as
    covered or unreadable to the judge, and its repair (a "plain version") can't change it."""
    out = []
    try:   # under a 3D shot: the beat is left empty on purpose
        from . import cinema
        out += [(s["start"], s["start"] + s["frames"] / cinema.FPS) for s in cinema.shots_over(ep)]
    except Exception as e:
        print(f"visual check: 3D shot times not found ({e})")
    try:
        for seg in segments.plan_segments(ep):
            out += [(t["start"], t["start"] + segments.REWIND) for _, b, t in seg["beats"]
                    if (b.get("edit") or {}).get("transition") == "rewind"]
            if seg["kind"] == "diagram":
                for b in segments.diagram_data(ep, seg)["beats"]:
                    for ring in (b.get("highlight"), b.get("focus")):   # half a circle reads as a stray curve (three flows lost theirs)
                        if ring:
                            out.append((seg["start"] + ring["at"], seg["start"] + ring["at"] + RING_S))
                    for p in b.get("punches", []):
                        out.append((seg["start"] + p["at"] - PUNCH_PAD[0], seg["start"] + p["until"] + PUNCH_PAD[1]))
            elif seg["kind"] == "board" and any((b.get("shot") or {}).get("recap") for _, b, _ in seg["beats"]):
                out.append((seg["end"] - RECAP_S, seg["end"]))
    except Exception as e:   # the check still runs, on the usual frames
        print(f"visual check: punch and recap times not found ({e})")
    return out


def _check_time(start: float, sec: float, avoid: list):
    """When in a beat to look: late, once what comes on has come on (not mid-count), but outside a punch
    or recap. None: the beat is all punch or recap."""
    at = start + max(min(sec * 0.8, sec - 0.4), sec - 0.6, 0)
    floor = start + min(sec * 0.3, 1.5)
    while at >= floor - 1e-9:
        if not any(a <= at <= b for a, b in avoid):
            return at
        at = round(at - 0.2, 3)
    return None


def _as_drawn(shot: dict, bid: str, media: dict) -> dict:
    """The shot as segments.board_data draws it: a photo that was never found is a note, or nothing beside something
    else to look at. Expecting the photo had every such board flagged as broken and rendered again."""
    if shot.get("kind") == "footage" and not shot.get("clip"):
        shot = footage.as_photo(shot)
    if segments.seg_kind(shot) != "board":
        return shot
    items = [{"type": "note", "text": segments._no_photo_note(it), "_no_photo": True}
             if it.get("type") == "photo" and not media.get(f"{bid}:{i}") else it
             for i, it in enumerate(shot.get("items") or []) if isinstance(it, dict)]
    if any(it.get("type") not in segments.NOTE_LIKE for it in items):
        items = segments._drop_missing_photos(items)
    return {**shot, "items": items}


def frames(ep: Episode, only: set | None = None, tag: str = "", group: list | None = None) -> list:
    """[{id, time, file, say, meant}] one per beat, about 0.6 s before its end and clear of punch lines
    and recaps (only: just these beats)."""
    from .package import _visual, screen_texts
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    srcs = _sources(ep, group)
    folder = ep.path("build", "check")
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    avoid = _deliberate(ep)
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    for k, t in enumerate(ep.load("timeline.json")):
        if only is not None and t["id"] not in only:
            continue
        beat = beats.get(t["id"]) or {}
        shot = _as_drawn(beat.get("shot") or {}, t["id"], media)
        at = _check_time(t["start"], t["seconds"], avoid)
        if at is None:
            continue
        f = folder / f"{tag}{k:03d}.jpg"
        video, local = _at(srcs, at)
        if video is None or not _frame(video, local, f):
            continue
        text = screen_texts(shot)
        out.append({"id": t["id"], "time": round(at, 2), "file": f, "say": beat.get("say", ""), "scene": str(shot.get("kind") or "?"),
                    "meant": _visual(shot) + ("; on-screen text: " + "; ".join(text) if text else "")})
    return out


def scan(ep: Episode, only: set | None = None, group: list | None = None) -> list:
    """Every frame of the video, without Claude: ffmpeg finds black stretches (half a second or more
    with 99.5% of the picture near pure black: a dark night scene still has its lit windows) and frozen ones (1.5 s or more
    without a pixel changing: the renders always move, even a held chapter card drifts). Each is a
    serious problem on the beat it falls in."""
    timeline = ep.load("timeline.json")
    total = sum(t["seconds"] for t in timeline)
    srcs = _sources(ep, group)
    windows = [(a, b - a) for a, b, _ in srcs] if only is None else \
        [(t["start"], t["seconds"]) for t in timeline if t["id"] in only]   # after a repair: just those beats
    spans = []
    for start, dur in windows:
        video, local = _at(srcs, start)
        if video is None or not video.exists():
            continue
        r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{local:.3f}", "-t", f"{dur:.3f}", "-i", str(video), "-an",
                            "-vf", "blackdetect=d=0.5:pic_th=0.995:pix_th=0.02,freezedetect=n=0.001:d=1.5", "-f", "null", "-"],
                           capture_output=True, text=True)
        spans += [("black", start + float(a), start + float(b))
                  for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)]
        starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", r.stderr)]
        ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", r.stderr)]
        spans += [("frozen", start + a, start + (ends[i] if i < len(ends) else dur)) for i, a in enumerate(starts)]
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    folder = ep.path("build", "check")
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    from .segments import FADE_IN, FADE_OUT
    spans = [(w, a, b) for w, a, b in spans   # the episode's own fade in from black and out to it
             if not (a < 0.1 and b <= FADE_IN + 0.3) and not (a >= total - FADE_OUT - 0.5)]
    try:   # a beat under a 3D shot is left empty on purpose (the shot is laid over it at the end): not a fault
        from . import cinema
        under = cinema.hidden_beats(ep)
    except Exception as e:
        print(f"visual check: 3D shot beats not found ({e})")
        under = set()
    for what, a, b in spans:
        for t in timeline:
            lo, hi = max(a, t["start"]), min(b, t["start"] + t["seconds"])
            if hi - lo < 0.3 or t["id"] in out or t["id"] in under or (only is not None and t["id"] not in only):
                continue
            mid = (lo + hi) / 2
            f = folder / f"scan-{t['id']}.jpg"
            video, local = _at(srcs, mid)
            if video is None or not _frame(video, local, f):
                continue
            out[t["id"]] = {"id": t["id"], "time": round(mid, 2), "at": _clock(mid), "severity": "serious",
                            "what": f"the picture is {what} for {b - a:.1f} s ({_clock(a)}-{_clock(b)}; found by the frame scan)",
                            "say": (beats.get(t["id"]) or {}).get("say", "")[:160], "file": str(f), "scan": True,
                            "kind": "blank_or_broken", "scene": str(((beats.get(t["id"]) or {}).get("shot") or {}).get("kind") or "?")}
    return list(out.values())


def _judge(batch: list) -> list:
    blocks = [{"type": "text", "text": (
        "Frames from a faceless documentary: low-poly 3D scenes (the people are deliberately simple, faceless "
        "figures), a few more detailed, filmed-looking 3D shots, an investigation board (photos, notes, numbers and stamps pinned up, handwriting that writes "
        "itself in), and full-screen graphics on the same board: money-flow diagrams (paper cards joined by marker arrows "
        "with coins moving along them), maps (a paper map with pushpins and dashed routes; a whole-world view is deliberate), "
        "timelines (index cards along a strip of tape), charts on graph paper, webs of people joined by red string, "
        "stacks of cash compared side by side, typed documents (lines blacked out on purpose are redactions), receipts, "
        "spreadsheets, clipped headlines, a magnified clause, two sides compared, blueprints, and now and then another medium on "
        "purpose: a phone text thread, a TV news broadcast (its anchor is a drawn silhouette), an old computer's screen, a comic "
        "strip), and archive film clips with a caption label. Chapters set in the past are graded like old film (black and white or "
        "faded, grainy) or videotape (colour fringes, scan lines). Each frame is taken late in its beat, with the line being said and what the shot was meant to "
        "show. Flag only what a viewer would see as broken:\n"
        "serious: a blank, black or frozen-looking frame; the shot's main content missing; a broken render "
        "(glitches, stretched or garbled picture); a figure badly cut off by the frame or stuck inside a wall or "
        "object; text running off the screen, or unreadable on top of other text.\n"
        "minor: awkward but watchable (a small overlap, a cramped label, a photo that doesn't fit the line).\n"
        "Not problems: the simple faceless figures, handwriting or items still animating in, a deliberately empty "
        "board area, motion blur from a camera move or a card sliding away. A 3D scene is cut between camera angles within one "
        "line, so a shot of two people may be seen here from a later angle: closer, on one of them, or on an object they named. "
        "That is not missing content.")}]
    for i, fr in enumerate(batch, 1):
        blocks += [{"type": "text", "text": f"Frame {i} at {_clock(fr['time'])}. Said: \"{fr['say'][:200]}\". "
                                            f"Meant to show: {fr['meant'][:300]}"},
                   llm.image_block(fr["file"], max_side=WIDTH)]
    blocks.append({"type": "text", "text": 'Reply with JSON: {"problems":[{"frame":<number>,"severity":"serious|minor",'
                                            '"kind":"<one of the kinds below>","what":"what is wrong, briefly"}]} (an empty list if all is well).\n'
                                            "Kinds: " + "; ".join(f"{k} = {v}" for k, v in KINDS.items())})
    ans = llm.ask_json(SYSTEM, blocks, max_tokens=6000)
    found = ans if isinstance(ans, list) else ans.get("problems") if isinstance(ans, dict) else None
    if not isinstance(found, list):   # no verdict is not a clean one
        raise ValueError(f"no list of problems in the answer: {str(ans)[:80]}")
    out = []
    for p in found:
        if not isinstance(p, dict):
            continue
        try:
            k = int(re.search(r"\d+", str(p.get("frame"))).group())   # ("Frame 3" is 3: the fault was dropped without a word)
        except AttributeError:
            continue
        if not 1 <= k <= len(batch):   # frame 0 would otherwise be read as the last one
            continue
        fr = batch[k - 1]
        out.append({"id": fr["id"], "time": fr["time"], "at": _clock(fr["time"]), "severity": "serious" if str(p.get("severity")).strip().lower() == "serious" else "minor",
                    "what": str(p.get("what", ""))[:200], "say": fr["say"][:160], "file": str(fr["file"]),
                    "kind": p.get("kind") if p.get("kind") in KINDS else "other", "scene": fr.get("scene", "?")})
    return out


def _sheet(problems: list, out):
    """The flagged frames in a grid, each labelled with its time and severity."""
    ims = [Image.open(p["file"]).convert("RGB") for p in problems[:12]]
    if not ims:
        return
    w, h = ims[0].size
    cols = min(3, len(ims))
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * (h + 34)), "white")
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(SCENES / "assets" / "fonts" / "Inter-Variable.ttf"), 20) \
        if (SCENES / "assets" / "fonts" / "Inter-Variable.ttf").exists() else ImageFont.load_default()
    for i, (im, p) in enumerate(zip(ims, problems)):
        x, y = (i % cols) * w, (i // cols) * (h + 34)
        label = f"{p['at']}  {p['severity'].upper()}: {p['what']}"
        while d.textlength(label, font=font) > w - 16 and len(label) > 10:   # fit the frame's width
            label = label[:-2].rstrip() + "…" if not label.endswith("…") else label[:-2] + "…"
        d.text((x + 8, y + 6), label, fill="#b00" if p["severity"] == "serious" else "#555", font=font)
        sheet.paste(im.resize((w, h)), (x, y + 34))
    sheet.save(out, "JPEG", quality=85)


def _look(frs: list, seen: set) -> list:
    """What Claude finds wrong in these frames; `seen` gets the beats it really looked at (a batch can fail)."""
    out = []
    for i in range(0, len(frs), BATCH):
        try:
            out += _judge(frs[i:i + BATCH])
            seen |= {f["id"] for f in frs[i:i + BATCH]}
        except Exception as e:
            print(f"  visual check: frames {i + 1}-{i + BATCH} skipped ({str(e)[:120]})", flush=True)
    return out


def _worst(problems: list) -> dict:
    """{beat id: its worst problem}"""
    out = {}
    for p in problems:
        if RANK[p["severity"]] > RANK[(out.get(p["id"]) or {}).get("severity")]:
            out[p["id"]] = p
    return out


def _find(sc: dict, bid: str):
    for ci, ch in enumerate(sc.get("chapters", [])):
        for bi, b in enumerate(ch.get("beats", [])):
            if beat_id(ci, bi, b) == bid:
                return ci, b
    return None, None


# What a picture that builds over several beats is made of: a repair may not touch it (one episode's repairs
# rewrote cards in the middle of a build, so a card swapped or vanished at the next line)
BUILT = {"flow": "nodes", "web": "nodes", "chart": "points", "stack": "stacks", "timeline": "events", "document": "lines",
         "map": "places", "sheet": "rows", "split": "items", "versus": "points", "headlines": "items", "blueprint": "zones"}


def _in_build(ep: Episode, bid: str) -> bool:
    """Whether a beat is part of a picture built over several beats: the beat before or after it, in the same
    segment, is the same kind of graphic (the later one carries the earlier one's parts)."""
    try:
        for sg in segments.plan_segments(ep):
            ids = [b for b, _, _ in sg["beats"]]
            if bid in ids:
                k = ids.index(bid)
                kind = lambda j: ((sg["beats"][j][1].get("shot") or {}).get("kind"))   # noqa: E731
                me = kind(k)
                return me in BUILT and ((k > 0 and kind(k - 1) == me) or (k + 1 < len(ids) and kind(k + 1) == me))
    except Exception:
        return True   # unknown: treated as built, so nothing in it can change
    return False


def _ask_fix(beat: dict, problem: dict, tries: list, cast: dict, built: bool = False) -> dict | None:
    from .write import VISUALS
    shot = beat.get("shot") or {}
    earlier = "".join(f"\nAn earlier fix that still looked wrong ({t['what']}):\n{json.dumps(t['shot'], ensure_ascii=False)}"
                      for t in tries)
    blocks = [{"type": "text", "text": "How shots are written:\n" + VISUALS,   # the same in every repair: cached
               "cache_control": {"type": "ephemeral", "ttl": "1h"}},
              {"type": "text", "text": (
                  f"The cast (ids for scenes): {json.dumps({k: (v or {}).get('name', k) if isinstance(v, dict) else k for k, v in cast.items()}, ensure_ascii=False)}\n\n"
                  f"The narrator says: \"{beat.get('say', '')}\"\n"
                  f"The shot as written:\n{json.dumps(shot, ensure_ascii=False)}\n\n"
                  f"This frame (late in the beat) came out wrong: {problem['what']}{earlier}")},
              llm.image_block(problem["file"], max_side=WIDTH),
              {"type": "text", "text": (
                  "Write the corrected shot. Rules: keep \"kind\" as it is (\"" + (shot.get("kind") if shot.get("kind") in ("scene",) + shots.GRAPHIC_KINDS else "board")
                  + "\"); keep chapter and title cards as chapter and title cards; keep any photo item exactly as it is "
                  "(its picture is already downloaded) or leave it out, and add no new photos; use only sets, marks, poses, "
                  "props, item and overlay types listed above, and only cast ids from the cast. Fix the cause, and prefer "
                  "simpler: fewer people, items and overlays, shorter text. "
                  + (f"This picture builds over several lines, so its {BUILT.get(shot.get('kind'), 'parts')} stay exactly as "
                     "written (the same ids, labels and values, none added or dropped) and so does its title: fix it with "
                     "everything else (link labels, highlight, notes, punches). " if built else "")
                  + 
                  'Reply with JSON: {"cause": "what made it go wrong, briefly", "shot": {...}}')}]
    ans = llm.ask_json(FIXER, blocks, max_tokens=4000)
    new = ans.get("shot") if isinstance(ans, dict) else None
    return new if isinstance(new, dict) else None


def _photo_pool(ep: Episode, bid: str, shot: dict) -> dict:
    """{query: downloaded picture} for a beat's photos (a board's photo items, a web's people)."""
    from .media import photo_slots
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    return {it.get("query"): media[key] for key, it in photo_slots(bid, shot) if media.get(key)}


def _web_photos_follow(ep: Episode, bid: str, new: dict, pool: dict) -> tuple:
    """A repaired web keeps the pictures of the people still in it (by query); one with no
    picture already downloaded becomes a name card."""
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    for k in [k for k in media if k.startswith(bid + ":web:")]:
        media.pop(k)
    nodes = []
    for n in new.get("nodes") or []:
        n = dict(n)
        if n.get("photo") in pool:
            media[f"{bid}:web:{n['id']}"] = pool[n["photo"]]
        else:
            n.pop("photo", None)
        nodes.append(n)
    return dict(new, nodes=nodes), media


def _photos_follow(ep: Episode, bid: str, new: dict, pool: dict) -> tuple:
    """Photos are found per item position: when a repaired board moves or drops items, the
    downloaded pictures follow their query; a photo with no picture goes, or, alone on the board, becomes its caption as a note.
    (the shot, media/index.json as it should then be)"""
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    for k in [k for k in media if k.startswith(bid + ":")]:
        media.pop(k)
    items = []
    raw = [x for x in new.get("items") or [] if isinstance(x, dict)]
    # beside something else to look at, a photo with no picture goes (as on a first render: one
    # episode's repaired board wrote "the guest" alone, where a hotel guest's photo should have been)
    others = any(x.get("type") not in ("photo", *segments.NOTE_LIKE) for x in raw)
    for it in raw:
        if it.get("type") == "photo" and it.get("query") not in pool:
            if others:
                continue
            it = {"type": "note", "text": segments._no_photo_note(it)}
        if it.get("type") == "note" and not str(it.get("text", "")).strip():
            continue
        if it.get("type") == "photo":   # photos are found by their place on the board
            media[f"{bid}:{len(items)}"] = pool[it["query"]]
        items.append(it)
    return dict(new, items=items), media


def _apply(ep: Episode, bid: str, new: dict, pool: dict) -> bool:
    """Put a repaired shot in script.json (after shots.fix_shot); False if it can't be used."""
    from .render import is_chapter_card
    sc = ep.load("script.json")
    ci, beat = _find(sc, bid)
    if beat is None:
        return False
    old = beat.get("shot") or {}
    kind = old.get("kind") if old.get("kind") in ("scene",) + shots.GRAPHIC_KINDS else "board"
    new = dict(new, kind=kind)   # a change of kind would move the segment boundaries
    titles = {"episode": sc.get("title", ""), "chapters": [c.get("title", "") for c in sc.get("chapters", [])]}
    new, _ = shots.fix_shot(new, sc.get("cast") or {}, titles, ci)
    media, built = None, kind in BUILT and _in_build(ep, bid)
    if kind == "board":
        new, media = _photos_follow(ep, bid, new, pool)
    elif kind == "web" and not built:   # (its people stay as they were: a portrait the rewrite forgot went out of the index)
        new, media = _web_photos_follow(ep, bid, new, pool)
    if built:   # part of a build: its parts and title stay as the build has them
        key = BUILT[kind]
        new = dict(new, **{key: copy.deepcopy(old.get(key) or [])}, **({"title": old["title"]} if "title" in old else {}))
        if kind != "split":   # (a page goes on only under the very same heading; a receipt also by its lines)
            new.update({f: old[f] for f in ("heading", "left", "right") if f in old})
        if kind in ("flow", "web"):
            ids = {n.get("id") for n in new[key] if isinstance(n, dict)}
            new["links"] = [x for x in new.get("links") or [] if isinstance(x, dict) and x.get("from") in ids and x.get("to") in ids]
            for f in ("highlight", "center"):
                if new.get(f) is not None and new[f] not in ids:
                    new.pop(f)
    if is_chapter_card({"shot": new}) != is_chapter_card(beat) or (kind != "scene" and shots.empty(new)) or new == old:
        return False   # (a chapter card's length depends on it being one: the timeline must not move)
    off = {(c, i) for c, i, _, _ in sums.wrong(sc)}
    beat["shot"] = new
    # the sums were checked before the render, and a repair must not undo that (one added a line "Your cruise spending $100"
    # to a receipt of $65 and $35). A receipt prints on over several beats, so the whole script is looked at.
    if {(c, i) for c, i, _, _ in sums.wrong(sc)} - off:
        print(f"  visual repair: {bid}'s new version doesn't add up; not used", flush=True)
        return False
    if media is not None:
        ep.save("media/index.json", media)
    ep.save("script.json", sc)
    return True


def _media_of(ep: Episode, bid: str) -> dict:
    """The beat's own entries of media/index.json."""
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    return {k: v for k, v in media.items() if k.startswith(bid + ":")}


def _restore(ep: Episode, bid: str, shot: dict, own: dict) -> None:
    """A beat back to a version it had, exactly (put through _apply again it could be refused, or come back changed)."""
    sc = ep.load("script.json")
    _find(sc, bid)[1]["shot"] = copy.deepcopy(shot)
    if ep.has("media/index.json"):
        media = {k: v for k, v in ep.load("media/index.json").items() if not k.startswith(bid + ":")}
        ep.save("media/index.json", {**media, **own})
    ep.save("script.json", sc)


def _sheet_pairs(repairs: list, out):
    """Each repaired frame before (left) and after (right)."""
    pairs = [(r["before"], r["after"], r) for r in repairs if r.get("after")][:10]
    if not pairs:
        return
    w, h = Image.open(pairs[0][0]).size
    sheet = Image.new("RGB", (2 * w, len(pairs) * (h + 34)), "white")
    d = ImageDraw.Draw(sheet)
    fp = SCENES / "assets" / "fonts" / "Inter-Variable.ttf"
    font = ImageFont.truetype(str(fp), 20) if fp.exists() else ImageFont.load_default()
    for k, (a, b, r) in enumerate(pairs):
        y = k * (h + 34)
        label = f"{r['at']}  {r['was']}  ->  {r['result']}"
        while d.textlength(label, font=font) > 2 * w - 16 and len(label) > 10:
            label = label[:-2].rstrip() + "…"
        d.text((8, y + 6), label, fill="#222", font=font)
        for j, f in enumerate((a, b)):
            sheet.paste(Image.open(f).convert("RGB").resize((w, h)), (j * w, y + 34))
    sheet.save(out, "JPEG", quality=85)


def _opens_on(segs: list, k: int) -> bool:
    """Whether the segment after k starts from k's picture (a board with the scene's last frame taped up): only then can
    a change in k show in it."""
    return k + 1 < len(segs) and segs[k]["kind"] == "scene" and segs[k + 1]["kind"] == "board" \
        and segments.print_style(segs[k + 1]) != "none"


def _within_budget(ep: Episode, todo: list, seconds: float, rank: dict | None = None) -> list:
    """The beats (in order) whose re-rendering fits in this many seconds: a beat costs its whole
    segment, and the board segment after it when that one opens on its last frame (_opens_on);
    a segment already being rendered for another beat costs nothing more. (Undoing a repair costs
    nothing: segments.render_all keeps every version it renders.)
    A 3D scene takes about a minute to render per second of video, so one with only a minor problem
    (rank 1) is never rendered again: in one episode that made one machine 20 minutes late, and two
    re-renders of another scene took 26 minutes, each for a note like "the framing is tight"."""
    segs = segments.plan_segments(ep)
    seg_of = {bid: k for k, sg in enumerate(segs) for bid, _, _ in sg["beats"]}
    cost = lambda k: RENDER_COST[segs[k]["kind"]] * (segs[k]["end"] - segs[k]["start"])
    chosen, taken, spent = [], set(), 0.0
    for bid in todo:
        k = seg_of[bid]
        if segs[k]["kind"] == "scene" and (rank or {}).get(bid, 2) < 2 and k not in taken:
            print(f"  visual repair: {bid} left as it is (a minor problem in a 3D scene isn't worth rendering it again)", flush=True)
            continue
        need = {k} | ({k + 1} if _opens_on(segs, k) else set())
        extra = sum(cost(j) for j in need - taken)
        if spent + extra > seconds:
            print(f"  visual repair: {bid} left as it is (no time left to render it again)", flush=True)
            continue
        chosen.append(bid)
        taken |= need
        spent += extra
    return chosen


def _rerender(ep: Episode, group: list | None):
    if group is None:
        from . import render
        render.rejoin(ep)
    else:   # a render machine: just its own segments (a scene's board after it is always in the same group)
        segments.render_all(ep, only=set(group))


def repair(ep: Episode, report: dict, group: list | None = None, minutes: float | None = None) -> dict:
    """Fix the flagged beats (see the module's docstring). Changes script.json, media/index.json
    and final/episode.mp4 (group: those segments only); report["problems"] becomes what is still
    wrong, report["repairs"] what was done."""
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    # an archive clip has no shot to rewrite, and a board in its place would be a segment of another kind (every segment
    # after it renumbered, out of step with the other machines'): it stays flagged
    worst = _worst([p for p in report["problems"] if p.get("id") and segments.seg_kind(beats[p["id"]].get("shot")) != "footage"])
    if not worst or os.getenv("VISUAL_REPAIR", "1") == "0":
        return report
    serious = sum(p["severity"] == "serious" for p in worst.values())
    if report["checked"] >= 10 and serious > SYSTEMIC * report["checked"]:
        report["systemic"] = True
        print(f"  visual repair: {serious} of {report['checked']} frames seriously broken, so the fault is in the "
              "renderer, not the shots; nothing repaired", flush=True)
        return report
    llm.STAGE["name"] = "visual repair"
    sc = ep.load("script.json")
    cast = sc.get("cast") or {}
    state = {}
    for bid, p in sorted(worst.items(), key=lambda x: (-RANK[x[1]["severity"]], x[1]["time"]))[:MAX_REPAIRS]:
        before = ep.path("build", "check", f"before-{bid}.jpg")
        shutil.copy(p["file"], before)
        state[bid] = {"orig": copy.deepcopy(beats[bid].get("shot") or {}), "best": copy.deepcopy(beats[bid].get("shot") or {}),
                      "pool": _photo_pool(ep, bid, beats[bid].get("shot")), "media": _media_of(ep, bid), "rank": RANK[p["severity"]], "problem": p, "problems": [p], "tries": [], "before": str(before),
                      "after": None, "how": None}
    deadline = time.time() + (REPAIR_MINUTES if minutes is None else minutes) * 60
    known = {bid: RANK[p["severity"]] for bid, p in worst.items()}   # each beat's worst problem so far
    dirty = False   # script.json differs from what was last rendered
    for rnd in range(REPAIR_ROUNDS + 1):
        last = rnd == REPAIR_ROUNDS
        todo = [b for b, s in state.items() if s["rank"] == 2 or (s["rank"] == 1 and not last)]
        todo = _within_budget(ep, sorted(todo, key=lambda b: -state[b]["rank"]),
                              (deadline - time.time()) / (REPAIR_ROUNDS + 1 - rnd), {b: state[b]["rank"] for b in todo})
        changed = {}
        for bid in todo:
            s = state[bid]
            beat = _find(ep.load("script.json"), bid)[1]
            try:
                built = (s["orig"].get("kind") in BUILT) and _in_build(ep, bid)
                if last and built:   # a plain stand-in in the middle of a build would swap the whole picture
                    continue
                new = shots.fallback(s["orig"], beat.get("say", ""), cast) if last else \
                    _ask_fix(dict(beat, shot=s["best"]), s["problem"], s["tries"], cast, built)
                if new and _apply(ep, bid, new, s["pool"]):
                    changed[bid] = "plain version" if last else "rewritten"
            except Exception as e:
                print(f"  visual repair: {bid} not rewritten ({str(e)[:120]})", flush=True)
        if not changed:
            continue
        print(f"  visual repair round {rnd + 1}: re-rendering {len(changed)} beat(s)", flush=True)
        try:
            _rerender(ep, group)
        except Exception as e:   # a shot the renderer can't draw must not reach the join, which would stop on it
            print(f"  visual repair: the new version(s) of {', '.join(changed)} could not be rendered, so they are taken back "
                  f"({str(e)[:160]})", flush=True)
            for bid in changed:
                state[bid]["tries"].append({"what": "it could not be rendered", "shot": _find(ep.load("script.json"), bid)[1]["shot"]})
                _restore(ep, bid, state[bid]["best"], state[bid]["media"])
            dirty = True
            continue
        dirty = False
        # A change can move what the beat after it shows (a board keeps earlier items up, and a board
        # after a scene opens on its last frame), so each beat changed is looked at again with the one
        # after it (not the whole segment: the ones before can't have moved).
        segs = segments.plan_segments(ep)
        seg_of = {bid: k for k, sg in enumerate(segs) for bid, _, _ in sg["beats"]}
        order = [bid for sg in segs for bid, _, _ in sg["beats"]]
        after_it = {b: order[order.index(b) + 1] for b in changed if b in order and order.index(b) + 1 < len(order)}
        recheck = set(changed) | {a for b, a in after_it.items() if seg_of[a] == seg_of[b] or _opens_on(segs, seg_of[b])}
        frs = frames(ep, only=recheck, tag=f"r{rnd}-", group=group)
        files = {f["id"]: str(f["file"]) for f in frs}
        seen = set()
        after = _look(frs, seen) + scan(ep, only=recheck, group=group)
        now = _worst(after)
        worse = {}   # segment -> a neighbour's problem that wasn't there before
        for bid, p in now.items():
            if bid not in changed and p["severity"] == "serious" and known.get(bid, 0) < 2:   # (minor: could be noise)
                k = seg_of[bid] if seg_of[bid] in {seg_of[c] for c in changed} else seg_of[bid] - 1
                if RANK[p["severity"]] > RANK[(worse.get(k) or {}).get("severity")]:
                    worse[k] = dict(p, what=f"the change broke a nearby beat ({p['at']}): {p['what']}")
        sc = ep.load("script.json")
        for bid, how in changed.items():
            s = state[bid]
            shot = _find(sc, bid)[1]["shot"]
            p, broke = now.get(bid), worse.get(seg_of[bid])
            if RANK[(broke or {}).get("severity")] > RANK[(p or {}).get("severity")]:
                p = broke
            r = RANK[(p or {}).get("severity")]
            # better (the plain version: no worse), without breaking a neighbour, and really looked at
            if bid in seen and not broke and (r < s["rank"] or (last and r <= s["rank"])):
                s.update(best=copy.deepcopy(shot), media=_media_of(ep, bid), rank=r, how=how, after=files.get(bid),
                         problem=p or s["problem"], problems=[q for q in after if q["id"] == bid])
                known[bid] = r
            else:   # no better: back to the best version so far, and tell the next try what went wrong
                if bid in seen:
                    s["tries"].append({"what": (p or {}).get("what", "no better"), "shot": shot})
                if p:
                    s["problem"] = p
                _restore(ep, bid, s["best"], s["media"])
                dirty = True
        if all(s["rank"] == 0 for s in state.values()):
            break
    if dirty:
        _rerender(ep, group)
    first = {p["id"]: p for p in report["problems"] if p.get("id")}
    repairs = []
    for bid, s in state.items():
        result = ("fixed" if s["rank"] == 0 else "still " + {1: "minor", 2: "serious"}[s["rank"]]) + \
                 (f" ({s['how']})" if s["how"] else "")
        repairs.append({"id": bid, "at": first[bid]["at"], "was": worst[bid]["what"], "result": result,
                        "before": s["before"], "after": s["after"], "how": s["how"], "rank": s["rank"]})
    left = [p for p in report["problems"] if p.get("id") not in state]
    for bid, s in state.items():   # what is still wrong with the version kept
        if s["rank"]:
            left += s["problems"] if s["how"] else [p for p in report["problems"] if p.get("id") == bid]
    report["problems"] = left
    report["repairs"] = repairs
    fixed = sum(r["rank"] == 0 for r in repairs)
    print(f"  visual repair: {fixed} of {len(repairs)} beat(s) fixed", flush=True)
    for r in repairs:
        print(f"    {r['at']} {r['was'][:80]} -> {r['result']}", flush=True)
    return report


def _check(ep: Episode, group: list | None, only: set | None = None, minutes: float | None = None) -> dict:
    """Look, repair; the report (problems, repairs, checked; "first": what was found before the repairs; "unseen":
    frames Claude could not be shown; "scan_only": no Claude, just the frame scan). only: just these beats."""
    claude = llm.available()
    llm.STAGE["name"] = "visual check"
    report = {"checked": 0, "problems": []}
    try:
        found = scan(ep, only=only, group=group)   # free: every frame
        print(f"  frame scan: {len(found)} beat(s) with black or frozen picture", flush=True)
        if claude:
            frs, seen = frames(ep, only=only or _in_group(ep, group), group=group), set()
            report["problems"] = _look(frs, seen)
            report["checked"], report["unseen"] = len(seen), len(frs) - len(seen)
        else:
            report["checked"] = len(only or _in_group(ep, group) or ep.load("timeline.json"))
            report["scan_only"] = True
        flagged = {p["id"] for p in report["problems"] if p["severity"] == "serious"}
        report["problems"] += [p for p in found if p["id"] not in flagged]
        report["first"] = copy.deepcopy(report["problems"])
        n = sum(p["severity"] == "serious" for p in report["problems"])
        print(f"  visual check: {report['checked']} frames, {n} serious and {len(report['problems']) - n} minor problems", flush=True)
        for p in report["problems"]:
            print(f"    {p['at']} {p['severity']}: {p['what']}", flush=True)
        try:
            report = repair(ep, report, group, minutes) if claude else report
        except Exception as e:
            print(f"  visual repair failed ({str(e)[:200]})", flush=True)
    except Exception as e:
        print(f"  visual check failed ({str(e)[:160]})", flush=True)
        report["failed"] = str(e)[:160] or type(e).__name__
    return report


def _finish_report(ep: Episode, report: dict) -> dict:
    report["problems"].sort(key=lambda p: (p["severity"] != "serious", p["time"]))
    try:
        _sheet(report["problems"], ep.path("final", "visual-check.jpg"))
        _sheet_pairs(report.get("repairs", []), ep.path("final", "visual-repairs.jpg"))
    except Exception as e:
        print(f"  visual check sheets skipped ({str(e)[:160]})", flush=True)
    ep.save("final/visual-check.json", report)
    try:
        remember(ep, report)
    except Exception as e:
        print(f"  repair history not updated ({str(e)[:160]})", flush=True)
    return report


def remember(ep: Episode, report: dict) -> None:
    """Every finding of this episode (what was found before the repairs) into state/repair_history.json,
    with the code it was rendered with and how its repair went; a re-run of the episode replaces its own."""
    if not report.get("checked"):
        return
    outcome = {r["id"]: r["result"] for r in report.get("repairs") or []}
    found = report.get("first") or report.get("problems") or []
    today = time.strftime("%Y-%m-%d")
    rows = [{"episode": ep.slug, "date": today, "code": (os.getenv("GITHUB_SHA") or "")[:7],
             "kind": p.get("kind") or "other", "scene": p.get("scene") or "?", "severity": p["severity"],
             "what": p["what"][:200], "result": outcome.get(p.get("id"), "not repaired")} for p in found]
    hist = json.loads(HISTORY.read_text()) if HISTORY.exists() else []
    hist = [h for h in hist if h["episode"] != ep.slug]
    # an episode with nothing found still counts as an episode (so a fault that stopped shows as stopped)
    hist += rows or [{"episode": ep.slug, "date": today, "code": (os.getenv("GITHUB_SHA") or "")[:7], "kind": None}]
    keep = list(dict.fromkeys(h["episode"] for h in hist))[-HISTORY_EPISODES:]
    hist = [h for h in hist if h["episode"] in keep]
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False))


def recurring(episodes: int = 5, latest: str | None = None) -> str:
    """Markdown: the faults found in more than one of the last few episodes, the ones the renderers
    should be fixed for ('' when there's no history)."""
    if not HISTORY.exists():
        return ""
    hist = json.loads(HISTORY.read_text())
    eps = list(dict.fromkeys(h["episode"] for h in hist))[-episodes:]
    if len(eps) < 2:
        return ""
    latest = latest or eps[-1]
    groups = {}
    for h in hist:
        if h["episode"] in eps and h.get("kind"):
            groups.setdefault((h["scene"], h["kind"]), []).append(h)
    rows = []
    for (scene, kind), hs in groups.items():
        n_eps = len({h["episode"] for h in hs})
        if n_eps < 2:
            continue
        here = sum(h["episode"] == latest for h in hs)
        fixed = sum(h["result"].startswith("fixed") for h in hs)
        tag = "content, not code" if kind in CONTENT_KINDS else "fix in code" if here else "not seen this run (fixed?)"
        example = next((h["what"] for h in reversed(hs)), "")
        rows.append((kind in CONTENT_KINDS, -len(hs), f"- **{scene}: {KINDS.get(kind, kind)}**: {len(hs)} time(s) in {n_eps} of the last "
                     f"{len(eps)} episodes, {here} this run, {fixed} repaired by Claude ← {tag}. E.g. \"{example[:110]}\""))
    if not rows:
        return f"**Recurring repairs:** nothing found in more than one of the last {len(eps)} episodes."
    rows.sort()
    return "\n".join([f"**Recurring repairs** (last {len(eps)} episodes; the full list is state/repair_history.json in the private repository):"]
                     + [r[2] for r in rows])


def check(ep: Episode) -> dict:
    """The whole joined video (a run on one machine)."""
    if os.getenv("VISUAL_CHECK", "1") == "0":
        return {}
    return _finish_report(ep, _check(ep, None))


def check_shard(ep: Episode, k: int, group: list) -> dict:
    """On render machine k, after its segments are rendered: look at them, repair them here, and
    write repairs/shard-K.json with the changed shots and photos (per beat), the report and the
    frames it points to (repairs/K/), for merge on the finishing machine."""
    if os.getenv("VISUAL_CHECK", "1") == "0":
        return {}
    mine = _in_group(ep, group)
    before = {bid: copy.deepcopy(b.get("shot")) for ci, bi, b in ep.beats() if (bid := beat_id(ci, bi, b)) in mine}
    report = _check(ep, group)
    folder = ep.path("repairs", str(k))
    folder.mkdir(parents=True, exist_ok=True)

    def keep(f):   # the frame, moved into repairs/K/ and named relative to the episode folder
        if not f or not os.path.exists(f):
            return None
        dst = folder / os.path.basename(f)
        if os.path.abspath(f) != os.path.abspath(dst):
            shutil.copy(f, dst)
        return str(dst.relative_to(ep.dir))
    for key in ("problems", "first"):
        for p in report.get(key) or []:
            p["file"] = keep(p.get("file"))
    for r in report.get("repairs") or []:
        r["before"], r["after"] = keep(r.get("before")), keep(r.get("after"))
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    shots_now = {bid: b.get("shot") for ci, bi, b in ep.beats() if (bid := beat_id(ci, bi, b)) in mine}
    changed = {bid: shot for bid, shot in shots_now.items() if shot != before.get(bid)}
    out = {"shard": k, "segments": sorted(group), "report": report, "shots": changed,
           "media": {bid: {key: v for key, v in media.items() if key.startswith(bid + ":")} for bid in changed},
           "usage": list(llm.USAGE)}
    ep.save(f"repairs/shard-{k}.json", out)
    print(f"  visual check on this machine: {len(changed)} shot(s) changed", flush=True)
    return out


def _late_beats(ep: Episode) -> set:
    """The beats planned for a 3D shot that never came: empty on the render machine that checked them."""
    if not ep.has("cinema/plan.json"):
        return set()
    from . import cinema
    return {b for s in ep.load("cinema/plan.json")["shots"] for b in s["beats"]} - cinema.hidden_beats(ep)


def check_dropped(ep: Episode, beats: set) -> None:
    """The beats of a 3D shot that came but would not splice (cinema.splice, during the join, so after merge): the same
    look, added to the report merge wrote. Without one, the joined video is looked at whole afterwards."""
    if not beats or os.getenv("VISUAL_CHECK", "1") == "0" or not ep.has("final/visual-check.json"):
        return
    report = ep.load("final/visual-check.json")
    if "shards" not in report:
        return
    _check_late(ep, report, beats)
    _finish_report(ep, report)


def _check_late(ep: Episode, report: dict, late: set | None = None) -> None:
    """Those beats get their own graphic on the finishing machine, where nobody had looked at it: rendered now (the
    join then finds them done), looked at and repaired like the others, into the same report."""
    try:
        late = _late_beats(ep) if late is None else late
        group = [n for n, sg in enumerate(segments.plan_segments(ep)) if late & {bid for bid, _, _ in sg["beats"]}]
        if not group:
            return
        print(f"  visual check: {len(late)} beat(s) whose 3D shot didn't come, rendered and looked at here", flush=True)
        segments.render_all(ep, only=set(group))
        r = _check(ep, group, late, min(LATE_MINUTES, REPAIR_MINUTES))
    except Exception as e:   # (a segment that can't be rendered stops the join itself, with its own error)
        print(f"  visual check of the late beats failed ({str(e)[:160]})", flush=True)
        report["failed"] = str(e)[:160] or type(e).__name__
        return
    for key in ("failed", "scan_only"):
        if r.get(key):
            report[key] = r[key]
    for key in ("problems", "first", "repairs"):
        report[key] = (report.get(key) or []) + (r.get(key) or [])
    for key in ("checked", "unseen"):
        report[key] = (report.get(key) or 0) + (r.get(key) or 0)


def merge(ep: Episode) -> dict | None:
    """On the finishing machine: the render machines' repairs put into script.json and
    media/index.json (so the segments they re-rendered match and none of those is rendered again here),
    their usage into llm.USAGE, and their reports into one final/visual-check.json.
    None when no render machine checked its segments."""
    parts = sorted(ep.path("repairs").glob("shard-*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not parts:
        return None
    sc = ep.load("script.json")
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    report = {"checked": 0, "problems": [], "first": [], "repairs": [], "shards": []}
    for p in parts:
        d = json.loads(p.read_text())
        for bid, shot in (d.get("shots") or {}).items():
            beat = _find(sc, bid)[1]
            if beat is None:
                continue
            beat["shot"] = shot
            for key in [x for x in media if x.startswith(bid + ":")]:
                media.pop(key)
            media.update((d.get("media") or {}).get(bid) or {})
        r = d.get("report") or {}
        fix = lambda f: str(ep.dir / f) if f else f
        for key in ("problems", "first"):
            report[key] += [dict(x, file=fix(x.get("file"))) for x in r.get(key) or []]
        report["repairs"] += [dict(x, before=fix(x.get("before")), after=fix(x.get("after"))) for x in r.get("repairs") or []]
        for key in ("checked", "unseen"):
            report[key] = (report.get(key) or 0) + (r.get(key) or 0)
        report["scan_only"] = report.get("scan_only") or r.get("scan_only", False)
        if r.get("failed") or not r:
            report["failed"] = r.get("failed") or "a render machine sent no report"
        report["systemic"] = report.get("systemic") or r.get("systemic", False)
        report["shards"].append(d.get("shard"))
        llm.USAGE.extend(d.get("usage") or [])
    if ep.has("shards.json") and sum(1 for g in ep.load("shards.json") if g) > len(parts):
        report["failed"] = "a render machine sent no report"
    ep.save("script.json", sc)
    ep.save("media/index.json", media)
    _check_late(ep, report)
    report["repairs"].sort(key=lambda x: [int(n) for n in re.findall(r"\d+", x.get("at") or "0")])
    print(f"  visual check from {len(parts)} render machine(s): {report['checked']} frames, "
          f"{sum(r['rank'] == 0 for r in report['repairs'])} of {len(report['repairs'])} repaired beat(s) fixed", flush=True)
    return _finish_report(ep, report)


def summary(ep: Episode) -> str:
    """Markdown for the release notes ('' when there was no check)."""
    if not ep.has("final/visual-check.json"):
        return ""
    r = ep.load("final/visual-check.json")
    probs = r.get("problems", [])
    if not r.get("checked"):
        return "**Visual check:** it could not run, so nobody has looked at this video: watch it before it goes out."
    lines = []
    reps = r.get("repairs") or []
    if reps:
        fixed = sum(x["rank"] == 0 for x in reps)
        lines += [f"**Visual repairs:** {fixed} of {len(reps)} flagged beat(s) fixed (before and after in visual-repairs.jpg):"] + \
                 [f"- {x['at']} {x['was']} → {x['result']}" for x in reps] + [""]
    if r.get("systemic"):
        lines += ["**Visual check:** so much of the video looked broken that the fault is in a renderer, not the shots; "
                  "nothing was repaired.", ""]
    if r.get("scan_only"):
        lines += ["**Visual check:** Claude was not available on every machine: there only a scan for black and frozen "
                  "picture was done.", ""]
    if r.get("failed"):
        lines += [f"**Visual check:** it broke off on part of the video, which nobody has looked at ({r['failed']}).", ""]
    if r.get("unseen"):
        lines += [f"**Visual check:** {r['unseen']} frame(s) could not be looked at (Claude gave no answer for them).", ""]
    if not probs:
        return "\n".join(lines + [f"**Visual check:** {r['checked']} frames looked at, nothing broken left."]).strip()
    serious = sum(p["severity"] == "serious" for p in probs)
    head = (f"**Visual check:** {serious} serious and {len(probs) - serious} minor problem(s) left in {r['checked']} frames "
            "(the frames are in visual-check.jpg):")
    return "\n".join(lines + [head] + [f"- {p['at']} **{p['severity']}**: {p['what']} (said: \"{p['say'][:80]}\")" for p in probs])


def summary_with_recurring(ep: Episode) -> str:
    """The release notes' visual check section and, after it, the faults that keep coming back."""
    parts = [summary(ep), recurring(latest=ep.slug)]
    return "\n\n".join(x for x in parts if x)


def serious(ep: Episode) -> int:
    if not ep.has("final/visual-check.json"):
        return 0
    return sum(p["severity"] == "serious" for p in ep.load("final/visual-check.json").get("problems", []))


UNSEEN_HOLD = .2   # more of the frames than this without an answer from Claude: the video wasn't looked at


def hold(ep: Episode) -> str:
    """Why the episode must not go out before a person has watched it ('' when it may): the check found serious problems
    it couldn't repair, or it could not look at the video (or a good part of it). Switched off (VISUAL_CHECK=0): never."""
    if os.getenv("VISUAL_CHECK", "1") == "0":
        return ""
    try:
        r = ep.load("final/visual-check.json")
        n, seen, unseen = serious(ep), r.get("checked") or 0, r.get("unseen") or 0
    except Exception:
        return "The visual check left no result, so nobody has looked at this video."
    if n:
        return f"After its repairs, the visual check still found {n} serious problem(s)."
    if not seen:
        return "The visual check could not run, so nobody has looked at this video."
    if r.get("scan_only"):
        return "Claude was not available to look at this video (or part of it): only black and frozen picture was looked for."
    if r.get("failed"):
        return "The visual check broke off, so part of this video has not been looked at."
    if unseen > UNSEEN_HOLD * (seen + unseen):
        return f"{unseen} of the {seen + unseen} frames sent to the visual check could not be looked at."
    return ""
