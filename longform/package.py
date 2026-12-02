"""Everything that goes up with the video: thumbnail, description (with chapters, sources and
credits), titles and tags, in final/."""
import json
import re
import textwrap

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from . import media, photos
from .config import SCENES
from .episode import Episode, beat_id

FONTS = SCENES / "assets" / "fonts"


def _clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def chapters(ep: Episode) -> list:
    """YouTube chapters: first at 0:00, each at least 10 seconds."""
    sc, tl = ep.load("script.json"), ep.load("timeline.json")
    starts = {}
    for t in tl:
        starts.setdefault(t["chapter"], t["start"])
    out = []
    for ci, ch in enumerate(sc["chapters"]):
        at = 0.0 if ci == 0 else starts.get(ci, 0.0)
        if out and at - out[-1][0] < 10:
            continue
        out.append((at, ch.get("title") or ("Intro" if ci == 0 else f"Part {ci}")))
    return out


def _best_thumb_photo(files: list, sc: dict, th: dict):
    """Claude (the cheap model) looks at the candidates and picks the one that works at thumbnail size."""
    from . import llm
    if not llm.available():
        return files[0]
    side = "left" if th.get("side") != "right" else "right"
    blocks = [{"type": "text", "text": f"Video title: {sc['title']}\nThumbnail words: {th.get('number', '')} {th.get('text', '')}"
               f" (they go on the {side} side, over a darkened part of the photo)."}]
    for i, f in enumerate(files, 1):
        blocks += [{"type": "text", "text": f"Photo {i}"}, llm.image_block(f)]
    blocks.append({"type": "text", "text": "Which photo makes the best YouTube thumbnail for this video at phone size: the "
                   "subject recognisable at a glance, strong contrast, the subject away from the text side? Reply with "
                   'JSON {"pick": <number>}.'})
    try:
        ans = llm.ask_json("You choose photos for YouTube thumbnails.", blocks, light=True)
        return files[max(1, min(len(files), int(ans.get("pick", 1)))) - 1]
    except Exception as e:
        print(f"  thumbnail photo choice failed ({str(e)[:100]}); taking the first", flush=True)
        return files[0]


def thumbnail(ep: Episode, theme: dict) -> str:
    """1280x720: the strongest photo, darkened on one side, with 2-4 huge words and the number."""
    sc = ep.load("script.json")
    th = sc.get("thumbnail", {})
    accent = theme.get("vars", {}).get("accent", "#e8b04a")
    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(th.get("color", ""))):   # chosen to stand out from the competitors
        accent = th["color"]
    right = th.get("side") == "right"   # words on the right, shade from the right
    files = []
    for c in photos.search(th.get("photo_query") or sc["title"], n=4):
        f = photos.download(c, ep.dir / "media")
        if f:
            files.append(f)
    src = _best_thumb_photo(files, sc, th) if len(files) > 1 else (files[0] if files else None)
    if not src:   # reuse the first photo of the episode
        idx = ep.load("media/index.json") if ep.has("media/index.json") else {}
        first = next((v for v in idx.values() if v), None)
        src = ep.dir / first["file"] if first else None
    img = Image.new("RGB", (1280, 720), theme.get("vars", {}).get("bg", "#111"))
    if src:
        im = Image.open(src).convert("RGB")
        s = max(1280 / im.width, 720 / im.height)
        im = im.resize((round(im.width * s), round(im.height * s)))
        x = (im.width - 1280) // 2
        img = ImageEnhance.Contrast(im.crop((x, 0, x + 1280, 720))).enhance(1.15)
    shade = Image.new("L", (1280, 1))
    for x in range(1280):
        shade.putpixel((x, 0), int(220 * max(0, 1 - (1279 - x if right else x) / 820)))
    img.paste(Image.new("RGB", (1280, 720), (0, 0, 0)), (0, 0), shade.resize((1280, 720)))
    d = ImageDraw.Draw(img)
    words = (th.get("text") or sc["title"]).upper()
    lines = textwrap.wrap(words, 12)[:3]
    size = 150 if max(len(x) for x in lines) <= 9 else 118
    f = ImageFont.truetype(str(FONTS / "Anton-Regular.ttf"), size)
    y = 60
    if th.get("number"):
        fn = ImageFont.truetype(str(FONTS / "Anton-Regular.ttf"), 190)
        d.text((1224 - d.textlength(th["number"], font=fn) if right else 56, 30), th["number"], font=fn, fill=accent,
               stroke_width=6, stroke_fill="black")
        y = 260
    for line in lines:
        d.text((1224 - d.textlength(line, font=f) if right else 56, y), line, font=f, fill="white",
               stroke_width=6, stroke_fill="black")
        y += int(size * 1.02)
    out = ep.path("final", "thumbnail.png")
    img.save(out)
    return str(out)


