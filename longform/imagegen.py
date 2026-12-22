"""Thumbnail pictures from an image model: Cloudflare Workers AI (free daily allowance).

Needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN (a token with Workers AI read), or
CLOUDFLARE_VIA_PROXY=1 where a network secret for api.cloudflare.com adds the token.
CF_IMAGE_MODEL picks the model (default FLUX.2 klein 4B: 16:9 at 1024x576, about 100 of the free
plan's 10,000 daily neurons an image; chosen over FLUX.1 schnell, FLUX.2 dev and Lucid Origin
in a side-by-side test as the cleanest, with no garbled text, and the cheapest).

The model draws the picture only: no words, letters or logos (image models garble them).
package.py adds the words and the number.
"""
import base64
import json
import os
from pathlib import Path

MODEL = os.getenv("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-2-klein-4b"
WIDTH, HEIGHT = int(os.getenv("CF_IMAGE_WIDTH") or 1024), int(os.getenv("CF_IMAGE_HEIGHT") or 576)   # 16:9
STEPS = int(os.getenv("CF_IMAGE_STEPS") or 8)   # FLUX.1 schnell only
# The channel's thumbnail look (from research/thumbnails in the private repo: the small
# channels that break out use one polished, saturated poster image with a single visual metaphor).
STYLE = os.getenv("THUMB_STYLE") or ("glossy cinematic 3D render, dramatic rim lighting, rich saturated colours, very high "
                                 "detail, crisp edges, clean uncluttered background, one bold subject, YouTube thumbnail, "
                                 "poster composition")
NEVER = ("absolutely no text, no letters, no words, no numbers, no signs, no labels, no price tags, no logos, "
         "no watermark; any people are fictional and generic, with natural faces")


def available() -> bool:
    return bool(os.getenv("CLOUDFLARE_ACCOUNT_ID")) and (
        bool(os.getenv("CLOUDFLARE_API_TOKEN")) or os.getenv("CLOUDFLARE_VIA_PROXY") == "1")


def prompt_for(idea: str, side: str = "left") -> str:
    """The full prompt: the idea, where the subject goes (away from the words), the style, the rules."""
    away, words = ("RIGHT", "LEFT") if side != "right" else ("LEFT", "RIGHT")
    rules = (f". Composition: the main subject large and fully in frame on the {away} half, "
             f"the {words} third plain and empty. {STYLE}. {NEVER}.")
    return idea.strip().rstrip(".")[:max(0, 2048 - len(rules))] + rules   # (a long idea is cut, never the no-text rules after it)


def generate(prompt: str, out: Path, seed: int | None = None) -> Path:
    """One image for the prompt, saved as out. FLUX.2 models take a form upload with the size
    (16:9 here); FLUX.1 schnell takes JSON and makes squares. A refusal or error raises, so the
    caller falls back to another idea or kind."""
    import requests
    url = f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/ai/run/{MODEL}"
    auth = {"Authorization": f"Bearer {os.getenv('CLOUDFLARE_API_TOKEN') or 'proxy-injected'}"}
    if "flux-2" in MODEL:
        fields = {"prompt": (None, prompt[:2048]), "width": (None, str(WIDTH)), "height": (None, str(HEIGHT))}
        r = requests.post(url, headers=auth, files=fields, timeout=180)
    else:
        body = {"prompt": prompt[:2048], "steps": STEPS}
        if "lucid" in MODEL or "phoenix" in MODEL:
            body |= {"width": WIDTH, "height": HEIGHT}
            body.pop("steps")
        r = requests.post(url, headers=auth | {"Content-Type": "application/json"}, data=json.dumps(body), timeout=180)
    data = r.content
    if "json" in r.headers.get("Content-Type", "") or data[:1] == b"{":
        reply = json.loads(data)
        if not reply.get("success", r.ok):
            raise RuntimeError(f"Workers AI: {reply.get('errors')}")
        image = (reply.get("result") or {}).get("image")
        if not image:
            raise RuntimeError(f"Workers AI returned no image: {str(reply)[:200]}")
        data = base64.b64decode(image)
    elif not r.ok:
        raise RuntimeError(f"Workers AI: HTTP {r.status_code}")
    from io import BytesIO

    from PIL import Image
    Image.open(BytesIO(data)).load()   # an error page or half an image raises here, not when the thumbnail is composed
    out = Path(out)
    out.write_bytes(data)
    return out
