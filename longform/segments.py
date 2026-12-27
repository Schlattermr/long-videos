"""Segments: runs of consecutive beats rendered together.

A beat's "shot" is either a low-poly scene ("kind": "scene", rendered by Remotion from
remotion/src/Segment.tsx) or a moment on the investigation board ("kind": "board", rendered
by HyperFrames from scenes/board.html). Consecutive beats of the same kind are one segment,
so the camera keeps moving across cuts within it. When a board segment follows a scene
segment, it opens on the scene's last frame taped to the board as a print.

Times: "on": "word" puts a pose change, overlay or board item on the moment the narrator says
that word (timing.json keeps each beat's word times); "at": 0..1 is a fraction of the beat.
Each segment is cached under a signature of everything that goes into it.
"""
import copy
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import footage, looks, shots, variety
from .config import CRF, FPS, ROOT, SCENES, X264_PRESET
from .episode import Episode, beat_id
from .scenes import headless_shell

REMOTION = ROOT / "remotion"
ENC = ["-c:v", "libx264", "-preset", X264_PRESET, "-crf", CRF,
       "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "15360", "-an"]
# Every segment in one colour space, converted and tagged: 3D scenes come as BT.601, boards as BT.709, and a filter that
# works in RGB (the past's grades, the rewind) gave a board back as untagged BT.601: joined, its reds and greens shifted.
COLOUR = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
REMOTION_CONCURRENCY = os.getenv("REMOTION_CONCURRENCY") or "2"


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(w).lower())


def _sig(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:14]


def _file_hash(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()[:10]


class Clock:
    """Turns "on"/"at" into seconds from the start of a segment."""

    def __init__(self, beat_start: float, beat_len: float, words: list, seg_start: float):
        self.s, self.n, self.words, self.seg = beat_start, beat_len, words or [], seg_start

    def word(self, w: str):
        target = [_norm(x) for x in str(w).split() if _norm(x)]
        if not target:
            return None
        spoken = [_norm(x) for x, _ in self.words]
        hits = [i for i in range(len(spoken)) if spoken[i:i + len(target)] == target] or \
            [i for i in range(len(spoken)) if len(target) == 1 and spoken[i].startswith(target[0])]   # ("own" is not "owner" when both are said)
        return self.s + self.words[hits[0]][1] - self.seg if hits else None

    def at(self, spec: dict, i: int = 0, n: int = 1) -> float:
        if spec.get("on") is not None:
            t = self.word(spec["on"])
            if t is not None:
                return round(t, 3)
        try:   # a share of the beat (0-1); anything else written there falls through to the spread
            return round(self.s - self.seg + min(max(float(spec["at"]), 0.0), 1.0) * self.n, 3)
        except (KeyError, TypeError, ValueError):
            pass
        # spread over the first two thirds of the beat
        return round(self.s - self.seg + min(self.n * .66, .15 + i * self.n * .6 / max(n, 1)), 3)

    @property
    def start(self):
        return round(self.s - self.seg, 3)

    @property
    def end(self):
        return round(self.s + self.n - self.seg, 3)


DIAGRAM_KINDS = ("flow", "map", "timeline", "chart", "web", "stack", "document",
                 "split", "sheet", "headlines", "fineprint", "versus", "scale", "blueprint",
                 "thread", "broadcast", "desktop", "comic")   # as shots.GRAPHIC_KINDS


def seg_kind(shot) -> str:
    """Which renderer draws a shot: "scene" (3D), "diagram" (money flows and maps) or "board"
    (everything else). Consecutive beats of one segment kind are one segment."""
    k = (shot or {}).get("kind") if isinstance(shot, dict) else None
    return "scene" if k == "scene" else "footage" if k == "footage" and (shot or {}).get("clip") \
        else "diagram" if k in DIAGRAM_KINDS else "board"


def plan_segments(ep: Episode) -> list:
    """[{kind, beats: [(bid, beat, timeline entry)], start, end}] in order."""
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    segs = []
    for ci, bi, beat in ep.beats():
        bid = beat_id(ci, bi, beat)
        sh = beat.get("shot")
        if isinstance(sh, dict) and sh.get("kind") == "footage" and not sh.get("clip"):
            beat = {**beat, "shot": footage.as_photo(sh)}   # no clip was found (or fetched): the board's photo of the same thing
        kind = seg_kind(beat.get("shot"))
        if not segs or segs[-1]["kind"] != kind:
            segs.append({"kind": kind, "beats": []})
        segs[-1]["beats"].append((bid, beat, tl[bid]))
    for i, s in enumerate(segs):
        s["after_board"] = i > 0 and segs[i - 1]["kind"] == "board"
        s["before_scene"] = i + 1 < len(segs) and segs[i + 1]["kind"] == "scene"
        s["start"] = s["beats"][0][2]["start"]
        s["end"] = round(s["beats"][-1][2]["start"] + s["beats"][-1][2]["seconds"], 3)
        s["frames"] = sum(b[2]["frames"] for b in s["beats"])
    return segs


# ---------------------------------------------------------------- scene segments (Remotion)

# The words a line can say that point at a prop on screen: the line names it, the camera goes to it.
PROP_WORDS = {
    "cash": "cash money dollars dollar paid pay paying payment bucks fee fees price profit profits revenue",
    "money_bag": "fortune billion billions million millions rich",
    "gold_bars": "gold reserves treasure",
    "laptop": "laptop computer email emails software code website online internet",
    "phone": "phone phones call called calls text texted app iphone smartphone",
    "phone_old": "phone call called calls",
    "briefcase": "deal contract offer acquisition merger lawyers",
    "newspaper": "newspaper headline headlines article press reported",
    "tv": "tv television show ad ads commercial broadcast",
    "servers": "servers server data cloud database",
    "car": "car cars drove drive driving vehicle",
    "plane": "plane jet flight flew flying",
    "cart": "shopping shoppers cart",
    "boxes": "shipments shipped boxes inventory stock warehouse",
    "crate": "shipments shipped crates cargo",
    "dvd_stack": "dvd dvds discs movies rentals",
    "coffee": "coffee",
    "burger": "burger burgers food",
    "trophy": "award awards trophy won winning",
    "sign": "sign store stores shop",
    "piggy_bank": "savings saved save",
    "easel": "plan chart presentation pitch",
}
_PROP_WORDS = {k: set(v.split()) for k, v in PROP_WORDS.items()}
CLAUSE = re.compile(r"[.,;:!?\u2014\u2013)]['\"\u201d\u2019]?$")
def _word_key(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(w).lower())


def cut_beat(shot: dict, sh: dict, words: list, seconds: float, t0: float, actors: list, before: str = None) -> list:
    """Split one beat's shot into pieces: [shot, ...] with times in segment seconds. A new angle at a
    clause or sentence break every 2-3.5 s (3.2-5 s with one person on screen), and a detail insert (1.3-1.8 s) on the word that names a
    prop in the shot. A beat the script marks "one_angle" (or the city, or the map room) stays whole
    but can still get its insert. before: the preset of the shot just before, in this set: the beat
    does not open on the same one (a jump cut)."""
    words = [w for w in words if isinstance(w, (list, tuple)) and len(w) >= 2 and not str(w[0]).startswith("<")]
    props = shot.get("props") or []
    still = sh.get("one_angle") or shot["set"] in ("city", "map_room")
    # the insert: the script's own ("detail": {"on": word, "prop": type or index}) or the first word naming a prop
    insert = None
    d = sh.get("detail")
    if isinstance(d, dict) and props and d.get("on"):
        target = [_word_key(x) for x in str(d["on"]).split() if _word_key(x)]
        at = next((float(w[1]) for i, w in enumerate(words) if target and [_word_key(x[0]) for x in words[i:i + len(target)]] == target), None)
        pi = d.get("prop", 0)
        if isinstance(pi, str):
            pi = next((i for i, p in enumerate(props) if p.get("type") == pi), 0)
        if at is not None and isinstance(pi, int) and 0 <= pi < len(props):
            insert = (at, pi)
    elif d is not False and props:
        for w in words:
            key = _word_key(w[0])
            pi = next((i for i, p in enumerate(props) if key in _PROP_WORDS.get(p.get("type"), ())), None)
            if pi is not None and 1.0 <= float(w[1]) <= seconds - 1.6:
                insert = (float(w[1]), pi)
                break
    # the cuts: the starts of words after a clause break, spaced 2-3.5 s apart. With one person on screen
    # every angle shows the same figure from the front, so the cuts come less often (3.2-5 s): cut every
    # 2-3.5 s, one episode's office looked like the same shot repeating.
    solo = len({a["id"] for a in actors}) <= 1
    lo, hi, aim, tail = (3.2, 5.0, 4.0, 2.4) if solo else (2.0, 3.6, 2.8, 1.8)
    cuts = []
    if not still and seconds > lo + tail:
        breaks = [float(words[i + 1][1]) for i in range(len(words) - 1) if CLAUSE.search(str(words[i][0]))]
        starts = [float(w[1]) for w in words]
        cur = 0.0
        while seconds - cur > lo + tail:
            ok = lambda c: cur + lo <= c <= cur + hi and seconds - c >= tail
            pick = [c for c in breaks if ok(c)] or [c for c in starts if ok(c)]
            if not pick:
                break
            c = min(pick, key=lambda c: abs(c - (cur + aim)))
            cuts.append(c)
            cur = c
    ins = None
    if insert:
        a = max(1.0, insert[0] - .08)   # (no sliver of a shot before it either)
        b = min(seconds - .6, a + 1.6)
        if b - a >= 1.1:
            ins = (a, b, insert[1])
            # no sliver of a shot around the insert
            cuts = [c for c in cuts if not (a - 1.0 < c < b + 1.0)]
            cuts += [a, b] if seconds - b >= 1.0 else [a]
            cuts = sorted(set(cuts))
    bounds = [0.0] + [c for c in cuts if 0 < c < seconds] + [seconds]
    cam = dict(shot.get("camera") or {})
    ids = [a["id"] for a in actors]
    subject = cam.get("subject") if cam.get("subject") in ids else (ids[0] if ids else None)
    other = cam.get("other") if cam.get("other") in ids else next((i for i in ids if i != subject), None)
    if len(ids) >= 2:
        plan = ["two_shot", "over_shoulder", "close", "over_shoulder", "medium", "wide"]
    elif ids:
        plan = ["medium", "wide", "close", "low"]   # (a wide second: medium, close and low all look alike)
    else:
        plan = ["wide", "high"] if shot["set"] not in ("city", "map_room") else ["wide"]
    # nobody is filmed over the shoulder of someone walking (or as they walk themselves): the shoulder leaves the shot
    # (a walk takes up to about 5 s, and starts sooner than told if it would run past the beat)
    walks = max((a["walk"]["start"] for a in actors if a.get("walk") and a["id"] in (subject, other)), default=None)
    off = lambda at: walks is not None and t0 + at < walks + 5
    if cam.get("preset") == "over_shoulder" and off(0):
        cam["preset"] = "two_shot"
    moves = ["push", "orbit", "pan_left", "still", "pull", "pan_right"]
    out, prev, k, flip = [], None, 0, False
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        # beat: the whole beat the piece is cut from. What happens in it (a walk, keyframed lights) runs over the
        # beat, not over each piece: a walker set off again from the start at every cut
        piece = {**shot, "start": round(t0 + a, 3), "end": round(t0 + b, 3), "beat": [round(t0, 3), round(t0 + seconds, 3)]}
        if i > 0:
            piece["whip_in"] = False
        if ins and abs(a - ins[0]) < 1e-6:
            piece["camera"] = {"preset": "detail", "prop": ins[2], "move": "push"}
        elif i == 0 and (cam.get("preset", "wide") != before or still or len(plan) < 2):
            piece["camera"] = cam
            prev = cam.get("preset", "wide")
        elif still:
            piece["camera"] = cam   # the same angle either side of the insert
        else:
            prev = prev or before
            for _ in range(2 * len(plan)):
                p = plan[k % len(plan)]
                k += 1
                if p != prev and not (p == "over_shoulder" and off(a)):
                    break
            prev = p
            # the shots on one person go back and forth between the two
            s1, s2 = (other, subject) if flip and other else (subject, other)
            if p in ("over_shoulder", "close"):
                flip = not flip
            c = {"preset": p, "move": moves[(i + k) % len(moves)] if p not in ("close", "over_shoulder") else ("push" if i % 2 else "still")}
            if s1:
                c["subject"] = s1
            if s2 and p in ("two_shot", "over_shoulder"):
                c["other"] = s2
            piece["camera"] = c
        out.append(piece)
    return out


def _clean_props(props: list) -> list:
    """The props as the renderer draws them: numbers as numbers, a label as text (a scale or a place written as text
    put the prop nowhere, and a year on a sign stopped the render)."""
    out = []
    for p in props or []:
        q = dict(p)
        for k in ("dx", "dz", "y", "rot", "scale"):
            if k in q:
                try:
                    q[k] = float(q[k])
                    if not math.isfinite(q[k]) or (k == "scale" and q[k] <= 0):
                        raise ValueError
                except (TypeError, ValueError):
                    q.pop(k)
        if q.get("label") is not None:
            q["label"] = str(q["label"])
        else:
            q.pop("label", None)
        if q.get("color") is not None and not looks._HEX.fullmatch(str(q["color"]).strip()):
            q.pop("color")
        out.append({k: v for k, v in q.items() if v is not None})
    return out


def _continues(shots: list, shot: dict) -> bool:
    """Whether a beat marked "continue" can run on in the shot before it: the same place, filmed on the people (an
    insert on a prop would stay on the prop for the whole beat), everyone in it already there (someone new would
    be standing in the first beat too, perhaps on another's mark), and nobody walking twice (one walk to a shot:
    the first would be lost). Otherwise it is cut like any other beat."""
    if not shots or shots[-1]["set"] != shot["set"] or (shots[-1]["camera"] or {}).get("preset") == "detail":
        return False
    there = {a["id"]: a for a in shots[-1]["actors"]}
    return all(a["id"] in there and not (a.get("walk") and there[a["id"]].get("walk")) for a in shot["actors"])


def scene_props(ep: Episode, seg: dict) -> dict:
    script, timing = ep.load("script.json"), ep.load("audio/timing.json")
    cast = {k: v.get("look", v) for k, v in (script.get("cast") or {}).items()}
    look = looks.look_for(ep.slug, script)
    shots, paper = [], []
    beats = seg["beats"]
    for k, (bid, beat, t) in enumerate(beats):
        sh = copy.deepcopy(beat.get("shot") or {})   # never change the script itself
        clk = Clock(t["start"], t["seconds"], timing.get(bid, {}).get("words"), seg["start"])
        actors = []
        for a in sh.get("cast", []):
            if not isinstance(a, dict) or not a.get("id"):
                continue   # a malformed cast entry from the script: skip it rather than stop the render
            if not isinstance(a.get("walk"), (dict, type(None))):
                a = {k: v for k, v in a.items() if k != "walk"}
            poses = [[clk.start, a.get("pose", "stand")]]
            holds = a.get("holds")
            for j, ch in enumerate(x for x in a.get("then", []) if isinstance(x, dict)):
                poses.append([clk.at(ch, j + 1, len(a.get("then", [])) + 1), ch.get("pose", "stand")])
            spec = {"id": a["id"], "mark": a.get("mark", "center"), "poses": sorted(poses)}
            if a.get("face") is not None:
                spec["face"] = a["face"]
            if a.get("walk"):
                w0 = clk.at(a["walk"]) if (a["walk"].get("on") or a["walk"].get("at") is not None) else clk.start
                spec["walk"] = {"to": a["walk"].get("to", "center"), "start": w0, "end": min(clk.end, w0 + a["walk"].get("seconds", 2.2))}
            if holds:
                spec["holds"] = holds
            if a.get("laugh"):
                spec["laugh"] = [clk.at(a["laugh"]) if isinstance(a["laugh"], dict) else clk.start, clk.end]
            actors.append(spec)
        shot = {"start": clk.start, "end": clk.end, "set": sh.get("set", "office"),
                "opts": looks.dress(sh.get("opts", {}), sh.get("set", "office"), ep.slug, look),
                # the city is an aerial view of towers with nobody in it: anyone cast there would stand inside a tower
                # (and so it is filmed from above: a medium or close shot there would look into a tower)
                "camera": (dict(sh.get("camera") or {}, preset="wide") if sh.get("set") == "city" and (sh.get("camera") or {}).get("preset") not in (None, "wide", "high") else sh.get("camera", {})),
                "actors": [] if sh.get("set") == "city" else actors, "props": _clean_props(sh.get("props")),
                "whip_in": (beat.get("edit") or {}).get("transition") == "whip" and k > 0}
        # one continuous shot across beats: "continue": true extends the previous shot
        on = bool(sh.get("continue")) and _continues(shots, shot)
        # Cut the beat up: a new angle every clause or sentence (2-3.5 s), and an insert on a prop when
        # the line names it.
        pieces = [] if on else cut_beat(
            shot, sh, timing.get(bid, {}).get("words") or [], t["seconds"], clk.start, actors,
            (shots[-1]["camera"] or {}).get("preset", "wide") if shots and shots[-1]["set"] == shot["set"] else None)
        second = pieces[1:] if pieces else []
        if pieces:
            shot = pieces[0]
        if on:
            for s in shots:   # (the pieces of the beat it extends: what happens in it runs on to the new end)
                if s["beat"] == shots[-1]["beat"] and s is not shots[-1]:
                    s["beat"] = [s["beat"][0], shot["end"]]
            shots[-1]["end"] = shot["end"]
            shots[-1]["beat"] = [shots[-1]["beat"][0], shot["end"]]
            for a in shot["actors"]:
                prev = next(x for x in shots[-1]["actors"] if x["id"] == a["id"])
                # they go on as they were, unless this beat has them do something else ("stand" is also what a
                # pose nobody wrote becomes)
                told = [p for i, p in enumerate(a["poses"]) if i or p[1] not in ("stand", prev["poses"][-1][1])]
                prev["poses"] = sorted(prev["poses"] + told)
                for key in ("walk", "laugh", "face"):
                    if key in a:
                        prev[key] = a[key]
        else:
            shots.append(shot)
        shots.extend(second)
        for j, p in enumerate(sh.get("paper", [])):
            q = {key: v for key, v in p.items() if key not in ("on", "at", "until")}
            for key in ("text", "sub", "by", "kicker", "prefix", "suffix"):   # (a year alone is a number)
                if key in q:
                    q[key] = "" if q[key] is None else str(q[key])
            q["at"] = clk.at(p, j, len(sh.get("paper", [])))
            until = p.get("until", "beat")
            if until == "segment":
                q["until"] = round(seg["end"] - seg["start"], 3)
            elif isinstance(until, int) or (isinstance(until, str) and until.isdigit()):
                last = beats[min(len(beats) - 1, k + int(until))][2]
                q["until"] = round(last["start"] + last["seconds"] - seg["start"] - .1, 3)
            elif until == "next":
                last = beats[min(len(beats) - 1, k + 1)][2]
                q["until"] = round(last["start"] + last["seconds"] - seg["start"] - .1, 3)
            else:
                q["until"] = round(clk.end - .1, 3)
            if q.get("type") in ("tag", "counter"):   # a number that counts: done, and held a moment, before it goes
                q["at"] = round(max(clk.start, min(q["at"], q["until"] - 2.8)), 3)
            if "items" in q:   # (anything but a list there stopped the render)
                q["items"] = q["items"] if isinstance(q["items"], list) else []
            rows = [r for r in q.get("items", []) if isinstance(r, dict)]   # (a plain string item shows with the paper)
            for j, it in enumerate(rows):
                at = clk.at(it) if (it.get("on") or it.get("at") is not None) else q["at"] + .4 + j * .9
                it.pop("on", None)
                it["text"] = str(it.get("text") or "")
                it["at"] = _row_at(at, j, len(rows), rows[j - 1]["at"] if j else q["at"] + .3, min(clk.end, q["until"]))
            paper.append(q)
    return {"cast": cast, "shots": shots, "paper": paper, "duration": round(seg["frames"] / FPS, 4),
            "enter": bool(seg.get("after_board")), "exit": False,
            "look": {k: look[k] for k in ("grade", "tint", "tintK", "vignette") if look.get(k)},
            "shadows": os.getenv("SHADOWS", "1") != "0",   # SHADOWS=0: ~15% faster 3D, flatter look
            "dof": os.getenv("DOF", "1") != "0"}   # DOF=0: no shallow focus on the close shots (faster)


_bundle = None


def remotion_bundle(build: Path) -> Path:
    """Bundle the Remotion project once per run (rendering from a bundle skips re-bundling)."""
    global _bundle
    if _bundle and _bundle.exists():
        return _bundle
    out = build / "remotion-bundle"
    if not (REMOTION / "node_modules").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=REMOTION, check=True)
    bundle = lambda: subprocess.run(["npx", "remotion", "bundle", "src/index.ts", "--out-dir", str(out), "--log=error"], cwd=REMOTION, check=True)
    bundle()
    plan = REMOTION / "src" / "lowpoly" / "floorplan.json"
    if not plan.exists() or json.loads(plan.read_text()).get("hash") != floorplan_hash():
        # the sets changed since their floor plans were taken (walks go round the furniture by them): take
        # them again from this bundle, then bundle again with the new ones
        env = dict(os.environ, REMOTION_BROWSER=headless_shell() or "")
        subprocess.run(["node", "floorplan.mjs", str(out), ",".join(shots.catalogue()["sets"])], cwd=REMOTION, check=True, env=env)
        bundle()
    _bundle = out
    return out


