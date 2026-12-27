"""What makes one episode look, sound and move differently from the last, beyond its story.

Every episode picks, and rotates away from the last few episodes':
  format      the container the story is told in (a case file, a ledger, one object followed through...):
              which graphics and board items it may use and how much of it is 3D scenes
  device      one signature on-screen element that exists only in that episode (a meter, a coin jar...)
  delivery    how the one narrator reads it (pace, pitch, pause length, writing register), length-neutral
  hook, intro_extra and ending archetypes
  media       chapters told in another medium (a news broadcast, a text thread, a retro desktop, a comic)
  era         a chapter set in the past gets the picture of its time (silent film, film, VHS)

state/episodes.json remembers each episode's picks (main.record); fingerprint.py measures how far apart
episodes really are and holds the plan to it.
"""
import hashlib
import json
import re

from .config import STATE

ALWAYS_ITEMS = {"photo", "note", "chapter", "title"}   # every format can use these board items

FORMATS = {
    "case_file": {
        "pitch": "a case file: the story as exhibits pulled from a folder, each one stamped and tagged",
        "graphics": ("document", "fineprint", "headlines", "web", "versus", "sheet", "timeline"),
        "items": ("stamp", "sticky", "article", "strike", "compare", "list"),
        "scene_share": 0.08, "sets": ("interrogation", "courtroom", "office", "newsroom"),
        "devices": ("counter", "meter"),
        "show": "exhibit labels and stamps on everything; documents, fine print and headlines carry the story",
    },
    "ledger": {
        "pitch": "a ledger: every chapter is a line of the books, and the story is the arithmetic",
        "graphics": ("sheet", "split", "stack", "chart", "scale", "flow", "versus"),
        "items": ("number", "compare", "chart", "dots", "strike", "list"),
        "scene_share": 0.10, "sets": ("office", "boardroom", "bank", "trading_floor", "store"),
        "devices": ("counter", "jar"),
        "show": "numbers, sheets and stacks; the money is always on screen and always adding up",
    },
    "one_object": {
        "pitch": "one object followed from start to finish (one dollar, one product, one ticket, one shipment), "
                 "the story told by where it goes and who touches it",
        "graphics": ("flow", "map", "timeline", "scale", "split", "blueprint"),
        "items": ("number", "timeline", "compare", "stamp", "dots"),
        "scene_share": 0.22, "sets": ("store", "warehouse", "port", "factory", "street", "airport"),
        "devices": ("clock", "counter"),
        "show": "the object in the picture as often as possible (a prop, a photo, an icon); maps and flows follow it",
    },
    "countdown": {
        "pitch": "a countdown: the story told in the hours, days or months before the moment it turned",
        "graphics": ("timeline", "headlines", "chart", "map", "document"),
        "items": ("timeline", "article", "stamp", "number", "strike", "sticky"),
        "scene_share": 0.18, "sets": ("boardroom", "newsroom", "office", "press_conference", "trading_floor"),
        "devices": ("clock", "meter"),
        "show": "dated cards and time stamps everywhere; each chapter is a step closer to the deadline",
    },
    "trial": {
        "pitch": "a trial: two sides argue the story in front of the viewer, evidence is entered one piece at a time",
        "graphics": ("versus", "document", "fineprint", "headlines", "web", "sheet"),
        "items": ("stamp", "sticky", "article", "strike", "compare", "list"),
        "scene_share": 0.26, "sets": ("courtroom", "press_conference", "interrogation", "boardroom"),
        "devices": ("meter", "counter"),
        "show": "claims against the record; every chapter ends with a verdict stamped on it",
    },
    "map_led": {
        "pitch": "a map-led story: where things are decides what happened, so the map and the floor plan lead",
        "graphics": ("map", "flow", "blueprint", "timeline", "scale", "stack"),
        "items": ("number", "dots", "compare", "stamp", "timeline"),
        "scene_share": 0.16, "sets": ("city", "port", "airport", "warehouse", "storefront", "street", "map_room"),
        "devices": ("counter", "clock"),
        "show": "a map or a plan on screen for most of the story; people only where something happened",
    },
    "scene_led": {
        "pitch": "a staged story: the low-poly figures act out the key moments and the narration plays over them, "
                 "with the board as the occasional evidence cut-in",
        "graphics": ("flow", "chart", "stack", "timeline", "versus"),
        "items": ("number", "sticky", "stamp", "compare", "strike", "article"),
        "scene_share": 0.38, "sets": (),
        "devices": ("meter", "jar", "clock"),
        "show": "scenes carrying whole chapters: many poses, camera moves, props and walk-ins",
    },
}

