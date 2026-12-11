"""🩺 Health check: a quick test of every feature on this Mac, with a plain-English fix for anything that fails.
And 🐞 problem reports: one text file with everything needed to fix a problem (no chats or files are included)."""
import datetime
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path

import settings
from storage import DATA

recent_errors = deque(maxlen=20)   # (time, text) of the last errors shown in chats
last_results = []                  # the latest health check, for the problem report
MAC = sys.platform == "darwin"


def note_error(text):
    recent_errors.append((datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), str(text)[:500]))


def _r(name, state, detail, fix=""):
    return {"name": name, "state": state, "detail": detail, "fix": fix}


def _osa(script, timeout=20):
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    return r.returncode == 0, (r.stdout.strip() or r.stderr.strip())


AUTOMATION_FIX = ("Open System Settings › Privacy & Security › Automation, find Local AI and turn on {app}. "
                  "If Local AI isn't listed there, ask it to do something with {app} once and click OK.")


# ---------- the checks: each returns one result ----------
def check_ollama(ctx):
    import requests
    from brain import CONFIG
    try:
        v = requests.get(CONFIG["ollama_host"].rstrip("/") + "/api/version", timeout=4).json()["version"]
    except Exception:
        return _r("Ollama (runs the AI)", "fail", "Not running.",
                  "Open the Ollama app (Applications on a Mac, the Start menu on Windows). If you don't have it, download it from ollama.com.")
    if ctx["ollama_old"]():
        return _r("Ollama (runs the AI)", "warn", f"Version {v}: works, but an older, slower version.",
                  "Download the latest Ollama from ollama.com and install it: answers get up to twice as fast.")
    return _r("Ollama (runs the AI)", "ok", f"Running, version {v}.")


def check_model(ctx):
    brain = ctx["brain"]
    st = brain.status()
    if st.get("code") == "no_ollama":
        return _r("AI model", "skip", "Needs Ollama first.")
    if not st["ok"]:
        return _r("AI model", "fail", f"{brain.model} isn't downloaded.",
                  "Close and reopen Local AI: it downloads the model automatically (keep the Mac online).")
    return _r("AI model", "ok", f"{brain.model} is downloaded.")


def check_answer(ctx):
    brain, lock = ctx["brain"], ctx["lock"]
    if not brain.status()["ok"]:
        return _r("AI answers", "skip", "Needs the model first.")
    if not lock.acquire(timeout=5):
        return _r("AI answers", "skip", "Busy answering a message: try the check again afterwards.")
    try:
        t = time.time()
        r = brain.client.chat(model=brain.model, messages=[{"role": "user", "content": "Reply with only the word OK."}],
                              think=False, keep_alive="30m", options={"num_ctx": 2048, "num_predict": 20})
        secs = time.time() - t
        speed = ""
        if getattr(r, "eval_count", None) and getattr(r, "eval_duration", None):
            speed = f", writing about {round(r.eval_count * 0.75 / (r.eval_duration / 1e9))} words a second"
        if not (r.message.content or "").strip():
            return _r("AI answers", "warn", "The model answered with nothing.",
                      "Try another model in Settings › Models, or restart the Mac.")
        state = "ok" if secs < 60 else "warn"
        return _r("AI answers", state, f"Answered in {secs:.0f}s{speed}.",
                  "" if state == "ok" else "That's slow. Close big apps, or choose a smaller model in Settings › Models.")
    except Exception as e:
        return _r("AI answers", "fail", f"Error: {str(e)[:200]}",
                  "Quit and reopen Ollama and Local AI. If it keeps failing, restart the Mac.")
    finally:
        lock.release()


def check_memory(ctx):
    from brain import memory_gb
    brain, ram = ctx["brain"], memory_gb()
    if not ram:
        return _r("Memory (RAM)", "skip", "Couldn't read it.")
    need = (brain.size_gb or 0) + 4
    if brain.size_gb and ram < need:
        return _r("Memory (RAM)", "warn", f"{ram:.0f} GB: tight for {brain.model} (about {brain.size_gb} GB).",
                  "Choose a smaller model in Settings › Models if answers are slow or the Mac stutters.")
    return _r("Memory (RAM)", "ok", f"{ram:.0f} GB: enough for {brain.model}.")