def floorplan_hash() -> str:
    """The hash floorplan.mjs keeps with the floor plans: of every source file the sets are made from."""
    h = hashlib.sha256()
    for f in sorted((REMOTION / "src" / "lowpoly").glob("*.ts*")):
        if f.suffix in (".ts", ".tsx"):
            h.update((f.name + "\n" + f.read_text(encoding="utf-8") + "\n").encode())
    return h.hexdigest()


def render_scene(ep: Episode, seg: dict, out: Path) -> Path:
    props = scene_props(ep, seg)
    pj = out.with_suffix(".props.json")
    pj.write_text(json.dumps(props))
    raw = out.with_suffix(".raw.mp4")
    cmd = ["npx", "remotion", "render", str(remotion_bundle(ep.dir / "build")), "Segment", str(raw), f"--props={pj}",
           "--gl=swangle", f"--concurrency={REMOTION_CONCURRENCY}", "--log=error"]
    if headless_shell():
        cmd.append(f"--browser-executable={headless_shell()}")
    subprocess.run(cmd, cwd=REMOTION, check=True)
    return raw


def thumbnail_props(ep: Episode, shot: dict) -> dict:
    """A thumbnail idea's scene ("shot": set, camera, cast with poses, props) as Segment props:
    one still shot, everyone already in their pose."""
    script = ep.load("script.json")
    # checked like any beat's scene (a real set, poses and props, cast entries that are objects)
    titles = {"episode": script.get("title", ""), "chapters": [c.get("title", "") for c in script.get("chapters", [])]}
    asked = bool(isinstance(shot, dict) and shot.get("cast"))
    shot, _ = shots.fix_shot(dict(shot if isinstance(shot, dict) else {}, kind="scene"), script.get("cast") or {}, titles, 0)
    if asked and not shot.get("cast") and shot.get("set") != "city":   # (an empty room is not the idea: a photo is used instead)
        raise ValueError("nobody in this thumbnail scene is in the episode's cast")
    cast = {k: v.get("look", v) for k, v in (script.get("cast") or {}).items() if isinstance(v, dict)}
    look = looks.look_for(ep.slug, script)
    actors = []
    for a in shot.get("cast", []):
        if a.get("id") not in cast:
            continue
        spec = {"id": a["id"], "mark": a.get("mark", "center"), "poses": [[0, a.get("pose", "stand")]]}
        for k in ("holds", "face"):
            if a.get(k) is not None:
                spec[k] = a[k]
        actors.append(spec)
    cam = dict(shot.get("camera") or {})
    cam["move"] = "still"
    if cam.get("subject") not in cast:
        cam["subject"] = actors[0]["id"] if actors else None
    set_name = shot.get("set", "office")
    return {"cast": cast, "duration": 2.0, "paper": [], "enter": False, "exit": False,
            "shots": [{"start": 0, "end": 2.0, "set": set_name, "opts": looks.dress(shot.get("opts", {}), set_name, ep.slug, look),
                       "camera": cam, "actors": actors, "props": _clean_props(shot.get("props"))}],
            "look": {k: look[k] for k in ("grade", "tint", "tintK", "vignette") if look.get(k)}, "shadows": True}


def render_still(ep: Episode, shot: dict, out: Path) -> Path:
    """One frame (1.5 seconds in, when the poses have settled) of a thumbnail scene, 1920x1080 PNG."""
    pj = out.with_suffix(".props.json")
    pj.write_text(json.dumps(thumbnail_props(ep, shot)))
    cmd = ["npx", "remotion", "still", str(remotion_bundle(ep.dir / "build")), "Segment", str(out), f"--props={pj}",
           "--frame=45", "--gl=swangle", "--log=error"]
    if headless_shell():
        cmd.append(f"--browser-executable={headless_shell()}")
    subprocess.run(cmd, cwd=REMOTION, check=True, timeout=600)
    return out


# ---------------------------------------------------------------- board segments (HyperFrames)

# How a board takes over from a 3D scene. The board can tape the scene's last frame up as a print
# ("left", "pull", "drop" in board.html), but the pull-back from it read as a blurry double zoom-out
# (episode 7): a board now always opens with a clean cut ("none").
def print_style(seg: dict) -> str:
    return "none"


# What a board beat's picture is about, for the icon on a panel: the first set whose words show up most in the line.
PANEL_ICONS = {
    "card": ("card", "cards", "gift", "balance", "loyalty", "reload", "stars", "app", "wallet"),
    "cash": ("cash", "money", "dollar", "dollars", "income", "revenue", "sales", "profit", "price", "paid", "pay", "cost", "billion", "million"),
    "store": ("store", "stores", "shop", "coffee", "cafe", "restaurant", "customers", "customer"),
    "bank": ("bank", "deposit", "interest", "loan", "savings", "account", "regulator"),
    "chart": ("percent", "growth", "rate", "year", "years", "quarter", "number", "numbers", "history", "trend"),
    "government": ("law", "laws", "court", "state", "regulation", "compliance", "government", "tax", "rules"),
    "building": ("company", "headquarters", "office", "corporate", "brand", "firm"),
    "person": ("people", "person", "founder", "ceo", "worker", "workers", "employees", "family", "cfo", "chairman", "president", "chief", "executive"),
    "investor": ("investor", "investors", "shareholders", "stock", "shares", "wall"),
    "globe": ("world", "global", "countries", "country", "international", "china"),
    "box": ("product", "products", "package", "inventory", "supply", "goods"),
    "truck": ("delivery", "shipping", "truck", "trucks", "logistics"),
    "phone": ("phone", "mobile", "online", "digital", "email"),
    "ticket": ("ticket", "coupon", "voucher", "pass", "reward", "rewards"),
    "oil": ("oil", "crude", "fuel", "gasoline", "barrel", "barrels", "refinery"),
    "ship": ("ship", "ships", "cruise", "cruises", "sailing", "sailed", "fleet"),
    "plane": ("airline", "airlines", "plane", "planes", "jet", "jets", "flight", "flights"),
    "factory": ("factory", "factories", "warehouse", "distribution"),
}
# words of a fall: the chart icon's line climbs, so a card about a drop gets the falling one
FALLS = re.compile(r"\b(?:plung|fell\b|falls?\b|falling|drop|crash|collaps|sank|sink|slump|tumbl|declin|shrink|shrank)", re.I)
SPARSE_TYPES = {"note", "strike", "stamp", "sticky"}


ROLES = {"ceo", "cfo", "coo", "founder", "chairman", "chairwoman", "president", "chief", "executive", "officer"}


def _no_photo_note(it: dict, say: str = "") -> str:
    """What stands in for a photo that wasn't found: its caption, with the name when that is only a job ("CFO"), or a job
    without its holder ("Acme CEO, 2015") whom the line (say) names."""
    cap = str(it.get("caption") or it.get("fallback") or it.get("query") or "")
    q = str(it.get("query") or "")
    said = set(re.findall(r"[a-z]+", cap.lower()))
    if said & ROLES and re.fullmatch(r"[A-Z][\w.'-]*( [A-Z][\w.'-]*){1,3}", q):
        name = re.findall(r"[a-z]+", q.lower())
        if said <= ROLES or (not said & set(name) and name[-1] in re.findall(r"[a-z]+", say.lower())):
            return f"{q}, {cap}"
    return cap


def _panel_icon(text: str) -> str:
    text = re.sub(r"\b(?:[A-Z][a-z]+ Dollar|Dollar [A-Z][a-z]+)\b", " ", text)   # (a company's name, not money)
    words = re.findall(r"[a-z]+", text.lower())
    hits = {k: sum(w in ws for w in words) for k, ws in PANEL_ICONS.items()}
    best = max(hits, key=lambda k: (hits[k], -list(PANEL_ICONS).index(k)))
    best = best if hits[best] else "chart"
    return "chart_down" if best == "chart" and FALLS.search(text) else best


_COMMON = set("about after also been before does from have into more most only over that their them then there they this what when which with would your".split())


