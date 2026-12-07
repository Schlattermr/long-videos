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
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import looks, shots
from .config import CRF, FPS, ROOT, SCENES, X264_PRESET
from .episode import Episode, beat_id
from .scenes import headless_shell

REMOTION = ROOT / "remotion"
ENC = ["-c:v", "libx264", "-preset", X264_PRESET, "-crf", CRF,
       "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "15360", "-an"]
REMOTION_CONCURRENCY = os.getenv("REMOTION_CONCURRENCY", "2")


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
        for i in range(len(spoken)):
            if spoken[i:i + len(target)] == target or (len(target) == 1 and spoken[i].startswith(target[0])):
                return self.s + self.words[i][1] - self.seg
        return None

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


DIAGRAM_KINDS = ("flow", "map", "timeline", "chart", "web", "stack", "document")   # as shots.GRAPHIC_KINDS


def seg_kind(shot) -> str:
    """Which renderer draws a shot: "scene" (3D), "diagram" (money flows and maps) or "board"
    (everything else). Consecutive beats of one segment kind are one segment."""
    k = (shot or {}).get("kind") if isinstance(shot, dict) else None
    return "scene" if k == "scene" else "diagram" if k in DIAGRAM_KINDS else "board"


def plan_segments(ep: Episode) -> list:
    """[{kind, beats: [(bid, beat, timeline entry)], start, end}] in order."""
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    segs = []
    for ci, bi, beat in ep.beats():
        bid = beat_id(ci, bi, beat)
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
# Where an establishing shot looks first, for a scene that opens indoors: the outside of the place.
EXTERIOR = {**{k: "city" for k in ("office", "boardroom", "trading_floor", "bank", "newsroom", "press_conference",
                                   "data_center", "lab", "keynote", "courtroom", "interrogation", "vault")},
            **{k: "storefront" for k in ("store", "aisle", "restaurant")},
            **{k: "street" for k in ("home", "garage")},
            **{k: "port" for k in ("warehouse", "factory")},
            **{k: k for k in ("street", "storefront", "port", "car_lot", "city")}}


def last_scene_set(ep: Episode, bid: str):
    """The set of the last 3D beat before this one in the episode (None if there was none)."""
    last = None
    for ci, bi, beat in ep.beats():
        if beat_id(ci, bi, beat) == bid:
            return last
        sh = beat.get("shot") or {}
        if isinstance(sh, dict) and sh.get("kind") == "scene":
            last = sh.get("set", "office")
    return last


def _word_key(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(w).lower())


def cut_beat(shot: dict, sh: dict, words: list, seconds: float, t0: float, actors: list, before: str = None) -> list:
    """Split one beat's shot into pieces: [shot, ...] with times in segment seconds. A new angle at a
    clause or sentence break every 2-3.5 s, and a detail insert (1.3-1.8 s) on the word that names a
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
    # the cuts: the starts of words after a clause break, spaced 2-3.5 s apart
    cuts = []
    if not still and seconds > 4.4:
        breaks = [float(words[i + 1][1]) for i in range(len(words) - 1) if CLAUSE.search(str(words[i][0]))]
        starts = [float(w[1]) for w in words]
        cur = 0.0
        while seconds - cur > 3.8:
            ok = lambda c: cur + 2.0 <= c <= cur + 3.6 and seconds - c >= 1.8
            pick = [c for c in breaks if ok(c)] or [c for c in starts if ok(c)]
            if not pick:
                break
            c = min(pick, key=lambda c: abs(c - (cur + 2.8)))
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
        plan = ["medium", "close", "low", "wide"]
    else:
        plan = ["wide", "high"] if shot["set"] not in ("city", "map_room") else ["wide"]
    moves = ["push", "orbit", "pan_left", "still", "pull", "pan_right"]
    out, prev, k, flip = [], None, 0, False
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        piece = {**shot, "start": round(t0 + a, 3), "end": round(t0 + b, 3)}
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
            for _ in range(len(plan)):
                p = plan[k % len(plan)]
                k += 1
                if p != prev:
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


def establishing(shot: dict, sh: dict, prev_set, seconds: float, ep: Episode, look: dict):
    """A short look at the place from outside when the scene moves somewhere new ("establish": false
    leaves it out, true asks for it, or a set name chooses the outside to show)."""
    e = sh.get("establish")
    if e is False or sh.get("continue"):
        return None
    if e is None and (prev_set == shot["set"] or seconds < 4.6):
        return None
    ext = e if isinstance(e, str) and e in EXTERIOR.values() else EXTERIOR.get(shot["set"])
    if not ext or seconds < 3.4:
        return None
    opts = {"time": shot["opts"].get("time")} if shot["opts"].get("time") else {}
    return {"start": shot["start"], "end": round(shot["start"] + (2.0 if seconds > 7 else 1.7), 3), "set": ext,
            "opts": looks.dress(opts, ext, ep.slug, look), "actors": [], "props": [],
            "camera": {"preset": "establish", "move": "orbit" if ext == "city" else "crane_down"}, "whip_in": False}


def scene_props(ep: Episode, seg: dict) -> dict:
    script, timing = ep.load("script.json"), ep.load("audio/timing.json")
    cast = {k: v.get("look", v) for k, v in (script.get("cast") or {}).items()}
    look = looks.look_for(ep.slug, script)
    shots, paper = [], []
    beats = seg["beats"]
    prev_set = last_scene_set(ep, beats[0][0])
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
                "actors": [] if sh.get("set") == "city" else actors, "props": sh.get("props", []),
                "whip_in": (beat.get("edit") or {}).get("transition") == "whip" and k > 0}
        # Cut the beat up: a new angle every clause or sentence (2-3.5 s), an insert on a prop when the
        # line names it, and an establishing look at the place when the scene has just moved there.
        pieces = [] if (sh.get("continue") and shots and shots[-1]["set"] == shot["set"]) else cut_beat(
            shot, sh, timing.get(bid, {}).get("words") or [], t["seconds"], clk.start, actors,
            (shots[-1]["camera"] or {}).get("preset", "wide") if shots and shots[-1]["set"] == shot["set"] else None)
        est = establishing(shot, sh, prev_set, t["seconds"], ep, look) if pieces else None
        if est:
            # the establishing shot takes the start of the beat; a piece it leaves too short goes
            while len(pieces) > 1 and pieces[0]["end"] - est["end"] < 1.2:
                pieces.pop(0)
            pieces[0]["start"] = est["end"]
            pieces[0]["cut_in"] = True
            est["whip_in"] = shot["whip_in"]
            pieces.insert(0, est)
        prev_set = shot["set"]
        second = pieces[1:] if pieces else []
        if pieces:
            shot = pieces[0]
        # one continuous shot across beats: "continue": true extends the previous shot
        if sh.get("continue") and shots and shots[-1]["set"] == shot["set"]:
            shots[-1]["end"] = shot["end"]
            for a in actors:
                prev = next((x for x in shots[-1]["actors"] if x["id"] == a["id"]), None)
                if prev:
                    prev["poses"] = sorted(prev["poses"] + [p for p in a["poses"] if p[0] > clk.start or a["poses"].index(p)])
                    for key in ("walk", "laugh", "face"):
                        if key in a:
                            prev[key] = a[key]
                else:
                    shots[-1]["actors"].append(a)
        else:
            shots.append(shot)
        shots.extend(second)
        for j, p in enumerate(sh.get("paper", [])):
            q = {key: v for key, v in p.items() if key not in ("on", "at", "until")}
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
            for it in q.get("items", []) or []:
                if not isinstance(it, dict):
                    continue   # a plain string item: the paper shows it with the paper
                it["at"] = clk.at(it) if (it.get("on") or it.get("at") is not None) else q["at"] + .4 + q["items"].index(it) * .9
                it.pop("on", None)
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
    shot, _ = shots.fix_shot(dict(shot if isinstance(shot, dict) else {}, kind="scene"), script.get("cast") or {}, titles, 0)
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
                       "camera": cam, "actors": actors, "props": shot.get("props", [])}],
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

# How a board takes over from a 3D scene, varied so the cut isn't always the same move: "left"
# (the scene's last frame taped on the left, the camera pulls back from it and travels right),
# "pull" (pulls far back to show the print on the board, a breath, then on), "drop" (a cut to the
# board, the print slapped on beside the first evidence), or "none" (a clean cut, no print).
PRINT_STYLES = ("left", "none", "pull", "drop", "none", "pull", "left", "drop", "none", "pull")


def print_style(seg: dict) -> str:
    return PRINT_STYLES[int(hashlib.sha1(seg["beats"][0][0].encode()).hexdigest(), 16) % len(PRINT_STYLES)]


def board_data(ep: Episode, seg: dict, print_png: Path | None) -> tuple:
    timing = ep.load("audio/timing.json")
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    script = ep.load("script.json")
    titles = {"episode": script.get("title", ""), "chapters": [c.get("title", "") for c in script.get("chapters", [])]}
    files = {}
    beats = []
    last_flash = -1e9
    for bid, beat, t in seg["beats"]:
        clk = Clock(t["start"], t["seconds"], timing.get(bid, {}).get("words"), seg["start"])
        items = []
        raw = copy.deepcopy((beat.get("shot") or {}).get("items", []))
        for i, it in enumerate(raw):
            if not isinstance(it, dict):
                continue   # malformed item from the script
            q = {k: v for k, v in it.items() if k not in ("on", "at")}
            q["at"] = clk.at(it, i, len(raw))
            _fill(q, titles, t.get("chapter"))
            if q.get("type") == "photo":
                m = media.get(f"{bid}:{i}")
                if not m:   # no photo found: the caption (or the query) becomes a handwritten note
                    q = {"type": "note", "text": it.get("caption") or it.get("fallback") or it.get("query", ""), "at": q["at"]}
                else:
                    name = f"photos/{bid}-{i}.jpg"
                    files[name] = ep.dir / m["file"]
                    q["src"] = "assets/" + name
                    if m.get("needs_credit"):
                        q["credit"] = m["credit"][:90]
                    # the first photo of a beat, now and then, flashes in like a camera flash (seen and heard)
                    if not any(x.get("type") == "photo" for x in items) and q["at"] - last_flash >= FLASH_EVERY:
                        q["flash"], last_flash = True, q["at"]
            for key in ("events",):
                if key in q:
                    q[key] = [list(e) for e in q[key]]
            if q.get("type") == "dots" and it.get("close_on"):
                ca = clk.word(it["close_on"])
                if ca is not None:
                    q["close_at"] = round(ca, 3)
            if q.get("type") == "list":
                for j, row in enumerate(q.get("items", [])):
                    if isinstance(row, dict) and (row.get("on") or row.get("at") is not None):
                        row["at"] = clk.at(row)
                        row.pop("on", None)
            items.append(q)
        beats.append({"start": clk.start, "end": clk.end, "items": items,
                      "whip": (beat.get("edit") or {}).get("transition") == "whip"})
    look = looks.look_for(ep.slug, ep.load("script.json"))
    shown = [b for b in beats if b["items"]]
    data = {"duration": round(seg["frames"] / FPS, 4), "beats": beats, "exit_whip": bool(seg.get("before_scene")),
            "print_style": print_style(seg),
            # the whole board at the end, as a recap: asked for ("recap": true), the outro, or a long run of evidence
            "recap": any((b.get("shot") or {}).get("recap") for _, b, _ in seg["beats"]) or len(shown) >= 5,
            "surface": look["board"], "surface_ink": looks.SURFACE_INK[look["board"]],
            "grade": look.get("grade", ""), "vignette": look.get("vignette", "")}
    if print_png:
        data["print"] = "assets/print.png"
        files["print.png"] = print_png
    return data, files


def _fill(q: dict, titles: dict, chapter) -> None:
    """Board items the way the board expects them, whatever shape the script wrote: a number given
    as text ("$225,000", "6.1B") split into prefix, value and suffix (the board would show NaN);
    a chapter card or title card without its title given the script's."""
    if q.get("type") == "number" and not isinstance(q.get("value"), (int, float)):
        m = re.match(r"\s*([^\d\-.]*)\s*(-?[\d,]*\.?\d+)\s*(.*)", str(q.get("value", "")))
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


def render_board(ep: Episode, seg: dict, out: Path, print_png: Path | None) -> Path:
    data, files = board_data(ep, seg, print_png)
    proj = out.with_suffix("")
    shutil.rmtree(proj, ignore_errors=True)
    (proj / "assets" / "photos").mkdir(parents=True)
    for f in ("cork.jpg", "paper.jpg", "desk.jpg", "slate.jpg", "blueprint.jpg"):
        shutil.copy(SCENES / "assets" / f, proj / "assets" / f)
    shutil.copytree(SCENES / "assets" / "fonts", proj / "assets" / "fonts")
    shutil.copy(ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js", proj / "assets" / "gsap.min.js")
    for name, src in files.items():
        shutil.copy(src, proj / "assets" / name)
    html = (SCENES / "board.html").read_text().replace("__DURATION__", f"{data['duration']:.3f}") \
        .replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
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
    else:
        out = list(shot.get({"timeline": "events", "stack": "stacks", "document": "lines"}.get(shot.get("kind"), "")) or [])
    return out


def diagram_data(ep: Episode, seg: dict) -> dict:
    from . import geo
    timing = ep.load("audio/timing.json")
    look = looks.look_for(ep.slug, ep.load("script.json"))
    beats, lons, prev, files = [], [], None, {}
    for bid, beat, t in seg["beats"]:
        clk = Clock(t["start"], t["seconds"], timing.get(bid, {}).get("words"), seg["start"])
        shot = copy.deepcopy(beat.get("shot") or {})
        order = _ordered(shot)
        for i, piece in enumerate(order):
            piece["_at"] = clk.at(piece, i, len(order))
        # every piece has time to finish drawing before the beat ends (a late "on" word or "at": 1 would cut it off)
        late = lambda at, need: round(min(at, max(clk.start, clk.end - need)), 3)   # noqa: E731
        b = {"start": clk.start, "end": clk.end, "kind": shot.get("kind"), "title": str(shot.get("title") or ""),
             "title_at": clk.start}
        if shot.get("kind") == "flow":
            nodes = [{"id": n["id"], "label": n.get("label", ""), "value": str(n.get("value") or ""),
                      "icon": n.get("icon", ""), "at": late(n["_at"], 1.2)} for n in shot.get("nodes") or []]
            when = {n["id"]: n["at"] for n in nodes}
            links = [{"from": x["from"], "to": x["to"], "amount": num_or_none(x.get("amount")), "label": str(x.get("label") or ""),
                      # a link never starts before both of its ends are on screen
                      "at": late(max(x["_at"], when.get(x["from"], 0) + .35, when.get(x["to"], 0) + .35), 1.6)}
                     for x in shot.get("links") or [] if x.get("from") in when and x.get("to") in when]
            # building on the flow before it: what was already there stays put, and the change is a cut
            if prev and prev.get("kind") == "flow" and {n["id"] for n in prev["nodes"]} & set(when):
                had = {n["id"]: n["label"] for n in prev["nodes"]}
                for n in nodes:
                    if had.get(n["id"]) == n["label"]:
                        n["at"] = when[n["id"]] = round(clk.start - 5, 3)
                old = {(x["from"], x["to"]) for x in prev["links"]}
                for x in links:
                    if (x["from"], x["to"]) in old:
                        x["at"] = round(clk.start - 5, 3)
                b["cut"] = True
            b.update(nodes=nodes, links=links)
            hl = shot.get("highlight")
            if hl in when:
                b["highlight"] = {"id": hl, "at": late(max(clk.at({"at": .75}), max([x["at"] for x in links] or [0]) + .9), .8)}
        elif shot.get("kind") in GRAPHIC_DATA:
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
            b.update(places=places, routes=routes, countries=countries)
        if prev and prev.get("kind") == b["kind"] and prev["title"] and prev["title"] == b["title"]:
            b["title_at"] = round(clk.start - 5, 3)   # the same caption stays up
        beats.append(b)
        prev = b
    data = {"duration": round(seg["frames"] / FPS, 4), "beats": beats,
            "colors": DIAGRAM_COLORS, "surface": look["board"], "surface_ink": looks.SURFACE_INK[look["board"]],
            "grade": look.get("grade", ""), "vignette": look.get("vignette", ""),
            "rotate": map_centre(lons), "files": files}
    return data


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


def _timeline_data(ep, bid, shot, b, clk, late, prev, files):
    b["events"] = [{"date": e["date"], "text": e["text"], "value": str(e.get("value") or ""), "at": late(e["_at"], 1.2)}
                   for e in shot.get("events") or []]
    _carry(b, prev, "events", lambda e: (e["date"], e["text"]), clk.start)
    f = shot.get("focus")
    if isinstance(f, int) and 0 <= f < len(b["events"]):
        b["focus"] = {"i": f, "at": late(max(clk.at({"at": .7}), b["events"][f]["at"] + .8), .8)}


def _chart_data(ep, bid, shot, b, clk, late, prev, files):
    pts, last = [], None
    for p in shot.get("points") or []:
        at = late(p["_at"], 1.0)
        if last is not None:
            at = max(at, round(last + .12, 3))   # the line runs left to right
        pts.append({"label": p["label"], "value": p["value"], "at": at})
        last = at
    b.update(style=shot.get("style", "line"), prefix=str(shot.get("prefix") or ""), suffix=str(shot.get("suffix") or ""), points=pts)
    _carry(b, prev, "points", lambda p: (p["label"], p["value"]), clk.start)
    b["notes"] = [{"point": n["point"], "text": n["text"], "at": late(max(n["_at"], pts[n["point"]]["at"] + .4), 1.0)}
                  for n in shot.get("notes") or [] if n.get("point", 99) < len(pts)]
    hl = shot.get("highlight")
    if isinstance(hl, int) and 0 <= hl < len(pts):
        b["highlight"] = {"i": hl, "at": late(max(clk.at({"at": .75}), pts[hl]["at"] + .6), .8)}


def _web_data(ep, bid, shot, b, clk, late, prev, files):
    media = ep.load("media/index.json") if ep.has("media/index.json") else {}
    nodes = []
    for n in shot.get("nodes") or []:
        node = {"id": n["id"], "label": n["label"], "role": n.get("role", ""), "icon": n.get("icon", ""), "at": late(n["_at"], 1.2)}
        m = media.get(f"{bid}:web:{n['id']}") if n.get("photo") else None
        if m:
            name = f"photos/{bid}-{re.sub(r'[^A-Za-z0-9_-]', '_', n['id'])}.jpg"
            files[name] = str(ep.dir / m["file"])
            node["src"] = "assets/" + name
            if m.get("needs_credit"):
                node["credit"] = m["credit"][:90]
        nodes.append(node)
    when = {n["id"]: n["at"] for n in nodes}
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
    ats, t = [], clk.start + .5
    for ln, d in zip(lines, dur):
        t = max(t, ln["_at"])
        ats.append(t)
        t += d
    room = max(.5, clk.end - .9 - keep - (clk.start + .5))
    if ats and ats[-1] + dur[-1] > clk.end - .9 - keep:   # too late to finish: everything evenly over the beat
        span = sum(dur)
        k = min(1.0, room / span) if span else 1.0
        t, ats, dur = clk.start + .5, [], [d * k for d in dur]
        for d in dur:
            ats.append(round(t, 3))
            t += d + (room - sum(dur)) / max(1, len(dur))
    b.update(style=shot.get("style", "memo"), heading=str(shot.get("heading") or ""), meta=shot.get("meta") or [],
             lines=[{"text": ln["text"], "amount": str(ln.get("amount") or ""), "mark": ln.get("mark", ""), "at": round(a, 3), "dur": round(d, 3)}
                    for ln, a, d in zip(lines, ats, dur)])
    if prev and prev.get("heading") == b["heading"]:
        _carry(b, prev, "lines", lambda x: x["text"], clk.start)
    if tot:
        end = max([x["at"] + x["dur"] for x in b["lines"]] or [clk.start])
        w = clk.at(tot) if (tot.get("on") or tot.get("at") is not None) else end + .4
        b["total"] = {"label": str(tot.get("label") or "TOTAL"), "amount": str(tot["amount"]), "at": late(max(end + .35, w), 1.4)}
    if shot.get("stamp"):
        end = max([x["at"] + x["dur"] for x in b["lines"]] + ([b["total"]["at"] + 1.1] if b.get("total") else []) or [clk.start])
        b["stamp"] = {"text": shot["stamp"], "at": late(max(end + .3, clk.at({"at": .8})), .8)}


GRAPHIC_DATA = {"timeline": _timeline_data, "chart": _chart_data, "web": _web_data, "stack": _stack_data, "document": _document_data}


def num_or_none(v):
    """A number from 27, "27", "$27", "1.5B" (for a link's thickness), or None."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    m = re.search(r"-?\d[\d,]*\.?\d*", str(v or ""))
    if not m:
        return None
    x = float(m.group(0).replace(",", ""))
    unit = str(v)[m.end():].strip()[:1].upper()
    return x * {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}.get(unit, 1)


def _wrap(v: float) -> float:
    return (v + 180) % 360 - 180


def _span(lons: list) -> float:
    """The narrowest stretch of longitude that holds them all (degrees)."""
    xs = sorted(v % 360 for v in lons)
    gaps = [(xs[(k + 1) % len(xs)] - xs[k]) % 360 for k in range(len(xs))]
    return 360 - max(gaps) if len(xs) > 1 else 0.0


def map_centre(beats: list) -> float:
    """The map's centre longitude: one where no map beat's places (and so its routes) are split
    across the map's edge (Orlando to Paris and Tokyo to Los Angeles both fit with the middle in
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
    for f in ("paper.jpg", f"{data['surface']}.jpg"):
        shutil.copy(SCENES / "assets" / f, proj / "assets" / f)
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


# Which effect each overlay or board item makes (sound.py plays the recordings in assets/sfx/<effect>/;
# an effect with no recordings is silent).
SCENE_SFX = {"tag": "cash", "counter": "slap", "label": "click", "sticky": "click", "checklist": "click", "title": "impact",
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


def sound_events(ep: Episode) -> list:
    """[(seconds from the episode start, effect)] for the slaps, stamps, scribbles and whips worth hearing."""
    ev = []
    for seg in plan_segments(ep):
        t0 = seg["start"]
        if seg["kind"] == "scene":
            props = scene_props(ep, seg)
            for p in props["paper"]:
                kind = SCENE_SFX.get(p.get("type"), "slap")
                ev.append((t0 + p["at"], "cash" if p.get("type") == "counter" and _money(p) else kind))
                for it in p.get("items", []) or []:
                    if isinstance(it, dict) and it.get("at") is not None:
                        ev.append((t0 + it["at"], "scratch"))
            for b in props["shots"][1:]:
                if b.get("whip_in"):   # a plain cut makes no sound; a whip pan whooshes
                    ev.append((t0 + b["start"] - .2, "whoosh"))
            if props["enter"]:
                ev.append((t0 - .2, "whoosh"))
        elif seg["kind"] == "diagram":
            for b in diagram_data(ep, seg)["beats"]:
                mark = len(ev)
                for n in b.get("nodes", []):
                    ev.append((t0 + n["at"], "pin" if b["kind"] == "web" else "click"))
                for x in b.get("links", []):
                    ev.append((t0 + x["at"], "cash" if "$" in x["label"] else "whoosh"))
                if b.get("highlight") and b["kind"] == "flow":
                    ev.append((t0 + b["highlight"]["at"], "scratch"))
                for e in b.get("events", []):
                    ev.append((t0 + e["at"], "pin"))
                for p in b.get("points", [])[:1]:
                    ev.append((t0 + p["at"], "scratch"))
                for n_ in b.get("notes", []):
                    ev.append((t0 + n_["at"], "slap"))
                for s_ in b.get("stacks", []):
                    ev.append((t0 + s_["at"], "cash"))
                for ln in b.get("lines", []):
                    ev.append((t0 + ln["at"], "typewriter"))
                if b.get("total"):
                    ev.append((t0 + b["total"]["at"] + .9, "cash" if "$" in b["total"]["amount"] else "impact"))
                if b.get("stamp"):
                    ev.append((t0 + b["stamp"]["at"], "stamp"))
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
            for b in data["beats"]:
                if b.get("whip"):
                    ev.append((t0 + b["start"] - .15, "whoosh"))
                for it in b["items"]:
                    kind = "flash" if it.get("flash") else BOARD_SFX.get(it.get("type"), "slap")
                    ev.append((t0 + it["at"], "cash" if it.get("type") == "number" and _money(it) else kind))
                    for row in it.get("items", []) if it.get("type") == "list" else []:
                        if isinstance(row, dict) and row.get("at") is not None:
                            ev.append((t0 + row["at"], "scratch"))
    return _thin(ev)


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
    cost = [(SCENE_COST if s["kind"] == "scene" else BOARD_COST) * s["frames"] / FPS + SEGMENT_COST for s in segs]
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


def render_all(ep: Episode, force: bool = False, only: set | None = None) -> list:
    """Every segment rendered to segments/NN.mp4 (exact frame count, common encoding).
    only: render just these segment numbers (one machine's share); the rest are skipped."""
    segs = plan_segments(ep)
    tmpl = {"board": _file_hash(SCENES / "board.html"), "diagram": _file_hash(SCENES / "diagram.html"),
            "scene": _sig(*[_file_hash(p) for p in sorted((REMOTION / "src").rglob("*.ts*"))])}
    outs, prev_out = [], None
    for n, seg in enumerate(segs):
        out = ep.path("segments", f"{n:02d}-{seg['kind']}.mp4")
        if only is not None and n not in only:
            outs.append(out)
            prev_out = out
            continue
        prev_print = prev_out if (seg["kind"] == "board" and n and segs[n - 1]["kind"] == "scene"
                                  and print_style(seg) != "none") else None
        spec = scene_props(ep, seg) if seg["kind"] == "scene" else \
            diagram_data(ep, seg) if seg["kind"] == "diagram" else board_data(ep, seg, None)[0]
        fade = (f",fade=t=in:d={FADE_IN}" if n == 0 else "") + \
            (f",fade=t=out:st={max(0.0, seg['frames'] / FPS - FADE_OUT):.3f}:d={FADE_OUT}" if n == len(segs) - 1 else "")
        sig = _sig(spec, tmpl[seg["kind"]], seg["frames"], _file_hash(prev_print) if prev_print and prev_print.exists() else None, fade)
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
            print(f"  segment {n:02d} ({seg['kind']}, {len(seg['beats'])} beats, {seg['frames'] / FPS:.1f}s)", flush=True)
            if seg["kind"] == "scene":
                raw = render_scene(ep, seg, out)
            elif seg["kind"] == "diagram":
                raw = render_diagram(ep, seg, out)
            else:
                png = last_frame(prev_print, out.with_suffix(".print.png")) if prev_print else None
                raw = render_board(ep, seg, out, png)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-vf",
                            f"fps={FPS},tpad=stop_mode=clone:stop_duration=2,scale=1920:1080,setsar=1{fade},format=yuv420p",
                            "-frames:v", str(seg["frames"]), *ENC, str(out)], check=True)
            raw.unlink(missing_ok=True)
            sig_file.write_text(sig)
            shutil.copy(out, kept)
        outs.append(out)
        prev_out = out
    return outs
