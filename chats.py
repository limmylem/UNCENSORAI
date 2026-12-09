"""Saved conversations: one JSON file per chat.
On the Mac app they live in ~/Library/Application Support/Local AI/chats, otherwise in ./data/chats."""
import json
import os
import re
import time
import uuid
from pathlib import Path

DIR = Path(os.environ.get("LOCALAI_DATA") or Path(__file__).parent / "data") / "chats"


def _path(chat_id):
    if not re.fullmatch(r"[0-9a-f]{32}", chat_id or ""):
        raise ValueError("bad chat id")
    return DIR / f"{chat_id}.json"


def new():
    now = time.time()
    return {"id": uuid.uuid4().hex, "title": "", "created": now, "updated": now, "turns": []}


def load(chat_id):
    try:
        return json.loads(_path(chat_id).read_text())
    except (OSError, ValueError):
        return None


def save(chat):
    DIR.mkdir(parents=True, exist_ok=True)
    chat["updated"] = time.time()
    tmp = _path(chat["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(chat, ensure_ascii=False))
    tmp.replace(_path(chat["id"]))


def delete(chat_id):
    try:
        _path(chat_id).unlink()
    except (OSError, ValueError):
        pass


def list_all():
    out = []
    for f in DIR.glob("*.json") if DIR.exists() else []:
        try:
            c = json.loads(f.read_text())
            out.append({"id": c["id"], "title": c["title"] or "New chat", "updated": c["updated"]})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda c: c["updated"], reverse=True)