def _sentence_with(say: str, text: str) -> str:
    """The sentence of the narration that holds the note's words, else the one that shares most of them (else its
    first: a lead-in like "Now for the odd part." said nothing under a card about something else), at most about 16 words."""
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", say.strip()) if x.strip()]
    key = " ".join(re.findall(r"[a-z0-9']+", text.lower()))
    stems = lambda s: {w[:5] for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 3 and w not in _COMMON}
    pick = next((x for x in sentences if key and key in " ".join(re.findall(r"[a-z0-9']+", x.lower()))),
                max(sentences, key=lambda x: len(stems(x) & stems(text)), default=""))
    words = pick.split()
    # (a line a few words over is shown whole: cut, it lost only its last word)
    return pick if len(words) <= 20 else " ".join(words[:16]).rstrip(",;:") + "…"


def _enrich_sparse(items: list, say: str, at: float) -> list:
    """A board beat with nothing but handwritten notes (a photo that couldn't be found, or a line the writer
    only noted) was a bare board with a word or two on it. It gets a card: a drawn icon, the note's words big,
    and the narration's sentence under them. The note itself becomes the card's headline; any further notes
    stay beside it. A strike aimed at the note crosses out the headline (dropped, the card stated in capitals
    the very claim the line says is wrong)."""
    notes = [i for i, it in enumerate(items) if it.get("type") == "note" and str(it.get("text") or "").strip()]
    if not items or not notes or any(it.get("type") not in SPARSE_TYPES for it in items):
        return items
    first = items[notes[0]]
    title = str(first["text"]).strip().rstrip(".")
    from .device import figures
    sub = _sentence_with(figures(say), title)   # (the voice's "twenty twenty one" was written out on the card)
    if " ".join(sub.lower().split()).rstrip("….") == " ".join(title.lower().split()):
        sub = ""   # the note already is the whole line
    panel = {"type": "panel", "title": title, "sub": sub, "icon": _panel_icon(f"{title} {title} {title} {say}"), "at": round(min(first["at"], at + .25), 3)}
    out = list(items)
    out[notes[0]] = panel
    return out


LAST_LOOK = .9     # seconds a board item is up at least before its beat ends (an item on the line's last word was
                   # there for a blink, its number still counting)


def _marks_after(items: list, start: float, end: float) -> None:
    """Every item early enough to be seen before the beat ends, and a stamp or strike never before the thing it
    marks ("not quite" was written, crossing out nothing, before the claim it answers)."""
    for k, it in enumerate(items):
        it["at"] = round(max(start, min(it["at"], end - LAST_LOOK)), 3)
        if it.get("type") in ("stamp", "strike") and k:
            t = it.get("target") if isinstance(it.get("target"), int) and 0 <= it["target"] < k else k - 1
            mark = items[t]
            if it["at"] < mark["at"] + .4:
                it["at"] = round(max(mark["at"], min(mark["at"] + .4, end - .5)), 3)


def _credit_line(credit: str, n: int = 90) -> str:
    """A credit short enough to sit on the photo: the title gives way, never the creator or the licence (a cut at
    n characters turned "CC BY-SA 4.0" into "CC BY", or lost it)."""
    title, q, rest = credit.rpartition('"')
    if len(credit) <= n or not q:
        return credit
    return title[:max(12, n - len(rest) - 2)].rstrip() + "…" + q + rest


NOTE_LIKE = ("note", "sticky", "stamp", "strike")   # (a quote is a card of its own: something to look at)
FIRST_WAIT = 1.5   # the first thing on a board or graphic beat is up by this many seconds into it
MAX_WAIT = 2.5     # and the next never waits longer than this after the one before


def _no_long_waits(pieces: list, key: str, start: float) -> None:
    """A piece timed to a word late in the line left the screen empty, or one small note on a bare board,
    for seconds (one episode: a graphic's title alone over the felt for 3 s; "2024 race: ticket
    sales lag" alone for 7 s before its number came). Pieces come earlier where they would wait longer than
    that, in the order they were going to come; one that is already early enough keeps its word."""
    prev = None
    for p in sorted((p for p in pieces if isinstance(p.get(key), (int, float))), key=lambda p: p[key]):
        cap = start + FIRST_WAIT if prev is None else prev + MAX_WAIT
        if p[key] > cap:
            p[key] = round(cap, 3)
        prev = p[key]


def _drop_missing_photos(items: list) -> list:
    """Items without the notes that stand in for photos that weren't found. A stamp or strike right
    after one (it would mark it) goes too; a strike's numeric target is renumbered."""
    gone, keep = set(), []
    for k, it in enumerate(items):
        if it.get("_no_photo"):
            gone.add(k)
        elif it.get("type") in ("stamp", "strike") and k - 1 in gone and it.get("target") is None:
            gone.add(k)
    for k, it in enumerate(items):
        if k in gone:
            continue
        t = it.get("target")
        if isinstance(t, int):
            if t in gone:
                continue
            it = {**it, "target": t - sum(1 for g in gone if g < t)}
        keep.append(it)
    return keep


def _hidden(ep: Episode) -> set:
    from . import cinema
    return cinema.hidden_beats(ep)


def board_data(ep: Episode, seg: dict, print_png: Path | None) -> tuple:
    timing = ep.load("audio/timing.json")
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    script = ep.load("script.json")
    titles = {"episode": script.get("title", ""), "chapters": [c.get("title", "") for c in script.get("chapters", [])]}
    files = {}
    beats = []
    last_flash = -1e9
    hidden = _hidden(ep)
    for bid, beat, t in seg["beats"]:
        clk = Clock(t["start"], t["seconds"], timing.get(bid, {}).get("words"), seg["start"])
        if bid in hidden:   # under a 3D shot: an empty stretch of board, so nothing of it shows around the shot
            beats.append({"start": clk.start, "end": clk.end, "items": [], "whip": False})
            continue
        items = []
        raw = copy.deepcopy((beat.get("shot") or {}).get("items", []))
        for i, it in enumerate(raw):
            if not isinstance(it, dict):
                continue   # malformed item from the script
            q = {k: v for k, v in it.items() if k not in ("on", "at")}
            q["at"] = clk.at(it, i, len(raw))
            _fill(q, titles, t.get("chapter"))
            if q.get("type") == "number" and _is_year(q, it.get("value"), str(beat.get("say") or "")):
                q["year"] = True
            if q.get("type") == "photo":
                m = media.get(f"{bid}:{i}")
                if not m:   # no photo found: the caption (or the query) becomes a handwritten note
                    q = {"type": "note", "text": _no_photo_note(it, str(beat.get("say") or "")), "at": q["at"],
                         "_no_photo": True}
                else:
                    name = f"photos/{Path(m['file']).name}"   # (its own name: another photo here is another segment to render)
                    files[name] = ep.dir / m["file"]
                    q["src"] = "assets/" + name
                    if m.get("focus"):
                        q["focus"] = m["focus"]
                    if m.get("needs_credit"):
                        q["credit"] = _credit_line(m["credit"])
                    # the first photo of a beat, now and then, flashes in like a camera flash (seen and heard)
                    if not any(x.get("type") == "photo" for x in items) and q["at"] - last_flash >= FLASH_EVERY:
                        q["flash"], last_flash = True, q["at"]
            for key in ("events",):
                if key in q:
                    q[key] = [list(e) for e in shots._list(q[key]) if isinstance(e, (list, tuple))]
            if q.get("type") == "dots" and it.get("close_on"):
                ca = clk.word(it["close_on"])
                if ca is not None:
                    q["close_at"] = round(ca, 3)
            if q.get("type") == "list":
                q["items"] = shots._list(q.get("items"))
                rows = [r for r in q["items"] if isinstance(r, dict)]
                for j, row in enumerate(rows):
                    at = clk.at(row) if (row.get("on") or row.get("at") is not None) else q["at"] + .5 + j * .8
                    row.pop("on", None)
                    row["at"] = _row_at(at, j, len(rows), rows[j - 1]["at"] if j else q["at"] + .3, clk.end)
            if it.get("on") is None and it.get("at") is None and q.get("type") != "list":   # (a list's rows are timed from it)
                q["_free"] = True
            items.append(q)
        # beside something else to look at, a missing photo's caption is a label pointing at nothing
        # (the visual check's most common board fault): it goes, with a stamp or strike aimed at it
        if any(x.get("type") not in NOTE_LIKE for x in items):
            up = min(x["at"] for x in items)
            items = _drop_missing_photos(items)
            if items and items[0].pop("_free", False):   # what is first now comes when the photo would have: the board stood bare
                items[0]["at"] = min(items[0]["at"], up)
        for x in items:
            x.pop("_no_photo", None)
            x.pop("_free", None)
        _no_long_waits(items, "at", clk.start)
        _marks_after(items, clk.start, clk.end)
        items = _enrich_sparse(items, str(beat.get("say") or ""), clk.start)
        beats.append({"start": clk.start, "end": clk.end, "items": items,
                      "whip": (beat.get("edit") or {}).get("transition") == "whip"})
    look = looks.look_for(ep.slug, ep.load("script.json"))
    data = {"duration": round(seg["frames"] / FPS, 4), "beats": beats, "exit_whip": bool(seg.get("before_scene")),
            "print_style": print_style(seg),
            # the whole board at the end, as a recap: only when asked for ("recap": true) and on the outro (an
            # automatic pull-back after every long run read as one zoom-out too many)
            "recap": any((b.get("shot") or {}).get("recap") for _, b, _ in seg["beats"]),
            "surface": look["board"], "surface_ink": looks.SURFACE_INK[look["board"]],
            "grade": look.get("grade", ""), "vignette": look.get("vignette", ""), **looks.style(look)}
    if print_png:
        data["print"] = "assets/print.png"
        files["print.png"] = print_png
    return data, files


ROW_WRITE = 1.7   # seconds a list row takes to be written and ticked, and seen done
ROW_GAP = .45


def _row_at(at: float, j: int, n: int, prev: float, end: float) -> float:
    """When row j of n in a written list starts: on its word, but never before the row above and
    always early enough that it, and the rows after it, are written and ticked before the picture
    moves on (episode 7's list was still being written as the camera left)."""
    latest = end - ROW_WRITE - (n - 1 - j) * ROW_GAP
    return round(max(min(at, latest), prev + ROW_GAP if j else prev), 3)


def _is_year(q: dict, written, say: str) -> bool:
    """A number card's figure is a year (2008, not "2,008"): a bare whole number from 1800 to 2099 that was
    written as text without a comma, or that the line says as a year."""
    v = q.get("value")
    if not isinstance(v, int) or not 1800 <= v <= 2099 or str(q.get("prefix") or "").strip() or str(q.get("suffix") or "").strip():
        return False
    from .shots import _spoken_years
    return written == str(v) or str(v) in _spoken_years(say)


def _fill(q: dict, titles: dict, chapter) -> None:
    """Board items the way the board expects them, whatever shape the script wrote: a number given
    as text ("$225,000", "6.1B") split into prefix, value and suffix (the board would show NaN);
    a chapter card or title card without its title given the script's."""
    if q.get("type") == "number" and not isinstance(q.get("value"), (int, float)):
        from .shots import _signed
        m = re.match(r"\s*([^\d\-.]*)\s*((?<![A-Za-z])-?[\d,]*\.?\d+)\s*(.*)", _signed(q.get("value")))   # (F-150 is a name, not minus 150)
        if m:
            digits = m.group(2).replace(",", "")
            q["value"] = float(digits) if "." in digits else int(digits)
            pre, suf = m.group(1).strip(), m.group(3).strip()
            q.setdefault("prefix", pre + " " if len(pre) > 1 and pre[-1].isalpha() else pre)   # "about 40", "$40"
            q.setdefault("suffix", " " + suf if len(suf) > 1 and suf[0].isalpha() else suf)    # "1.25 billion", "6.1B"
            if "." in digits:
                q.setdefault("decimals", len(digits.split(".")[1]))
        else:   # no number in it at all: show it as a handwritten note instead
            q.update(type="note", text=str(q.get("value") or q.get("label") or ""))
    if q.get("type") == "chapter":
        if not q.get("title") and isinstance(chapter, int) and chapter < len(titles["chapters"]):
            q["title"] = titles["chapters"][chapter]
        q.setdefault("number", chapter)
    if q.get("type") == "title" and not q.get("title"):
        q["title"] = titles["episode"]


def styled(html: str, data: dict) -> str:
    """The page with the look's fonts: the pages name their headline font "Anton" and their handwriting
    "Caveat" (as roles, used in dozens of places); this points those names at the look's own font files."""
    head, hand = data.get("head_font"), data.get("hand_font")
    if head and (SCENES / "assets" / "fonts" / head).exists():
        html = html.replace('url("assets/fonts/Anton-Regular.ttf")', f'url("assets/fonts/{head}")')
    if hand and (SCENES / "assets" / "fonts" / hand).exists():
        html = html.replace('url("assets/fonts/Caveat-Bold.woff2")', f'url("assets/fonts/{hand}")')
    return html


def copy_paper(data: dict, proj: Path) -> None:
    """The look's card paper (cream, white or newsprint), as the assets/paper.jpg the pages use."""
    src = SCENES / "assets" / f"{data.get('paper') or 'paper'}.jpg"
    shutil.copy(src if src.exists() else SCENES / "assets" / "paper.jpg", proj / "assets" / "paper.jpg")


