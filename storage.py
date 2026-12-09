"""Where the app keeps its data: ~/Library/Application Support/Local AI on the Mac app, else ./data."""
import json
import os
from pathlib import Path

DATA = Path(os.environ.get("LOCALAI_DATA") or Path(__file__).parent / "data")


def read_json(name, default):
    try:
        return json.loads((DATA / name).read_text())
    except (OSError, ValueError):
        return default


def write_json(name, obj):
    path = DATA / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(path)
