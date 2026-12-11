"""Voice: listen through the microphone until the user stops talking, then turn speech into text with
Whisper running on this computer. The voice tools are installed the first time they're used."""
import os
import plistlib
import subprocess
import sys
import threading
from pathlib import Path

from storage import DATA

RATE = 16000
BLOCK = 480                # 30 ms of audio
WHISPER_MODEL = "small"    # ~480 MB, good balance of speed and accuracy on Apple Silicon
_cancel = threading.Event()
_model = None
_lock = threading.Lock()


class VoiceError(Exception):
    pass


def availability():
    """'ok', 'needs_new_app' (the installed Mac app predates microphone support) or 'unsupported'."""
    if sys.platform == "win32":
        return "ok"
    if sys.platform != "darwin":
        return "unsupported"
    bundle = os.environ.get("LOCALAI_BUNDLE")
    if not bundle:
        return "needs_new_app"
    try:
        info = plistlib.loads((Path(bundle) / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError):
        return "needs_new_app"
    return "ok" if info.get("NSMicrophoneUsageDescription") else "needs_new_app"


def installed():
    try:
        import faster_whisper  # noqa: F401
        import sounddevice  # noqa: F401
        return True
    except Exception:
        return False


def install():
    """Install the voice tools into the app's Python (first use only)."""
    p = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q",
                        "faster-whisper", "sounddevice"], capture_output=True, text=True)
    if p.returncode != 0:
        raise VoiceError("Couldn't install the voice tools: " + (p.stderr.strip().splitlines() or ["unknown error"])[-1])


def model_ready():
    return _model is not None


def load_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8",
                                  download_root=str(DATA / "whisper"))
    return _model


def cancel():
    _cancel.set()


def detect_speech(blocks, on_start=None, wait_seconds=15.0, silence_end=1.1, max_seconds=40.0):
    """Given an iterator of float32 audio blocks, return the audio from when speech starts until the
    speaker pauses. Returns an empty array if nobody speaks within wait_seconds, None if cancelled."""
    import numpy as np
    noise, pre, speech = [], [], []
    started, silent, waited, peak = False, 0.0, 0.0, 0.0
    for x in blocks:
        if _cancel.is_set():
            return None
        t = len(x) / RATE
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        peak = max(peak, float(np.abs(x).max()) if len(x) else 0.0)
        if len(noise) < 10:  # first 0.3 s: measure the room's background noise
            noise.append(rms)
            continue
        threshold = max(0.012, 3.0 * float(np.median(noise)))
        if not started:
            waited += t
            pre = (pre + [x])[-10:]  # keep 0.3 s before speech starts
            if rms > threshold:
                started, speech = True, list(pre)
                if on_start:
                    on_start()
            elif waited > wait_seconds:
                if peak == 0.0:
                    raise VoiceError("The microphone isn't giving any sound. Allow Local AI in System Settings > "
                                     "Privacy & Security > Microphone, then try again.")
                return np.zeros(0, dtype=np.float32)
        else:
            speech.append(x)
            silent = silent + t if rms < threshold * 0.8 else 0.0
            if silent > silence_end or len(speech) * t > max_seconds:
                break
    return np.concatenate(speech) if speech else np.zeros(0, dtype=np.float32)


def listen(on_start=None):
    """Record from the microphone until the user stops talking."""
    import sounddevice as sd
    _cancel.clear()
    try:
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK) as stream:
            def blocks():
                while True:
                    data, _ = stream.read(BLOCK)
                    yield data[:, 0].copy()
            return detect_speech(blocks(), on_start)
    except VoiceError:
        raise
    except Exception as e:
        raise VoiceError(f"Couldn't use the microphone ({e}).")


def transcribe(audio):
    if audio is None or len(audio) < RATE * 0.4:  # under 0.4 s: a cough or click, not speech
        return ""
    segments, _ = load_model().transcribe(audio, beam_size=1, condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segments).strip()
    return "" if text.lower().strip(" .!") in {"thank you", "thanks for watching", "you", "bye"} else text
