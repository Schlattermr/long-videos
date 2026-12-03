"""Look at the finished video before anyone else does: one frame from late in every beat (when its
pictures have landed), shown to Claude with the line being said and what the shot was meant to
show, in batches. Claude flags what looks broken.

  serious  a blank or black frame; the shot's main content missing; a visibly broken render
           (glitches, stretched or garbled picture); a figure badly cut off or inside a wall;
           text running off the screen or unreadable on top of other text
  minor    awkward but watchable (a small overlap, a cramped label)

Writes final/visual-check.json and, when anything was flagged, final/visual-check.jpg: the
flagged frames side by side, labelled with their time. The release notes list the problems;
with HOLD_ON_VISUAL_PROBLEMS (on by default) a serious one stops the automatic YouTube post, so
the episode waits as a draft for a look. A failed check never stops the episode.
"""
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

from . import llm
from .config import SCENES
from .episode import Episode, beat_id

BATCH = 20          # frames per Claude call
WIDTH = 640         # frame width shown to Claude (enough to read on-screen text)
SYSTEM = "You are the last check on a documentary video before it goes to YouTube. You spot broken visuals."


def _frame(video, t: float, out) -> bool:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={WIDTH}:-2", "-q:v", "4", str(out)], capture_output=True)
    return r.returncode == 0 and out.exists()


def _clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def frames(ep: Episode) -> list:
    """[{time, file, say, meant}] one per beat, 80% of the way through it."""
    from .package import _texts, _visual
    beats = {beat_id(ci, bi, b): b for ci, bi, b in ep.beats()}
    video = ep.dir / "final" / "episode.mp4"
    folder = ep.path("build", "check")
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for k, t in enumerate(ep.load("timeline.json")):
        beat = beats.get(t["id"]) or {}
        shot = beat.get("shot") or {}
        at = t["start"] + min(t["seconds"] * 0.8, max(t["seconds"] - 0.4, 0))
        f = folder / f"{k:03d}.jpg"
        if not _frame(video, at, f):
            continue
        text = _texts(shot.get("paper")) + _texts(shot.get("items") if shot.get("kind") != "scene" else [])
        out.append({"time": round(at, 2), "file": f, "say": beat.get("say", ""),
                    "meant": _visual(shot) + ("; on-screen text: " + "; ".join(text) if text else "")})
    return out


def _judge(batch: list) -> list:
    blocks = [{"type": "text", "text": (
        "Frames from a faceless documentary: low-poly 3D scenes (the people are deliberately simple, faceless "
        "figures) and an investigation board (photos, notes, numbers and stamps pinned up, handwriting that writes "
        "itself in). Each frame is taken late in its beat, with the line being said and what the shot was meant to "
        "show. Flag only what a viewer would see as broken:\n"
        "serious: a blank, black or frozen-looking frame; the shot's main content missing; a broken render "
        "(glitches, stretched or garbled picture); a figure badly cut off by the frame or stuck inside a wall or "
        "object; text running off the screen, or unreadable on top of other text.\n"
        "minor: awkward but watchable (a small overlap, a cramped label, a photo that doesn't fit the line).\n"
        "Not problems: the simple faceless figures, handwriting or items still animating in, a deliberately empty "
        "board area, motion blur from a camera move or a card sliding away.")}]
    for i, fr in enumerate(batch, 1):
        blocks += [{"type": "text", "text": f"Frame {i} at {_clock(fr['time'])}. Said: \"{fr['say'][:200]}\". "
                                            f"Meant to show: {fr['meant'][:300]}"},
                   llm.image_block(fr["file"], max_side=WIDTH)]
    blocks.append({"type": "text", "text": 'Reply with JSON: {"problems":[{"frame":<number>,"severity":"serious|minor",'
                                            '"what":"what is wrong, briefly"}]} (an empty list if all is well).'})
    ans = llm.ask_json(SYSTEM, blocks, max_tokens=6000)
    out = []
    for p in ans.get("problems", []) if isinstance(ans, dict) else []:
        try:
            fr = batch[int(p.get("frame")) - 1]
        except (TypeError, ValueError, IndexError):
            continue
        out.append({"time": fr["time"], "at": _clock(fr["time"]), "severity": "serious" if p.get("severity") == "serious" else "minor",
                    "what": str(p.get("what", ""))[:200], "say": fr["say"][:160], "file": str(fr["file"])})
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


def check(ep: Episode) -> dict:
    if not llm.available() or os.getenv("VISUAL_CHECK", "1") == "0":
        return {}
    llm.STAGE["name"] = "visual check"
    report = {"checked": 0, "problems": []}
    try:
        frs = frames(ep)
        report["checked"] = len(frs)
        for i in range(0, len(frs), BATCH):
            try:
                report["problems"] += _judge(frs[i:i + BATCH])
            except Exception as e:
                print(f"  visual check: frames {i + 1}-{i + BATCH} skipped ({str(e)[:120]})", flush=True)
        report["problems"].sort(key=lambda p: (p["severity"] != "serious", p["time"]))
        _sheet(report["problems"], ep.path("final", "visual-check.jpg"))
    except Exception as e:
        print(f"  visual check failed ({str(e)[:160]})", flush=True)
    n = sum(p["severity"] == "serious" for p in report["problems"])
    print(f"  visual check: {report['checked']} frames, {n} serious and {len(report['problems']) - n} minor problems", flush=True)
    for p in report["problems"]:
        print(f"    {p['at']} {p['severity']}: {p['what']}", flush=True)
    ep.save("final/visual-check.json", report)
    return report


def summary(ep: Episode) -> str:
    """Markdown for the release notes ('' when there was no check)."""
    if not ep.has("final/visual-check.json"):
        return ""
    r = ep.load("final/visual-check.json")
    probs = r.get("problems", [])
    if not r.get("checked"):
        return ""
    if not probs:
        return f"**Visual check:** {r['checked']} frames looked at, nothing broken found."
    serious = sum(p["severity"] == "serious" for p in probs)
    head = (f"**Visual check:** {serious} serious and {len(probs) - serious} minor problem(s) in {r['checked']} frames "
            "(the frames are in visual-check.jpg):")
    return "\n".join([head] + [f"- {p['at']} **{p['severity']}**: {p['what']} (said: \"{p['say'][:80]}\")" for p in probs])


def serious(ep: Episode) -> int:
    if not ep.has("final/visual-check.json"):
        return 0
    return sum(p["severity"] == "serious" for p in ep.load("final/visual-check.json").get("problems", []))
