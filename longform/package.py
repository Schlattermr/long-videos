"""Everything that goes up with the video: thumbnail, description (with chapters, sources and
credits), titles and tags, in final/."""
import hashlib
import json
import os
import re
from pathlib import Path
import textwrap

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from . import media, photos
from .config import SCENES
from .episode import Episode, beat_id, spoken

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
        out.append((at, " ".join(str(ch.get("title") or "").split()) or ("Intro" if ci == 0 else f"Part {ci}")))
    end = max((t["start"] + t["seconds"] for t in tl), default=0.0)
    if len(out) > 1 and end - out[-1][0] < 10:   # the last one runs to the end of the video
        out.pop()
    return out


def _best_thumb_photo(files: list, sc: dict, th: dict, names: dict):
    """Claude (the cheap model) looks at the candidates and picks the one that works at thumbnail size; None if none of
    them shows the subject (a warship was put on a cruise line's thumbnail)."""
    from . import llm
    if not llm.available():
        return files[0]
    side = "left" if th.get("side") != "right" else "right"
    blocks = [{"type": "text", "text": f"Video title: {sc['title']}\nThumbnail words: {th.get('number', '')} {th.get('text', '')}"
               f" (they go on the {side} side, over a darkened part of the photo)."}]
    for i, f in enumerate(files, 1):
        blocks += [{"type": "text", "text": f"Photo {i}: {names.get(f, '')}"}, llm.image_block(f)]
    blocks.append({"type": "text", "text": "Which photo makes the best YouTube thumbnail for this video at phone size: the "
                   "subject recognisable at a glance, strong contrast, the subject away from the text side? It must show "
                   f"{th.get('photo_query') or sc['title']}, or at least the same kind of thing: a warship is not a cruise "
                   "ship, another company's shop is not this one's. fits is false if none of them does. Reply with "
                   'JSON {"pick": <number>, "fits": true|false}.'})
    try:
        ans = llm.ask_json("You choose photos for YouTube thumbnails.", blocks, light=True)
        if not ans.get("fits", True):
            return None
        return files[max(1, min(len(files), int(ans.get("pick", 1)))) - 1]
    except Exception as e:
        print(f"  thumbnail photo choice failed ({str(e)[:100]}); taking the first", flush=True)
        return files[0]


NUMBER_WIDTH = 640   # pixels of the 1280 a thumbnail's number may take: the subject is on the other side
MAX_RENDERED = 6   # thumbnail ideas rendered per episode (an image takes seconds); the best three are kept


def _photo_background(ep: Episode, sc: dict, th: dict):
    """A real photo for the idea; the credit its licence asks for goes in th["credit"]."""
    files, credit, names = [], {}, {}
    for c in photos.search(th.get("photo_query") or sc["title"], n=4):
        f = photos.download(c, ep.dir / "media")
        if f:
            files.append(f)
            names[f] = c.get("title", "")
            credit[f] = f"{photos.credit(c)}: {c['landing']}" if photos.needs_credit(c) else ""
    pick = _best_thumb_photo(files, sc, th, names) if files else None   # (one alone is looked at too)
    th["credit"] = credit.get(pick, "")
    return pick


def _background(ep: Episode, sc: dict, th: dict, i: int):
    """The picture under the words: a generated image, the idea's 3D scene rendered, or a real photo."""
    if th.get("kind") == "image" and th.get("image_prompt"):
        from . import imagegen
        if imagegen.available():
            try:
                return imagegen.generate(imagegen.prompt_for(th["image_prompt"], th.get("side") or "left"),
                                         ep.path("final", f"thumb-image-{i}.jpg"))
            except Exception as e:
                print(f"  thumbnail image {i} failed ({str(e)[:160]}); trying the next kind", flush=True)
    if th.get("kind") == "scene" and th.get("shot"):
        try:
            from . import segments
            return segments.render_still(ep, th["shot"], ep.path("final", f"thumb-scene-{i}.png"))
        except Exception as e:
            print(f"  thumbnail scene {i} failed to render ({str(e)[:120]}); using a photo", flush=True)
    src = _photo_background(ep, sc, th)
    if not src:   # one of the episode's own photos, looked at the same way (its first one could show anything)
        idx = ep.load("media/index.json") if ep.has("media/index.json") else {}
        own = {ep.dir / v["file"]: v.get("query") or "" for v in idx.values() if v and (ep.dir / v["file"]).exists()}
        src = _best_thumb_photo(list(own)[:4], sc, th, own) if own else None
    return src


