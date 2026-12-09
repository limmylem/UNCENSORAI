"""🌙 Scheduled jobs: tasks the AI does by itself at set times, e.g. "every Sunday at 9pm, find the best deals on
running shoes". Each result is saved as a chat in the "🌙 Scheduled jobs" project, with a notification, and
can be emailed to the user. The app must be open (the Mac can be asleep: a missed job runs when it wakes, the
same day)."""
import datetime
import re
import threading
import time
import uuid

import chats
import projects
import settings
from storage import read_json, write_json

PROJECT_NAME = "🌙 Scheduled jobs"
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
running = set()


def _state():
    return read_json("jobs.json", {"project_id": None, "runs": {}})


def state(job_id):
    return _state()["runs"].get(job_id, {})


def all_states():
    return _state()["runs"]


def _project_id():
    s = _state()
    if not projects.get(s.get("project_id")):
        p = projects.save({"name": PROJECT_NAME, "instructions": "Results of scheduled jobs, done by Local AI on its own."})
        s["project_id"] = p["id"]
        write_json("jobs.json", s)
    return s["project_id"]


def clean(jobs):
    """Tidy job settings from the window."""
    out = []
    for j in (jobs or [])[:20]:
        task = " ".join(str(j.get("task", "")).split())[:1000]
        if not task:
            continue
        when = j.get("when") if j.get("when") in ["daily", "weekdays"] + DAYS else "daily"
        t = j.get("time") if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(j.get("time", ""))) else "21:00"
        out.append({"id": re.sub(r"[^\w-]", "", str(j.get("id", "")))[:20] or uuid.uuid4().hex[:10],
                    "created": j.get("created") if isinstance(j.get("created"), (int, float)) else time.time(),
                    "task": task, "when": when, "time": t,
                    "mode": j.get("mode") if j.get("mode") in ("research", "agent", "auto") else "research",
                    "email": bool(j.get("email")), "enabled": j.get("enabled", True) is not False})
    return out


def collect(events, reply):
    """Turn a stream of answer events into a saved reply (like the chat window does)."""
    for ev in events:
        kind = ev["type"]
        if kind == "token":
            reply["content"] += ev["text"]
        elif kind == "thinking":
            reply["thinking"] += ev["text"]
        elif kind == "tool":
            reply["tools"].append({"name": ev["name"], "args": ev["args"]})
            if reply.get("mode") in ("auto", "agent"):
                reply["content"] = ""
        elif kind == "error":
            reply["error"] = ev["text"]
        elif kind == "found":
            reply["found"] = ev["files"]
        elif kind == "saved":
            reply["saved"].append({"path": ev["path"], "name": ev["name"]})
        elif kind == "step":
            reply.setdefault("steps", []).append(ev["text"])
        elif kind == "added":
            reply.setdefault("added", []).append({k: ev[k] for k in ("kind", "title", "when", "where")})
        elif kind == "note":
            reply.setdefault("notes", []).append(ev["text"])
        elif kind == "picture":
            reply["pictures"].append({k: ev[k] for k in ("id", "prompt", "path", "shape")})
        elif kind == "stats":
            reply["stats"] = {k: ev[k] for k in ("tokens", "seconds", "total")}
    return reply


def plain(md):
    """Markdown answer -> readable plain text for an email."""
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", md)
    t = re.sub(r"^#+\s*", "", t, flags=re.M)
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def run(brain, lock, job, notify):
    """Do one job now (waits for any answer in progress). Returns the new chat's id."""
    if job["id"] in running:
        return None
    running.add(job["id"])
    chat_id, error = None, ""
    try:
        with lock:
            chat = chats.new()
            chat["project_id"] = _project_id()
            today = datetime.date.today()
            chat["title"] = f"🌙 {job['task'][:45]} · {today:%d %b}"
            reply = {"role": "assistant", "content": "", "thinking": "", "tools": [], "mode": job["mode"], "code": [],
                     "found": [], "saved": [], "pictures": []}
            chat["turns"] = [{"role": "user", "content": job["task"]}, reply]
            try:
                collect(brain.ask([], job["task"], job["mode"]), reply)
            except Exception as e:
                reply["error"] = f"The job failed ({e})."
            chats.save(chat)
            chat_id, error = chat["id"], reply.get("error", "")
        if job.get("email") and reply["content"].strip():
            to = settings.get().get("job_email", "").strip()
            if to:
                try:
                    import macapps
                    body = plain(reply["content"])
                    if reply["saved"]:
                        body += "\n\nFiles saved in Downloads/Local AI: " + ", ".join(s["name"] for s in reply["saved"])
                    macapps.send_email(to, f"Local AI: {job['task'][:60]}", body + "\n\n— Sent by Local AI on your Mac")
                except Exception as e:
                    error = error or f"Done, but couldn't send the email ({e})."
        notify(("⚠️ " + error[:80]) if error else f"🌙 Done: {job['task'][:60]}")
    finally:
        s = _state()
        s["runs"][job["id"]] = {"last": datetime.date.today().isoformat(), "chat_id": chat_id, "error": error,
                                "at": time.time()}
        write_json("jobs.json", s)
        running.discard(job["id"])
    return chat_id


def due(job, now=None):
    now = now or datetime.datetime.now()
    if not job.get("enabled", True) or job["id"] in running:
        return False
    day = DAYS[now.weekday()]
    if job["when"] == "weekdays" and day in ("sat", "sun"):
        return False
    if job["when"] in DAYS and job["when"] != day:
        return False
    hh, mm = (int(x) for x in job["time"].split(":"))
    if now.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp() < job.get("created", 0):
        return False  # made after today's time: first run is next time
    return state(job["id"]).get("last") != now.date().isoformat() and (now.hour, now.minute) >= (hh, mm)


def scheduler(brain, lock, notify):
    def loop():
        time.sleep(90)
        while True:
            for job in settings.get().get("jobs", []):
                try:
                    if due(job):
                        run(brain, lock, job, notify)
                except Exception as e:
                    print("job:", e)
            time.sleep(30)
    threading.Thread(target=loop, daemon=True).start()
