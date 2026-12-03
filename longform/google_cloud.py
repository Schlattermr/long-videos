"""Cloud Vision, called with an API key: checks generated thumbnails for garbled text and other
companies' logos.

GOOGLE_CLOUD_API_KEY, or YOUTUBE_API_KEY if that key is allowed to call Vision too. Google
serves Vision only with billing turned on in the project (free up to 1,000 units per feature a
month); without it every call is refused, and the pipeline stops trying for the rest of the run.
"""
import base64
import json
import os
import urllib.request
from pathlib import Path

VISION_PER_RUN = int(os.getenv("VISION_PER_RUN", "6"))   # thumbnails checked per episode (2 units each)


def key() -> str:
    return os.getenv("GOOGLE_CLOUD_API_KEY") or os.getenv("YOUTUBE_API_KEY") or ""


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(f"{url}?key={key()}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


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
