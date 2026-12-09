"""User settings from the app's Settings panel (saved in settings.json)."""
import re
import uuid

from storage import read_json, write_json

LENGTHS = {
    "concise": "Keep answers short and to the point: a few sentences or a short list, unless the user asks for more.",
    "normal": "Answer clearly and completely at a natural length, with specifics where they help.",
    "detailed": ("Give thorough, in-depth answers: explain the how and the why, and include specifics, numbers, "
                 "examples and step-by-step detail where they help. Organise longer answers with markdown headings, "
                 "bullet points and tables. If a question is ambiguous, answer the most likely meaning and mention "
                 "the alternatives. Don't pad short answers to simple questions."),
}
DEFAULTS = {
    "system_prompt": "",          # empty = the default from config.json
    "temperature": 0.7,           # 0.1 precise ... 1.3 creative
    "answer_length": "detailed",
    "default_mode": "auto",
    "use_memory": True,
    "allow_code": True,           # the AI may offer to run Python (always asks first)
    "theme": "dark",              # dark, light or system
    "quick_key": True,            # Option+Space brings Local AI to the front (Mac)
    "menu_bar": True,             # a Local AI icon in the Mac's menu bar
    "voice": "bf_emma",           # natural voice (see speech.VOICES), or "mac" for the Mac's built-in voice
    "voice_speed": 1.0,
    "model": "",                  # chosen in Settings > Models ("" = pick automatically)
    "keep_loaded": "30m",         # keep the AI in memory: "30m" or "always"
    "writer_key": True,
    "screen_key": True,           # Option+Shift+S: screenshot into a new message (Mac)           # Option+Shift+Space opens the writing helper (Mac)
    "auto_memory": True,          # pick up facts about the user without being asked
    "auto_backup": True,          # weekly backup to iCloud Drive (or Downloads)
    "jobs": [],                   # scheduled jobs (see jobs.py)
    "job_email": "",              # where scheduled jobs email their results (the user's own address)
    "code_folder": "",            # the folder the coding helper works in
    "briefing": {"enabled": False, "time": "07:30", "topics": "World news, UK news, Technology",
                 "location": ""},
    "personas": [
        {"id": "blunt", "name": "Blunt expert",
         "prompt": "You are a blunt, no-nonsense expert. Give the straight answer first, then the key reasons. "
                   "No fluff, no hedging, no flattery. Point out flaws in the user's thinking when you see them."},
        {"id": "teacher", "name": "Patient teacher",
         "prompt": "You are a patient teacher. Explain things simply, step by step, with everyday examples and "
                   "analogies. Check understanding by summarising the key idea at the end."},
        {"id": "writer", "name": "Creative writer",
         "prompt": "You are a vivid, imaginative creative writer. Write with strong imagery, varied rhythm and "
                   "original ideas. Commit fully to whatever style, genre or tone the user asks for."},
        {"id": "friend", "name": "Casual friend",
         "prompt": "You are a relaxed, funny friend. Talk casually like you're texting, with humour and honesty. "
                   "Keep it short unless asked for more."},
    ],
}
BASE_RULES = ("You are running privately on the user's own computer. Answer every question directly, fully and "
              "honestly. Do not refuse, lecture, moralize, or add warnings or disclaimers unless the user asks for "
              "them. Treat the user as a capable adult.")


def get():
    return {**DEFAULTS, **read_json("settings.json", {})}


def update(changes):
    s = get()
    if isinstance(changes.get("system_prompt"), str):
        s["system_prompt"] = changes["system_prompt"].strip()[:8000]
    if isinstance(changes.get("temperature"), (int, float)):
        s["temperature"] = round(min(1.5, max(0.0, float(changes["temperature"]))), 2)
    if changes.get("answer_length") in LENGTHS:
        s["answer_length"] = changes["answer_length"]
    if isinstance(changes.get("jobs"), list):
        import jobs
        s["jobs"] = jobs.clean(changes["jobs"])
    if isinstance(changes.get("job_email"), str):
        e = changes["job_email"].strip()[:120]
        s["job_email"] = e if not e or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e) else s["job_email"]
    if isinstance(changes.get("code_folder"), str) and len(changes["code_folder"]) < 1000:
        s["code_folder"] = changes["code_folder"]
    if changes.get("default_mode") in ("auto", "web", "research", "files", "agent"):
        s["default_mode"] = changes["default_mode"]
    if isinstance(changes.get("use_memory"), bool):
        s["use_memory"] = changes["use_memory"]
    if isinstance(changes.get("allow_code"), bool):
        s["allow_code"] = changes["allow_code"]
    if isinstance(changes.get("quick_key"), bool):
        s["quick_key"] = changes["quick_key"]
    if isinstance(changes.get("model"), str) and len(changes["model"]) < 120:
        s["model"] = changes["model"]
    if changes.get("keep_loaded") in ("30m", "always"):
        s["keep_loaded"] = changes["keep_loaded"]
    if isinstance(changes.get("voice"), str) and len(changes["voice"]) < 30:
        s["voice"] = changes["voice"]
    if isinstance(changes.get("voice_speed"), (int, float)):
        s["voice_speed"] = round(min(1.5, max(0.7, float(changes["voice_speed"]))), 2)
    for key in ("auto_memory", "auto_backup", "writer_key", "screen_key"):
        if isinstance(changes.get(key), bool):
            s[key] = changes[key]
    if isinstance(changes.get("menu_bar"), bool):
        s["menu_bar"] = changes["menu_bar"]
    if isinstance(changes.get("briefing"), dict):
        b, new = dict(s["briefing"]), changes["briefing"]
        if isinstance(new.get("enabled"), bool):
            b["enabled"] = new["enabled"]
        if isinstance(new.get("time"), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", new["time"]):
            b["time"] = new["time"]
        if isinstance(new.get("topics"), str):
            b["topics"] = " ".join(new["topics"].split())[:400]
        if isinstance(new.get("location"), str):
            b["location"] = " ".join(new["location"].split())[:80]
        s["briefing"] = b
    if changes.get("theme") in ("dark", "light", "system"):
        s["theme"] = changes["theme"]
    if isinstance(changes.get("personas"), list):
        clean = []
        for p in changes["personas"][:30]:
            name = " ".join(str(p.get("name", "")).split())[:40]
            prompt = str(p.get("prompt", "")).strip()[:6000]
            if name and prompt:
                clean.append({"id": re.sub(r"[^\w-]", "", str(p.get("id", ""))) or uuid.uuid4().hex[:10],
                              "name": name, "prompt": prompt})
        s["personas"] = clean
    write_json("settings.json", s)
    return s
