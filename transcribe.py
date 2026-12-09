"""🎵 Recordings: turns an attached podcast, voice memo, meeting recording or video into text with Whisper, on
this Mac (nothing is uploaded). The same speech recognition as the 🎤 button; installed on first use."""
import time

import voice

AUDIO_TYPES = {".mp3", ".m4a", ".wav", ".aac", ".aiff", ".aif", ".flac", ".ogg", ".opus", ".caf", ".mp4", ".mov",
               ".m4v", ".webm", ".amr", ".3gp"}
MAX_MB = 150


class TranscribeError(Exception):
    pass


def stamp(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def run(path, progress, stop=None):
    """Transcribe an audio or video file. progress(text) gets updates. Returns the transcript with a time
    marker at the start of each paragraph, e.g. '[12:30] ...'."""
    if not voice.installed():
        progress("Installing speech recognition (first time only, about a minute)…")
        try:
            voice.install()
        except voice.VoiceError as e:
            raise TranscribeError(str(e))
    if not voice.model_ready():
        progress("Loading speech recognition (the first time downloads about 500 MB)…")
        voice.load_model()
    progress("Listening to the recording…")
    try:
        segments, info = voice.load_model().transcribe(str(path), beam_size=1, vad_filter=True)
    except Exception as e:
        raise TranscribeError(f"Couldn't play this recording ({str(e)[:150]}). Try saving it as MP3 or M4A.")
    total = max(1.0, float(getattr(info, "duration", 0) or 1))
    paras, cur, cur_start, last_note = [], [], 0.0, 0.0
    for seg in segments:
        if stop is not None and stop.is_set():
            raise TranscribeError("Stopped.")
        if not cur:
            cur_start = seg.start
        cur.append(seg.text.strip())
        if seg.end - cur_start > 60 or (seg.text.strip().endswith((".", "?", "!")) and seg.end - cur_start > 35):
            paras.append(f"[{stamp(cur_start)}] " + " ".join(cur))
            cur = []
        if time.time() - last_note > 1.5:
            last_note = time.time()
            progress(f"Transcribing… {min(99, int(100 * seg.end / total))}% of {stamp(total)}")
    if cur:
        paras.append(f"[{stamp(cur_start)}] " + " ".join(cur))
    text = "\n\n".join(p for p in paras if p.strip())
    if not text.strip():
        raise TranscribeError("I couldn't hear any speech in that recording.")
    lang = getattr(info, "language", "")
    return f"Transcript of a {stamp(total)} recording" + (f" (language: {lang})" if lang else "") + ":\n\n" + text
