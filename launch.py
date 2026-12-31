"""Build the pinned Blood server outside the plugin, then attach stdio."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
PIN = "0.0.28"
HOME = Path(os.environ.get("REELWEAVE_HOME") or os.environ.get("PLUGIN_DATA")
            or Path.home() / "ReelWeave").expanduser().resolve()


def build():
    sources = [ROOT / "server" / name for name in ("main.blood", "package.blood", "package.lock")]
    key = hashlib.sha256((PIN + sys.platform + platform.machine()).encode())
    for src in sources:
        key.update(src.read_bytes())
    folder = HOME / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    name = "reelweave-" + key.hexdigest()[:16] + (".exe" if os.name == "nt" else "")
    output = folder / name
    if output.is_file():
        return output
    blood = shutil.which("blood")
    if not blood:
        raise RuntimeError(f"Install Blood {PIN} and put blood on PATH. See README.md.")
    version = subprocess.check_output([blood, "--version"], text=True).split()
    if version[:2] != ["blood", PIN]:
        raise RuntimeError(f"Use Blood {PIN}. Found {' '.join(version[:2])}.")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for src in sources:
            shutil.copy2(src, tmp)
        subprocess.run([blood, "--frozen", "build", "-o", name], cwd=tmp,
                       stdout=sys.stderr, check=True)
        if not output.exists():
            (Path(tmp) / name).replace(output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="Build and print a local MCP config")
    args = parser.parse_args()
    try:
        exe = build()
        if args.setup:
            (HOME / "assets").mkdir(exist_ok=True)
            print(json.dumps({"mcpServers": {"reelweave": {"command": sys.executable,
                  "args": [str(ROOT / "launch.py")], "env": {"REELWEAVE_HOME": str(HOME)}}}}, indent=2))
        else:
            os.chdir(ROOT)
            os.environ.update(REELWEAVE_PYTHON=sys.executable, REELWEAVE_HOME=str(HOME))
            if os.name == "nt":
                sys.exit(subprocess.call([str(exe)]))
            os.execv(str(exe), [str(exe)])
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"ReelWeave startup failed: {exc}")
