"""Google Cloud APIs called with an API key: Text-to-Speech (a fallback voice) and Cloud Vision
(checking thumbnails for garbled text and other companies' logos).

GOOGLE_CLOUD_API_KEY, or YOUTUBE_API_KEY if that key is allowed to call these APIs too.
Both need billing turned on in the Google Cloud project; this project stays inside the free
monthly allowances (Vision: 1,000 units per feature; Text-to-Speech Chirp 3 HD: 1 million
characters), and the hard limits are quota caps set in the console (the private repo's setup notes).
"""
import base64
import json
import os
import urllib.request
from pathlib import Path

GOOGLE_VOICE = os.getenv("GOOGLE_VOICE", "en-US-Chirp3-HD-Charon")
VISION_PER_RUN = int(os.getenv("VISION_PER_RUN", "6"))   # thumbnails checked per episode (2 units each)


def key() -> str:
    return os.getenv("GOOGLE_CLOUD_API_KEY") or os.getenv("YOUTUBE_API_KEY") or ""


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(f"{url}?key={key()}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def speak(text: str, out: Path, rate: str = "+20%") -> Path:
    """MP3 of the text in GOOGLE_VOICE. rate is Edge-style ('+20%'); Google takes 0.25-4.0."""
    pct = float(str(rate).strip().rstrip("%") or 0)
    reply = _post("https://texttospeech.googleapis.com/v1/text:synthesize", {
        "input": {"text": text[:4800]},
        "voice": {"languageCode": GOOGLE_VOICE[:5], "name": GOOGLE_VOICE},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": round(1 + pct / 100, 2)}})
    Path(out).write_bytes(base64.b64decode(reply["audioContent"]))
    return Path(out)


def text_and_logos(image: Path) -> dict:
    """What Cloud Vision finds in an image: {"text": [...], "logos": [...]} (2 units)."""
    content = base64.b64encode(Path(image).read_bytes()).decode()
    reply = _post("https://vision.googleapis.com/v1/images:annotate", {"requests": [{
        "image": {"content": content},
        "features": [{"type": "TEXT_DETECTION", "maxResults": 10}, {"type": "LOGO_DETECTION", "maxResults": 5}]}]})
    r = (reply.get("responses") or [{}])[0]
    if r.get("error"):
        raise RuntimeError(r["error"].get("message", "Vision error"))
    words = [t["description"] for t in r.get("textAnnotations", [])[1:]]   # [0] is all the text joined
    logos = [(l["description"], round(l.get("score", 0), 2)) for l in r.get("logoAnnotations", [])]
    return {"text": words, "logos": logos}