DEVICES = {
    "counter": "a running figure in a corner, updated each chapter (money lost, stores left, days to go)",
    "meter": "a bar that fills or drains chapter by chapter (trust, cash left, pressure, how close to collapse)",
    "clock": "a clock face that moves on each chapter (time running out, the hour of the day, years passing)",
    "jar": "a jar of coins that fills or empties as the money does",
}

MEDIA = {
    "broadcast": "a TV news broadcast: a chyron, a ticker and a headline over the anchor desk (for a moment the "
                 "press covered, a statement, a market open)",
    "thread": "a phone text thread: messages arriving one by one between real people (for what was said in private; "
              "only words from the fact sheet, otherwise paraphrase and label it a reconstruction)",
    "desktop": "a retro computer screen: windows, dialogs and an inbox (a company's internal systems, a memo, an "
               "error, a login, a first website)",
    "comic": "a comic strip: three or four panels with captions and speech balloons (a moment that is better drawn "
             "than described; the words only from the fact sheet)",
}
MEDIA_KINDS = tuple(MEDIA)

# How the one narrator reads it. Pace is Edge's rate, so the words per minute of the script are scaled to match
# and the video's length stays the same. "register" is what the writer is told about how it should read.
BASE_RATE = 15   # percent: the default pace the rates below are written against (config.RATE moves them all, see base_rate)
DELIVERY = {
    "steady": {"rate": 15, "pitch": 0, "pause": 0.42,
               "register": "calm and sharp: concrete, a little wry, even rhythm"},
    "urgent": {"rate": 19, "pitch": 2, "pause": 0.30,
               "register": "urgent and close: short sentences, forward lean, fewer asides, every line pushes to the next"},
    "measured": {"rate": 11, "pitch": -2, "pause": 0.55,
                 "register": "measured and dry: longer sentences that land on a plain short one, understatement, the "
                             "odd deadpan aside"},
    "storyteller": {"rate": 13, "pitch": 1, "pause": 0.50,
                    "register": "warm storyteller: scenes and people first, sensory detail, the numbers carried by "
                                "what they meant to somebody"},
}
PACE_STEP = {"slow": -3, "steady": 0, "brisk": 3}   # a chapter's pace, in points of rate on top of the delivery's

HOOKS = {
    "claim_promise": "the plain claim, then the promise: 'X did Y, and I'm going to show you why.'",
    "number_lead": "lead with the one number, then the claim it proves: 'Nine billion dollars a year. And almost none of it comes from selling anything.'",
    "contrast": "what everyone believes, then the record: 'Everyone says X. The filings say Y.'",
    "direct_question": "ask the title's question in plain words, then give the short answer and promise the proof",
    "verdict": "the blunt verdict in under ten words, then 'Here's the proof.'",
    "quote_lead": "the title's claim made with one short real quote from the fact sheet inside it, in the same line",
}
INTRO_EXTRAS = {
    "bigger_stake": "the bigger thing at stake than they clicked for",
    "twist": "a twist the story really delivers: who actually came out ahead",
    "human_cost": "the person or people who paid for it",
    "time_bomb": "how close it came, or how fast it happened",
    "villain": "the unexpected party behind it",
}
ENDINGS = {
    "ring_back": "return to the opening image or number, now carrying everything the viewer learned",
    "epilogue": "where things stand today, in one concrete before-and-after",
    "the_number": "end on one number that sums the whole story, said plainly",
    "the_object": "end on a single physical image (a store sign, a door, a ticket), described and left alone",
    "flat_verdict": "a plain, unadorned statement of what it all meant, with no flourish",
}

RECENT = 2   # an option used by either of the last RECENT episodes is not offered again


# ---------------------------------------------------------------- history

def history() -> list:
    p = STATE / "episodes.json"
    try:
        return json.loads(p.read_text()) if p.exists() else []
    except (OSError, ValueError):
        return []


def recent_values(key: str, n: int = RECENT, slug: str = "") -> list:
    others = [e for e in history() if e.get("slug") != slug]   # a redo is not its own predecessor
    return [e.get(key) for e in others[-n:] if e.get(key)]


def allowed(options: dict, key: str, slug: str = "") -> dict:
    """The options not used by the last episodes (all of them if that would leave none)."""
    recent = set(recent_values(key, RECENT, slug))
    out = {k: v for k, v in options.items() if k not in recent}
    return out or dict(options)


def allowed_devices(fmt: str, slug: str = "") -> dict:
    """The devices a format uses, without those of the last episodes (all of the format's if that would leave none)."""
    own = {k: v for k, v in DEVICES.items() if k in (FORMATS.get(fmt) or {}).get("devices", DEVICES)}
    fresh = set(allowed(DEVICES, "device", slug))
    return {k: v for k, v in own.items() if k in fresh} or own


