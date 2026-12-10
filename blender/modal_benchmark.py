"""The PC benchmark (benchmark.py), run on a rented GPU at Modal instead of your PC.

It answers two questions before the cinema shots move off your PC:
  1. does EEVEE get the cloud GPU (the summary's "EEVEE card" line names an NVIDIA card,
     not "llvmpipe", which would mean slow software drawing), and
  2. how many seconds a frame it takes there, against your PC's 2.2-3.8 s (Radeon RX 580, EEVEE).

Run it from GitHub: Actions -> "Modal GPU benchmark" -> Run workflow. Or on any computer that has
run `pip install modal` and `modal setup`:

    MODAL_BENCH_GPU=L4 modal run blender/modal_benchmark.py --scale 100

Blender here is the `bpy` module from PyPI, the same 5.3.1 as on your PC. The log and the rendered
frames are written to modal_benchmark_out/.
"""
import io
import os
import pathlib
import subprocess
import zipfile

import modal

HERE = pathlib.Path(__file__).parent
GPU = os.environ.get("MODAL_BENCH_GPU", "L4")

image = (
    modal.Image.debian_slim(python_version="3.13")
    # the libraries Blender links against, and EGL/OpenGL for drawing EEVEE without a display
    .apt_install("libegl1", "libgl1", "libgles2", "libglvnd0", "libx11-6", "libxi6", "libxxf86vm1",
                 "libxfixes3", "libxrender1", "libxkbcommon0", "libsm6", "libice6", "libgomp1", "pciutils")
    .pip_install("bpy==5.3.1")
    # ask for the graphics part of the NVIDIA driver too, not only compute (EEVEE needs it)
    .env({"NVIDIA_DRIVER_CAPABILITIES": "all", "EGL_PLATFORM": "device"})
    .add_local_file(HERE / "benchmark.py", "/root/bench/benchmark.py")
)

app = modal.App("long-videos-blender-benchmark", image=image)


def _sh(cmd: str) -> str:
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return f"$ {cmd}\n{(r.stdout + r.stderr).strip()}\n"


@app.function(gpu=GPU, timeout=3600, cpu=4, memory=16384)
def bench(scale: int) -> tuple:
    """Runs benchmark.py on this GPU machine: (log text, zip of the rendered frames)."""
    diag = "".join(_sh(c) for c in (
        "nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv",
        "ls /usr/share/glvnd/egl_vendor.d/ /etc/glvnd/egl_vendor.d/ 2>&1",
        "ls /usr/lib/x86_64-linux-gnu/ | grep -i -E 'nvidia|EGL' | head -30",
        "nproc",
    ))
    r = subprocess.run(["python", "/root/bench/benchmark.py", "--", str(scale)], cwd="/root/bench",
                       capture_output=True, text=True, timeout=3300)
    log = f"===== machine =====\n{diag}\n===== benchmark (exit {r.returncode}) =====\n{r.stdout}\n{r.stderr[-6000:]}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in pathlib.Path("/root/bench/benchmark_frames").rglob("*.png"):
            z.write(f, f.relative_to("/root/bench/benchmark_frames"))
    return log, buf.getvalue()


@app.local_entrypoint()
def main(scale: int = 100):
    out = pathlib.Path("modal_benchmark_out")
    out.mkdir(exist_ok=True)
    print(f"Benchmark on a Modal {GPU} at {scale}% size (takes about 5-15 minutes)...", flush=True)
    log, frames = bench.remote(scale)
    (out / "log.txt").write_text(log)
    (out / "frames.zip").write_bytes(frames)
    print(log)
    summary = log.split("===== paste everything below this line back to Claude =====")
    (out / "summary.txt").write_text(f"GPU at Modal: {GPU}\n" + (summary[1].strip() if len(summary) > 1
                                                                 else "the benchmark did not finish: see log.txt"))
