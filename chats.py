"""Saved conversations: one JSON file per chat.
On the Mac app they live in ~/Library/Application Support/Local AI/chats, otherwise in ./data/chats."""
import json
import re
import time
import uuid

from storage import DATA

DIR = DATA / "chats"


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
            out.append({"id": c["id"], "title": c["title"] or "New chat", "updated": c["updated"],
                        "project_id": c.get("project_id")})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda c: c["updated"], reverse=True)


def search(query):
    """Chats whose title or messages contain every word of the query, newest first, with a snippet."""
    words = [w for w in query.lower().split() if w]
    if not words:
        return []
    out = []
    for f in DIR.glob("*.json") if DIR.exists() else []:
        try:
            c = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        texts = [c.get("title", "")] + [t.get("content", "") for t in c.get("turns", [])]
        whole = "\n".join(texts).lower()
        if not all(w in whole for w in words):
            continue
        snippet = ""
        for t in texts[1:]:
            i = t.lower().find(words[0])
            if i >= 0:
                start = max(0, i - 40)
                piece = re.sub(r"[#*_`>|]+", "", t[start:i + 80])
                snippet = ("…" if start else "") + " ".join(piece.split()) + "…"
                break
        out.append({"id": c["id"], "title": c["title"] or "New chat", "updated": c["updated"], "snippet": snippet})
    return sorted(out, key=lambda c: c["updated"], reverse=True)[:50]


def unassign_project(project_id):
    """When a project is deleted, its chats stay but move out of it."""
    for f in DIR.glob("*.json") if DIR.exists() else []:
        try:
            c = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if c.get("project_id") == project_id:
            c["project_id"] = None
            save(c)
