"""Audio tags for the narration (ElevenLabs eleven_v4 / eleven_v3 only).

A tag is a word in square brackets placed right before the words it colours: "[short pause] And then
Blockbuster said no." The model performs it instead of speaking it. The script's "say" lines stay
plain (captions, the video description and picture timing all read them); the tagged copy is made here
at voicing time, sent to ElevenLabs, and kept in audio/delivery.json so a re-voice reuses it.

Claude (the light model) picks where a few tags go in each chapter. Its answer is kept only if
  - taking the tags back out gives exactly the original words and punctuation,
  - every tag is on the allowed list below,
  - there are not too many (about one for every 25 words at most).
Otherwise that line is voiced plain: tags are a nicety, never a reason for an episode to fail.
"""
import json
import re

from . import llm
from .config import DELIVERY_SFX

TAG = re.compile(r"\s*\[[^\[\]]{1,40}\]\s*")
# From ElevenLabs' own tag picker. Left out: character voices (witch, drunken, sleepy), humming, singing, yawning,
# sniffling, coughing, panting, gasping, weak, bored, angry: they don't fit a documentary narrator.
TONE = {"short pause", "pause", "long pause", "slowly", "softly", "whispering", "curious", "serious", "warmly",
        "dramatically", "surprised", "cautiously", "thoughtful", "excited", "tired", "playful", "menacing"}
VOCAL = {"clears throat", "sighing", "chuckling", "scoffing", "sharp exhale"}   # a narrator's small human moments
SFX = {"keyboard typing", "echoing", "knocking on door", "bell ringing", "phone ringing", "dog barking",
       "crowd cheering", "applause", "rain falling", "drum roll", "heartbeat", "engine starting"}
MAX_SFX_PER_CHAPTER = 2   # sounds are baked into the voice track, so they stay rare
MAX_PER_WORDS = 25
MODELS = ("eleven_v4", "eleven_v3")


def allowed() -> set:
    return TONE | VOCAL | (SFX if DELIVERY_SFX else set())


def _system() -> str:
    sfx = ("""
- Sound effects ([""" + "], [".join(sorted(SFX)) + """]): only where the narration itself names that sound
  ("the phone rang" gets [phone ringing] right before it, the opening bell gets [bell ringing]). Never as
  decoration. At most """ + str(MAX_SFX_PER_CHAPTER) + """ in a chapter, and most chapters get none.""") if DELIVERY_SFX else ""
    return """You direct the delivery of a faceless YouTube business documentary read aloud by one narrator
(ElevenLabs). You add audio tags to the narration and change nothing else.

A tag is a word or two in square brackets placed right before the words it colours, and it holds until the
next tag. Allowed tags only:
- Pauses and tone: """ + ", ".join(f"[{t}]" for t in sorted(TONE)) + """.
- Small human moments, very rarely (a wry beat, not a laugh track): """ + ", ".join(f"[{t}]" for t in sorted(VOCAL)) + "." + sfx + """

Rules:
- Keep every word, number and punctuation mark exactly as given. Only insert tags.
- Be sparing: documentary narration is calm and steady. At most one tag for every """ + str(MAX_PER_WORDS) + """ words,
  and most lines get none. Use a tag where a real narrator would change delivery: a [short pause] before a
  turn or a reveal ("But then..."), [pause] before the line that lands a chapter, [slowly] or [softly] for a
  heavy fact, [curious] for a question, [scoffing] for a claim the story is about to knock down. Don't tag
  every sentence and don't stack tags.
- Never put a tag inside a quote.
- Reply with JSON only."""


def strip(text: str) -> str:
    """The text without its tags (single spaces where a tag was)."""
    return re.sub(r"\s{2,}", " ", TAG.sub(" ", text)).strip()


def _sfx_count(tagged: str) -> int:
    return sum(t.strip().lower() in SFX for t in re.findall(r"\[([^\[\]]{1,40})\]", tagged))


def _ok(plain: str, tagged: str) -> bool:
    tags = re.findall(r"\[([^\[\]]{1,40})\]", tagged)
    if any(t.strip().lower() not in allowed() for t in tags):
        return False
    if "[" in strip(tagged) or "]" in strip(tagged):
        return False
    if strip(tagged) != re.sub(r"\s{2,}", " ", plain).strip():
        return False
    return len(tags) <= max(1, len(plain.split()) // MAX_PER_WORDS + 1)


CLOSING_TAGS = "[pause] [slowly] [softly]"


def closing(text: str) -> str:
    """The episode's last line, delivered as the end: a beat of quiet, then the final sentence slow and soft, so it
    falls and comes to rest (no tag of Claude's own in that sentence, which the tags here would only fight)."""
    # (not after "Dr.", "U.S." or an initial: that put the pause in the middle of the last sentence)
    sentences = re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"'”’)]))(?<!\b[A-Z]\.)(?<!\b(?:Mr|Ms|Dr|St|Jr|Sr|vs)\.)"
                         r"(?<!\b(?:Mrs|Inc|Ltd)\.)(?<!\b(?:Corp|Prof)\.)\s+(?![a-z])", text.strip())
    last = TAG.sub(" ", sentences[-1]).strip()
    return " ".join(sentences[:-1] + [f"{CLOSING_TAGS} {last}"]).strip()


def tag_chapters(ep, chapters: dict) -> dict:
    """{chapter: [(beat_id, plain_text)]} -> {beat_id: tagged text} for the beats that got a tag.
    Saved in audio/delivery.json keyed by the plain text, so unchanged lines never ask Claude twice."""
    path = "audio/delivery.json"
    saved = ep.load(path) if ep.has(path) else {}
    out, dirty = {}, False
    llm.STAGE["name"] = "delivery"
    for ci, items in chapters.items():
        todo = [(b, t) for b, t in items if saved.get(b, {}).get("plain") != t]
        if todo:
            payload = [{"line": i, "say": t} for i, (_, t) in enumerate(items)]
            try:
                ans = llm.ask_json(_system(), f"Chapter {ci}, one line per beat:\n" + json.dumps(payload, ensure_ascii=False, indent=1)
                                   + '\n\nReply: {"lines":[{"line":0,"say":"the line with tags inserted"}]}', light=True)
                new = {int(x["line"]): str(x.get("say") or "").strip() for x in ans.get("lines") or []
                       if isinstance(x, dict) and re.fullmatch(r"\s*\d+\s*", str(x.get("line")))}
            except Exception as e:
                print(f"  delivery: chapter {ci} voiced plain ({str(e)[:100]})", flush=True)
                new = {}
            sfx = 0
            for i, (b, t) in enumerate(items):
                cand = new.get(i, "")
                good = bool(cand) and cand != t and _ok(t, cand)
                n = _sfx_count(cand) if good else 0
                if good and sfx + n > MAX_SFX_PER_CHAPTER:
                    good = False
                sfx += n if good else 0
                saved[b] = {"plain": t, "tagged": cand if good else ""}
            dirty = True
        for b, t in items:
            if saved.get(b, {}).get("tagged"):
                out[b] = saved[b]["tagged"]
    if dirty:
        ep.save(path, saved)
        n = sum(len(re.findall(r"\[", v)) for v in out.values())
        print(f"  delivery: {n} tags in {len(out)} of {sum(len(i) for i in chapters.values())} lines", flush=True)
    return out
