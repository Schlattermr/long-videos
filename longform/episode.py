"""An episode is a folder: episodes/<slug>/. Every stage writes its result there, so a run that
fails can be started again and picks up at the first stage that hasn't finished.

  topic.json      what the episode is about and why it should work
  research.json   the sourced fact sheet
  script.json     chapters -> beats (narration + the visual for each), titles, thumbnail
  audio/          narration per beat, and timing.json
  media/          downloaded photos and their credits
  clips/          one MP4 per beat
  final/          episode.mp4, thumbnail.png, description.txt, captions.srt, meta.json
"""
import json
import re
from pathlib import Path

from .config import EPISODES


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "episode"


class Episode:
    def __init__(self, slug: str):
        self.slug = slug
        self.dir = EPISODES / slug
        self.dir.mkdir(parents=True, exist_ok=True)

    def path(self, *parts) -> Path:
        p = self.dir.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def has(self, name: str) -> bool:
        return (self.dir / name).exists()

    def load(self, name: str):
        return json.loads((self.dir / name).read_text())

    def save(self, name: str, data) -> Path:
        p = self.path(name)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        tmp.replace(p)
        return p

    def beats(self):
        """[(chapter_index, beat_index, beat)] in order, from script.json. Every beat carries a
        stable "id" (given here the first time), so inserting or removing a beat later doesn't
        shift the others' voice, photo or clip."""
        script = self.load("script.json")
        if ensure_ids(script):
            self.save("script.json", script)
        return [(ci, bi, b) for ci, ch in enumerate(script["chapters"]) for bi, b in enumerate(ch["beats"])]


def _tidy(beat: dict) -> bool:
    """Fix the shapes Claude sometimes gets wrong, so no later stage trips on them: a shot that isn't
    an object, a plain string where a board item belongs (it becomes a handwritten note), and cast,
    paper or prop entries that aren't objects (dropped). Returns whether anything changed."""
    changed = False
    if not isinstance(beat.get("say"), str):   # narration is always text (None, a number or a list would break .strip())
        say = beat.get("say")
        beat["say"] = " ".join(map(str, say)) if isinstance(say, list) else ("" if say is None else str(say))
        changed = True
    shot = beat.get("shot")
    if not isinstance(shot, dict):
        beat["shot"], changed = {}, changed or shot is not None
        shot = beat["shot"]
    if not isinstance(beat.get("edit"), (dict, type(None))):
        beat.pop("edit")
        changed = True
    for key in ("items", "cast", "paper", "props"):
        v = shot.get(key)
        if v is None:
            continue
        v = v if isinstance(v, list) else [v]
        fixed = [({"type": "note", "text": x} if key == "items" and isinstance(x, str) and x.strip() else x) for x in v]
        fixed = [x for x in fixed if isinstance(x, dict) and (key != "cast" or x.get("id"))]
        if fixed != shot[key]:
            shot[key], changed = fixed, True
    return changed


def ensure_ids(script: dict) -> bool:
    taken = {b["id"] for ch in script["chapters"] for b in ch.get("beats") or [] if isinstance(b, dict) and b.get("id")}
    changed, seen = False, set()
    for ch in script["chapters"]:
        beats = [b for b in ch.get("beats") or [] if isinstance(b, dict)]
        if beats != ch.get("beats"):
            ch["beats"], changed = beats, True
        for b in beats:
            changed = _tidy(b) or changed
    for ci, ch in enumerate(script["chapters"]):
        for bi, b in enumerate(ch["beats"]):
            if not b.get("id") or b["id"] in seen:   # (two beats under one id would share a voice, a picture and a place in time)
                bid, n = f"c{ci:02d}b{bi:03d}", 0
                while bid in taken:
                    n += 1
                    bid = f"c{ci:02d}b{bi:03d}x{n}"
                b["id"] = bid
                taken.add(bid)
                changed = True
            seen.add(b["id"])
    return changed


def beat_id(ci: int, bi: int, beat: dict | None = None) -> str:
    if beat and beat.get("id"):
        return beat["id"]
    return f"c{ci:02d}b{bi:03d}"


_CUE = re.compile(r"\[\s*(?:f?\d+(?:\s*,\s*f?\d+)*|[^\]]*\b(?:pause|beat|music|sfx|silence|sigh\w*|laugh\w*|chuckl\w*|softly|slowly|"
                  r"whisper\w*|curious|serious|warmly|dramatic\w*|narrator|cut to|on screen)\b[^\]]*)\s*\]", re.I)


def spoken(say) -> str:
    """Narration as Claude wrote it, with only the words to be said: the voice is paid to read whatever is here, and
    the captions show it. Markdown, stage directions, fact ids and a "Narrator:" are taken out."""
    if isinstance(say, dict):
        say = next((say[k] for k in ("say", "text", "narration", "line") if isinstance(say.get(k), str)), "")
    if isinstance(say, list):
        say = " ".join(x for x in say if isinstance(x, str))
    t = _CUE.sub(" ", "" if say is None else str(say))
    t = re.sub(r"\s*\((?:see |fact |facts )?f\d+(?:\s*,\s*f\d+)*\)", "", t, flags=re.I)
    t = re.sub(r"[*`\[\]]+|(?<!\w)_+|_+(?!\w)|^\s*#+\s", "", t)   # (words in brackets are part of a quote: only the brackets go)
    t = re.sub(r"^\s*(?:narrator|narration|voice ?over|v\.?o\.?)\s*:\s*", "", t, flags=re.I)
    return re.sub(r"\s+([.,;:!?])", r"\1", " ".join(t.split()))


def no_line(text: str) -> bool:
    """Whether a "corrected" line is a remark about the line, not narration ("null", "(unchanged)", "No change needed.")."""
    return bool(re.fullmatch(r"\W*(?:null|none|n/?a|unchanged|(?:leave |left )?as is|no (?:changes?|corrections?|fix|tells?)(?: (?:needed|required|necessary))?|"
                             r"same(?: as (?:before|above|the original|original))?)\W*", str(text), re.I))


def num(x, default: float = 0.0) -> float:
    """A number the script gave (Claude may write 300, "300" or "about 300 words"); default if none."""
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return float(x)
    m = re.search(r"-?(?:\d+(?:\.\d+)?|\.\d+)", re.sub(r"(?<=\d),(?=\d{3}\b)", "", str(x or "")))   # ("1,200 words" is not 1)
    return float(m.group()) if m else default