def _ink(hex_colour: str) -> str:
    """Black or white, whichever reads better on this colour."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return "black" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "white"


def compose(src, th: dict, title: str, accent: str, bg: str = "#111") -> Image.Image:
    """1280x720 in the style that breaks out in this niche: the picture full-bleed, a light shade
    on the words' side, the number huge in white, and up to 3 bold words on a block of the accent
    colour. A rendered scene (subject centred by the camera) is cropped off-centre so the subject
    sits away from the words; a square generated image is cropped to its middle band."""
    right = th.get("side") == "right"
    img = Image.new("RGB", (1280, 720), bg)
    if src:
        im = Image.open(src).convert("RGB")
        if th.get("kind") == "image" and abs(im.width - im.height) < 8:
            # A square image: blurred and darkened to fill the frame, with the sharp picture on
            # the side away from the words, fading into the blur (the model ignores placement).
            from PIL import ImageFilter
            back = im.resize((1280, 1280)).crop((0, 280, 1280, 1000)).filter(ImageFilter.GaussianBlur(28))
            back = ImageEnhance.Brightness(back).enhance(0.55)
            sharp = im.resize((720, 720), Image.LANCZOS)
            x0 = 0 if right else 1280 - 720
            mask = Image.new("L", (720, 720), 255)
            for x in range(160):   # fade the edge that faces the words
                v = int(255 * x / 160)
                for col in ((x,) if not right else (719 - x,)):
                    mask.paste(v, (col, 0, col + 1, 720))
            back.paste(sharp, (x0, 0), mask)
            im = back
        if th.get("kind") == "scene" and im.size == (1920, 1080):
            w, h = 1440, 810   # subject at about 65% across (35% with the words on the right)
            x0 = int(min(1920 - w, max(0, 960 - (0.35 if right else 0.65) * w)))
            im = im.crop((x0, 70, x0 + w, 70 + h))   # a little above centre: keeps the head in frame
        s = max(1280 / im.width, 720 / im.height)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        x, y = (im.width - 1280) // 2, (im.height - 720) // 2
        img = ImageEnhance.Color(ImageEnhance.Contrast(im.crop((x, y, x + 1280, y + 720))).enhance(1.12)).enhance(1.1)
    shade = Image.new("L", (1280, 1))
    for x in range(1280):
        shade.putpixel((x, 0), int(170 * max(0, 1 - (1279 - x if right else x) / 700)))
    img.paste(Image.new("RGB", (1280, 720), (0, 0, 0)), (0, 0), shade.resize((1280, 720)))
    d = ImageDraw.Draw(img)
    font = str(FONTS / "Anton-Regular.ttf")
    margin, y = 48, 40
    style = STYLES.get(th.get("style") or "yellow_block", STYLES["yellow_block"])
    yellow = os.getenv("THUMB_YELLOW") or "#FFD400"
    col = lambda c: {"yellow": yellow, "accent": accent}.get(c, c)
    from .write import foreign_money
    number = str(th.get("number") or "")
    if number and not foreign_money(number):   # thumbnails show US dollars only
        # a long number shrinks to its side of the picture, or it covers the subject; past 120 points only to stay in the frame
        size, wide = 210, d.textlength(number, font=ImageFont.truetype(font, 210)) / 210
        size = int(min(size, max(NUMBER_WIDTH / wide, 120), (1280 - 2 * margin) / wide))
        fn = ImageFont.truetype(font, size)
        x = 1280 - margin - d.textlength(number, font=fn) if right else margin
        d.text((x, y), number, font=fn, fill=col(style["number"]), stroke_width=9, stroke_fill="black")
        y += round(255 * size / 210)
    words = " ".join(str(th.get("text") or "").split() or title.split()).upper()
    # at most 3 lines, every word whole: more words than fit at 12 letters a line get longer lines
    lines = next((x for x in (textwrap.wrap(words, w, break_long_words=False) for w in range(12, len(words) + 13)) if len(x) <= 3))
    size = 120 if max(len(x) for x in lines) <= 9 else 96
    if not style["block"]:
        size = int(size * 1.12)   # bare words get a little bigger to hold their own
    # shrunk when too wide, or when they would run off the bottom or, on the right, under YouTube's duration badge
    gap, floor = (44, 22) if style["block"] else (22, 0), 636 if right else 700
    while size > 40:
        f = ImageFont.truetype(font, size)
        boxes = [d.textbbox((0, 0), x, font=f) for x in lines]
        if (max(b[2] for b in boxes) <= 1280 - 2 * margin
                and y + sum(b[3] + gap[0] for b in boxes) - gap[1] <= floor):
            break
        size -= 4
    for n, line in enumerate(lines):
        w = d.textlength(line, font=f)
        x = 1280 - margin - w if right else margin
        top, bottom = d.textbbox((x, y), line, font=f)[1], d.textbbox((x, y), line, font=f)[3]
        fill = col(style["words"][min(n, len(style["words"]) - 1)])
        if style["block"]:
            block = col(style["block"])
            d.rectangle((x - 18, top - 14, x + w + 18, bottom + 16), fill=block)
            d.text((x, y), line, font=f, fill=_ink(block) if fill == "ink" else fill)
            y = bottom + 30
        elif len(lines) == 1 and len(style["words"]) > 1 and " " in line:
            # one line, two colours: the last word in the second colour
            head, last = line.rsplit(" ", 1)
            d.text((x, y), head + " ", font=f, fill=col(style["words"][0]), stroke_width=8, stroke_fill="black")
            d.text((x + d.textlength(head + " ", font=f), y), last, font=f, fill=col(style["words"][1]),
                   stroke_width=8, stroke_fill="black")
            y = bottom + 22
        else:
            d.text((x, y), line, font=f, fill=fill, stroke_width=8, stroke_fill="black")
            y = bottom + 22
    return img


# How the words and number look. Yellow leads, with variety: each episode's candidates rotate
# through THUMB_STYLES (most of them yellow), so the ranking picks the strongest and the channel
# doesn't look stamped. "ink" = black or white, whichever reads on the block.
STYLES = {
    "yellow_block": {"block": "yellow", "words": ["ink"], "number": "white"},
    "yellow_text": {"block": None, "words": ["yellow"], "number": "white"},
    "white_then_yellow": {"block": None, "words": ["white", "yellow"], "number": "yellow"},
    "yellow_number": {"block": None, "words": ["white"], "number": "yellow"},
    "red_block": {"block": "#E3201B", "words": ["white"], "number": "yellow"},
    "white_block": {"block": "#FFFFFF", "words": ["ink"], "number": "yellow"},
}
ROTATION = [x.strip() for x in (os.getenv("THUMB_STYLES") or "yellow_text,yellow_block,white_then_yellow,red_block,"
                                                          "yellow_number,white_block").split(",") if x.strip() in STYLES] or list(STYLES)


def _rank(ep: Episode, sc: dict, files: list) -> list:
    """Claude (the planning model) compares the finished thumbnails with the competitors' and
    ranks them for click-through. Returns the files, best first."""
    from . import llm
    if len(files) < 2 or not llm.available():
        return files
    comp = sorted((ep.dir / "competition").glob("thumb-*.jpg"))[:3] if (ep.dir / "competition").exists() else []
    blocks = [{"type": "text", "text": f"Our video's title: {sc['title']}\nOur thumbnail candidates:"}]
    for i, f in enumerate(files, 1):
        blocks += [{"type": "text", "text": f"Candidate {i}"}, llm.image_block(f, max_side=768)]
    if comp:
        blocks.append({"type": "text", "text": "The thumbnails of the videos already on this story, which ours appears next to:"})
        blocks += [llm.image_block(f, max_side=512) for f in comp]
    blocks.append({"type": "text", "text": (
        "Judge them as a viewer scrolling on a phone, where a thumbnail is about 360 pixels wide: which makes them most "
        "need to click, next to the competitors? Look for a subject readable at a glance, a feeling (curiosity, disbelief, "
        "stakes), words and number legible and not covering the subject, and contrast with the competitors. Image "
        "models sometimes draw garbled writing or a real company's logo into the picture: rank any candidate with "
        "visible garbled text or someone else's logo last, and list it in \"reject\". Rank all of them. Reply with JSON "
        '{"order":[candidate numbers, best first],"reject":[candidate numbers],"why":"one sentence"}.')})
    try:
        ans = llm.ask_json("You are a YouTube packaging expert judging thumbnails for click-through.", blocks, plan=True)
        order = [int(i) - 1 for i in ans.get("order", []) if str(i).isdigit() and 0 < int(i) <= len(files)]
        bad = {int(i) - 1 for i in ans.get("reject", []) if str(i).isdigit()}
        ranked = [files[i] for i in dict.fromkeys(order)] + [f for i, f in enumerate(files) if i not in order]
        ranked = [f for f in ranked if files.index(f) not in bad] + [f for f in ranked if files.index(f) in bad]
        print(f"  thumbnails ranked: {ans.get('why', '')}", flush=True)
        return ranked
    except Exception as e:
        print(f"  thumbnail ranking failed ({str(e)[:100]}); keeping the packaging order", flush=True)
        return files


def thumbnail(ep: Episode, theme: dict) -> list:
    """The episode's thumbnails, best first: final/thumbnail.png, thumbnail-2.png, thumbnail-3.png
    (the extra two for YouTube's Test & Compare). Several of packaging's ranked ideas are rendered
    (3D scene or photo), finished with the words, then ranked by Claude against the competition."""
    from . import llm
    llm.STAGE["name"] = "thumbnails"   # (its usage was counted under whichever stage ran before)
    sc = ep.load("script.json")
    chosen = sc.get("thumbnail", {})
    ideas = [chosen] + [t for t in (sc.get("packaging") or {}).get("thumbnails", [])[1:] if isinstance(t, dict)]
    # a reuse run brings the earlier run's thumbnails (takes/<slug>/final): the same title and ideas keep them, so
    # Claude isn't paid to pick photos and rank them again, and the episode doesn't come back with a new face
    sig = hashlib.sha1(json.dumps([sc.get("title"), ideas[:MAX_RENDERED]], sort_keys=True).encode()).hexdigest()[:16]
    saved = ep.load("final/thumbs.json") if ep.has("final/thumbs.json") else {}
    kept = [str(ep.dir / f) for f in saved.get("files", [])]
    if saved.get("sig") == sig and kept and all(Path(f).exists() for f in kept):
        print(f"  thumbnails: the {len(kept)} saved with this script (no new ones made)", flush=True)
        return kept
    accent = theme.get("vars", {}).get("accent", "#e8b04a")
    start = int(hashlib.sha1(ep.slug.encode()).hexdigest(), 16) % len(ROTATION)   # each episode starts elsewhere
    files, credit = [], {}
    for i, th in enumerate(ideas[:MAX_RENDERED], 1):
        th = dict(th)
        for k in ("color", "side"):   # the competition study's colour and side unless the idea set its own
            th.setdefault(k, chosen.get(k))
        th.setdefault("style", ROTATION[(start + i - 1) % len(ROTATION)])
        bg = _background(ep, sc, th, i)
        img = compose(bg, th, sc["title"], accent, theme.get("vars", {}).get("bg", "#111"))
        f = ep.path("final", f"thumb-candidate-{i}.png")
        img.save(f)
        files.append(f)
        credit[f] = th.get("credit", "")
    ranked = _rank(ep, sc, files)
    out = []
    for n, f in enumerate(ranked[:3], 1):
        dest = ep.path("final", "thumbnail.png" if n == 1 else f"thumbnail-{n}.png")
        Image.open(f).save(dest)
        out.append(str(dest))
    ep.save("final/thumbs.json", {"sig": sig, "files": [str(Path(f).relative_to(ep.dir)) for f in out],
                                 "credits": [c for c in dict.fromkeys(credit[f] for f in ranked[:3]) if c]})
    return out


def description(ep: Episode, music_credit: str) -> str:
    sc, sheet = ep.load("script.json"), ep.load("research.json")
    # what the fact sheet and the beats list, whatever shape Claude gave it (a chapter card's "facts": null stopped the finish)
    rows = lambda key: [x for x in (sheet.get(key) if isinstance(sheet, dict) and isinstance(sheet.get(key), list) else []) if isinstance(x, dict)]
    parts = [spoken(sc.get("description_hook")), ""]   # (no fact ids, notes or markdown)
    parts += [f"{_clock(t)} {name}" for t, name in chapters(ep)]
    used = {str(f) for _, _, b in ep.beats() for f in (b["facts"] if isinstance(b.get("facts"), list) else [b.get("facts")]) if f}
    srcs, seen = [], set()
    for f in [f for f in rows("facts") if not used or str(f.get("id")) in used] + rows("series") + rows("quotes"):
        link = re.search(r"(?:https?://|www\.)\S+", str(f.get("url") or ""))   # ("not available", or a note after the link, isn't one)
        if link and (url := link.group().rstrip(",;")) not in seen:
            seen.add(url)
            srcs.append(f"- {f.get('source') or 'Source'}: {url}")
    if srcs:
        parts += ["", "Sources:"] + srcs
    thumbs = ep.load("final/thumbs.json") if ep.has("final/thumbs.json") else {}
    creds = list(dict.fromkeys(media.credits(ep) + thumbs.get("credits", [])))   # a thumbnail can be a photo the video doesn't show
    if creds:
        parts += ["", "Photo credits:"] + [f"- {c}" for c in creds]
    from . import footage
    clips = footage.credits(ep)
    if clips:
        parts += ["", "Archival film:"] + [f"- {c}" for c in clips]
    parts += ["", music_credit, "",
              "Narrated with a synthetic (AI) voice. Researched and fact-checked against the sources above. "
              "This video is for information and entertainment, not financial advice."]
    tags = hashtags(sc)
    if tags:   # YouTube shows the first three hashtags of a description above the title
        parts += ["", " ".join("#" + t for t in tags)]
    # YouTube allows 5,000 bytes and no angle brackets: drop sources from the end of the list
    # (never the chapters, credits or hashtags) until it fits.
    clean = lambda x: x.replace("<", "").replace(">", "")
    parts = [clean(p) for p in parts]
    while len("\n".join(parts).strip().encode()) > 4900 and srcs:
        last = clean(srcs.pop())
        if last in parts:
            parts.remove(last)
    if not srcs and "Sources:" in parts:   # none fitted: no heading over nothing
        parts.remove("Sources:")
    text = "\n".join(parts).strip()
    ep.path("final", "description.txt").write_text(text)
    return text


def _listed(v) -> list:
    """Tags as a list; Claude sometimes writes them as one line of text."""
    return [x.strip() for x in re.split(r"[,\n#]", v) if x.strip()] if isinstance(v, str) else v if isinstance(v, list) else []


def hashtags(sc: dict, n: int = 3) -> list:
    """Up to n hashtags: the outline's own, else the shortest-worded of its tags, CamelCased, with
    the channel's (CHANNEL_HASHTAG, from the private settings) last."""
    def tag(x):
        words = re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", str(x)))   # accented letters stay: YouTube takes them
        t = "".join(w if w.isupper() and len(w) > 1 else w[:1].upper() + w[1:] for w in words)
        return t if 2 < len(t) <= 30 and not t.isdigit() else ""
    channel = tag(os.getenv("CHANNEL_HASHTAG", ""))
    pool = _listed(sc.get("hashtags")) or sorted(_listed(sc.get("tags")), key=lambda x: len(str(x).split()))
    out = []
    for x in pool:
        t = tag(x)
        if t and t.lower() not in {o.lower() for o in out} and t.lower() != channel.lower():
            out.append(t)
        if len(out) >= n - (1 if channel else 0):
            break
    return out + ([channel] if channel else [])


TEXT_KEYS = ("title", "text", "label", "value", "quote", "final_note", "caption", "who")


def _texts(items: list) -> list:
    """The words an overlay or board item puts on screen."""
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        bits = [str(it[k]) for k in TEXT_KEYS if isinstance(it.get(k), (str, int, float)) and str(it[k]).strip()]
        bits += [str(x.get("text") if isinstance(x, dict) else x) for x in it.get("items") or []
                 if isinstance(x, str) or (isinstance(x, dict) and x.get("text"))]   # list and checklist rows
        if bits:
            out.append(f"{it.get('type', 'text')}: " + " / ".join(bits))
    return out


def screen_texts(shot: dict) -> list:
    """Every piece of text a shot puts on screen, whatever its kind."""
    shot = shot or {}
    if shot.get("kind") == "flow":
        out = [f"title: {shot['title']}"] if shot.get("title") else []
        out += [f"box: {n.get('label', '')}" + (f" / {n['value']}" if n.get("value") else "") for n in shot.get("nodes") or []]
        out += [f"arrow: {x['label']}" for x in shot.get("links") or [] if x.get("label")]
        return out
    if shot.get("kind") == "map":
        out = [f"title: {shot['title']}"] if shot.get("title") else []
        out += [f"pin: {p.get('label') or p.get('name', '')}" + (f" / {p['value']}" if p.get("value") else "") for p in shot.get("places") or []]
        out += [f"route: {r['label']}" for r in shot.get("routes") or [] if r.get("label")]
        out += [f"country: {c['label']}" for c in shot.get("countries") or [] if c.get("label")]
        return out
    k = shot.get("kind")
    head = [f"title: {shot['title']}"] if shot.get("title") and k in ("timeline", "chart", "web", "stack", "document", "split", "sheet",
                                                                     "headlines", "fineprint", "versus", "scale", "blueprint",
                                                                     "thread", "broadcast", "desktop", "comic") else []
    if k == "timeline":
        return head + [f"card: {e.get('date', '')}: {e.get('text', '')}" + (f" / {e['value']}" if e.get("value") else "") for e in shot.get("events") or []]
    if k == "chart":
        pre, suf = shot.get("prefix", ""), shot.get("suffix", "")
        num = lambda v: f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)   # noqa: E731
        return head + [f"point: {p.get('label', '')} = {pre}{num(p.get('value', ''))}{suf}" for p in shot.get("points") or []] \
            + [f"note: {n.get('text', '')}" for n in shot.get("notes") or []]
    if k == "web":
        return head + [f"card: {n.get('label', '')}" + (f" ({n['role']})" if n.get("role") else "") for n in shot.get("nodes") or []] \
            + [f"string: {x['label']}" for x in shot.get("links") or [] if x.get("label")]
    if k == "stack":
        return head + [f"stack: {x.get('label', '')} / {x.get('text') or x.get('value', '')}" for x in shot.get("stacks") or []]
    if k == "document":
        out = head + ([f"heading: {shot['heading']}"] if shot.get("heading") else [])
        out += [f"{m[0]}: {m[1]}" for m in shot.get("meta") or [] if isinstance(m, (list, tuple)) and len(m) >= 2]
        out += [("[blacked out] " if ln.get("mark") == "redact" else "") + ln.get("text", "") + (f"  {ln['amount']}" if ln.get("amount") else "")
                for ln in shot.get("lines") or []]
        return out + ([f"stamp: {shot['stamp']}"] if shot.get("stamp") else [])
    if k == "split":
        out = head + ([f"heading: {shot['heading']}"] if shot.get("heading") else [])
        out += [f"receipt: {x.get('text', '')}  {x.get('amount', '')}" for x in shot.get("items") or []]
        out += [f"total: {shot['total'].get('amount', '')}"] if isinstance(shot.get("total"), dict) else []
        sp = shot.get("split") or {}
        return out + ([f"split: {sp['title']}"] if sp.get("title") else []) + [f"share: {x.get('label', '')} {x.get('text') or x.get('value', '')}" for x in sp.get("parts") or []]
    if k == "sheet":
        return head + [f"row {i + 1}: {r.get('label', '')} = {r.get('value', '')}" + (f" ({r['formula']})" if r.get("formula") else "") for i, r in enumerate(shot.get("rows") or [])]
    if k == "headlines":
        return head + [f"headline ({x.get('outlet', '')}{', ' + x['date'] if x.get('date') else ''}): {x.get('text', '')}" for x in shot.get("items") or []]
    if k == "fineprint":
        return head + ([f"heading: {shot['heading']}"] if shot.get("heading") else []) + ([f"source: {shot['source']}"] if shot.get("source") else []) \
            + [("[magnified] " if ln.get("clause") else "") + ln.get("text", "") for ln in shot.get("lines") or []]
    if k == "versus":
        out = head + [f"left heading: {shot.get('left', '')}", f"right heading: {shot.get('right', '')}"]
        out += [f"{x.get('side')}: {x.get('text', '')}" for x in shot.get("points") or []]
        return out + ([f"verdict: {shot['verdict'].get('text', '')}"] if isinstance(shot.get("verdict"), dict) else [])
    if k == "scale":
        return head + [f"amount: {a.get('text') or a.get('value')}" + (f" ({a['label']})" if a.get("label") else "") + " shown as $100 bills, bundles, briefcases, pallets, truckloads" for a in shot.get("amounts") or []]
    if k == "blueprint":
        return head + [f"zone: {z.get('label', '')}" for z in shot.get("zones") or []] + [f"arrow: {a['label']}" for a in shot.get("arrows") or [] if a.get("label")] \
            + [f"note: {n.get('text', '')}" for n in shot.get("notes") or []]
    if k == "thread":
        return head + ([f"contact: {shot['contact']}"] if shot.get("contact") else []) \
            + [f"message ({'me' if m.get('me') else m.get('from', '')}): {m.get('text', '')}" for m in shot.get("messages") or []]
    if k == "broadcast":
        return head + [f"{x}: {shot[x]}" for x in ("channel", "anchor", "headline") if shot.get(x)] \
            + [f"chyron: {x.get('text', '')}" for x in shot.get("lines") or []] + [f"ticker: {x}" for x in shot.get("ticker") or []]
    if k == "desktop":
        return head + [f"window: {' / '.join([str(w.get('title', '')), *map(str, w.get('lines') or [])])}" for w in shot.get("windows") or []]
    if k == "comic":
        return head + [f"panel: {' / '.join(str(p[x]) for x in ('caption', 'balloon') if p.get(x))}" for p in shot.get("panels") or []]
    if k == "footage":
        return [f"caption: {shot['caption']}"] if shot.get("caption") else []
    return _texts(shot.get("paper")) + _texts(shot.get("items") if shot.get("kind") != "scene" else [])


