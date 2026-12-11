"""Making pictures on the Mac with Z-Image Turbo (a fast, open image model) run by mflux, Apple's MLX engine.
Everything is private and offline after the first-time setup:
  1. the picture tools are installed in their own folder (they need Python 3.11+, so a private copy of
     Python 3.12 is set up with 'uv'): about 1.5 GB, a few minutes, once;
  2. the picture model is downloaded the first time a picture is made: about 6 GB, once.
Changing a photo ("put him in a suit and tie") uses FLUX.2 Klein 4B, a photo-editing model that keeps the
person's face, pose and background and changes only what was asked: about 4.3 GB more, downloaded on first use.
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
EDIT_MODEL = "Runpod/FLUX.2-klein-4B-mflux-4bit"   # 4-bit FLUX.2 Klein 4B, made for mflux
EDIT_BASE = "flux2-klein-4b"
EDIT_STEPS = 4
EDIT_MAX_SIDE = 1024
_proc = None


class PictureError(Exception):
    pass


def supported():
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _cli():
    return ENGINE / "bin" / "mflux-generate-z-image-turbo"


def installed():
    return _cli().exists()


def install(status):
    """Set up the picture tools. status(text) reports progress."""
    import pyenv
    if not supported():
        raise PictureError("Making pictures needs a Mac with Apple silicon (M1 or newer).")
    status("Setting up the picture tools (first time only: about 1.5 GB, a few minutes)…")
    try:
        pyenv.ensure("pictures", [MFLUX], status)
    except pyenv.EnvError as e:
        raise PictureError(f"Couldn't install the picture tools ({e}).")
    if not installed():
        raise PictureError("The picture tools didn't install properly.")


def make(prompt, shape, out_path, status, stop=None, image=None, strength=0.55):
    """Make one new picture (or, as a fallback for editing, redraw `image` loosely). Returns the seed."""
    if not installed():
        install(status)
    w, h = SHAPES.get(shape, SHAPES["square"])
    seed = random.randint(1, 2**31 - 1)
    cmd = [str(_cli()), "--model", MODEL, "--prompt", prompt, "--steps", str(STEPS), "--width", str(w),
           "--height", str(h), "--seed", str(seed), "--output", str(out_path), "--low-ram"]
    if image:
        cmd += ["--image", str(image), str(strength)]
    status("Getting the picture model ready…")
    _run(cmd, out_path, status, stop, STEPS, "Painting", "the picture model (about 6 GB")
    return seed


def edit_size(width, height):
    """The size to edit a photo at: at most EDIT_MAX_SIDE on the long side, in multiples of 16."""
    scale = min(1.0, EDIT_MAX_SIDE / max(width, height))
    return max(256, int(width * scale) // 16 * 16), max(256, int(height * scale) // 16 * 16)


def edit(instruction, image, out_path, status, stop=None):
    """Change a photo (`image`, a file path) as the instruction says, e.g. "Dress the man in a navy suit and
    tie; keep his face, pose and the background unchanged". Returns the seed."""
    if not installed():
        install(status)
    from PIL import Image
    with Image.open(image) as im:
        w, h = edit_size(*im.size)
        im.convert("RGB").resize((w, h), Image.LANCZOS).save(image)
    seed = random.randint(1, 2**31 - 1)
    cmd = [str(ENGINE / "bin" / "mflux-generate-flux2-edit"), "--model", EDIT_MODEL, "--base-model", EDIT_BASE,
           "--image-paths", str(image), "--prompt", instruction, "--steps", str(EDIT_STEPS), "--width", str(w),
           "--height", str(h), "--seed", str(seed), "--output", str(out_path), "--low-ram"]
    status("Getting the photo-editing model ready…")
    _run(cmd, out_path, status, stop, EDIT_STEPS, "Changing your photo", "the photo-editing model (about 4.3 GB")
    return seed


def _run(cmd, out_path, status, stop, steps_total, doing, model_label):
    """Run an mflux command, turning its progress bars into friendly status messages."""
    global _proc
    env = {**os.environ, "HF_HUB_ENABLE_HF_TRANSFER": "1", "PYTHONUNBUFFERED": "1"}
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
            if steps and int(steps.group(2)) == steps_total:
                status(f"{doing}… step {steps.group(1)} of {steps_total}")
            elif pct and ("B/s" in line or "GB" in line or "MB" in line or "Fetching" in line or "Download" in line):
                status(f"Downloading {model_label}, first time only)… {pct.group(1)}%")
            elif "Fetching" in line or "Downloading" in line:
                status(f"Downloading {model_label}, first time only)…")
        code = _proc.wait()
    finally:
        _proc = None
    if code != 0 or not Path(out_path).exists():
        detail = next((l for l in reversed(tail) if "Error" in l or "error" in l), tail[-1] if tail else "")
        raise PictureError(f"The picture couldn't be made ({detail[:300]}).")


def cancel():
    if _proc and _proc.poll() is None:
        _proc.terminate()