def render_board(ep: Episode, seg: dict, out: Path, print_png: Path | None) -> Path:
    data, files = board_data(ep, seg, print_png)
    proj = out.with_suffix("")
    shutil.rmtree(proj, ignore_errors=True)
    (proj / "assets" / "photos").mkdir(parents=True)
    shutil.copy(SCENES / "assets" / f"{data['surface']}.jpg", proj / "assets" / f"{data['surface']}.jpg")
    copy_paper(data, proj)
    shutil.copytree(SCENES / "assets" / "fonts", proj / "assets" / "fonts")
    shutil.copy(ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js", proj / "assets" / "gsap.min.js")
    for name, src in files.items():
        shutil.copy(src, proj / "assets" / name)
    html = (SCENES / "board.html").read_text().replace("__DURATION__", f"{data['duration']:.3f}") \
        .replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    html = styled(html, data)
    (proj / "index.html").write_text(html)
    raw = out.with_suffix(".raw.mp4")
    env = {**os.environ, "HYPERFRAMES_SKIP_SKILLS": "1", "PRODUCER_RENDER_READY_TIMEOUT_MS": "240000"}
    if headless_shell():
        env["PRODUCER_HEADLESS_SHELL_PATH"] = headless_shell()
    hf = ROOT / "node_modules" / ".bin" / "hyperframes"
    subprocess.run([str(hf), "render", "-q", "standard", "-f", str(FPS), "-w", "3", "--player-ready-timeout", "240000", "-o", str(raw)],
                   cwd=proj, env=env, check=True)
    return raw


# ---------------------------------------------------------------- diagram segments (money flows, maps)

# Diagram colours per look: a dark background (or paper, for the light looks), money in the
# channel's yellow
# The printed map's colours (a paper atlas on the episode's board, whatever the look)
DIAGRAM_COLORS = {"bg": "#f3ead6", "panel": "#fbf6ea", "ink": "#1d1b19", "muted": "#6b6457", "accent": "#f2c230",
                  "line": "#cdbf9f", "land": "#efe3c8", "border": "#9c8a68", "ocean": "#a9c3c9", "grid": "#7f9aa1"}
WORLD = ROOT / "node_modules" / "world-atlas" / "countries-50m.json"


def _ordered(shot: dict) -> list:
    """A diagram's pieces in the order they come on when the script doesn't time them: a flow's
    links each after the two things they join; a map's countries, then places, then routes."""
    out = []
    if shot.get("kind") == "flow":
        nodes = {n["id"]: n for n in shot.get("nodes") or []}
        for link in shot.get("links") or []:
            for end in (link.get("from"), link.get("to")):
                if end in nodes and not any(x is nodes[end] for x in out):
                    out.append(nodes[end])
            out.append(link)
        out += [n for n in nodes.values() if not any(x is n for x in out)]
    elif shot.get("kind") == "map":
        out = list(shot.get("countries") or []) + list(shot.get("places") or []) + list(shot.get("routes") or [])
    elif shot.get("kind") == "web":   # each string after the two people it joins
        nodes = {n["id"]: n for n in shot.get("nodes") or []}
        for link in shot.get("links") or []:
            for end in (link.get("from"), link.get("to")):
                if end in nodes and not any(x is nodes[end] for x in out):
                    out.append(nodes[end])
            out.append(link)
        out += [n for n in nodes.values() if not any(x is n for x in out)]
    elif shot.get("kind") == "chart":
        out = list(shot.get("points") or []) + list(shot.get("notes") or [])
    elif shot.get("kind") == "split":   # the receipt prints, its total, then where the money goes
        out = list(shot.get("items") or []) + ([shot["total"]] if isinstance(shot.get("total"), dict) else []) \
            + list((shot.get("split") or {}).get("parts") or [])
    elif shot.get("kind") == "versus":
        out = list(shot.get("points") or []) + ([shot["verdict"]] if isinstance(shot.get("verdict"), dict) else [])
    elif shot.get("kind") == "blueprint":
        out = list(shot.get("zones") or []) + list(shot.get("arrows") or []) + list(shot.get("notes") or [])
    elif shot.get("kind") == "fineprint":   # only the clause is timed: the page is there from the start
        out = [ln for ln in shot.get("lines") or [] if ln.get("clause")]
    else:
        out = list(shot.get({"timeline": "events", "stack": "stacks", "document": "lines", "sheet": "rows", "headlines": "items",
                             "scale": "amounts", "thread": "messages", "broadcast": "lines", "desktop": "windows",
                             "comic": "panels"}.get(shot.get("kind"), "")) or [])
    return out


def label_key(label) -> str:
    """A card's label as compared between beats: case, punctuation, "&" and the little words don't count."""
    words = re.sub(r"[^a-z0-9 ]+", " ", str(label or "").lower().replace("&", " and ")).split()
    return " ".join(w for w in words if w not in ("and", "the", "a", "of"))


def same_label(a, b) -> bool:
    """The same card written two ways ("Smith and Jones" then "Smith, Jones"): not a new card."""
    ka, kb = label_key(a), label_key(b)
    return bool(ka) and (ka == kb or (min(len(ka), len(kb)) >= 6 and difflib.SequenceMatcher(None, ka, kb).ratio() >= 0.88))


def same_ids(shot: dict, before: list):
    """A card, once on the board, never changes: a card under an id already there keeps the label it was placed
    with, whatever this beat calls it ("Lower fuel bill" became "Acme's fuel bill" under the same id, and the card
    swapped in place); and a card written another way under a new id ("vb" then "value_barn"; "Smith and Jones"
    then "Smith, Jones") is the card already there. A new figure still goes on it (its value). Otherwise the card
    fades out and back in, or the flow is drawn again from scratch over itself. Links follow. Changes shot in place."""
    olds = [n for n in before if str(n.get("label", "")).strip()]
    taken = {n.get("id") for n in shot.get("nodes") or []}
    rename = {}
    for n in shot.get("nodes") or []:
        mine = next((o for o in olds if o["id"] == n.get("id")), None)
        if mine:
            n["label"] = mine["label"]
            continue
        match = next((o for o in olds if label_key(o["label"]) == label_key(n.get("label"))), None) \
            or next((o for o in olds if same_label(o["label"], n.get("label"))), None)
        if match and match["id"] != n.get("id") and match["id"] not in taken:
            rename[n["id"]] = match["id"]
            taken.add(match["id"])
            n["label"] = match["label"]
    for n in shot.get("nodes") or []:
        n["id"] = rename.get(n["id"], n["id"])
    for x in shot.get("links") or []:
        x["from"], x["to"] = rename.get(x.get("from"), x.get("from")), rename.get(x.get("to"), x.get("to"))
    for f in ("highlight", "center"):
        if shot.get(f) in rename:
            shot[f] = rename[shot[f]]


def carry_flow(prev: dict, nodes: list, links: list, when: dict, start: float) -> tuple:
    """A flow that builds on the one before it keeps that one's cards: a card the beat before had, that this
    beat doesn't mention, stays on the board with the money still running into it (a build adds to the picture
    and never drops a card without a word: the second card used to vanish when the next line was about something
    else, and the gap it left filled with a different card). A card this beat re-labels, or that has the same
    label as a new one, is the new beat's to say. `when` (card id -> when it appears) is updated in place.
    Returns (nodes, links) with the carried ones first, already on the board at `start`."""
    labels = {n["label"].lower() for n in nodes}
    kept = [dict(n, at=round(start - 5, 3)) for n in prev["nodes"]
            if n["id"] not in when and n["label"].lower() not in labels]
    kept = kept[:max(0, shots.MAX_NODES - len(nodes))]
    for n in kept:
        when[n["id"]] = n["at"]
    old = {(x["from"], x["to"]) for x in prev["links"]}
    for x in links:
        if (x["from"], x["to"]) in old:
            x["at"] = round(start - 5, 3)
    have = {(x["from"], x["to"]) for x in links}
    more = [dict(x, at=round(start - 5, 3)) for x in prev["links"]
            if (x["from"], x["to"]) not in have and x["from"] in when and x["to"] in when]
    return kept + nodes, links + more


def diagram_data(ep: Episode, seg: dict) -> dict:
    from . import geo
    timing = ep.load("audio/timing.json")
    look = looks.look_for(ep.slug, ep.load("script.json"))
    beats, lons, prev, files = [], [], None, {}
    hidden = _hidden(ep)
    for bid, beat, t in seg["beats"]:
        clk = Clock(t["start"], t["seconds"], timing.get(bid, {}).get("words"), seg["start"])
        if bid in hidden:   # under a 3D shot: nothing drawn, and the graphic after it starts afresh, not half built
            beats.append({"start": clk.start, "end": clk.end, "kind": "hidden", "title": "", "title_at": clk.start,
                          "punches": []})
            prev = None
            continue
        shot = copy.deepcopy(beat.get("shot") or {})
        order = _ordered(shot)
        for i, piece in enumerate(order):
            piece["_at"] = clk.at(piece, i, len(order))
        if shot.get("kind") in ("flow", "web"):   # an arrow timed to its word doesn't wait for a card the script didn't time
            ends = {n["id"]: n for n in shot.get("nodes") or []}
            for x in shot.get("links") or []:
                if x.get("on") is not None and clk.word(x["on"]) is not None:
                    for n in (ends.get(x.get("from")), ends.get(x.get("to"))):
                        if n and n.get("at") is None and (n.get("on") is None or clk.word(n["on"]) is None):
                            n["_at"] = round(max(clk.start, min(n["_at"], x["_at"] - .4)), 3)
        _no_long_waits(order, "_at", clk.start)
        # every piece has time to finish drawing before the beat ends (a late "on" word or "at": 1 would cut it off)
        late = lambda at, need: round(min(at, max(clk.start, clk.end - need)), 3)   # noqa: E731
        b = {"start": clk.start, "end": clk.end, "kind": shot.get("kind"), "title": str(shot.get("title") or ""),
             "title_at": clk.start}
        if shot.get("kind") == "flow":
            if prev and prev.get("kind") == "flow":   # the same card under a new id is still the same card
                same_ids(shot, prev["nodes"])
            nodes = [{"id": n["id"], "label": n.get("label", ""), "value": str(n.get("value") or ""),
                      "icon": n.get("icon", ""), "at": late(n["_at"], 1.2)} for n in shot.get("nodes") or []]
            when = {n["id"]: n["at"] for n in nodes}
            if prev and prev.get("kind") == "flow":   # an arrow doesn't wait for a card that is already up
                when.update({n["id"]: round(clk.start - 5, 3) for n in prev["nodes"] if any(x["id"] == n["id"] and x["label"] == n["label"] for x in nodes)})
            links = [{"from": x["from"], "to": x["to"], "amount": num_or_none(x.get("amount")),
                      "money": isinstance(x.get("amount"), str) and "$" in x["amount"], "label": str(x.get("label") or ""),
                      # a link never starts before both of its ends are on screen
                      "at": late(max(x["_at"], when.get(x["from"], 0) + .35, when.get(x["to"], 0) + .35), 1.6)}
                     for x in shot.get("links") or [] if x.get("from") in when and x.get("to") in when]
            # building on the flow before it: what was already there stays put, and the change is a cut
            if prev and prev.get("kind") == "flow" and {n["id"] for n in prev["nodes"]} & set(when):
                had = {n["id"]: n["label"] for n in prev["nodes"]}
                worth = {n["id"]: n["value"] for n in prev["nodes"] if n["value"]}
                for n in nodes:   # a card keeps its figure unless the beat gives it a new one (not wiped, then back)
                    if not n["value"] and had.get(n["id"]) == n["label"]:
                        n["value"] = worth.get(n["id"], "")
                for n in nodes:
                    if had.get(n["id"]) == n["label"]:
                        if n["value"] and n["value"] != worth.get(n["id"], ""):   # a new figure on a card already up:
                            n["value_at"] = round(max(n["at"], clk.start + .2), 3)   # it counts up then, not there at the cut
                        n["at"] = when[n["id"]] = round(clk.start - 5, 3)
                # an arrow's sticky, once up, keeps its words for the run ("gasoline and diesel" became "gasoline,
                # diesel", "crude oil in" became "crude": the note swapped and jumped to the other side of the arrow)
                said = {(x["from"], x["to"]): x["label"] for x in prev["links"] if x.get("label")}
                for x in links:
                    if (x["from"], x["to"]) in said:
                        x["label"] = said[(x["from"], x["to"])]
                nodes, links = carry_flow(prev, nodes, links, when, clk.start)
                b["cut"] = True
                if prev["title"]:   # the same picture keeps its caption while it builds
                    b["title"] = prev["title"]
            b.update(nodes=nodes, links=links)
            hl = shot.get("highlight")
            if hl in when:
                b["highlight"] = {"id": hl, "at": late(max(clk.at({"at": .75}), max([x["at"] for x in links] or [0]) + .9), .8)}
                if b.get("cut") and (prev.get("highlight") or {}).get("id") == hl:   # the ring already round it stays
                    b["highlight"]["at"] = round(clk.start - 5, 3)
            was = prev.get("highlight") if b.get("cut") else None
            if was and was["id"] != (b.get("highlight") or {}).get("id"):   # wiped off .45 s before the cut: drawn whole, and seen, first
                was["at"] = round(min(was["at"], max(prev["start"], prev["end"] - 1.6)), 3)
        elif shot.get("kind") in GRAPHIC_DATA:
            if shot.get("kind") == "web" and prev and prev.get("kind") == "web":   # a person once up keeps their card
                same_ids(shot, prev["nodes"])
            GRAPHIC_DATA[shot["kind"]](ep, bid, shot, b, clk, late, prev if prev and prev.get("kind") == shot["kind"] else None, files)
        else:
            places = []
            for p in shot.get("places") or []:
                if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lon"), (int, float)):
                    places.append({"label": p.get("label", p.get("name", "")), "value": str(p.get("value") or ""),
                                   "lat": p["lat"], "lon": p["lon"], "at": late(p["_at"], 1.2)})
            names = [str(p.get("name")) for p in shot.get("places") or [] if isinstance(p.get("lat"), (int, float))]
            routes = []
            for r in shot.get("routes") or []:
                if r.get("from") in names and r.get("to") in names and r["from"] != r["to"]:
                    a, z = names.index(r["from"]), names.index(r["to"])
                    routes.append({"from": a, "to": z, "label": str(r.get("label") or ""),
                                   "at": late(max(r["_at"], places[a]["at"] + .3, places[z]["at"] + .3), 2.2)})
            countries = [{"name": c["name"], "label": str(c.get("label") or ""), "at": late(c["_at"], 1.2)}
                         for c in shot.get("countries") or [] if c.get("name") in geo.countries()]
            if places or countries:
                lons.append([p["lon"] for p in places] + [geo.countries()[c["name"]]["lon"] for c in countries])
            if prev and prev.get("kind") == "map":   # still on the map from the beat before: no second drop
                pins = {(p["lat"], p["lon"]) for p in prev["places"]}
                for p in places:
                    if (p["lat"], p["lon"]) in pins:
                        p["at"] = round(clk.start - 5, 3)
                lit = {c["name"] for c in prev["countries"]}
                for c in countries:
                    if c["name"] in lit:
                        c["at"] = round(clk.start - 5, 3)
                spot = lambda ps, r: tuple((ps[r[e]]["lat"], ps[r[e]]["lon"]) for e in ("from", "to"))   # noqa: E731
                drawn = {spot(prev["places"], r) for r in prev["routes"]}
                for r in routes:
                    if spot(places, r) in drawn:
                        r["at"] = round(clk.start - 5, 3)
            b.update(places=places, routes=routes, countries=countries)
        if prev and prev.get("kind") == b["kind"] and prev["title"] and prev["title"] == b["title"]:
            b["title_at"] = round(clk.start - 5, 3)   # the same caption stays up
        b["punches"] = punches(beat.get("say", ""), timing.get(bid, {}).get("words") or [], shot, clk)
        beats.append(b)
        prev = b
    data = {"duration": round(seg["frames"] / FPS, 4), "beats": beats,
            "colors": DIAGRAM_COLORS, "surface": look["board"], "surface_ink": looks.SURFACE_INK[look["board"]],
            "grade": look.get("grade", ""), "vignette": look.get("vignette", ""),
            "rotate": map_centre(lons), "files": files, **looks.style(look)}
    return data


_FILLER = {"the", "a", "an", "and", "but", "so", "of", "to", "in", "on", "it", "is", "that", "this", "its", "it's", "for", "with"}


_NUMBER_KINDS = {"split", "sheet", "scale", "chart", "stack", "timeline"}
_NUMBER_WORDS = set("one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy "
                    "eighty ninety hundred thousand million billion trillion percent dollars dollar cents".split())
_TURN = ("but", "not", "nobody", "no", "never", "every", "from", "thats", "its", "and", "nothing", "none", "until", "then", "only", "still", "yet")
_SETUP = ("here", "now", "so", "say", "lets", "picture", "imagine", "first", "next", "well", "okay", "this")


def punches(say: str, words: list, shot: dict, clk) -> list:
    """The short lines that land a turn ("Nobody would say.", "From you. Every year.") as big type over the
    graphic while they are spoken. Short sentences next to each other go up together; setup lines ("So do
    the maths.") and lines that only read out what is on screen don't. The best one a beat (two in a long
    beat), a few seconds apart. [{text, at, until}] in segment seconds."""
    if not words:
        return []
    shown = {w for x in _strings(shot) for w in (_norm(t) for t in str(x).split()) if w}
    spoken = [_norm(w) for w, _ in words]
    sents, cur = [], 0
    for sent in re.findall(r"[^.!?]+[.!?]+['\"\u201d\u2019]?", str(say)):
        toks = [w for w in sent.split() if _norm(w)]
        if not toks:
            continue
        try:
            i = spoken.index(_norm(toks[0]), cur)
        except ValueError:
            continue
        j = next((k for k in range(i + max(0, len(toks) - 3), min(len(spoken), i + len(toks) + 4)) if spoken[k] == _norm(toks[-1])),
                 min(len(spoken) - 1, i + len(toks) - 1))
        cur = j + 1
        sents.append({"text": sent.strip(), "toks": toks, "i": i, "j": j})
    # short neighbours join ("From you." + "Every year.")
    groups = []
    for x in sents:
        g = groups[-1] if groups else None
        if g and len(x["toks"]) <= 4 and len(g["toks"]) <= 5 and len(g["toks"]) + len(x["toks"]) <= 7 \
                and words[x["i"]][1] - words[g["j"]][1] < 1.4 and g["short"]:
            g.update(text=g["text"] + " " + x["text"], toks=g["toks"] + x["toks"], j=x["j"])
        else:
            groups.append(dict(x, short=len(x["toks"]) <= 4))
    scored = []
    for n, g in enumerate(groups):
        toks = [_norm(w) for w in g["toks"]]
        content = [w for w in toks if w not in _FILLER and len(w) > 2]
        if not 2 <= len(toks) <= 7 or not content or all(w in shown for w in content):
            continue
        if shot.get("kind") in _NUMBER_KINDS and any(w in _NUMBER_WORDS or w.isdigit() for w in toks):
            continue   # the graphic already shows its numbers
        score = 7 - len(toks) + (2 if n == len(groups) - 1 else 0) + (2 if toks[0] in _TURN else 0) - (6 if toks[0] in _SETUP else 0)
        if score >= 4:
            scored.append((score, g))
    out = []
    for score, g in sorted(scored, key=lambda x: -x[0]):
        at = round(clk.start + words[g["i"]][1], 3)
        if len(out) >= (2 if clk.n > 15 else 1) or any(abs(at - o["at"]) < 4 for o in out):
            continue
        end = words[g["j"] + 1][1] if g["j"] + 1 < len(words) else clk.n
        out.append({"text": g["text"], "at": at, "until": round(min(clk.end - .15, clk.start + end + .55), 3)})
    return sorted(out, key=lambda o: o["at"])


def _strings(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)
    elif isinstance(x, str):
        yield x


def _carry(b: dict, prev: dict | None, key: str, ident, start: float) -> None:
    """A beat building on the one before (same kind): what was already up stays put and the
    change is a cut, not a fade."""
    if not prev:
        return
    had = {ident(x) for x in prev.get(key) or []}
    hit = False
    for x in b.get(key) or []:
        if ident(x) in had:
            x["at"], hit = round(start - 5, 3), True
    if hit:
        b["cut"] = True


def _stay(b: dict, prev: dict | None, key: str, ident, start: float, most: int = 99) -> int:
    """After _carry: what the beat before had up and this one doesn't repeat stays up too, ahead of this beat's own (the
    layout keeps its place, so it left a gap there when it vanished). Returns how many were put in front."""
    if not prev or not b.get("cut"):
        return 0
    seen = {ident(x) for x in b.get(key) or []}
    old = [dict(x, at=round(start - 5, 3)) for x in prev.get(key) or [] if ident(x) not in seen][:max(0, most - len(seen))]
    b[key] = old + (b.get(key) or [])
    return len(old)


def _up(prev: dict | None, key: str, ident) -> set:
    """What the beat before already had on screen (by ident)."""
    return {ident(x) for x in (prev or {}).get(key) or []}


def _in_turn(pieces: list, clk, gaps: list, needs: list, first: float, up: list | None = None) -> list:
    """When each piece lands, for pieces that come one after another: on its own time, at least its gap after the one
    ahead of it, and all of them with time left in the beat to be seen (needs: the seconds each wants before its end).
    Pieces already up (True in `up`) are not in the queue: counted, they held a new row back long after its word. A
    piece with no time of its own makes way for a timed one behind it, and a queue too long for the beat closes up
    (the last ones used to land after the beat was over: never seen)."""
    live = [i for i in range(len(pieces)) if not (up and up[i])]
    out = [round(clk.start - 5, 3)] * len(pieces)
    if not live:
        return out
    timed = lambda p: (p.get("on") is not None and clk.word(p["on"]) is not None) or p.get("at") is not None   # noqa: E731
    at = {i: pieces[i].get("_at", clk.start) for i in live}
    for i, nxt in reversed(list(zip(live, live[1:]))):
        if not timed(pieces[i]):
            at[i] = min(at[i], at[nxt] - gaps[nxt])
    room, want = clk.end - needs[live[-1]] - clk.start - first, sum(gaps[i] for i in live[1:])
    k = min(1.0, max(.05, room / want)) if want > 0 else 1.0
    last = None
    for i in live:
        at[i] = last = max(at[i], clk.start + first if last is None else last + gaps[i] * k)
    cap = None
    for i in reversed(live):
        lim = clk.end - needs[i]
        cap = lim if cap is None else min(lim, cap)
        at[i] = max(clk.start + min(first, .1), min(at[i], cap))
        cap = at[i] - gaps[i] * k
        out[i] = round(at[i], 3)
    return out


def _timeline_data(ep, bid, shot, b, clk, late, prev, files):
    b["events"] = [{"date": e["date"], "text": e["text"], "value": str(e.get("value") or ""), "at": late(e["_at"], 1.2)}
                   for e in shot.get("events") or []]
    _carry(b, prev, "events", lambda e: (e["date"], e["text"]), clk.start)
    more = _stay(b, prev, "events", lambda e: (e["date"], e["text"]), clk.start)
    f = shot.get("focus")
    if isinstance(f, int) and 0 <= f < len(b["events"]) - more:
        f += more
        b["focus"] = {"i": f, "at": late(max(clk.at({"at": .7}), b["events"][f]["at"] + .8), .8)}
        if b.get("cut") and prev.get("focus"):   # the ring already round this card stays round it
            was = prev["events"][prev["focus"]["i"]]
            if (was["date"], was["text"]) == (b["events"][f]["date"], b["events"][f]["text"]):
                b["focus"]["at"] = round(clk.start - 5, 3)


RATIO = re.compile(r"^\s*(about|nearly|almost|over|roughly|around|up|down|~)?\s*(\d+(?:\.\d+)?)\s*(?:x|×|times)\s*"
                   r"(more|less|higher|lower|bigger|smaller|larger|as much|bigger|greater|fewer)?\s*[!.]?\s*$", re.I)


def ratio_note(text: str, k: int, pts: list) -> str:
    """A bare ratio on a bar ("2.8× more") says what it is compared with: the bar whose value it is that many times
    ("2.8× more than 2024"). Left as it is when it already names something, or no bar fits."""
    m = RATIO.match(str(text or ""))
    if not m:
        return text
    try:
        n, mine = float(m.group(2)), float(pts[k]["value"])
    except (TypeError, ValueError, IndexError, KeyError):
        return text
    word = (m.group(3) or "").lower()
    if (m.group(1) or "").lower() in ("up", "down") and not word:   # "up 2.8×": more; "down 3×": less
        word = "more" if m.group(1).lower() == "up" else "less"
    best = None
    for j, p in enumerate(pts):
        try:
            v = float(p["value"])
        except (TypeError, ValueError):
            continue
        if j == k or not v or not mine:
            continue
        r = mine / v if word not in ("less", "lower", "smaller", "fewer") else v / mine
        err = abs(r - n) / n
        if err < (.16 if m.group(1) and m.group(1).lower() not in ("up", "down") else .06) and (best is None or err < best[0]):
            best = (err, str(p["label"]))
    if not best:
        return text
    num = ((m.group(1) + " ") if m.group(1) and m.group(1).lower() not in ("up", "down", "~") else "") + m.group(2)
    if word == "as much":
        return f"{num}× as much as {best[1]}"
    return f"{num}× {word} than {best[1]}" if word else f"{num}× {best[1]}" + ("'" if best[1].endswith("s") else "'s")


def _chart_data(ep, bid, shot, b, clk, late, prev, files):
    src = shot.get("points") or []
    ident = lambda p: (p["label"], p["value"])   # noqa: E731
    if shot.get("style") == "bars":   # bars land on their own words, in any order
        # (time to grow, .7 s, and for its figure to be read: with 1 s, a bar on the line's last word was cut away as its
        # figure faded in)
        ats = [late(p["_at"], 2.0) for p in src]
    else:   # the line runs left to right
        was = _up(prev, "points", ident)
        ats = _in_turn(src, clk, [.12] * len(src), [1.6] * len(src), 0.0, [ident(p) in was for p in src])
    pts = [{"label": p["label"], "value": p["value"], "at": at} for p, at in zip(src, ats)]
    b.update(style=shot.get("style", "line"), prefix=str(shot.get("prefix") or ""), suffix=str(shot.get("suffix") or ""), points=pts)
    _carry(b, prev, "points", ident, clk.start)
    b["notes"] = [{"point": n["point"], "text": ratio_note(n["text"], n["point"], pts), "at": late(max(n["_at"], pts[n["point"]]["at"] + .4), 1.0)}
                  for n in shot.get("notes") or [] if n.get("point", 99) < len(pts)]
    hl = shot.get("highlight")
    if isinstance(hl, int) and 0 <= hl < len(pts):
        b["highlight"] = {"i": hl, "at": late(max(clk.at({"at": .75}), pts[hl]["at"] + .6), .8)}
    more = _stay(b, prev, "points", ident, clk.start)
    for x in b["notes"]:
        x["point"] += more
    if b.get("highlight"):
        b["highlight"]["i"] += more


def _web_data(ep, bid, shot, b, clk, late, prev, files):
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    nodes = []
    for n in shot.get("nodes") or []:
        node = {"id": n["id"], "label": n["label"], "role": n.get("role", ""), "icon": n.get("icon", ""), "at": late(n["_at"], 1.2)}
        m = media.get(f"{bid}:web:{n['id']}") if n.get("photo") else None
        if m:
            name = f"photos/{Path(m['file']).name}"
            files[name] = str(ep.dir / m["file"])
            node["src"] = "assets/" + name
            if m.get("focus"):
                node["focus"] = m["focus"]
            if m.get("needs_credit"):
                node["credit"] = _credit_line(m["credit"])
        nodes.append(node)
    was = _up(prev, "nodes", lambda n: (n["id"], n["label"]))   # a string doesn't wait for a card that is already up
    when = {n["id"]: clk.start - 5 if (n["id"], n["label"]) in was else n["at"] for n in nodes}
    b["nodes"] = nodes
    b["strings"] = [{"from": x["from"], "to": x["to"], "label": str(x.get("label") or ""),
                     "at": late(max(x["_at"], when.get(x["from"], 0) + .4, when.get(x["to"], 0) + .4), 1.4)}
                    for x in shot.get("links") or [] if x.get("from") in when and x.get("to") in when]
    _carry(b, prev, "nodes", lambda n: (n["id"], n["label"]), clk.start)
    if b.get("cut"):
        old = {(x["from"], x["to"]) for x in prev.get("strings") or []}
        for x in b["strings"]:
            if (x["from"], x["to"]) in old:
                x["at"] = round(clk.start - 5, 3)
        _stay(b, prev, "nodes", lambda n: n["id"], clk.start, shots.MAX_PEOPLE)
        ids = {n["id"] for n in b["nodes"]}
        _stay(b, {"strings": [x for x in prev.get("strings") or [] if x["from"] in ids and x["to"] in ids]}, "strings",
              lambda x: frozenset((x["from"], x["to"])), clk.start)
    if shot.get("center") in when:
        b["center"] = shot["center"]


def _stack_data(ep, bid, shot, b, clk, late, prev, files):
    b["stacks"] = [{"label": x["label"], "value": x["value"], "text": str(x.get("text") or ""), "at": late(x["_at"], 2.6)}   # grown (1.4 s) and held a moment before the cut
                   for x in shot.get("stacks") or []]
    _carry(b, prev, "stacks", lambda x: (x["label"], x["value"]), clk.start)


def _document_data(ep, bid, shot, b, clk, late, prev, files):
    """Lines type one after another (each starts no sooner than the last one finished), squeezed
    to fit in the beat when the script times them too late."""
    lines = shot.get("lines") or []
    tot = shot.get("total") if isinstance(shot.get("total"), dict) else None
    keep = 1.7 if tot else 0.0   # the end of the beat kept for the total to land in
    dur = [min(1.3, .3 + len(ln["text"]) * .022) for ln in lines]
    was = _up(prev, "lines", lambda x: x["text"]) if prev and prev.get("heading") == str(shot.get("heading") or "") else set()
    old = [ln["text"] in was for ln in lines]   # typed in the beat before: not typed again, nor waited for
    dur = [0.0 if o else d for o, d in zip(old, dur)]
    ats, t = [], clk.start + .5
    for ln, d, o in zip(lines, dur, old):
        t = t if o else max(t, ln["_at"])
        ats.append(t)
        t += d
    room = max(.5, clk.end - .9 - keep - (clk.start + .5))
    if ats and ats[-1] + dur[-1] > clk.end - .9 - keep:   # too late to finish: everything evenly over the beat
        span = sum(dur)
        k = min(1.0, room / span) if span else 1.0
        t, ats, dur = clk.start + .5, [], [d * k for d in dur]
        for d in dur:
            ats.append(round(t, 3))
            t += d + ((room - sum(dur)) / max(1, sum(1 for x in dur if x)) if d else 0)
    b.update(style=shot.get("style", "memo"), heading=str(shot.get("heading") or ""), meta=shot.get("meta") or [],
             lines=[{"text": ln["text"], "amount": str(ln.get("amount") or ""), "mark": ln.get("mark", ""), "at": round(a, 3), "dur": round(d or .3, 3)}
                    for ln, a, d in zip(lines, ats, dur)])
    if prev and prev.get("heading") == b["heading"]:
        _carry(b, prev, "lines", lambda x: x["text"], clk.start)
    if tot:
        end = max([x["at"] + x["dur"] for x in b["lines"]] or [clk.start])
        w = clk.at(tot) if (tot.get("on") or tot.get("at") is not None) else end + .4
        b["total"] = {"label": str(tot.get("label") or "TOTAL"), "amount": str(tot["amount"]), "at": late(max(end + .35, w), 1.4)}
        if b.get("cut") and (prev.get("total") or {}).get("amount") == b["total"]["amount"]:   # it landed in the beat before
            b["total"]["at"] = round(clk.start - 5, 3)
    if shot.get("stamp"):
        end = max([x["at"] + x["dur"] for x in b["lines"]] + ([b["total"]["at"] + 1.1] if b.get("total") else []) or [clk.start])
        b["stamp"] = {"text": shot["stamp"], "at": late(max(end + .3, clk.at({"at": .8})), .8)}
        if b.get("cut") and (prev.get("stamp") or {}).get("text") == shot["stamp"]:
            b["stamp"]["at"] = round(clk.start - 5, 3)


def _heading_key(text: str) -> str:
    return " ".join(re.sub(r"\b(19|20)\d\d\b|[^a-z0-9$ ]", " ", str(text or "").lower()).split())


def same_receipt(prev: dict, b: dict) -> bool:
    """Whether a receipt beat goes on with the one before: the same heading, near enough ('$100 of Acme sales,
    2025' then '$100 of Acme sales' printed the receipt again from the top), or a line already printed on it."""
    a, z = _heading_key(prev.get("heading")), _heading_key(b.get("heading"))
    if a == z or (a and z and (a.startswith(z) or z.startswith(a))):
        return True
    return bool({(x["text"], x["amount"]) for x in prev.get("items") or []} & {(x["text"], x["amount"]) for x in b.get("items") or []})


def _split_data(ep, bid, shot, b, clk, late, prev, files):
    items = shot.get("items") or []
    b["heading"] = str(shot.get("heading") or "")
    b["items"] = [{"text": x["text"], "amount": x["amount"], "at": clk.start} for x in items]
    tot = shot.get("total") if isinstance(shot.get("total"), dict) else None
    parts = (shot.get("split") or {}).get("parts") or []
    same = bool(prev) and same_receipt(prev, b)
    was = _up(prev, "items", lambda x: (x["text"], x["amount"])) if same else set()
    had = {(x["label"], x["value"]) for x in ((prev.get("split") or {}).get("parts") or [])} if same else set()
    up = [(x["text"], x["amount"]) in was for x in items] \
        + ([same and (prev.get("total") or {}).get("amount") == tot["amount"]] if tot else []) + [(x["label"], x["value"]) in had for x in parts]
    # printed one after another, never two at once; then the total; then where it goes
    ats = _in_turn(items + ([tot] if tot else []) + parts, clk,
                   [.35] * len(items) + ([.6] if tot else []) + [.8 if k == 0 else .45 for k in range(len(parts))],
                   [1.0] * len(items) + ([1.2] if tot else []) + [1.1] * len(parts), .65 if items else .1, up)
    for x, at in zip(b["items"], ats):
        x["at"] = at
    if tot:
        b["total"] = {"label": tot["label"], "amount": tot["amount"], "at": ats[len(items)]}
    if parts:
        pats = ats[-len(parts):]
        b["split"] = {"title": shot["split"].get("title", ""), "at": round(max(clk.start + .1, min(pats) - .5), 3),
                      "parts": [{"label": x["label"], "value": x["value"], "text": str(x.get("text") or ""), "at": at} for x, at in zip(parts, pats)]}
    if prev and same_receipt(prev, b):   # the same receipt, a line further on: what's printed stays printed
        b["heading"] = prev.get("heading") or b["heading"]   # (a heading the next line words a little differently)
        ident = lambda x: (x["text"], x["amount"])
        new = [x for x in b["items"] if ident(x) not in was]   # a line printed before stays on the paper, where it was printed
        b["items"] = [dict(x) for x in prev.get("items") or []] + new
        if not b.get("total") and prev.get("total") and not new:   # and so does its total, unless more lines print over it
            b["total"] = dict(prev["total"])
        old, now = prev.get("split"), b.get("split")
        if old and not now:   # the dollar already divided up stays divided up
            b["split"] = copy.deepcopy(old)
        elif old and now["title"] == old["title"]:   # the shares this beat adds to it join the ones there
            more = [dict(x) for x in old["parts"] if (x["label"], x["value"]) not in {(y["label"], y["value"]) for y in now["parts"]}]
            both = more + now["parts"]
            if len(both) <= shots.MAX_PARTS and all(re.search(r"[%¢]", x["text"]) for x in both) and sum(x["value"] for x in both) <= 100.5:
                now["parts"] = both
        _carry(b, prev, "items", ident, clk.start)
        up = clk.start - 5
        if b.get("total") and prev.get("total") and (prev["total"]["label"], prev["total"]["amount"]) == (b["total"]["label"], b["total"]["amount"]):
            b["total"]["at"] = up
        if b.get("split") and prev.get("split"):
            old = {(x["label"], x["value"]) for x in prev["split"]["parts"]}
            for x in b["split"]["parts"]:
                if (x["label"], x["value"]) in old:
                    x["at"] = up
            if prev["split"]["title"] == b["split"]["title"]:
                b["split"]["at"] = up


def _sheet_data(ep, bid, shot, b, clk, late, prev, files):
    src = shot.get("rows") or []
    was = _up(prev, "rows", lambda r: (r["label"], r["value"]))
    # a formula is typed in the bar first
    ats = _in_turn(src, clk, [1.0 if x.get("formula") else .45 for x in src], [1.9 if x.get("formula") else 1.0 for x in src],
                   1.2 if src and src[0].get("formula") else .65, [(x["label"], x["value"]) in was for x in src])
    b["rows"] = [{"label": x["label"], "value": x["value"], "formula": x.get("formula", ""), "mark": x.get("mark", ""), "at": at} for x, at in zip(src, ats)]
    _carry(b, prev, "rows", lambda r: (r["label"], r["value"]), clk.start)


def _headlines_data(ep, bid, shot, b, clk, late, prev, files):
    src = shot.get("items") or []
    was = _up(prev, "items", lambda x: (x["outlet"], x["text"]))
    if src and not prev:   # the first clipping is up as the beat begins (an empty wall waiting for its name looks frozen)
        src[0].update(_at=clk.start + .25, at=0)
    ats = _in_turn(src, clk, [.5] * len(src), [1.0] * len(src), .25, [(x["outlet"], x["text"]) in was for x in src])
    b["items"] = [{"outlet": x["outlet"], "text": x["text"], "date": str(x.get("date") or ""), "at": at} for x, at in zip(src, ats)]
    _carry(b, prev, "items", lambda x: (x["outlet"], x["text"]), clk.start)


def _fineprint_data(ep, bid, shot, b, clk, late, prev, files):
    clause = next((ln for ln in shot.get("lines") or [] if ln.get("clause")), None)
    b.update(heading=str(shot.get("heading") or ""), source=str(shot.get("source") or ""),
             lines=[{"text": ln["text"], "clause": bool(ln.get("clause"))} for ln in shot.get("lines") or []])
    # the glass comes over the page, finds the clause and the camera goes in on it
    at = max(clk.start + 1.2, late(clause["_at"], 2.4)) if clause else clk.start + 1.2
    b["lens_at"] = round(at - 1.0, 3)
    b["clause_at"] = round(at, 3)


def _versus_data(ep, bid, shot, b, clk, late, prev, files):
    b.update(left=shot.get("left", ""), right=shot.get("right", ""))
    src = shot.get("points") or []
    said, last = [], -1e9   # as they are said, whichever side is listed first (one with no word follows the one before it)
    for x in src:
        last = x["_at"] if x.get("on") is not None or x.get("at") is not None else last
        said.append(last)
    src = [src[i] for i in sorted(range(len(src)), key=lambda i: said[i])]
    v = shot.get("verdict") if isinstance(shot.get("verdict"), dict) else None
    was = _up(prev, "points", lambda x: (x["side"], x["text"]))
    ats = _in_turn(src + ([v] if v else []), clk, [.4] * len(src) + [.7], [.9] * len(src) + [1.0], .5,
                   [(x["side"], x["text"]) in was for x in src] + [False])
    b["points"] = [{"side": x["side"], "text": x["text"], "at": at} for x, at in zip(src, ats)]
    _carry(b, prev, "points", lambda x: (x["side"], x["text"]), clk.start)
    if v:
        b["verdict"] = {"text": v["text"], "at": ats[-1]}
        if b.get("cut") and (prev.get("verdict") or {}).get("text") == v["text"]:   # stamped in the beat before
            b["verdict"]["at"] = round(clk.start - 5, 3)


# The scale ladder: cash in $100 bills, each rung the one before many times over. A $100 bill is
# 156 x 66 x 0.11 mm; a bundle is a hundred of them; a million dollars (10,000 bills, 11 litres) fills a
# briefcase; a pallet stacked chest high holds about $100 million; a trailer takes 26 pallets; an
# American football field (with its end zones) floored with pallets takes about 4,460.
SCALE_RUNGS = [("one $100 bill", "bill", 100), ("a bundle of 100 bills", "bundle", 10_000), ("a briefcase", "case", 1_000_000),
               ("a pallet", "pallet", 100_000_000), ("a truckload: 26 pallets", "truck", 2_600_000_000),
               ("a football field of pallets", "field", 446_000_000_000)]


def _scale_data(ep, bid, shot, b, clk, late, prev, files):
    am = (shot.get("amounts") or [None])[0]
    if not am:
        return
    v = float(am["value"])
    rungs = [r for r in SCALE_RUNGS if r[2] <= v] or SCALE_RUNGS[:1]
    t0, t1 = clk.start + .3, min(max(clk.start + 1.5, clk.end - 2.6), max(clk.start + .3, clk.end - 1.7))   # (a short beat still gets to the amount)
    step = (t1 - t0) / max(1, len(rungs) - 1) if len(rungs) > 1 else 0
    b["rungs"] = [{"label": r[0], "icon": r[1], "value": r[2], "at": round(t0 + k * min(step, 1.6), 3)} for k, r in enumerate(rungs)]
    top = rungs[-1]
    count = v / top[2]
    b["amount"] = {"value": v, "text": am.get("text") or "", "label": am.get("label") or "", "unit": top[0], "icon": top[1],
                   "count": round(count, 1 if count < 10 else 0), "at": round(max(b["rungs"][-1]["at"] + 1.0, late(am["_at"], 2.0)), 3)}
    if prev and (prev.get("amount") or {}).get("value") == v:   # the same pile, still up: not climbed to again
        b["cut"] = True
        for x in b["rungs"] + [b["amount"]]:
            x["at"] = round(clk.start - 5, 3)


def _blueprint_data(ep, bid, shot, b, clk, late, prev, files):
    src = shot.get("zones") or []
    was = _up(prev, "zones", lambda z: z["id"])
    ats = _in_turn(src, clk, [.35] * len(src), [1.0] * len(src), .05, [z["id"] in was for z in src])
    zones = [{k: z[k] for k in ("id", "label", "x", "y", "w", "h")} | {"at": at} for z, at in zip(src, ats)]
    when = {z["id"]: z["at"] for z in zones}
    b["zones"] = zones
    b["arrows"] = [{"from": a["from"], "to": a["to"], "label": a.get("label", ""), "at": late(max(a["_at"], when[a["from"]] + .6, when[a["to"]] + .6), 1.2)}
                   for a in shot.get("arrows") or [] if a["from"] in when and a["to"] in when]
    b["notes"] = [{"zone": n["zone"], "text": n["text"], "at": late(max(n["_at"], when[n["zone"]] + .6), 1.0)} for n in shot.get("notes") or [] if n["zone"] in when]
    _carry(b, prev, "zones", lambda z: z["id"], clk.start)
    if b.get("cut"):   # and the arrows and notes already drawn on them
        _carry(b, prev, "arrows", lambda a: (a["from"], a["to"]), clk.start)
        _carry(b, prev, "notes", lambda n: (n["zone"], n["text"]), clk.start)
    if shot.get("highlight") in when:
        end = max([z["at"] for z in zones] + [a["at"] for a in b["arrows"]] or [clk.start])
        b["highlight"] = {"id": shot["highlight"], "at": late(max(clk.at({"at": .7}), end + .8), .9)}
        if b.get("cut") and (prev.get("highlight") or {}).get("id") == shot["highlight"]:
            b["highlight"]["at"] = round(clk.start - 5, 3)


def _timed(items: list, shot_items: list, clk, need: float, first: float = .5) -> None:
    """Each piece's time: the script's own, but never before the one ahead of it (they arrive in order), and with
    time left in the beat to be seen."""
    for x, at in zip(items, _in_turn(shot_items, clk, [.6] * len(items), [need] * len(items), first)):
        x["at"] = at


def _carry_media(b: dict, prev: dict | None, key: str, start: float, ident) -> None:
    """A media beat right after one of its kind (the same phone, the same desktop, the same comic page): what was
    already on screen stays, already there, and the new pieces arrive after it. Each beat drawing only its own
    pieces made the messages, windows and panels vanish at every line and new ones appear in their place."""
    if not prev:
        return
    old = [dict(x, at=round(start - 5, 3)) for x in prev.get(key) or []]
    seen = {ident(x) for x in old}
    b[key] = old + [x for x in b[key] if ident(x) not in seen]
    b["cut"] = True


def _thread_data(ep, bid, shot, b, clk, late, prev, files):
    msgs = [dict(m) for m in shot.get("messages") or []]
    b.update(contact=str(shot.get("contact") or ""), messages=[{"from": m.get("from", ""), "me": bool(m.get("me")),
                                                                   "text": m["text"]} for m in msgs])
    _timed(b["messages"], msgs, clk, 1.4)
    if prev and (not b["contact"] or not prev.get("contact") or prev["contact"] == b["contact"]):   # the same phone
        b["contact"] = b["contact"] or prev.get("contact", "")
        _carry_media(b, prev, "messages", clk.start, lambda m: (m["from"], m["me"], m["text"]))   # (old ones scroll up)


def _broadcast_data(ep, bid, shot, b, clk, late, prev, files):
    lines = [dict(x) for x in shot.get("lines") or []]
    b.update(channel=str(shot.get("channel") or "NEWS"), anchor=str(shot.get("anchor") or ""), ticker=list(shot.get("ticker") or []),
             headline=str(shot.get("headline") or ""), lines=[{"text": x["text"]} for x in lines])
    _timed(b["lines"], lines, clk, 1.6, first=.3)
    if prev:   # the same broadcast goes on: its channel, anchor, ticker and headline stay unless this line changes them,
        # and the chyron keeps the last line until the next one lands (it dropped out and slid back in at every cut)
        b["channel"] = prev.get("channel") or b["channel"]
        b["anchor"] = b["anchor"] or prev.get("anchor", "")
        b["ticker"] = b["ticker"] or list(prev.get("ticker") or [])
        b["headline"] = b["headline"] or prev.get("headline", "")
        if prev.get("lines"):
            b["lines"] = [dict(prev["lines"][-1], at=round(clk.start - 5, 3))] + [x for x in b["lines"] if x["text"] != prev["lines"][-1]["text"]]
        b["cut"] = True


def _desktop_data(ep, bid, shot, b, clk, late, prev, files):
    wins = [dict(w) for w in shot.get("windows") or []]
    b.update(os=str(shot.get("os") or "win98"), windows=[{"title": w["title"], "lines": w.get("lines") or [],
                                                           "button": w.get("button", "")} for w in wins])
    _timed(b["windows"], wins, clk, 1.6, first=.4)
    # a screen holds four windows; a beat that would go past that opens on a clean desktop (they piled up and shrank)
    if prev and len(prev.get("windows") or []) + len(b["windows"]) <= 4:
        _carry_media(b, prev, "windows", clk.start, lambda w: (w["title"], tuple(w["lines"])))


def _comic_data(ep, bid, shot, b, clk, late, prev, files):
    panels = [dict(x) for x in shot.get("panels") or []]
    b.update(panels=[{"caption": x.get("caption", ""), "balloon": x.get("balloon", ""), "icon": x.get("icon", "")} for x in panels])
    _timed(b["panels"], panels, clk, 1.5, first=.4)
    # the page fills up to four panels; a beat that would go past that turns to a new page (a fade, not a blink)
    if prev and len(prev.get("panels") or []) + len(b["panels"]) <= 4:
        _carry_media(b, prev, "panels", clk.start, lambda x: (x["caption"], x["balloon"]))


GRAPHIC_DATA = {"thread": _thread_data, "broadcast": _broadcast_data, "desktop": _desktop_data, "comic": _comic_data, "timeline": _timeline_data, "chart": _chart_data, "web": _web_data, "stack": _stack_data, "document": _document_data,
                "split": _split_data, "sheet": _sheet_data, "headlines": _headlines_data, "fineprint": _fineprint_data,
                "versus": _versus_data, "scale": _scale_data, "blueprint": _blueprint_data}


def num_or_none(v):
    """A number from 27, "27", "$27", "1.5B" (for a link's thickness), or None."""
    return shots._amount(v)   # (read by its first letter, "12 thousand" was 12 trillion and "$20 back" 20 billion)


def _wrap(v: float) -> float:
    return (v + 180) % 360 - 180


def _span(lons: list) -> float:
    """The narrowest stretch of longitude that holds them all (degrees)."""
    xs = sorted(v % 360 for v in lons)
    gaps = [(xs[(k + 1) % len(xs)] - xs[k]) % 360 for k in range(len(xs))]
    return 360 - max(gaps) if len(xs) > 1 else 0.0


def map_centre(beats: list) -> float:
    """The map's centre longitude: one where no map beat's places (and so its routes) are split
    across the map's edge (Boston to Paris and Tokyo to Los Angeles both fit with the middle in
    the Pacific), and, among those, the one that keeps them nearest the middle. 0 with no maps."""
    beats = [b for b in beats if b]
    if not beats:
        return 0.0
    best = None
    for c in range(-180, 180, 5):
        split = cost = 0.0
        for lons in beats:
            r = [_wrap(v - c) for v in lons]
            if max(r) - min(r) > _span(lons) + 1 or max(abs(x) for x in r) > 165:
                split += 1
            cost += sum(abs(x) for x in r) / len(r)
        key = (split, round(cost / 15), abs(c))   # Greenwich in the middle when the rest is equal
        if best is None or key < best[0]:
            best = (key, c)
    return float(best[1])


def render_diagram(ep: Episode, seg: dict, out: Path) -> Path:
    data = diagram_data(ep, seg)
    proj = out.with_suffix("")
    shutil.rmtree(proj, ignore_errors=True)
    (proj / "assets").mkdir(parents=True)
    shutil.copytree(SCENES / "assets" / "fonts", proj / "assets" / "fonts")
    shutil.copy(SCENES / "assets" / f"{data['surface']}.jpg", proj / "assets" / f"{data['surface']}.jpg")
    copy_paper(data, proj)
    for name, src in data["files"].items():   # the web's photos
        (proj / "assets" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, proj / "assets" / name)
    nm = ROOT / "node_modules"
    for src, name in ((nm / "gsap" / "dist" / "gsap.min.js", "gsap.min.js"), (nm / "d3-array" / "dist" / "d3-array.min.js", "d3-array.min.js"),
                      (nm / "d3-geo" / "dist" / "d3-geo.min.js", "d3-geo.min.js"),
                      (nm / "topojson-client" / "dist" / "topojson-client.min.js", "topojson-client.min.js")):
        shutil.copy(src, proj / "assets" / name)
    if any(b["kind"] == "map" for b in data["beats"]):
        data["world"] = json.loads(WORLD.read_text())
    html = (SCENES / "diagram.html").read_text().replace("__DURATION__", f"{data['duration']:.3f}") \
        .replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    html = styled(html, data)
    (proj / "index.html").write_text(html)
    raw = out.with_suffix(".raw.mp4")
    env = {**os.environ, "HYPERFRAMES_SKIP_SKILLS": "1", "PRODUCER_RENDER_READY_TIMEOUT_MS": "240000"}
    if headless_shell():
        env["PRODUCER_HEADLESS_SHELL_PATH"] = headless_shell()
    hf = ROOT / "node_modules" / ".bin" / "hyperframes"
    subprocess.run([str(hf), "render", "-q", "standard", "-f", str(FPS), "-w", "3", "--player-ready-timeout", "240000", "-o", str(raw)],
                   cwd=proj, env=env, check=True)
    return raw


# ---------------------------------------------------------------- all segments

def last_frame(mp4: Path, png: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.1", "-i", str(mp4), "-frames:v", "1", "-update", "1", str(png)], check=True)
    return png


# Which effect each overlay or board item makes (sound.py plays the recordings in config.SFX_DIRS;
# an effect with no recordings is silent).
SCENE_SFX = {"tag": "slap", "counter": "slap", "label": "click", "sticky": "click", "checklist": "click", "title": "impact",
             "stamp": "stamp"}
BOARD_SFX = {"photo": "pin", "number": "slap", "dots": "slap", "chart": "slap", "timeline": "typewriter", "list": "slap",
             "compare": "slap", "chapter": "impact", "title": "impact", "sticky": "click", "quote": "click", "stamp": "stamp",
             "note": "scratch", "strike": "scratch", "article": "slap"}
# Effects are accents, not a soundtrack: each kind waits this long (seconds) before it plays again,
# no two effects play within SFX_GAP of each other, and when two collide the more important one wins.
KIND_GAP = {"whoosh": 12.0, "slap": 2.5, "click": 2.5, "scratch": 3.0, "pin": 2.0, "typewriter": 6.0, "cash": 3.0,
            "stamp": 4.0, "impact": 4.0, "flash": 0.0}
PRIORITY = {"flash": 6, "impact": 5, "stamp": 5, "cash": 4, "whoosh": 3, "pin": 3, "slap": 2, "typewriter": 2,
            "click": 1, "scratch": 1}
SFX_GAP = 0.8
STAMP_LANDS = .18   # seconds from a stamp's time until it hits the paper (board.html, diagram.html, Paper.tsx): unseen until
                    # just before, so its thud at the start was heard with nothing there yet
FLASH_EVERY = 12.0   # seconds: at most one photo per segment flashes in like a camera flash this often


def _money(item: dict) -> bool:
    return any("$" in str(item.get(k, "")) for k in ("prefix", "text", "value", "label"))


def _thin(ev: list) -> list:
    """Keep the important effects and drop the ones crowding them (see KIND_GAP, SFX_GAP, PRIORITY)."""
    kept = []
    for t, k in sorted(((round(max(0.0, t), 3), k) for t, k in ev), key=lambda e: (-PRIORITY.get(e[1], 0), e[0])):
        if any(abs(t - u) < SFX_GAP or (j == k and abs(t - u) < KIND_GAP.get(k, 2.0)) for u, j in kept):
            continue
        kept.append((t, k))
    return sorted(kept)


def _board_whip(data: dict, k: int, printed: bool) -> float | None:
    """When the camera whips to board beat k (as board.html times it: held until just before the beat's first item),
    or None when there is nothing to whip from: a board's first beat, unless it opens on the scene's print."""
    b = data["beats"][k]
    if not b.get("whip") or not (k or printed):
        return None
    first = min((it["at"] for it in b["items"] if it.get("at") is not None), default=b["end"])
    return min(max(b["start"], first - .6, .9 if not k else 0), max(b["start"], b["end"] - 1))


def sound_events(ep: Episode, covered: list = ()) -> list:
    """[(seconds from the episode start, effect)] for the slaps, stamps, scribbles and whips worth hearing. Nothing in
    `covered` ([(start, end)]: a 3D shot is on screen there), left out before the thinning: a stamp nobody sees or hears
    used to silence the one that landed just after the shot."""
    ev = []
    before = None
    for seg in plan_segments(ep):
        t0 = seg["start"]
        printed, before = before == "scene" and print_style(seg) != "none", seg["kind"]
        for bid, beat, t in seg["beats"]:   # a tape rewinding
            if (beat.get("edit") or {}).get("transition") == "rewind":
                ev.append((t["start"], "whoosh"))
                ev.append((t["start"] + REWIND - .3, "click"))   # PLAY
        if seg["kind"] == "scene":
            props = scene_props(ep, seg)
            for p in props["paper"]:
                kind = SCENE_SFX.get(p.get("type"), "slap")
                ev.append((t0 + p["at"] + (STAMP_LANDS if kind == "stamp" else 0), "cash" if p.get("type") in ("tag", "counter") and _money(p) else kind))
                for it in p.get("items", []) or []:
                    if isinstance(it, dict) and it.get("at") is not None:
                        ev.append((t0 + it["at"], "scratch"))
            for a, b in zip(props["shots"], props["shots"][1:]):
                if b.get("whip_in") or a["set"] != b["set"]:   # a plain cut makes no sound; a whip pan (always between places) whooshes
                    ev.append((t0 + b["start"] - .2, "whoosh"))
            if props["enter"]:
                ev.append((t0 - .2, "whoosh"))
        elif seg["kind"] == "diagram":
            for b in diagram_data(ep, seg)["beats"]:
                for p_ in b.get("punches", []):
                    ev.append((t0 + p_["at"], "impact"))
                mark = len(ev)
                for n in b.get("nodes", []):
                    ev.append((t0 + n["at"], "pin" if b["kind"] == "web" else "click"))
                for x in b.get("links", []):
                    ev.append((t0 + x["at"], "cash" if "$" in x["label"] else "whoosh"))
                if b.get("highlight") and b["kind"] == "flow":
                    ev.append((t0 + b["highlight"]["at"], "scratch"))
                for e in b.get("events", []):
                    ev.append((t0 + e["at"], "pin"))
                for p in b.get("points", [])[:1] if b["kind"] == "chart" else []:   # (a versus card is no pen line)
                    ev.append((t0 + p["at"], "scratch"))
                for n_ in b.get("notes", []):
                    ev.append((t0 + n_["at"], "slap"))
                for s_ in b.get("stacks", []):
                    ev.append((t0 + s_["at"], "cash"))
                for ln in b.get("lines", []):
                    if "at" in ln:
                        ev.append((t0 + ln["at"], "click" if b["kind"] == "broadcast" else "typewriter"))   # (a news line slides in: nobody types it)
                for x in [*b.get("messages", []), *b.get("windows", []), *b.get("panels", [])]:   # a phone, a desktop, a comic page
                    ev.append((t0 + x["at"], "click"))
                if b["kind"] == "split":
                    for x in b.get("items", []):
                        ev.append((t0 + x["at"], "click"))
                    for x in (b.get("split") or {}).get("parts", []):
                        ev.append((t0 + x["at"], "slap"))
                for r in b.get("rows", []):
                    ev.append((t0 + r["at"], "click"))
                if b["kind"] == "headlines":
                    for x in b.get("items", []):
                        ev.append((t0 + x["at"], "slap"))
                if b.get("clause_at") is not None:
                    ev.append((t0 + b["clause_at"], "scratch"))
                if b["kind"] == "versus":
                    for x in b.get("points", []):
                        ev.append((t0 + x["at"], "slap"))
                if b.get("verdict"):
                    ev.append((t0 + b["verdict"]["at"] + STAMP_LANDS, "stamp"))
                for r in b.get("rungs", [])[1:]:
                    ev.append((t0 + r["at"], "whoosh"))
                if b.get("amount"):
                    ev.append((t0 + b["amount"]["at"], "cash"))
                for z in b.get("zones", []):
                    ev.append((t0 + z["at"], "scratch"))
                for a in b.get("arrows", []):
                    ev.append((t0 + a["at"], "whoosh"))
                if b.get("total"):
                    counted = .9 if b["kind"] == "document" else 0   # (there it counts up first; on a receipt it is printed whole)
                    ev.append((t0 + b["total"]["at"] + counted, "cash" if "$" in b["total"]["amount"] else "impact"))
                if b.get("stamp"):
                    ev.append((t0 + b["stamp"]["at"] + STAMP_LANDS, "stamp"))
                if b["kind"] == "web":
                    for x in b.get("strings", []):
                        ev.append((t0 + x["at"], "scratch"))
                for p in b.get("places", []):
                    ev.append((t0 + p["at"], "pin"))
                for c in b.get("countries", []):
                    ev.append((t0 + c["at"], "slap"))
                for r in b.get("routes", []):
                    ev.append((t0 + r["at"], "whoosh"))
                # what a building beat carries over from the one before is already up (its "at" is
                # before the beat): it makes no sound again
                ev[mark:] = [e for e in ev[mark:] if e[0] >= t0 + b["start"] - .05]
        else:
            data, _ = board_data(ep, seg, None)
            for k, b in enumerate(data["beats"]):
                whip = _board_whip(data, k, printed) if seg["kind"] == "board" else None   # (footage only cuts)
                if whip is not None:
                    ev.append((t0 + whip - .15, "whoosh"))
                for it in b["items"]:
                    kind = "flash" if it.get("flash") else BOARD_SFX.get(it.get("type"), "slap")
                    ev.append((t0 + it["at"] + (STAMP_LANDS if kind == "stamp" else 0), "cash" if it.get("type") == "number" and _money(it) else kind))
                    for row in it.get("items", []) if it.get("type") == "list" else []:
                        if isinstance(row, dict) and row.get("at") is not None:
                            ev.append((t0 + row["at"], "scratch"))
    return _thin([e for e in ev if not any(a <= e[0] < b for a, b in covered)])


FADE_IN, FADE_OUT = 1.0, 2.5   # seconds: the episode fades up from black and, after the outro, down to it

# Render cost per second of video, in scene-seconds (about 60 s per second of 3D scene with shallow
# focus on most shots, 28 without; 3 s per second of board), and each segment's start-up (a browser,
# a bundle) on top.
SCENE_COST, BOARD_COST, SEGMENT_COST = 1.0, .05, .25   # (diagrams cost about what boards do)


def shards(ep: Episode, n: int) -> list:
    """Split the segments into n groups of consecutive segments (fewer only when there are too few
    places to cut) so that the slowest group renders as fast as it can: the best split, not a greedy
    one. A group never starts with a board that opens on the previous scene's last frame: the two
    stay together (so a machine can re-render a repaired scene and the board after it by itself)."""
    segs = plan_segments(ep)
    m = len(segs)
    if not m:
        return []
    # (a segment all of whose beats a planned 3D shot covers is only black there: render_all draws nothing)
    under = {b for s in ep.load("cinema/plan.json").get("shots") or [] for b in s["beats"]} if ep.has("cinema/plan.json") else set()
    cost = [0 if under and all(b[0] in under for b in s["beats"]) else
            (SCENE_COST if s["kind"] == "scene" else BOARD_COST) * s["frames"] / FPS + SEGMENT_COST for s in segs]
    cuts = [i for i in range(1, m) if segs[i]["kind"] == "scene" or segs[i - 1]["kind"] != "scene"]
    k = max(1, min(n, len(cuts) + 1))
    pre = [0.0]
    for c in cost:
        pre.append(pre[-1] + c)
    starts = [0] + cuts
    # best[j][i]: the smallest possible slowest group when the segments before starts... i (a cut
    # point, or m) are split into j groups; how[j][i] the start of the last of them
    ends = cuts + [m]
    inf = float("inf")
    best = [{e: inf for e in ends} for _ in range(k + 1)]
    how = [{e: 0 for e in ends} for _ in range(k + 1)]
    for e in ends:
        best[1][e] = pre[e]
    for j in range(2, k + 1):
        for e in ends:
            for s in starts:
                if 0 < s < e and best[j - 1][s] < inf:
                    v = max(best[j - 1][s], pre[e] - pre[s])
                    if v < best[j][e]:
                        best[j][e], how[j][e] = v, s
    j = max(x for x in range(1, k + 1) if best[x][m] < inf)
    groups, e = [], m
    while j > 1:
        s = how[j][e]
        groups.insert(0, list(range(s, e)))
        e, j = s, j - 1
    groups.insert(0, list(range(0, e)))
    return groups


REWIND = 1.3   # seconds of the rewind screen at the start of a beat that jumps back in time
_SYMBOLS = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")   # has the tape-deck triangles


def _ff(p: Path) -> str:
    return p.as_posix().replace(":", "\\:")


def rewind_filter(seg: dict, now: int | None = None) -> str:
    """The ffmpeg filters for each beat in the segment whose edit is a "rewind": its first REWIND seconds
    become a screen of their own, like a VCR rewinding (the picture gone under dark tape static, tracking
    bars rolling through, "REWIND" blinking at the top) with the year spinning back huge in the middle from
    today's (now) to the one the story goes to; then PLAY and a white flash into the beat."""
    import datetime
    bebas = _ff(SCENES / "assets" / "fonts" / "BebasNeue-Regular.ttf")
    sym = _ff(_SYMBOLS) if _SYMBOLS.exists() else bebas
    rew, play = ("\u25c0\u25c0", "\u25b6") if _SYMBOLS.exists() else ("<<", ">")
    out = ""
    for bid, beat, t in seg["beats"]:
        edit = beat.get("edit") or {}
        if edit.get("transition") != "rewind":
            continue
        say = str(beat.get("say") or "")
        to = str(edit.get("to") or "")
        if not re.fullmatch(r"1[5-9]\d\d|20\d\d", to):
            yrs = sorted(shots._spoken_years(say)) or sorted(str(e.get("date", ""))[:4] for e in (beat.get("shot") or {}).get("events") or []
                                                            if re.match(r"1[5-9]\d\d|20\d\d", str(e.get("date", ""))))
            to = yrs[0] if yrs else ""
        now = now or datetime.date.today().year
        # half a frame early, so the frame the beat starts on is the first of these and the frame at the end is not one
        # (the times are rounded: the beat's own picture showed for one frame before the tape)
        a0 = t["start"] - seg["start"] - .5 / FPS
        a = max(0.0, round(a0, 3))
        spin = round(a0 + REWIND - .3, 3)   # the counter rolls back, then PLAY
        b = round(a0 + REWIND, 3)
        on, rolling, playing = (f"enable='between(t,{a},{b})'", f"enable='between(t,{a},{spin})'", f"enable='between(t,{spin},{b})'")
        # a bar across the picture, h pixels tall, rolling down it: the box behind see-through letters (Bebas capitals are .7 of
        # their size), because drawbox can't move (its "t" is the box's thickness, so the bars stood still)
        roll = lambda speed, start, up, h, colour: (   # noqa: E731
            f",drawtext=fontfile='{bebas}':text='{'H' * (5400 * 7 // (10 * h) + 1)}':x=-20:y='mod((t-{a})*{speed}+{start}\\,1080)+{up}'"
            f":fontsize={round(h / .7)}:fontcolor=white@0:box=1:boxcolor={colour}:{rolling}")
        blink = f"enable='between(t,{a},{spin})*lt(mod((t-{a})*3\\,1)\\,.62)'"
        out += (f",drawbox=x=0:y=0:w=iw:h=ih:color=0x0d1016@1:t=fill:{on}"            # the picture gone
                f",noise=alls=55:allf=t:{on}"                                           # tape static
                f"{roll(2900, 0, -60, 120, 'white@0.16')}"
                f"{roll(1900, 520, 0, 34, 'black@0.55')}"
                f"{roll(3700, 260, 0, 8, 'white@0.35')}"
                f",drawtext=fontfile='{sym}':text='{rew}':x=(w/2)-345:y=118:fontsize=92:fontcolor=white:{blink}"
                f",drawtext=fontfile='{bebas}':text='REWIND':x=(w/2)-170:y=110:fontsize=120:fontcolor=white:{blink}")
        if to and int(to) < now:
            # eased: fast through the recent years, slowing onto the one it stops at
            u = f"min(1\\,(t-{a})/{max(.3, spin - a - .1):.2f})"
            out += (f",drawtext=fontfile='{bebas}':text='%{{eif\\:{to}+({now}-{to})*pow(1-{u}\\,2.2)\\:d}}'"
                    f":x=(w-tw)/2:y=(h-th)/2+40:fontsize=380:fontcolor=white:shadowx=0:shadowy=0:{on}")
        out += (f",drawtext=fontfile='{bebas}':text='PLAY':x=(w/2)-120:y=110:fontsize=120:fontcolor=white:{playing}"
                f",drawtext=fontfile='{sym}':text='{play}':x=(w/2)+75:y=124:fontsize=92:fontcolor=white:{playing}"
                f",rgbashift=rh=-7:bh=7:{on}"                                           # colour bleed, VHS
                f",drawbox=x=0:y=0:w=iw:h=ih:color=white@0.75:t=fill:enable='between(t,{round(b - .07, 3)},{b})'")
    return out


def era_spans(ep: Episode, seg: dict) -> list:
    """[(era, start, end)] in the segment's own seconds: the beats of chapters set in the past (variety.eras). Each from
    half a frame before its first frame to half a frame before the next beat's (the grade ran one frame into it)."""
    script = ep.load("script.json")
    era_of = variety.eras(script)
    spans = []
    for bid, beat, t in seg["beats"]:
        era = era_of.get(t.get("chapter"))
        if not era or bid in ("intro", "outro"):
            continue
        a, z = round(t["start"] - seg["start"], 3), round(t["start"] + t["seconds"] - seg["start"], 3)
        if spans and spans[-1][0] == era and abs(spans[-1][2] - a) < .01:
            spans[-1] = (era, spans[-1][1], z)
        else:
            spans.append((era, a, z))
    return [(era, max(0.0, round(a - .5 / FPS, 3)), round(z - .5 / FPS, 3)) for era, a, z in spans]


def footage_spec(ep: Episode, seg: dict) -> dict:
    """What a footage segment is made of (and cached under): each beat's clip, seconds and caption."""
    beats = []
    for bid, beat, t in seg["beats"]:
        sh = beat.get("shot") or {}
        clip = ep.dir / str(sh.get("clip") or "")
        beats.append({"clip": _file_hash(clip) if clip.is_file() else "", "frames": t["frames"],
                      "caption": str(sh.get("caption") or ""), "credit": str(sh.get("credit") or "")})
    return {"footage": beats, "accent": looks.style(looks.look_for(ep.slug, ep.load("script.json")))["accent"]}


def _caption_png(text: str, out: Path, look: dict) -> Path:
    """A tape label for the footage's caption, bottom left, in the episode's accent."""
    from PIL import Image, ImageDraw, ImageFont
    st = looks.style(look)
    font = ImageFont.truetype(str(SCENES / "assets" / "fonts" / "Inter-Variable.ttf"), 44)
    small = ImageFont.truetype(str(SCENES / "assets" / "fonts" / "Inter-Variable.ttf"), 24)
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if text:
        w = int(d.textlength(text, font=font)) + 64
        d.rectangle([80, 880, 80 + w, 880 + 84], fill=(244, 239, 230, 235))
        d.rectangle([80, 880, 90, 880 + 84], fill=st["accent"])
        d.text((112, 898), text, font=font, fill=(29, 27, 25, 255))
    d.rectangle([80, 836, 80 + 260, 836 + 36], fill=(0, 0, 0, 170))
    d.text((94, 840), "ARCHIVE FILM", font=small, fill=(255, 255, 255, 235))
    img.save(out)
    return out


def render_footage(ep: Episode, seg: dict, out: Path) -> Path:
    """Archival clips cut to their beats' lengths, 1080p, a little grain and a vignette, a caption label on each."""
    look = looks.look_for(ep.slug, ep.load("script.json"))
    parts = []
    for k, (bid, beat, t) in enumerate(seg["beats"]):
        sh = beat.get("shot") or {}
        clip = ep.dir / str(sh.get("clip") or "")
        png = _caption_png(str(sh.get("caption") or ""), out.with_suffix(f".cap{k}.png"), look)
        part = out.with_suffix(f".part{k}.mp4")
        vf = ("[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,fps=%d,"
              "eq=contrast=1.06:saturation=0.9,noise=alls=10:allf=t,vignette=PI/5[v];[v][1:v]overlay=0:0,%s" % (FPS, COLOUR))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(clip), "-i", str(png),
                        "-filter_complex", vf, "-frames:v", str(t["frames"]), "-an", *ENC, str(part)], check=True)
        parts.append(part)
    lst = out.with_suffix(".parts.txt")
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    raw = out.with_suffix(".raw.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(raw)], check=True)
    for p in parts + [lst] + list(out.parent.glob(out.stem + ".cap*.png")):
        Path(p).unlink(missing_ok=True)
    return raw


def render_all(ep: Episode, force: bool = False, only: set | None = None) -> list:
    """Every segment rendered to segments/NN.mp4 (exact frame count, common encoding).
    only: render just these segment numbers (one machine's share); the rest are skipped."""
    segs = plan_segments(ep)
    tmpl = {"board": _file_hash(SCENES / "board.html"), "diagram": _file_hash(SCENES / "diagram.html"),
            "scene": _sig(*[_file_hash(p) for p in sorted((REMOTION / "src").rglob("*.ts*"))]), "footage": "footage-v2"}
    outs, prev_out = [], None
    for n, seg in enumerate(segs):
        out = ep.path("segments", f"{n:02d}-{seg['kind']}.mp4")
        if only is not None and n not in only:
            outs.append(out)
            prev_out = out
            continue
        prev_print = prev_out if (seg["kind"] == "board" and n and segs[n - 1]["kind"] == "scene"
                                  and print_style(seg) != "none") else None
        covered = {bid for bid, _, _ in seg["beats"]} <= _hidden(ep)   # all of it under 3D shots: nothing to draw
        spec = {"covered": seg["frames"]} if covered else scene_props(ep, seg) if seg["kind"] == "scene" else \
            footage_spec(ep, seg) if seg["kind"] == "footage" else \
            {k: v for k, v in diagram_data(ep, seg).items() if k != "files"} if seg["kind"] == "diagram" else board_data(ep, seg, None)[0]
        fades = (f",fade=t=in:d={FADE_IN}" if n == 0 else "") + \
            (f",fade=t=out:st={max(0.0, seg['frames'] / FPS - FADE_OUT):.3f}:d={FADE_OUT}" if n == len(segs) - 1 else "")
        eras = variety.era_filter(era_spans(ep, seg))
        fade = fades + rewind_filter(seg) + eras
        sig = _sig(spec, tmpl[seg["kind"]], seg["frames"], _file_hash(prev_print) if prev_print and prev_print.exists() else None,
                   fades + rewind_filter(seg, 9999) + eras + COLOUR)   # (today's year left out: a finish after New Year's Eve re-rendered it)
        sig_file = out.with_suffix(".sig")
        kept = ep.path("build", "segcache", f"{sig}.mp4")   # every version rendered here: undoing a change is free
        if out.exists() and not force and sig_file.exists() and sig_file.read_text() == sig:
            print(f"  segment {n:02d} ({seg['kind']}, {seg['frames'] / FPS:.1f}s): unchanged", flush=True)
        elif kept.exists() and not force:
            shutil.copy(kept, out)
            sig_file.write_text(sig)
            print(f"  segment {n:02d} ({seg['kind']}, {seg['frames'] / FPS:.1f}s): rendered before", flush=True)
        else:
            if out.exists() and sig_file.exists():   # keep the version being replaced
                shutil.copy(out, ep.path("build", "segcache", f"{sig_file.read_text().strip()}.mp4"))
                sig_file.unlink()   # (stopped while writing the new one, it must not pass for the old)
            print(f"  segment {n:02d} ({seg['kind']}, {len(seg['beats'])} beats, {seg['frames'] / FPS:.1f}s)", flush=True)
            if covered:
                raw = out.with_suffix(".covered.mp4")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s=1920x1080:r={FPS}",
                                "-frames:v", str(seg["frames"]), "-pix_fmt", "yuv420p", str(raw)], check=True)
            elif seg["kind"] == "scene":
                raw = render_scene(ep, seg, out)
            elif seg["kind"] == "footage":
                raw = render_footage(ep, seg, out)
            elif seg["kind"] == "diagram":
                raw = render_diagram(ep, seg, out)
            else:
                png = last_frame(prev_print, out.with_suffix(".print.png")) if prev_print else None
                raw = render_board(ep, seg, out, png)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-vf",
                            f"fps={FPS},tpad=stop_mode=clone:stop=-1,scale=1920:1080,setsar=1{fade},{COLOUR}",
                            "-frames:v", str(seg["frames"]), *ENC, str(out)], check=True)
            raw.unlink(missing_ok=True)
            sig_file.write_text(sig)
            shutil.copy(out, kept)
        outs.append(out)
        prev_out = out
    return outs