def allowed_media(slug: str = "") -> dict:
    """Media not used by the last episode (the one before is fair game: a medium is a chapter, not the episode)."""
    last = set()
    for e in [e for e in history() if e.get("slug") != slug][-1:]:
        last |= set(e.get("media") or [])
    return {k: v for k, v in MEDIA.items() if k not in last} or dict(MEDIA)


# ---------------------------------------------------------------- what the writer is told

def outline_brief(slug: str = "") -> str:
    """The outline stage's part of the brief: choose a format, a device, a delivery, the hook, intro and ending types,
    and which chapters (if any) are told in another medium."""
    fm = allowed(FORMATS, "format", slug)
    dv = allowed(DELIVERY, "delivery", slug)
    hk = allowed(HOOKS, "hook_type", slug)
    ex = allowed(INTRO_EXTRAS, "intro_type", slug)
    en = allowed(ENDINGS, "ending_type", slug)
    md = allowed_media(slug)
    return (
        "- The format (the container the story is told in, so no two episodes look like the same video with a new story "
        "in it; the recent ones used the others): choose the one that suits this story:\n"
        + "".join(f"  {k}: {v['pitch']}. Uses mostly {', '.join(v['graphics'])}"
                  f"{'; scenes about ' + str(round(v['scene_share'] * 100)) + '% of the narration'}; its device: {' or '.join(allowed_devices(k, slug))}\n" for k, v in fm.items())
        + "  The format's graphics and board items replace the default mix in the visuals section: use only what it lists "
          "(plus photos, notes and the chapter and title cards), and its share of 3D scenes.\n"
        + "- The device: one signature on-screen element that exists only in this episode, a small piece in a corner that "
          "changes at every chapter and tells the story's running number or tension. Choose one of the kinds "
          "listed with the format you chose: "
        + "; ".join(f"{k} ({v})" for k, v in DEVICES.items())
        + ". Give it a label and one stop per chapter: {\"kind\":\"meter\",\"label\":\"CASH LEFT\",\"stops\":"
          "[{\"chapter\":1,\"level\":0.9,\"text\":\"$4.1B\"}, ...]} where level is 0 to 1 (for a counter it only sets "
          "the size; for a clock it is the fraction of a full turn) and text is what is written on it (up to 12 characters, "
          "true to the fact sheet).\n"
        + "- The narrator's delivery (one voice, a different way of reading it): "
        + "; ".join(f"{k} ({v['register']})" for k, v in dv.items())
        + ". Write the whole script in that register. Each chapter may also set \"pace\": slow, steady or brisk "
          "(slow for a moment that should land, brisk for a rush); its \"words\" count is adjusted automatically so the "
          "episode keeps its length.\n"
        + "- The hook's type (it still states the title's claim at once, only the shape differs): "
        + "; ".join(f"{k}: {v}" for k, v in hk.items()) + ".\n"
        + "- The intro's extra line (the second line) is about: " + "; ".join(f"{k}: {v}" for k, v in ex.items()) + ".\n"
        + "- The ending's type: " + "; ".join(f"{k}: {v}" for k, v in en.items()) + ".\n"
        + "- Media: at most two chapters, never the intro, may have one moment (one or two lines in a row, never the "
          "whole chapter) shown in another medium when the story has a moment that fits it: "
        + "; ".join(f"{k}: {v}" for k, v in md.items())
        + ". Mark such a chapter with \"medium\": the kind. Most episodes have one or none.\n"
        + "- Time: give each chapter that is set in a particular year \"year\": 1987 (its main year; leave it out for "
          "recent or timeless chapters). Chapters before 2000 get the picture of their time automatically (silent film, "
          "film, VHS).\n"
        + "- Archival footage: where a real clip of the period or place would carry a line better than a photo (a 1950s "
          "supermarket, a rocket launch, an old factory floor), a beat's shot may be {\"kind\": \"footage\", "
          "\"query\": \"what to search for in the Internet Archive's public-domain films\", \"caption\": \"short\"}; "
          "at most five in an episode, only where the story is before about 1990 or concerns a place, a process or a "
          "machine. It becomes a board photo if nothing is found.\n"
        + 'Add to the reply JSON: "format":"' + "|".join(fm) + '","device":{...},"delivery":"' + "|".join(dv)
        + '","hook_type":"' + "|".join(hk) + '","intro_type":"' + "|".join(ex) + '","ending_type":"' + "|".join(en) + '".\n')