def check_disk(ctx):
    free = shutil.disk_usage(str(Path.home())).free / 1024**3
    if free < 5:
        return _r("Free disk space", "fail", f"Only {free:.1f} GB free.",
                  "Free up space (empty the Bin, delete big downloads): models and pictures need room.")
    if free < 20:
        return _r("Free disk space", "warn", f"{free:.0f} GB free.", "Fine for now; new models need 3 to 17 GB each.")
    return _r("Free disk space", "ok", f"{free:.0f} GB free.")


def check_search(ctx):
    try:
        from ddgs import DDGS
        hits = list(DDGS().text("weather forecast", max_results=3))
        if hits:
            return _r("Web search", "ok", f"Working ({len(hits)} results for a test search).")
        return _r("Web search", "warn", "The test search found nothing.", "Check the internet connection, then try again.")
    except Exception as e:
        return _r("Web search", "fail", f"Error: {str(e)[:160]}",
                  "Check the internet connection. If it's on, the search service may be busy: try again in a minute.")


def check_pages(ctx):
    import requests
    try:
        requests.get("https://example.com", timeout=10).raise_for_status()
        return _r("Reading web pages", "ok", "Working.")
    except Exception as e:
        return _r("Reading web pages", "fail", f"Error: {str(e)[:160]}",
                  "Check the internet connection, or any VPN or firewall app.")


def check_files(ctx):
    import library
    fl = library.folders()
    if not fl:
        return _r("My files", "skip", "No folders added (optional).", "Add one in Settings › My files to search your documents.")
    names = ", ".join(Path(f["path"]).name for f in fl)
    missing = [f for f in fl if not Path(f["path"]).exists()]
    if missing:
        return _r("My files", "warn", f"{Path(missing[0]['path']).name} has moved or been deleted.",
                  "Remove it in Settings › My files and add it again.")
    bad = [f for f in fl if f["status"].get("state") == "error"]
    if bad:
        return _r("My files", "fail", bad[0]["status"].get("message", "Indexing failed."),
                  "Click ↻ next to the folder in Settings › My files. If it fails again, send a problem report.")
    n = sum(f.get("chunks", 0) or 0 for f in fl)
    return _r("My files", "ok", f"{len(fl)} folder{'s' if len(fl) > 1 else ''} ({names}), {n} passages searchable.")


def check_voice_out(ctx):
    import speech
    if not MAC and sys.platform != "win32":
        return _r("Reading aloud", "skip", "Only on a Mac or Windows.")
    if settings.get().get("voice", "mac") == "mac":
        return _r("Reading aloud", "ok", "Using the computer's built-in voice.")
    if speech.ready():
        return _r("Reading aloud", "ok", "Natural voice is installed.")
    return _r("Reading aloud", "warn", "Natural voice not downloaded yet (the built-in voice is used instead).",
              "Settings › Voice › Download natural voices.")
    # (on Windows the built-in voice is used meanwhile)


def check_voice_in(ctx):
    import voice
    a = voice.availability()
    if a == "unsupported":
        return _r("Speaking to it (🎤)", "skip", "Only on a Mac or Windows.")
    if a == "needs_new_app":
        return _r("Speaking to it (🎤)", "fail", "This copy of the app can't use the microphone.",
                  "Download the latest Local AI app once (see the README) and replace the old one.")
    if voice.installed():
        return _r("Speaking to it (🎤)", "ok", "Speech recognition is installed.")
    return _r("Speaking to it (🎤)", "ok", "Ready (speech recognition installs the first time you press 🎤).")


def check_pictures(ctx):
    import pictures
    if not pictures.supported():
        return _r("Making pictures", "skip", "Needs a Mac with Apple silicon.")
    if pictures.installed():
        return _r("Making pictures", "ok", "Picture tools are installed.")
    return _r("Making pictures", "ok", "Ready (the picture tools install the first time you ask for a picture or a photo change).")


def check_transcribe(ctx):
    import voice
    if voice.installed():
        return _r("Transcribing recordings", "ok", "Ready.")
    return _r("Transcribing recordings", "ok", "Ready (installs the first time you attach a recording).")