def description(ep: Episode, music_credit: str) -> str:
    sc, sheet = ep.load("script.json"), ep.load("research.json")
    parts = [sc.get("description_hook", "").strip(), ""]
    parts += [f"{_clock(t)} {name}" for t, name in chapters(ep)]
    used = {f for _, _, b in ep.beats() for f in b.get("facts", [])}
    srcs, seen = [], set()
    for f in sheet.get("facts", []):
        if (not used or f.get("id") in used) and f.get("url") and f["url"] not in seen:
            seen.add(f["url"])
            srcs.append(f"- {f.get('source', 'Source')}: {f['url']}")
    for s in sheet.get("series", []) + sheet.get("quotes", []):
        if s.get("url") and s["url"] not in seen:
            seen.add(s["url"])
            srcs.append(f"- {s.get('source', 'Source')}: {s['url']}")
    if srcs:
        parts += ["", "Sources:"] + srcs
    creds = media.credits(ep)
    if creds:
        parts += ["", "Photos (Wikimedia Commons / Openverse):"] + [f"- {c}" for c in creds]
    parts += ["", music_credit, "",
              "Narrated with a synthetic (AI) voice. Researched and fact-checked against the sources above. "
              "This video is for information and entertainment, not financial advice."]
    text = "\n".join(parts).strip()
    ep.path("final", "description.txt").write_text(text)
    return text


TEXT_KEYS = ("title", "text", "label", "value", "quote", "final_note", "caption", "who")


def _texts(items: list) -> list:
    """The words an overlay or board item puts on screen."""
    out = []
    for it in items or []:
        bits = [str(it[k]) for k in TEXT_KEYS if isinstance(it.get(k), (str, int, float)) and str(it[k]).strip()]
        bits += [str(x) for x in it.get("items", []) if isinstance(x, str)]
        if bits:
            out.append(f"{it.get('type', 'text')}: " + " / ".join(bits))
    return out


def _visual(shot: dict) -> str:
    if shot.get("kind") == "scene":
        cam = shot.get("camera") or {}
        cast = ", ".join(f"{c.get('id')} ({c.get('pose', 'stand')}"
                         + (f", holding {c['hold']}" if c.get("hold") else "")
                         + (f", walks to {c['walk'].get('to')}" if isinstance(c.get("walk"), dict) else "") + ")"
                         for c in shot.get("cast", []))
        props = ", ".join(str(p.get("type")) for p in shot.get("props", []))
        return (f"3D scene, {shot.get('set', '?')} set; {cam.get('preset', 'wide')} shot"
                + (f", camera {cam['move']}" if cam.get("move") else "")
                + (f"; cast: {cast}" if cast else "") + (f"; props: {props}" if props else ""))
    kinds = ", ".join(str(it.get("type")) for it in shot.get("items", []))
    return f"Investigation board: {kinds or 'continues'}"


def script_md(ep: Episode) -> str:
    """final/script.md: the script as a human would read it, scene by scene: the timecode, the
    narration, the visual direction, the on-screen text and the editing notes."""
    sc = ep.load("script.json")
    starts = {t["id"]: t["start"] for t in (ep.load("timeline.json") or [])}
    lines = [f"# {sc['title']}", ""]
    if sc.get("hook"):
        lines += [f"**Hook (first five seconds):** {sc['hook']}", ""]
    for ci, ch in enumerate(sc["chapters"]):
        lines += [f"## {ci}. {ch.get('title') or ('Intro' if ci == 0 else f'Part {ci}')}", ""]
        for bi, beat in enumerate(ch["beats"]):
            shot = beat.get("shot") or {}
            at = starts.get(beat_id(ci, bi, beat))
            lines.append(f"**Scene {ci}.{bi + 1}**" + (f" — {_clock(at)}" if at is not None else ""))
            if beat.get("say"):
                lines.append(f"- Narration: {beat['say']}")
            lines.append(f"- Visual: {_visual(shot)}")
            text = _texts(shot.get("paper")) + _texts(shot.get("items") if shot.get("kind") != "scene" else [])
            if text:
                lines.append("- On-screen text: " + "; ".join(text))
            edit = beat.get("edit") or {}
            notes = [f"{edit['transition']} transition in" if edit.get("transition") else "",
                     f"music {edit['music']}" if edit.get("music") else "",
                     f"{edit['pause']} s pause after" if edit.get("pause") else ""]
            if any(notes):
                lines.append("- Editing: " + ", ".join(n for n in notes if n))
            lines.append("")
    if sc.get("ending"):
        lines += ["---", f"**Ending:** {sc['ending']}", ""]
    text = "\n".join(lines)
    ep.path("final", "script.md").write_text(text)
    return text


def package(ep: Episode, theme: dict, built: dict) -> dict:
    sc = ep.load("script.json")
    thumb = thumbnail(ep, theme)
    desc = description(ep, built.get("music_credit", ""))
    script_md(ep)
    pk = sc.get("packaging") or {}
    meta = {"title": sc["title"], "title_options": (pk.get("titles") or [])[1:10] or sc.get("title_options", []),
            "thumbnail_options": [f"{t.get('number', '')} {t.get('text', '')}".strip() for t in (pk.get("thumbnails") or [])[1:10]],
            "tags": sc.get("tags", []),
            "seconds": built["seconds"], "video": built["file"], "thumbnail": thumb,
            "captions": str(ep.dir / "final" / "captions.srt"), "description": desc,
            "altered_or_synthetic": True}
    ep.save("final/meta.json", meta)
    return meta
