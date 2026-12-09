"""Projects: folders of chats that share instructions and files (saved in projects.json)."""
import time
import uuid

from storage import read_json, write_json


def all_projects():
    return read_json("projects.json", [])


def get(project_id):
    return next((p for p in all_projects() if p["id"] == project_id), None)


def save(data):
    """Create (no id) or update a project. Returns the project."""
    items = all_projects()
    name = " ".join(str(data.get("name", "")).split())[:60] or "Untitled project"
    instructions = str(data.get("instructions", "")).strip()[:8000]
    files = [{k: f.get(k) for k in ("id", "name", "kind", "pages")} for f in data.get("files", []) if f.get("id")]
    existing = next((p for p in items if p["id"] == data.get("id")), None)
    if existing:
        existing.update(name=name, instructions=instructions, files=files)
        project = existing
    else:
        project = {"id": uuid.uuid4().hex, "name": name, "instructions": instructions, "files": files,
                   "created": time.time()}
        items.append(project)
    write_json("projects.json", items)
    return project


def delete(project_id):
    write_json("projects.json", [p for p in all_projects() if p["id"] != project_id])
