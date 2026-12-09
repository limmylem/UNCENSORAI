"""Runs inside the voice's private Python (see speech.py). Reads requests as JSON lines on stdin:
{"text", "voice", "speed", "out"} and writes each as a .wav file, answering "ok" or "error: …" per line."""
import json
import sys
import wave

import numpy as np
from kokoro_onnx import Kokoro

kokoro = Kokoro(sys.argv[1], sys.argv[2])
print("ready", flush=True)
for line in sys.stdin:
    try:
        req = json.loads(line)
        voice = req.get("voice", "bf_emma")
        lang = "en-gb" if voice.startswith("b") else "en-us"
        samples, rate = kokoro.create(req["text"], voice=voice, speed=float(req.get("speed", 1.0)), lang=lang)
        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
        with wave.open(req["out"], "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm)
        print("ok", flush=True)
    except Exception as e:
        print("error: " + str(e).replace("\n", " "), flush=True)
