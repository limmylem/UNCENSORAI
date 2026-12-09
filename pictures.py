"""Making pictures on the Mac with Z-Image Turbo (a fast, open image model) run by mflux, Apple's MLX engine.
Everything is private and offline after the first-time setup:
  1. the picture tools are installed in their own folder (they need Python 3.11+, so a private copy of
     Python 3.12 is set up with 'uv'): about 1.5 GB, a few minutes, once;
  2. the picture model is downloaded the first time a picture is made: about 6 GB, once.
While a picture is being made, the chat model is unloaded so both fit in 16 GB of memory."""
import os
import platform
import random
import re
import subprocess
import sys
from pathlib import Path

from storage import DATA

ENGINE = DATA / "pictures"
MFLUX = "mflux==0.24.0"                      # pinned: newer versions may change the command
MODEL = "filipstrand/Z-Image-Turbo-mflux-4bit"
SHAPES = {"square": (1024, 1024), "wide": (1280, 720), "tall": (768, 1152)}
STEPS = 9
_proc = None


class PictureError(Exception):
    pass


def supported():
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _cli():
    return ENGINE / "bin" / "mflux-generate-z-image-turbo"


def installed():
    return _cli().exists()


def _run(cmd, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise PictureError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip()
                           else f"{cmd[0]} failed")


def install(status):
    """Set up the picture tools. status(text) reports progress."""
    if not supported():
        raise PictureError("Making pictures needs a Mac with Apple silicon (M1 or newer).")
    status("Setting up the picture tools (first time only, a few minutes)…")
    try:
        import uv  # noqa: F401
    except ImportError:
        _run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "uv"])
    uv = [sys.executable, "-m", "uv"]
    env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(DATA / "python")}
    if not (ENGINE / "bin" / "python").exists():
        status("Setting up the picture tools: getting Python 3.12…")
        _run(uv + ["venv", "--python", "3.12", str(ENGINE)], env)
    status("Setting up the picture tools: installing (about 1.5 GB, a few minutes)…")
    _run(uv + ["pip", "install", "--python", str(ENGINE / "bin" / "python"), MFLUX], env)
    if not installed():
        raise PictureError("The picture tools didn't install properly.")


def make(prompt, shape, out_path, status, stop=None):
    """Make one picture. status(text) reports progress. Returns the seed used."""
    global _proc
    if not installed():
        install(status)
    w, h = SHAPES.get(shape, SHAPES["square"])
    seed = random.randint(1, 2**31 - 1)
    cmd = [str(_cli()), "--model", MODEL, "--prompt", prompt, "--steps", str(STEPS), "--width", str(w),
           "--height", str(h), "--seed", str(seed), "--output", str(out_path), "--low-ram"]
    env = {**os.environ, "HF_HUB_ENABLE_HF_TRANSFER": "1", "PYTHONUNBUFFERED": "1"}
    status("Getting the picture model ready…")
    _proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    tail, buf = [], b""
    try:
        while True:
            ch = _proc.stdout.read(1)
            if not ch:
                break
            if ch not in (b"\r", b"\n"):
                buf += ch
                continue
            line = buf.decode(errors="ignore").strip()
            buf = b""
            if not line:
                continue
            tail = (tail + [line])[-8:]
            if stop and stop.is_set():
                _proc.terminate()
                raise PictureError("Stopped.")
            pct = re.search(r"(\d+)%\|", line)
            steps = re.search(r"\|\s*(\d+)/(\d+)\s*\[", line)
            if steps and int(steps.group(2)) == STEPS:
                status(f"Painting… step {steps.group(1)} of {STEPS}")
            elif pct and ("B/s" in line or "GB" in line or "MB" in line or "Fetching" in line or "Download" in line):
                status(f"Downloading the picture model (about 6 GB, first time only)… {pct.group(1)}%")
            elif "Fetching" in line or "Downloading" in line:
                status("Downloading the picture model (about 6 GB, first time only)…")
        code = _proc.wait()
    finally:
        _proc = None
    if code != 0 or not Path(out_path).exists():
        detail = next((l for l in reversed(tail) if "Error" in l or "error" in l), tail[-1] if tail else "")
        raise PictureError(f"The picture couldn't be made ({detail[:300]}).")
    return seed


def cancel():
    if _proc and _proc.poll() is None:
        _proc.terminate()
