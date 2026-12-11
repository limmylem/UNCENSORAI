"""The natural voice (Kokoro): realistic speech made on this computer, used for Read aloud, Talk mode and the
phone. Needs a one-time setup: a private Python with the voice engine (~150 MB) and the voice model (~350 MB).
Speech is made sentence by sentence, so it starts quickly and the next sentence is ready as one finishes."""
import json
import queue
import re
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

import pyenv
from storage import DATA

HERE = Path(__file__).parent
MODELS = DATA / "voice-model"
FILES = {"kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
         "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"}
VOICES = {"bf_emma": "Emma (British)", "bf_isabella": "Isabella (British)", "bf_alice": "Alice (British)",
          "bm_george": "George (British)", "bm_daniel": "Daniel (British)", "bm_lewis": "Lewis (British)",
          "af_heart": "Heart (American)", "af_bella": "Bella (American)", "af_nicole": "Nicole (American)",
          "am_michael": "Michael (American)", "am_adam": "Adam (American)", "am_onyx": "Onyx (American)"}
TMP = Path(tempfile.gettempdir()) / "localai-voice"
_worker, _wlock = None, threading.Lock()
_play = {"proc": None, "gen": 0, "busy": False}
setup_status = {"state": "idle", "message": ""}


class SpeechError(Exception):
    pass


def ready():
    return pyenv.python("tts").exists() and all((MODELS / f).exists() for f in FILES)


def install(status=lambda t: None):
    """Install the voice engine and download the voice model (once)."""
    import requests

    def say(t):
        setup_status.update(state="installing", message=t)
        status(t)
    try:
        if not pyenv.python("tts").exists() or subprocess.run(
                [str(pyenv.python("tts")), "-c", "import kokoro_onnx"], capture_output=True).returncode:
            say("Installing the natural voice (first time only)…")
            pyenv.ensure("tts", ["kokoro-onnx==0.6.1"], say)
        MODELS.mkdir(parents=True, exist_ok=True)
        for name, url in FILES.items():
            dest = MODELS / name
            if dest.exists():
                continue
            part = dest.with_suffix(".partial")
            with requests.get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                total, done = int(r.headers.get("Content-Length", 0)), 0
                with open(part, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            say(f"Downloading the voice… {100 * done // total}%")
            part.replace(dest)
        setup_status.update(state="ready", message="")
    except Exception as e:
        setup_status.update(state="error", message=str(e))
        raise SpeechError(f"Couldn't set up the natural voice ({e}).")


def _start_worker():
    global _worker
    if _worker and _worker.poll() is None:
        return _worker
    _worker = subprocess.Popen([str(pyenv.python("tts")), str(HERE / "tts_worker.py"), str(MODELS / "kokoro-v1.0.onnx"),
                                str(MODELS / "voices-v1.0.bin")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, bufsize=1)
    if _worker.stdout.readline().strip() != "ready":
        _worker = None
        raise SpeechError("The voice engine didn't start.")
    return _worker


def synth(text, voice="bf_emma", speed=1.0):
    """Make speech for one piece of text. Returns the path of a .wav file."""
    if not ready():
        raise SpeechError("The natural voice isn't set up yet.")
    TMP.mkdir(exist_ok=True)
    out = TMP / f"{uuid.uuid4().hex}.wav"
    with _wlock:
        w = _start_worker()
        w.stdin.write(json.dumps({"text": text, "voice": voice if voice in VOICES else "bf_emma",
                                  "speed": speed, "out": str(out)}) + "\n")
        w.stdin.flush()
        answer = w.stdout.readline().strip()
    if answer != "ok":
        raise SpeechError(answer or "The voice engine stopped.")
    return out


def pieces(text, size=280):
    """Split into sentence groups of about `size` characters."""
    sentences = re.split(r"(?<=[.!?…])\s+|\n+", text.strip())
    out, cur = [], ""
    for s in (x.strip() for x in sentences):
        if not s:
            continue
        if cur and len(cur) + len(s) > size:
            out.append(cur)
            cur = ""
        cur = (cur + " " + s).strip()
        while len(cur) > size * 2:
            cut = cur.rfind(" ", 0, size) if " " in cur[:size] else size
            out.append(cur[:cut])
            cur = cur[cut:].strip()
    if cur:
        out.append(cur)
    return out


def speak(text, voice="bf_emma", speed=1.0):
    """Read text aloud on the Mac's speakers (stops anything already being read)."""
    stop()
    gen = _play["gen"]
    _play["busy"] = True
    q = queue.Queue(maxsize=2)

    def make():
        for p in pieces(text):
            if _play["gen"] != gen:
                break
            try:
                q.put(synth(p, voice, speed))
            except Exception as e:
                print("voice:", e)
                break
        q.put(None)

    def play():
        try:
            while (path := q.get()) is not None:
                if _play["gen"] == gen:
                    _play["proc"] = subprocess.Popen(player(path), **NO_WINDOW)
                    _play["proc"].wait()
                Path(path).unlink(missing_ok=True)
        finally:
            if _play["gen"] == gen:
                _play["busy"] = False
    threading.Thread(target=make, daemon=True).start()
    threading.Thread(target=play, daemon=True).start()


NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # no black console window on Windows


def player(path):
    """The command that plays a .wav file through the speakers."""
    if sys.platform == "win32":
        return ["powershell", "-NoProfile", "-Command", f"(New-Object Media.SoundPlayer '{path}').PlaySync()"]
    return ["afplay", str(path)]


def speaking():
    return _play["busy"]


def stop():
    _play["gen"] += 1
    _play["busy"] = False
    p = _play["proc"]
    if p and p.poll() is None:
        p.terminate()
