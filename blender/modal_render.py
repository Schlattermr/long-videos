"""Blender on a rented GPU at Modal: where every Blender run of the cinema shots happens.

longform/cinema.py's run_blender() sends one Blender run here (a shot's build.py with its test
frames, or one chunk of its final render) and gets back the files that run wrote. Everything else
(the Claude calls, ffmpeg, splicing) stays on the GitHub machine. Blender is the `bpy` module from
PyPI, the same 5.3.1 as on the PC; EEVEE draws on the NVIDIA GPU through Vulkan (checked by
a benchmark: about 1.1 s a 1080p frame on an L4, against 3.8 s on the RX 580). The
opening's shots use Cycles on the same GPU (about 6.8 s a 1080p frame there; OptiX or CUDA, from the bpy wheel; the
NVIDIA_DRIVER_CAPABILITIES below carry the driver's OptiX library); a shot Cycles fails on is rendered again in EEVEE by
longform/cinema.py.

The blender jobs (.github/workflows/cinema.yml) deploy this before the shots are built (`modal deploy blender/modal_render.py`), with
the repository secrets MODAL_TOKEN_ID and MODAL_TOKEN_SECRET. Files keep their absolute paths from
the GitHub machine, so build.py, kit.py and the CINEMA_* variables need no rewriting.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

import modal

APP, FUNCTION = "long-videos-blender", "blender"
GPU = os.environ.get("CINEMA_MODAL_GPU", "L4")
CORES, GIB = 2, 8
# Modal's list prices in dollars a second (modal.com/pricing, December 2026), for the estimate in the log: only its Team
# plan can report the real bill. A GPU not listed here is counted as an L4.
PRICES = {"T4": .000150, "L4": .000206, "A10": .000275, "A10G": .000275, "L40S": .000553}
USD_PER_S = PRICES.get(GPU.upper(), PRICES["L4"]) + CORES * .0000131 + GIB * .00000222
IDLE = 2   # seconds a machine waits for more work, paid for, before it shuts down
_since = time.time()   # when this machine started, or finished its last run

image = (
    modal.Image.debian_slim(python_version="3.13")
    # the libraries Blender links against, and EGL/OpenGL/Vulkan loaders for drawing without a display
    .apt_install("libegl1", "libgl1", "libgles2", "libglvnd0", "libx11-6", "libxi6", "libxxf86vm1",
                 "libxfixes3", "libxrender1", "libxkbcommon0", "libsm6", "libice6", "libgomp1")
    .pip_install("bpy==5.3.1")
    .env({"NVIDIA_DRIVER_CAPABILITIES": "all", "EGL_PLATFORM": "device"})   # graphics, not only compute
    .env({"CINEMA_MODAL_GPU": GPU})   # so the machine knows its own price
)

app = modal.App(APP, image=image)

SKIP = {".blend", ".blend1"}   # the saved scene is only for opening by hand: not worth the transfer


# scaledown_window: Modal bills a machine until it shuts down, and keeps it 60 s by default in case another
# run comes. None does in time here (a shot's next test follows Claude's review, minutes later), so it
# shuts down 2 s after its run. Blender needs the GPU, not many cores: 2 cores and 8 GB are plenty.
@app.function(gpu=GPU, timeout=3600, cpu=CORES, memory=GIB * 1024, scaledown_window=IDLE, retries=modal.Retries(max_retries=1))
def blender(files: dict, script: str, cwd: str, env: dict, timeout: int) -> dict:
    """Writes the files (absolute path -> bytes), runs `python script` in cwd with env, and returns
    {"returncode", "stdout", "stderr", "timeout", "seconds", "usd", "outputs": {path: bytes}} with every file the run
    wrote under cwd. Blender failing is a result, not an exception (only Modal's own failures retry)."""
    global _since
    shutil.rmtree(cwd, ignore_errors=True)   # a reused container must not hand back an earlier run's frames
    for path, data in files.items():
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    written = {path: Path(path).stat().st_mtime_ns for path in files}
    try:
        r = subprocess.run(["python", script], cwd=cwd, env={**os.environ, **env}, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=min(timeout, 3500))
        code, out, err, late = r.returncode, r.stdout, r.stderr, False
    except subprocess.TimeoutExpired as e:
        code, out, err, late = -9, str(e.stdout or ""), str(e.stderr or ""), True
    outputs = {str(p): p.read_bytes() for p in Path(cwd).rglob("*")
               if p.is_file() and p.suffix not in SKIP and written.get(str(p)) != p.stat().st_mtime_ns}
    now = time.time()
    seconds, _since = now - _since + IDLE, now
    return {"seconds": round(seconds, 1), "usd": round(seconds * USD_PER_S, 5), "returncode": code, "stdout": out[-200_000:], "stderr": err[-200_000:], "timeout": late,
            "outputs": outputs}