def chapter_brief(script: dict) -> str:
    """What every chapter's writer is told about the episode's format, delivery and media (the outline has them)."""
    fm = FORMATS.get(script.get("format") or "")
    out = ""
    if fm:
        out += (f"FORMAT: {script['format']}: {fm['pitch']}. Visual rules for this episode: graphics only from "
                f"{', '.join(fm['graphics'])}; board items beside photos and notes only from {', '.join(fm['items'])}; "
                f"about {round(fm['scene_share'] * 100)}% of the narration in 3D scenes (the format's share replaces the "
                f"15% and the one-beat-in-five limit above"
                + (f"; sets that fit: {', '.join(fm['sets'])}" if fm["sets"] else "")
                + f"). Show: {fm['show']}.\n")
    dv = DELIVERY.get(script.get("delivery") or "")
    if dv:
        out += f"DELIVERY: {script['delivery']}: write it {dv['register']}.\n"
    dev = script.get("device")
    if isinstance(dev, dict) and dev.get("kind") in DEVICES:
        out += (f"DEVICE: the episode's {dev['kind']} reads \"{dev.get('label', '')}\" and changes at each chapter; "
                f"the narration never mentions it (no 'watch the {dev['kind']}', no 'the money in the {dev['kind']}'): it comes up on "
                "its own for a few seconds where the corner is free, so it may not be on screen when a line is said.\n")
    out += ("MEDIA kinds a chapter marked with \"medium\" has one moment in (one or two beats in a row, never more): "
            + "; ".join(f"{k}: " + v for k, v in MEDIA.items()) + ".\n"
            "  thread: {\"kind\":\"thread\",\"title\":\"optional\",\"contact\":\"who the phone belongs to\",\"messages\":[{\"from\":\"name\",\"me\":false,\"text\":\"up to 14 words\",\"on\":\"word\"}]} (2-6 messages)\n"
            "  broadcast: {\"kind\":\"broadcast\",\"channel\":\"NEWS 24\",\"headline\":\"up to 10 words\",\"ticker\":[\"short crawl line\"],\"anchor\":\"optional name\",\"lines\":[{\"text\":\"chyron line\",\"on\":\"word\"}]}\n"
            "  desktop: {\"kind\":\"desktop\",\"os\":\"win98\",\"title\":\"window title\",\"windows\":[{\"title\":\"Inbox\",\"lines\":[\"short line\"],\"button\":\"OK\",\"on\":\"word\"}]} (1-3 windows, each up to 5 short lines)\n"
            "  comic: {\"kind\":\"comic\",\"panels\":[{\"caption\":\"up to 12 words\",\"balloon\":\"optional up to 8 words\",\"icon\":ICON,\"on\":\"word\"}]} (3-4 panels)\n"
            "  footage: {\"kind\":\"footage\",\"query\":\"search\",\"caption\":\"optional\"}\n")
    return out


# ---------------------------------------------------------------- length-neutral pace

def base_rate() -> int:
    """config.RATE (TTS_RATE) as a number: the pace WORDS_PER_MINUTE is for, which each delivery is a little off."""
    from . import config
    m = re.fullmatch(r"\s*([+-]?\d+)\s*%\s*", str(config.RATE))
    return int(m[1]) if m else BASE_RATE


def rate_of(script: dict, chapter: int = 0) -> tuple:
    """(rate percent, pitch Hz, longest pause seconds) the narrator reads a chapter with."""
    d = DELIVERY.get(script.get("delivery") or "")
    if not d:
        return None
    chs = script.get("chapters") or []
    step = PACE_STEP.get(str((chs[chapter] if chapter < len(chs) else {}).get("pace") or "steady").lower(), 0)
    return base_rate() + d["rate"] - BASE_RATE + step, d["pitch"], d["pause"]


def speed_factor(rate: int) -> float:
    """How much faster than the default pace a rate reads: the words a chapter needs to fill the same time."""
    return (100 + rate) / (100 + base_rate())


def compensate(script: dict) -> None:
    """Chapter word counts scaled so every chapter fills the time it was planned for at the default pace: a brisk
    chapter gets more words, a slow one fewer, and the episode's length does not move."""
    from .config import TTS_PROVIDER
    if TTS_PROVIDER != "edge":   # the delivery's rate is only read by Edge: an ElevenLabs chapter speaks at its usual pace
        return
    for ci, ch in enumerate(script.get("chapters") or []):
        r = rate_of(script, ci)
        if r and isinstance(ch.get("words"), (int, float)):
            ch["words"] = max(40, round(ch["words"] * speed_factor(r[0])))


def tag_for(script: dict, chapter: int) -> str:
    """What a chapter's voiced take is stamped with beyond the global settings ('' for the default delivery)."""
    r = rate_of(script, chapter)
    return f" r{r[0]} p{r[1]} m{r[2]}" if r else ""


