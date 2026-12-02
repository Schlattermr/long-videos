"""Graphic scenes (charts, numbers, timelines, quotes, chapter cards) rendered by HyperFrames.

Each graphic beat gets its own small HyperFrames project in clips/<beat>/, made from
scenes/scene.html with the beat's JSON filled in, and is rendered to a short MP4. Scenes are
independent, so they render in parallel and a failed one is simply rendered again.

The episode's theme (colours and fonts) is chosen once per episode from THEMES, so episodes
don't share one look, while a single episode stays consistent.
"""
import json
import os
import random
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import FPS, ROOT, SCENE_QUALITY, SCENE_WORKERS, SCENES

GRAPHIC_TYPES = {"title", "chapter", "stat", "line_chart", "bar_chart", "timeline", "quote", "fact",
                 "compare", "list", "custom"}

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


def _node_bin() -> str:
    local = ROOT / "node_modules" / ".bin" / "hyperframes"
    return str(local) if local.exists() else "hyperframes"


def build_project(folder: Path, scene: dict, theme: dict, duration: float) -> Path:
    """A HyperFrames project for one scene: index.html plus links to the shared fonts and GSAP."""
    folder.mkdir(parents=True, exist_ok=True)
    html = (SCENES / "scene.html").read_text()
    data = json.dumps(scene, ensure_ascii=False).replace("</", "<\\/")
    html = (html.replace("__DURATION__", f"{duration:.3f}").replace("__SCENE_JSON__", data)
                .replace("__THEME_JSON__", json.dumps(theme)))
    if scene.get("type") == "custom" and scene.get("css"):
        html = html.replace("/*CUSTOM_CSS*/", scene["css"])
    (folder / "index.html").write_text(html)
    assets = folder / "assets"
    if not assets.exists():
        assets.mkdir()
        os.symlink(SCENES / "assets" / "fonts", assets / "fonts")
        shutil.copy(ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js", assets / "gsap.min.js")
    return folder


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


def render_scene(folder: Path, out: Path, quality: str = SCENE_QUALITY) -> Path:
    tmp = out.with_name(out.stem + ".hf.mp4")
    cmd = [_node_bin(), "render", "-q", quality, "-f", str(FPS), "-w", "2", "-o", str(tmp)]
    env = {**os.environ, "HYPERFRAMES_SKIP_SKILLS": "1", "HYPERFRAMES_TELEMETRY": "0", "DO_NOT_TRACK": "1"}
    if headless_shell():
        env["PRODUCER_HEADLESS_SHELL_PATH"] = headless_shell()
    r = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, env=env, timeout=1800)
    if r.returncode != 0 or not tmp.exists():
        raise RuntimeError(f"HyperFrames failed for {folder.name}: {(r.stderr or r.stdout)[-1500:]}")
    return tmp


def render_many(jobs: list, workers: int = SCENE_WORKERS) -> dict:
    """jobs: [(folder, out_path)]. Returns {out_path: error or None}."""
    results = {}

    def one(job):
        folder, out = job
        try:
            render_scene(folder, out)
            return out, None
        except Exception as e:
            return out, str(e)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for out, err in pool.map(one, jobs):
            results[out] = err
            print(f"  scene {Path(out).stem}: {'failed: ' + err[:200] if err else 'ok'}", flush=True)
    return results