def check_screen(ctx):
    if sys.platform == "win32":
        return _r("Looking at the screen", "ok", "Ready (🖥️ button or Ctrl+Alt+S).")
    if not MAC:
        return _r("Looking at the screen", "skip", "Only on a Mac or Windows.")
    try:
        import Quartz
        ok = bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        return _r("Looking at the screen", "skip", "Couldn't check the permission.")
    if ok:
        return _r("Looking at the screen", "ok", "Screen recording permission is on.")
    return _r("Looking at the screen", "warn", "Screen recording permission isn't on yet (only needed for 🖥️).",
              "System Settings › Privacy & Security › Screen & System Audio Recording: turn on Local AI, then reopen it.")


def check_accessibility(ctx):
    if not MAC:
        return _r("Writing helper copy/paste", "skip", "Only on a Mac.")
    import writer
    if writer.trusted():
        return _r("Writing helper copy/paste", "ok", "Accessibility permission is on.")
    return _r("Writing helper copy/paste", "warn", "Accessibility permission is off: the helper can't grab or paste text itself.",
              "System Settings › Privacy & Security › Accessibility: turn on Local AI.")


def check_shortcuts(ctx):
    if sys.platform == "win32" and "desktop" in sys.modules:
        import desktop
        n = desktop.win_status["hotkeys"]
        st = settings.get()
        wanted = sum(bool(st.get(k, True)) for k in ("quick_key", "screen_key"))
        if n < wanted:
            return _r("Keyboard shortcuts", "warn", f"{n} of {wanted} shortcuts are working.",
                      "Another app may be using Ctrl+Alt+Space or Ctrl+Alt+S. Close it, then reopen Local AI.")
        return _r("Keyboard shortcuts", "ok", f"{n} shortcut{'s' if n != 1 else ''} active (Ctrl+Alt+Space, Ctrl+Alt+S).")
    if not MAC or "desktop" not in sys.modules:
        return _r("Keyboard shortcuts", "skip", "Only in the app.")
    import hotkey
    n = len(hotkey._callbacks)
    st = settings.get()
    wanted = sum(bool(st.get(k, True)) for k in ("quick_key", "writer_key", "screen_key"))
    if wanted and not n:
        return _r("Keyboard shortcuts", "fail", "None of the shortcuts are working.",
                  "Another app may be using Option+Space. Quit apps like Alfred or Raycast, then reopen Local AI.")
    if n < wanted:
        return _r("Keyboard shortcuts", "warn", f"{n} of {wanted} shortcuts are working.",
                  "Another app may be using the same keys. Quit it, then reopen Local AI.")
    return _r("Keyboard shortcuts", "ok", f"{n} shortcut{'s' if n != 1 else ''} active.")


def check_reminders(ctx):
    if not MAC:
        return _r("Reminders and Calendar", "skip", "Only on a Mac.")
    problems = []
    for app_name, script in (("Reminders", 'tell application "Reminders" to count lists'),
                             ("Calendar", 'tell application "Calendar" to count calendars')):
        try:
            ok, out = _osa(script)
        except subprocess.TimeoutExpired:
            ok, out = False, "timed out (a permission question may be waiting on screen)"
        if not ok:
            problems.append((app_name, out))
    if not problems:
        return _r("Reminders and Calendar", "ok", "Local AI can add reminders and events.")
    app_name, out = problems[0]
    names = " and ".join(p[0] for p in problems)
    return _r("Reminders and Calendar", "fail", f"Can't use {names}: {out[:120]}", AUTOMATION_FIX.format(app=names))


def check_mail(ctx):
    if not MAC:
        return _r("Mail", "skip", "Only on a Mac.")
    try:
        ok, out = _osa('tell application "Mail" to count accounts', timeout=30)
    except subprocess.TimeoutExpired:
        ok, out = False, "timed out (a permission question may be waiting on screen)"
    if not ok:
        return _r("Mail", "fail", f"Can't use Mail: {out[:120]}", AUTOMATION_FIX.format(app="Mail"))
    if out.strip() == "0":
        return _r("Mail", "warn", "Mail has no email accounts set up.",
                  "Open Mail and add your email account if you want Local AI to read or draft emails.")
    return _r("Mail", "ok", f"Can read and draft emails ({out} account{'s' if out != '1' else ''}).")


def check_phone(ctx):
    import phone
    if not phone.enabled():
        return _r("Phone access", "skip", "Off (optional).")
    if ctx["phone_running"]():
        urls = phone.addresses()
        return _r("Phone access", "ok" if urls else "warn",
                  f"On: {urls[0]}" if urls else "On, but this Mac isn't on a Wi-Fi network.",
                  "" if urls else "Connect the Mac to Wi-Fi.")
    return _r("Phone access", "fail", ctx["phone_problem"]() or "Turned on but not running.",
              "Turn it off and on again in Settings › Use it on your phone, or restart the Mac.")