# ---------------------------------------------------------------- era

def era_for_year(year) -> str:
    m = re.search(r"(?<!\d)(1\d{3}|20\d\d)(?!\d)", str(year))   # (1987, "1950s", "the late 1950s", "July 1969"; 0 or 87 is no year)
    if not m:
        return ""
    y = int(m[1])
    if y < 1930:
        return "silent"
    if y < 1970:
        return "film"
    if y < 2000:
        return "vhs"
    return ""


def eras(script: dict) -> dict:
    """{chapter index: era} for the chapters that have one (a chapter's own "era" wins over its "year")."""
    out = {}
    for ci, ch in enumerate(script.get("chapters") or []):
        e = ch.get("era") if ch.get("era") in ("silent", "film", "vhs") else era_for_year(ch.get("year"))
        if e and ci > 0:
            out[ci] = e
    return out


# Every filter takes the timeline option, so one chain grades only the beats it is told to.
ERA_FILTERS = {
    "silent": ["colorchannelmixer=.3:.59:.11:0:.3:.59:.11:0:.3:.59:.11:0:enable='{e}'",
               "eq=contrast=1.22:brightness=-0.03:enable='{e}'",
               "noise=alls=24:allf=t:enable='{e}'"],
    "film": ["colorchannelmixer=.55:.55:.15:0:.30:.62:.14:0:.2:.42:.2:0:enable='{e}'",
             "eq=contrast=1.08:saturation=0.85:enable='{e}'",
             "noise=alls=16:allf=t:enable='{e}'"],
    "vhs": ["rgbashift=rh=-4:bh=4:enable='{e}'",
            "eq=saturation=1.3:contrast=1.06:enable='{e}'",
            "noise=alls=14:allf=t:enable='{e}'",
            "drawgrid=w=0:h=4:t=1:c=black@0.16:enable='{e}'"],
}


def era_filter(spans: list) -> str:
    """ffmpeg filters (with a leading comma, or '') grading [(era, start seconds, end seconds)] of a segment."""
    out = ""
    for era, a, b in spans:
        if era not in ERA_FILTERS or b <= a:
            continue
        e = f"between(t,{a:.3f},{b:.3f})"
        out += "".join("," + f.format(e=e) for f in ERA_FILTERS[era])
    return out


# ---------------------------------------------------------------- holding shots to the format

def format_of(script: dict) -> dict | None:
    return FORMATS.get(script.get("format") or "")


def scene_share(script: dict, default: float) -> float:
    f = format_of(script)
    return f["scene_share"] if f else default


def graphic_to_board(shot: dict, say: str) -> dict:
    """A graphic as board evidence: a timeline or chart keeps its data, anything else is its title or the line's words."""
    from . import shots
    k, items = shot.get("kind"), []
    if k == "timeline":
        ev = [[str(e.get("date", "")), str(e.get("text", ""))] for e in shots._dicts(shot.get("events"))]
        ev = ev if len(ev) <= 6 else []
        if 2 <= len(ev) == len(shots._dicts(shot.get("events"))):   # never cut short: a longer one stays a graphic
            items.append({"type": "timeline", "events": ev})
    elif k == "chart":
        pts = [[str(p.get("label", "")), p.get("value")] for p in shots._dicts(shot.get("points")) if shots.num(p.get("value"), None) is not None]
        if 2 <= len(pts) <= 8 and len(pts) == len(shots._dicts(shot.get("points"))) and not shot.get("notes"):   # its notes would be lost
            items.append({"type": "chart", "title": shot.get("title", ""), "points": pts,
                          "prefix": shot.get("prefix", ""), "suffix": shot.get("suffix", "")})
    if items:
        return {"kind": "board", "items": items}
    title = shots._short(shot.get("title") or shot.get("heading"), 60)
    if title:
        return {"kind": "board", "items": [{"type": "note", "text": title}]}
    return shots.fallback({"kind": "board"}, say, {})


MEDIA_BEATS = 2   # a medium is a moment (one or two lines), not a chapter: a whole chapter of it was too long


def _media_words(shot: dict) -> str:
    """A media shot's main words, for the board note that replaces it."""
    k = shot.get("kind")
    first = lambda xs, f: next((str(x.get(f) or "") for x in xs or [] if isinstance(x, dict) and x.get(f)), "")
    return {"broadcast": str(shot.get("headline") or "") or first(shot.get("lines"), "text"),
            "thread": first(shot.get("messages"), "text"), "desktop": first(shot.get("windows"), "title"),
            "comic": first(shot.get("panels"), "caption")}.get(k, "")


