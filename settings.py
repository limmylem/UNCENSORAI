"""User settings from the app's Settings panel (saved in settings.json)."""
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
}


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
    if changes.get("default_mode") in ("auto", "web", "research"):
        s["default_mode"] = changes["default_mode"]
    if isinstance(changes.get("use_memory"), bool):
        s["use_memory"] = changes["use_memory"]
    write_json("settings.json", s)
    return s