def check_backup(ctx):
    import backup
    if not settings.get().get("auto_backup", True):
        return _r("Backups", "warn", "Automatic backups are off.", "Turn them on in Settings › Backup.")
    last = backup.last()
    if not last:
        return _r("Backups", "warn", "No backup yet.", "Settings › Backup › Back up now (one is also made automatically).")
    days = (time.time() - last) / 86400
    when = "today" if days < 1 else f"{days:.0f} day{'s' if days >= 1.5 else ''} ago"
    if days > 21:
        return _r("Backups", "warn", f"Last backup was {when}.", "Settings › Backup › Back up now.")
    return _r("Backups", "ok", f"Last backup: {when}.")


def check_jobs(ctx):
    import jobs
    js = settings.get().get("jobs", [])
    if not js:
        return _r("Scheduled jobs", "skip", "None set up (optional).")
    failed = [j for j in js if jobs.state(j["id"]).get("error")]
    if failed:
        return _r("Scheduled jobs", "warn", f"\"{failed[0]['task'][:50]}\" failed last time: {jobs.state(failed[0]['id'])['error'][:120]}",
                  "Open 🧰 Tools › Scheduled jobs and press ▶ Run now to try it again.")
    return _r("Scheduled jobs", "ok", f"{len(js)} job{'s' if len(js) > 1 else ''} set up.")


CHECKS = [check_ollama, check_model, check_answer, check_memory, check_disk, check_search, check_pages,
          check_files, check_voice_out, check_voice_in, check_transcribe, check_pictures, check_screen,
          check_accessibility, check_shortcuts, check_reminders, check_mail, check_phone, check_backup, check_jobs]


def run_all(ctx):
    """Run every check, yielding each result as it finishes."""
    global last_results
    results = []
    for check in CHECKS:
        try:
            r = check(ctx)
        except Exception as e:
            r = _r(check.__name__.replace("check_", "").title(), "fail", f"The check itself failed: {e}",
                   "Send a problem report.")
        results.append(r)
        yield r
    last_results = results


# ---------- problem report ----------
def _log_tail(lines=250):
    path = DATA / "log.txt"
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return "(no log file)"


def report(ctx, what_happened=""):
    """Write a problem report into Downloads/Local AI and return its path. Contains no chats, files or memory."""
    import docs
    from brain import memory_gb
    st = settings.get()
    safe = {k: v for k, v in st.items() if k not in ("personas", "system_prompt", "jobs", "briefing", "code_folder", "job_email")}
    safe["briefing_on"] = st.get("briefing", {}).get("enabled")
    safe["jobs"] = len(st.get("jobs", []))
    lines = ["LOCAL AI PROBLEM REPORT", "=" * 40,
             f"Made: {datetime.datetime.now():%Y-%m-%d %H:%M}",
             f"App version: {ctx['version']}",
             f"Computer: {('macOS ' + platform.mac_ver()[0]) if MAC else platform.platform()}, {platform.machine()}, "
             f"{memory_gb():.0f} GB memory",
             f"Python: {sys.version.split()[0]}",
             f"Model: {ctx['brain'].model}"]
    if what_happened.strip():
        lines += ["", "What happened (in the user's words):", what_happened.strip()[:2000]]
    lines += ["", "Settings (no personal text):", str(safe), "", "Last errors shown in chats:"]
    lines += [f"  {t}  {e}" for t, e in recent_errors] or ["  (none)"]
    lines += ["", "Health check:" + ("" if last_results else " (not run yet)")]
    icon = {"ok": "✅", "warn": "⚠️", "fail": "❌", "skip": "➖"}
    lines += [f"  {icon[r['state']]} {r['name']}: {r['detail']}" for r in last_results]
    lines += ["", "Log (last lines):", _log_tail()]
    text = "\n".join(lines)
    home = str(Path.home())
    text = text.replace(home, "~")  # don't include the user's account name
    path = docs.save_bytes("Local AI problem report.txt", text.encode())
    if MAC:
        try:
            subprocess.run(["pbcopy"], input=text.encode(), timeout=5)
        except Exception:
            pass
    return path, text