def _media_rows(shot: dict) -> list:
    """What a media shot says, line by line, each with the word it comes in on: [{"text", "on"?}]."""
    from . import shots
    rows = []
    for x in shot.get({"broadcast": "lines", "thread": "messages", "desktop": "windows", "comic": "panels"}.get(shot.get("kind"), "")) or []:
        if not isinstance(x, dict):
            continue
        said = [str(t).strip() for t in shots._texts(x.get("lines"))[:2] if isinstance(t, str) and t.strip()] if shot["kind"] == "desktop" else []
        text = ": ".join([str(x.get("title")).strip()] * bool(x.get("title")) + [", ".join(said)]) if said else \
            str(x.get("text") or x.get("caption") or x.get("title") or "").strip()   # (a window is what it says, not "Inbox")
        if text and shot["kind"] == "thread" and x.get("from"):
            text = f"{x['from']}: {text}"
        if text:
            rows.append({"text": text, **({"on": x["on"]} if x.get("on") else {})})
    return rows


# a sum of money or a percentage, as written on screen ("$650M", "-60.6%", "$1.3 billion"); a bare number may be a date
_FIGURE = re.compile(r"(?<![\w.,$])([-+\u2212]?)([$\u20ac\u00a3]?)(\d[\d,]*(?:\.\d+)?)(%|[KMBT]\b|[ -](?:thousand|million|billion|trillion)\b)?(?![\w%]|[.,]\d)", re.I)


# the first half of a range, or of a choice, whose figure comes after it ("5-10%", "5 to 10%", "3 or 4%")
_RANGE = re.compile(r"\d[\d,.]*\s*(?:-|\u2013|\u2014|/|to\b|or\b|and\b)\s*$", re.I)


def _figure_item(text: str, label: str, **timing) -> dict | None:
    """A board number from the one sum or percentage in a line, or None (none there, several, or a range: which one is
    meant?). label: used when it names the same figure; else the line's own other words, so a number is never put under
    a headline about something wider (one company's fall under "stocks plunge"); the whole line when the figure stands in
    the middle of a sentence ("Fees of on each sale" is no label)."""
    text = str(text or "")
    hits = [m for m in _FIGURE.finditer(text) if m[2] or (m[4] or "") == "%"]
    if len(hits) != 1 or re.match(r"\s*(?:-|\u2013|to\b)\s*[$\u20ac\u00a3]?\d", text[hits[0].end():]) or _RANGE.search(text[:hits[0].start()]):
        return None
    m = hits[0]
    minus = re.search(r"\bminus\s*$", text[:m.start()], re.I)
    bare = lambda x: x[0].strip("-+\u2212 ").lower()
    named = next((x for x in _FIGURE.finditer(label) if bare(x) == bare(m)), None)   # the figure in the label itself
    of, at = (label, named) if named else (text, m)
    left, right = re.sub(r"\bminus\s*$", "", of[:at.start()], flags=re.I).rstrip(), re.sub(r"^\+", "", of[at.end():])
    clean = (not left or left[-1] in ":,-") and (not right.strip() or right[0] in " :,.")
    own = " ".join(f"{left.rstrip(' :,-')} {right.lstrip(' :,.-')}".split())
    label = own if clean and (own or named) else of.strip() if not clean else label   # (big above it: not said again)
    digits, unit = m[3].replace(",", ""), (m[4] or "").replace("-", " ")
    out = {"type": "number", "value": float(digits) if "." in digits else int(digits), "prefix": m[2], "suffix": (unit if len(unit) > 1 else unit.upper()) + "+" * (text[m.end():m.end() + 1] == "+"),
           "label": label, **timing}
    if minus or m[1] in ("-", "\u2212"):
        out["value"] = -out["value"]
    if "." in digits:
        out["decimals"] = len(digits.split(".")[1])
    return out


def _lone(shot) -> str:
    """The type of a board's only item ('' for anything else): what makes two beats in a row look the same."""
    items = (shot or {}).get("items") or [] if (shot or {}).get("kind") == "board" else []
    return str(items[0].get("type") or "") if len(items) == 1 and isinstance(items[0], dict) else ""


def _media_board(shot: dict, before: str, numbers: bool) -> dict | None:
    """A media shot's content as board evidence: its figure as a big number, or its lines as a list, whichever the
    beat before (its lone item's type) didn't just show. None when it has neither."""
    from . import shots
    head, rows = shots._short(_media_words(shot), 60), _media_rows(shot)
    number = next((n for n in (_figure_item(r["text"], head, **({"on": r["on"]} if r.get("on") else {})) for r in rows) if n), None) if numbers else None
    lines = {"type": "list", "title": head, "items": [{**r, "mark": "none"} for r in rows[:5]]} if len(rows) > 1 else None   # (statements: a tick would call them done)
    if lines and lines["title"].rstrip("…").lower() in rows[0]["text"].lower():   # (a thread's first message was its title and, after a name, its first row)
        lines["title"] = ""
    order = (lines, number) if before == "number" else (number, lines)
    item = next((x for x in order if x), None)
    return {"kind": "board", "items": [item]} if item else None


