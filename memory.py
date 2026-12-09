"""Long-term memory: facts about the user that are included in every chat (saved in memory.json)."""
import re
import time
import uuid

from storage import read_json, write_json

MAX_ITEMS = 100

# "remember that I live in Leeds", "please remember: my dog is called Max"
REMEMBER = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?remember(?:\s+that|\s*:)?\s+(.{3,})", re.I | re.S)


def all_items():
    return read_json("memory.json", [])


def add(text, learned=False):
    text = " ".join(str(text).split())[:300].rstrip(".")
    if not text:
        return None
    text = text[0].upper() + text[1:] + "."
    items = all_items()
    if any(i["text"].lower() == text.lower() for i in items):
        return None
    item = {"id": uuid.uuid4().hex[:12], "text": text, "created": time.time()}
    if learned:
        item["learned"] = True
    items = (items + [item])[-MAX_ITEMS:]
    write_json("memory.json", items)
    return item


def delete(item_id):
    write_json("memory.json", [i for i in all_items() if i["id"] != item_id])


def clear():
    write_json("memory.json", [])


def explicit_request(message):
    """If the message is 'remember that …', return the fact to save."""
    m = REMEMBER.match(message)
    if not m:
        return None
    fact = m.group(1).strip()
    return fact