def _visual(shot: dict) -> str:
    if shot.get("kind") == "flow":
        links = ", ".join(f"{x.get('from')} -> {x.get('to')}" for x in shot.get("links") or [])
        return f"Money-flow diagram: {len(shot.get('nodes') or [])} boxes" + (f"; arrows {links}" if links else "")
    if shot.get("kind") == "map":
        places = ", ".join(str(p.get("name")) for p in shot.get("places") or [])
        countries = ", ".join(str(c.get("name")) for c in shot.get("countries") or [])
        routes = ", ".join(f"{r.get('from')} -> {r.get('to')}" for r in shot.get("routes") or [])
        return ("Animated map" + (f"; pins: {places}" if places else "") + (f"; countries lit: {countries}" if countries else "")
                + (f"; routes: {routes}" if routes else "") + ("" if places or countries else "; the whole world"))
    k = shot.get("kind")
    if k == "timeline":
        return f"Timeline: {len(shot.get('events') or [])} index cards along a strip of tape"
    if k == "chart":
        return f"{'Bar' if shot.get('style') == 'bars' else 'Line'} chart on graph paper: {len(shot.get('points') or [])} points"
    if k == "web":
        return f"Red-string web: {len(shot.get('nodes') or [])} cards, {len(shot.get('links') or [])} strings"
    if k == "stack":
        return "Cash stacks: " + ", ".join(str(x.get("label")) for x in shot.get("stacks") or [])
    if k == "document":
        return f"Typed {shot.get('style', 'memo')}: {len(shot.get('lines') or [])} lines" + (f", stamped {shot['stamp']}" if shot.get("stamp") else "")
    names = {"split": "Your receipt, then where each dollar goes", "sheet": "Spreadsheet working out a number",
             "headlines": "Wall of real headlines", "fineprint": "Magnifying glass on a clause of fine print",
             "versus": "Two sides: claim against the record", "scale": "Cash scale ladder", "blueprint": "Blueprint plan",
             "thread": "Phone text thread", "broadcast": "TV news broadcast", "desktop": "Retro computer screen", "comic": "Comic strip",
             "footage": f"Archive film: {shot.get('query', '')}"}
    if k in names:
        return names[k]
    if shot.get("kind") == "scene":
        cam = shot.get("camera") or {}
        cast = ", ".join(f"{c.get('id')} ({c.get('pose', 'stand')}"
                         + (f", holding {c['holds']}" if c.get("holds") else "")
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
    # the line as it is spoken: the later passes may have reworded the outline's hook
    hook = next((str(b["say"]).strip() for c in sc["chapters"] for b in c["beats"] if str(b.get("say") or "").strip()), sc.get("hook"))
    if hook:
        lines += [f"**Hook (first five seconds):** {hook}", ""]
    for ci, ch in enumerate(sc["chapters"]):
        lines += [f"## {ci}. {ch.get('title') or ('Intro' if ci == 0 else f'Part {ci}')}", ""]
        for bi, beat in enumerate(ch["beats"]):
            shot = beat.get("shot") or {}
            at = starts.get(beat_id(ci, bi, beat))
            lines.append(f"**Scene {ci}.{bi + 1}**" + (f" — {_clock(at)}" if at is not None else ""))
            if beat.get("say"):
                lines.append(f"- Narration: {beat['say']}")
            lines.append(f"- Visual: {_visual(shot)}")
            text = screen_texts(shot)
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
    thumbs = thumbnail(ep, theme)
    thumb = thumbs[0]
    desc = description(ep, built.get("music_credit", ""))
    script_md(ep)
    pk = sc.get("packaging") or {}
    others = [t for t in (pk.get("titles") or sc.get("title_options") or []) if isinstance(t, str) and t.strip() and t != sc["title"]][:9]
    meta = {"episode": ep.slug, "title": sc["title"], "title_format": sc.get("title_format", ""), "title_format_from": sc.get("title_format_from", ""),
            "title_options": others,
            "thumbnail_options": [f"{t.get('number', '')} {t.get('text', '')}".strip() for t in (pk.get("thumbnails") or [])[MAX_RENDERED:10] if isinstance(t, dict)],
            "tags": [str(t) for t in _listed(sc.get("tags")) if isinstance(t, (str, int, float))],
            "seconds": built["seconds"], "video": built["file"], "thumbnail": thumb, "thumbnails": thumbs,
            "captions": str(ep.dir / "final" / "captions.srt"), "description": desc,
            "altered_or_synthetic": True}
    ep.save("final/meta.json", meta)
    return meta