NOTE_ROW = 2   # beats in a row that may show nothing but one written note


def break_note_rows(beats: list, numbers: bool = True) -> list:
    """A run of beats that each show one lone note is a run of the same card (seven in a row, 45 seconds, in one
    chapter). Every second one that names a sum or a percentage shows it as a big number instead, with its words
    under it. [(beat index, note)]; beats changed in place."""
    out, before, run = [], "", 0
    for bi, b in enumerate(beats):
        t = _lone(b.get("shot"))
        if t == "note" and before == "note" and numbers:
            it = b["shot"]["items"][0]
            n = _figure_item(it.get("text"), str(it.get("text") or ""), **{k: it[k] for k in ("on", "at") if k in it})
            if n:
                b["shot"], t = {**b["shot"], "items": [n]}, "number"
                out.append((bi, "a second lone note in a row -> its number"))
        run = run + 1 if t == "note" else 0
        if run == NOTE_ROW + 1:
            print(f"  shots: more than {NOTE_ROW} lone notes in a row from {b.get('id') or bi}", flush=True)
        before = t
    return out


def cap_media(beats: list, numbers: bool = True) -> list:
    """Keeps a chapter's media shots to one run of at most MEDIA_BEATS beats in a row (the first); any other media
    beat's content goes on the board: its figure, its lines as a list, else a note of its main words (numbers: whether
    the format shows numbers). [(beat index, note)] for what was changed; beats changed in place."""
    from . import shots
    out, run, done = [], 0, False
    for bi, b in enumerate(beats):
        sh = b.get("shot") or {}
        if sh.get("kind") not in MEDIA_KINDS:
            done = done or run > 0
            continue
        if not done and run < MEDIA_BEATS:
            run += 1
            continue
        done = True
        rows = _media_rows(sh)
        words = shots._short(rows[0]["text"] if sh["kind"] == "desktop" and rows else _media_words(sh), 60)
        board = _media_board(sh, _lone(beats[bi - 1].get("shot")) if bi else "", numbers)
        b["shot"] = board if board else {"kind": "board", "items": [{"type": "note", "text": words}]} if words \
            else shots.fallback({"kind": "board"}, str(b.get("say") or ""), {})
        out.append((bi, f"{sh['kind']} past its {MEDIA_BEATS} beats -> board"))
    return out


def _as_note(it: dict) -> str:
    """A board item's whole content as a note's text, or '' when a note would lose some of it (a list's rows, a
    compare's sides, a chart's points): those are kept as they are. A number keeps its figure and its label."""
    from . import shots
    t = it.get("type")
    if t == "number":
        v = shots.num(it.get("value"), None)
        if v is None:
            return ""
        d = int(shots.num(it.get("decimals"), 0) or 0)
        fig = f"{it.get('prefix', '')}{v:,.{d}f}{it.get('suffix', '')}"
        text = f"{fig}: {it['label']}" if it.get("label") else fig
        return text if len(text) <= 60 else ""
    # (a sticky's speaker, an article's outlet and headline, and a strike's crossing-out would be lost on a note)
    if t == "stamp" or (t == "sticky" and not it.get("by")):
        text = shots._text_of(it)
        return text if text and len(text) <= 60 else ""
    return ""


def shows_numbers(script: dict) -> bool:
    """Whether the episode's format uses board numbers (enforce turns them into notes when it doesn't)."""
    f = format_of(script)
    return not f or "number" in f["items"]


def enforce(shot: dict, script: dict, say: str, notes: list) -> dict:
    """The shot held to the episode's format: a graphic or board item the format doesn't use becomes the nearest
    thing it does (a note, a board timeline or chart). Media kinds, footage and scenes are left alone."""
    f = format_of(script)
    if not f or not isinstance(shot, dict):
        return shot
    from . import shots
    k = shot.get("kind")
    if k in ("scene", "footage") + MEDIA_KINDS:
        return shot
    if k in shots.GRAPHIC_KINDS:
        if k in f["graphics"]:
            return shot
        board = graphic_to_board(shot, say)
        if not any(it.get("type") in ("timeline", "chart") for it in board.get("items") or []):
            return shot   # only a timeline or chart keeps its data on the board: a flow, map or stack would become a bare title
        notes.append(f"format {script['format']}: {k} -> board")
        return board
    keep = ALWAYS_ITEMS | set(f["items"])
    items, changed = [], False
    for it in shot.get("items") or []:
        if isinstance(it, dict) and it.get("type") not in keep:
            text = _as_note(it)
            if text:   # only an item whose whole content fits a note is turned into one; anything else stays as it is
                changed = True
                notes.append(f"format {script['format']}: {it.get('type')} -> note")
                items.append({"type": "note", "text": text, **{x: it[x] for x in ("on", "at") if x in it}})
                continue
        items.append(it)
    return {**shot, "items": items} if changed and items else shot


