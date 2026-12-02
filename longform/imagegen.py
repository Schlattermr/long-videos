"""Thumbnail pictures from an image model: Cloudflare Workers AI (free daily allowance).

Needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN (a token with Workers AI read), or
CLOUDFLARE_VIA_PROXY=1 where a network secret for api.cloudflare.com adds the token.
CF_IMAGE_MODEL picks the model (default FLUX.1 schnell: 1024x1024, prompt up to 2048
characters, 4-8 steps).

The model draws the picture only: no words, letters or logos (image models garble them).
package.py adds the words and the number.
"""
import base64
import json
import os
import urllib.request
from pathlib import Path

MODEL = os.getenv("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
STEPS = int(os.getenv("CF_IMAGE_STEPS", "8"))
# The channel's thumbnail look (from research/thumbnails in the private repo: the small
# channels that break out use one polished, saturated poster image with a single visual metaphor).
STYLE = os.getenv("THUMB_STYLE", "glossy cinematic 3D render, dramatic rim lighting, rich saturated colours, very high "
                                 "detail, crisp edges, clean uncluttered background, one bold subject, YouTube thumbnail, "
                                 "poster composition")
NEVER = ("absolutely no text, no letters, no words, no numbers, no signs, no labels, no price tags, no logos, "
         "no watermark, no real person's face")


def available() -> bool:
    return bool(os.getenv("CLOUDFLARE_ACCOUNT_ID")) and (
        bool(os.getenv("CLOUDFLARE_API_TOKEN")) or os.getenv("CLOUDFLARE_VIA_PROXY") == "1")


def prompt_for(idea: str, side: str = "left") -> str:
    """The full prompt: the idea, where the subject goes (away from the words), the style, the rules."""
    return (f"{idea.strip().rstrip('.')}. The main subject large, centred and fully in frame, on a clean "
            f"background. {STYLE}. {NEVER}.")[:2048]


def generate(prompt: str, out: Path, seed: int | None = None) -> Path:
    """One image for the prompt, saved as out (JPEG or PNG bytes as the model returns them)."""
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/ai/run/{MODEL}")
    body = {"prompt": prompt[:2048], "steps": STEPS}
    if seed is not None and os.getenv("CF_IMAGE_SEED") == "1":   # FLUX.1 schnell on Workers AI rejects a seed
        body["seed"] = seed
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {os.getenv('CLOUDFLARE_API_TOKEN') or 'proxy-injected'}",
        "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data, ctype = r.read(), r.headers.get("Content-Type", "")
    if "json" in ctype or data[:1] == b"{":
        reply = json.loads(data)
        if not reply.get("success", True):
            raise RuntimeError(f"Workers AI: {reply.get('errors')}")
        image = (reply.get("result") or {}).get("image")
        if not image:
            raise RuntimeError(f"Workers AI returned no image: {str(reply)[:200]}")
        data = base64.b64decode(image)
    out = Path(out)
    out.write_bytes(data)
    return out
