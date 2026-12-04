"""The episode's theme (colours and fonts, chosen once per episode from THEMES, so episodes
don't share one look while a single episode stays consistent), and the headless Chrome the
board renders (segments.py) capture with."""
import os
import random
from pathlib import Path

from .config import ROOT

THEMES = {
    "ledger":    {"vars": {"bg": "#0b1320", "bg2": "#15233a", "ink": "#f3efe6", "muted": "#8a96a8", "accent": "#e8b04a", "accent2": "#e0604e", "display": "Anton", "body": "Inter"}, "grain": True},
    "newsprint": {"vars": {"bg": "#efe9dd", "bg2": "#f7f3ea", "ink": "#16140f", "muted": "#6d665a", "accent": "#c8281e", "accent2": "#1d4e89", "display": "Archivo Black", "body": "Inter"}, "grain": True},
    "terminal":  {"vars": {"bg": "#07100c", "bg2": "#0f2018", "ink": "#e6f2ea", "muted": "#6f8b7c", "accent": "#3ddc84", "accent2": "#ff6b5b", "display": "Bebas Neue", "body": "Inter"}, "grain": False},
    "crimson":   {"vars": {"bg": "#140c0e", "bg2": "#2a1418", "ink": "#f6ecea", "muted": "#a08a8c", "accent": "#ff4d4d", "accent2": "#ffc857", "display": "Anton", "body": "Inter"}, "grain": True},
    "boardroom": {"vars": {"bg": "#101418", "bg2": "#1d252d", "ink": "#eef2f5", "muted": "#8695a3", "accent": "#4cc9f0", "accent2": "#f72585", "display": "Bebas Neue", "body": "Inter"}, "grain": False},
}


def pick_theme(seed: str, name: str = "") -> dict:
    name = name if name in THEMES else random.Random(seed).choice(sorted(THEMES))
    return {"name": name, **THEMES[name]}


def headless_shell() -> str:
    """Chrome's headless shell lets HyperFrames capture with BeginFrame, about 4x faster than
    screenshots (a 6 s chart: 13 s instead of 51 s). Found via PRODUCER_HEADLESS_SHELL_PATH,
    Playwright's copy, or the one `npx @puppeteer/browsers install chrome-headless-shell` puts
    in ~/.cache (the workflow installs it)."""
    if os.getenv("PRODUCER_HEADLESS_SHELL_PATH"):
        return os.environ["PRODUCER_HEADLESS_SHELL_PATH"]
    for base in (Path("/opt/pw-browsers"), Path.home() / ".cache" / "puppeteer", ROOT / ".browsers"):
        if base.exists():
            hits = sorted(base.rglob("chrome-headless-shell"))
            hits = [h for h in hits if h.is_file()]
            if hits:
                return str(hits[-1])
    return ""