# ---------------------------------------------------------------- the same pose, the same angle

# only calm, neutral poses: the line decides whether anyone is shocked or despairing, never a hash of the beat's id
POSES_MORE = ("think", "point", "lean", "present", "clasp", "pockets", "crossed", "nod")
MOVES_ROTATE = ("push", "pull", "orbit", "pan_left", "pan_right", "crane_up", "crane_down")


def _h(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def vary_scene(shot: dict, slug: str, bid: str, notes: list) -> dict:
    """A scene whose people never change pose, and whose camera does what every other scene's does, gets a pose change
    and a different move (chosen from the beat's id, so the same shot always gets the same one)."""
    if shot.get("kind") != "scene":
        return shot
    shot = dict(shot)
    cast = [dict(a) for a in shot.get("cast") or [] if isinstance(a, dict)]
    changed = False
    for j, a in enumerate(cast):
        if not a.get("then") and not a.get("walk") and a.get("pose") in (None, "stand") and len(cast) <= 3:
            pose = POSES_MORE[_h(slug, bid, j) % len(POSES_MORE)]
            a["pose"] = pose
            changed = True
    if changed:
        shot["cast"] = cast
        notes.append("scene: the people held a stand, so they got a pose")
    cam = dict(shot.get("camera") or {})
    if not cam.get("move"):
        cam["move"] = MOVES_ROTATE[_h(slug, bid, "m") % len(MOVES_ROTATE)]
        shot["camera"] = cam
        notes.append(f"scene: camera move {cam['move']}")
    return shot


# ---------------------------------------------------------------- titles

TITLE_STOP = {"how", "why", "what", "the", "a", "an", "of", "for", "to", "in", "on", "and", "or", "is", "are", "with",
              "its", "that", "this", "from", "was", "were", "did", "does",
              # the title rules ask for these in every title ("$5 Billion", "in 48 Hours"): they never wear out
              "hundred", "thousand", "million", "billion", "trillion", "minutes", "hours", "days", "weeks", "months", "years",
              "minute", "hour", "day", "week", "month", "year", "night", "one"}


def overused_title_words(titles: list, n: int = 4) -> list:
    """Words that appear in two or more of the last n titles (the channel's own frame, which wears out)."""
    seen = {}
    for t in titles[-n:]:
        for w in set(re.findall(r"[a-z]{3,}", str(t).lower())):
            seen[w] = seen.get(w, 0) + 1
    return sorted(w for w, c in seen.items() if c >= 2 and w not in TITLE_STOP)


# ---------------------------------------------------------------- audio palette (one voice, no silent chapters)

ROOM_TONES = {   # a barely-there bed under the narration: colour of the noise, band, level (dB)
    "paper_room": ("pink", 180, 3800, -52),
    "night_office": ("brown", 60, 900, -48),
    "street_air": ("pink", 120, 2400, -51),
    "studio_hush": ("white", 2500, 9000, -58),
}


def _pick(slug: str, salt: str, n: int) -> int:
    return int(hashlib.sha1(f"{slug}:{salt}".encode()).hexdigest(), 16) % n


def sfx_palette(slug: str) -> dict:
    """This episode's sound effects: which recording each folder starts on, a gain nudge per effect
    (so one episode's stamps are heavier and another's whooshes are airier), and one accent effect
    played down so the palette differs. Seeded by the slug, so a re-render sounds the same."""
    kinds = ("whoosh", "slap", "stamp", "scratch", "pin", "impact", "typewriter", "cash", "click", "flash")
    gain = {k: (.8, .9, 1.0, 1.1, 1.2)[_pick(slug, "g" + k, 5)] for k in kinds}
    quiet = kinds[_pick(slug, "quiet", len(kinds))]
    gain[quiet] *= .55
    return {"offset": _pick(slug, "offset", 7), "gain": gain}


def room_tone(slug: str) -> tuple:
    """(name, colour, low_hz, high_hz, dB) of this episode's room tone."""
    name = sorted(ROOM_TONES)[_pick(slug, "room", len(ROOM_TONES))]
    colour, lo, hi, db = ROOM_TONES[name]
    return name, colour, lo, hi, db
