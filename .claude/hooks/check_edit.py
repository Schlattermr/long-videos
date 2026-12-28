"""After an edit: Ruff on a Python file, the type check on Remotion's TypeScript. Exit 2 shows Claude what broke."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TSC = ROOT / "remotion" / "node_modules" / ".bin" / "tsc"
TSC_FLAGS = "--noEmit --jsx react-jsx --module esnext --moduleResolution bundler --target es2022 --skipLibCheck --strict".split()

data = json.load(sys.stdin)
file = Path((data.get("tool_input") or {}).get("file_path") or "").resolve()
if not file.is_relative_to(ROOT) or not file.exists() or "node_modules" in file.parts:
    sys.exit(0)

cmd = None
if file.suffix == ".py" and shutil.which("ruff"):
    # an unused import is let through: it is often written just before the code that uses it
    cmd = ["ruff", "check", "--no-cache", "--output-format", "concise", "--extend-ignore", "F401", str(file)]
elif file.suffix in (".ts", ".tsx") and file.is_relative_to(ROOT / "remotion" / "src") and TSC.exists():
    cmd = [str(TSC), *TSC_FLAGS, *map(str, sorted((ROOT / "remotion" / "src").rglob("*.ts*")))]
if cmd:
    r = subprocess.run(cmd, cwd=ROOT / "remotion" if cmd[0] == str(TSC) else ROOT, capture_output=True, text=True)
    if r.returncode:
        print((r.stdout + r.stderr)[-3000:], file=sys.stderr)
        sys.exit(2)
