"""'Look at my screen' (Mac): takes a screenshot of the main display and attaches it to the chat, so the AI can
see (and read) whatever is on screen. macOS asks once for Screen Recording permission for Local AI; until it's
given, screenshots show only the desktop background."""
import datetime
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import files


class ScreenError(Exception):
    pass


def capture(hide=None, show=None):
    """Screenshot -> attached file item. hide/show: functions that move the Local AI window out of the way."""
    if sys.platform == "win32":
        return _capture_windows(hide, show)
    if sys.platform != "darwin":
        raise ScreenError("Looking at the screen only works on a Mac or Windows.")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "screen.jpg"
        try:
            if hide:
                hide()
                time.sleep(0.45)
            subprocess.run(["screencapture", "-x", "-m", "-t", "jpg", str(path)], timeout=20)
        finally:
            if show:
                show()
        if not path.exists():
            raise ScreenError("Couldn't take a screenshot. Allow Local AI in System Settings > Privacy & Security > "
                              "Screen Recording, then try again.")
        subprocess.run(["sips", "-Z", "1800", str(path)], capture_output=True)  # smaller for the AI
        data = path.read_bytes()
    name = "Screen " + datetime.datetime.now().strftime("%H.%M") + ".jpg"
    return files.save(name, data)


def _capture_windows(hide=None, show=None):
    import io
    from PIL import ImageGrab
    try:
        if hide:
            hide()
            time.sleep(0.45)
        img = ImageGrab.grab(all_screens=False)
    except Exception as e:
        raise ScreenError(f"Couldn't take a screenshot ({e}).")
    finally:
        if show:
            show()
    img.thumbnail((1800, 1800))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    name = "Screen " + datetime.datetime.now().strftime("%H.%M") + ".jpg"
    return files.save(name, buf.getvalue())
