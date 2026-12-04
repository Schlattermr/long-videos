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


def plan_segments(ep: Episode) -> list:
    """[{kind, beats: [(bid, beat, timeline entry)], start, end}] in order."""
    tl = {t["id"]: t for t in ep.load("timeline.json")}
    segs = []
    for ci, bi, beat in ep.beats():
        bid = beat_id(ci, bi, beat)
        kind = "scene" if (beat.get("shot") or {}).get("kind") == "scene" else "board"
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
                "camera": sh.get("camera", {}), "actors": actors, "props": sh.get("props", []),
                "whip_in": (beat.get("edit") or {}).get("transition") == "whip" and k > 0}
        # A long beat cuts to a second angle near its middle (on a word), so nothing sits still.
        second = None
        cam = shot["camera"] or {}
        subject = cam.get("subject") or (actors[0]["id"] if actors else None)
        if (t["seconds"] > 6.5 and actors and not sh.get("continue") and not sh.get("one_angle")
                and shot["set"] not in ("city", "map_room")):
            words = timing.get(bid, {}).get("words") or []
            mid = t["seconds"] / 2
            cut = min((w[1] for w in words if 2.5 < w[1] < t["seconds"] - 2.5), key=lambda w: abs(w - mid), default=None)
            if cut:
                alt = {"wide": "medium", "medium": "close", "close": "medium", "two_shot": "over_shoulder",
                       "over_shoulder": "two_shot", "low": "medium", "high": "wide"}.get(cam.get("preset", "wide"), "medium")
                other = cam.get("other") or next((x["id"] for x in actors if x["id"] != subject), None)
                if alt in ("two_shot", "over_shoulder") and not other:
                    alt = "medium"
                ncam = {"preset": alt, "subject": subject, "move": "orbit" if cam.get("move") in (None, "push") else "push"}
                if other:
                    ncam["other"] = other
                second = {**shot, "start": round(clk.start + cut - .05, 3), "camera": ncam, "whip_in": False}
                shot["end"] = second["start"]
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
        if second:
            shots.append(second)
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
            for it in q.get("items", []) or []:
                if not isinstance(it, dict):
                    continue   # a plain string item: the paper shows it with the paper
                it["at"] = clk.at(it) if (it.get("on") or it.get("at") is not None) else q["at"] + .4 + q["items"].index(it) * .9
                it.pop("on", None)
            paper.append(q)
    return {"cast": cast, "shots": shots, "paper": paper, "duration": round(seg["frames"] / FPS, 4),
            "enter": bool(seg.get("after_board")), "exit": False,
            "look": {k: look[k] for k in ("grade", "tint", "tintK", "vignette") if look.get(k)},
            "shadows": os.getenv("SHADOWS", "1") != "0"}   # SHADOWS=0: ~15% faster 3D, flatter look


_bundle = None


def remotion_bundle(build: Path) -> Path:
    """Bundle the Remotion project once per run (rendering from a bundle skips re-bundling)."""
    global _bundle
    if _bundle and _bundle.exists():
        return _bundle
    out = build / "remotion-bundle"
    if not (REMOTION / "node_modules").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=REMOTION, check=True)
    subprocess.run(["npx", "remotion", "bundle", "src/index.ts", "--out-dir", str(out), "--log=error"], cwd=REMOTION, check=True)
    _bundle = out
    return out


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
            "surface": look["board"], "surface_ink": looks.SURFACE_INK[look["board"]]}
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

# Render cost per second of video, in scene-seconds (measured on the runners: about 28 s per second of
# 3D scene, 3 s per second of board), and each segment's start-up (a browser, a bundle) on top.
SCENE_COST, BOARD_COST, SEGMENT_COST = 1.0, .11, .5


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
    tmpl = {"board": _file_hash(SCENES / "board.html"),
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
        spec = scene_props(ep, seg) if seg["kind"] == "scene" else board_data(ep, seg, None)[0]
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
