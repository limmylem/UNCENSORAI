"""🗂️ Tidy a folder: the AI looks at the file names (and a little of each document) in one folder and suggests
sub-folders to sort them into. Nothing moves until the user approves, and every tidy-up can be undone."""
import json
import re
import shutil
import time
import uuid
from pathlib import Path

from storage import read_json, write_json

MAX_FILES = 400
PLAN_SCHEMA = {
    "type": "object",
    "properties": {"moves": {"type": "array", "items": {"type": "object", "properties": {
        "file": {"type": "string"}, "folder": {"type": "string"}}, "required": ["file", "folder"]}}},
    "required": ["moves"],
}
KINDS = {"Pictures": {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".tiff", ".bmp", ".svg"},
         "Videos": {".mp4", ".mov", ".m4v", ".avi", ".mkv"}, "Music and audio": {".mp3", ".m4a", ".wav", ".aac", ".flac"},
         "Installers": {".dmg", ".pkg", ".exe", ".msi"}, "Archives": {".zip", ".rar", ".7z", ".gz", ".tar"},
         "Spreadsheets": {".xlsx", ".xls", ".csv", ".numbers"}, "Presentations": {".pptx", ".ppt", ".key"},
         "Documents": {".pdf", ".docx", ".doc", ".txt", ".pages", ".rtf", ".md"}}


class OrganiseError(Exception):
    pass


def _check_folder(path):
    p = Path(path).expanduser()
    if not p.is_dir():
        raise OrganiseError("That folder doesn't exist.")
    home = Path.home()
    if p in (Path("/"), home, home / "Library") or p.is_relative_to(home / "Library") or not p.is_relative_to(home):
        raise OrganiseError("Choose a normal folder inside your home folder, like Downloads, Desktop or Documents.")
    return p


def listing(folder):
    """The loose files at the top of the folder (sub-folders are left alone)."""
    files = [f for f in sorted(folder.iterdir(), key=lambda f: f.name.lower())
             if f.is_file() and not f.name.startswith(".") and not f.name.endswith((".download", ".crdownload", ".part"))]
    return files[:MAX_FILES]


def _clean_folder_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(name)).strip(" .")
    return " ".join(name.split())[:50]


def plan(brain, path, how=""):
    """Suggest where each file should go. Returns {'folder', 'groups': {folder: [file names]}, 'existing': [...]}."""
    folder = _check_folder(path)
    files = listing(folder)
    if not files:
        raise OrganiseError("There are no loose files in that folder to tidy.")
    existing = [d.name for d in folder.iterdir() if d.is_dir() and not d.name.startswith(".")][:60]
    lines = []
    for f in files:
        st = f.stat()
        lines.append(f"{f.name}  ({st.st_size // 1024} KB, {time.strftime('%Y-%m', time.localtime(st.st_mtime))})")
    prompt = ("Sort these files into sub-folders so the folder is tidy and easy to browse. Group by what the files "
              "are about (e.g. 'Tax and bills', 'Holiday 2025', 'Work - Acme', 'Recipes'), falling back to the kind of "
              "file (Pictures, Installers, Archives...) when the name doesn't say. Aim for roughly 4 to 12 folders with "
              "short, clear names; reuse an existing sub-folder when one fits. Every file must appear exactly once, "
              "with its exact name.\n"
              + (f"The user's wishes: {how.strip()[:400]}\n" if how.strip() else "")
              + (f"\nExisting sub-folders: {', '.join(existing)}\n" if existing else "")
              + f"\nFiles in '{folder.name}':\n" + "\n".join(lines))
    groups = {}
    try:
        r = brain.client.chat(model=brain.model, messages=[{"role": "user", "content": prompt}], format=PLAN_SCHEMA,
                              think=False, keep_alive="30m", options={"num_ctx": 16384, "temperature": 0.2})
        for m in json.loads(r.message.content).get("moves", []):
            name, target = str(m.get("file", "")).strip(), _clean_folder_name(m.get("folder", ""))
            if target:
                groups.setdefault(target, set()).add(name)
    except Exception as e:
        print("organise plan:", e)
    by_name = {f.name: f for f in files}
    placed, out = set(), {}
    for target, names in groups.items():
        for n in names:
            if n in by_name and n not in placed:
                out.setdefault(target, []).append(n)
                placed.add(n)
    def kind(name):
        ext = Path(name).suffix.lower()
        return next((k for k, exts in KINDS.items() if ext in exts), "Other")
    for f in files:  # anything the AI missed: with files of the same kind, else a folder for that kind
        if f.name not in placed:
            k = kind(f.name)
            same = [t for t, names in out.items() if names and all(kind(n) == k for n in names)]
            out.setdefault(same[0] if same and k != "Other" else k, []).append(f.name)
    return {"folder": str(folder), "groups": {k: sorted(v, key=str.lower) for k, v in sorted(out.items())},
            "existing": existing, "count": len(files)}


def apply(path, groups):
    """Move the files. groups: {sub-folder: [file names]}. Returns the undo record."""
    folder = _check_folder(path)
    moves = []
    for target, names in (groups or {}).items():
        target = _clean_folder_name(target)
        if not target:
            continue
        dest_dir = folder / target
        for name in names:
            src = folder / str(name)
            if "/" in str(name) or not src.is_file() or src.parent != folder:
                continue
            dest_dir.mkdir(exist_ok=True)
            dest, n = dest_dir / src.name, 2
            while dest.exists():
                dest, n = dest_dir / f"{src.stem} ({n}){src.suffix}", n + 1
            shutil.move(str(src), str(dest))
            moves.append([str(src), str(dest)])
    record = {"id": uuid.uuid4().hex[:10], "folder": str(folder), "moves": moves, "at": time.time()}
    history = read_json("organise.json", [])[-9:]
    write_json("organise.json", history + [record])
    return record


def last():
    h = read_json("organise.json", [])
    return h[-1] if h else None


def undo(record_id):
    """Put the files of one tidy-up back where they were. Returns how many were moved back."""
    history = read_json("organise.json", [])
    rec = next((r for r in history if r["id"] == record_id), None)
    if not rec:
        raise OrganiseError("Nothing to undo.")
    back = 0
    for src, dest in reversed(rec["moves"]):
        s, d = Path(src), Path(dest)
        if d.is_file() and not s.exists():
            shutil.move(str(d), str(s))
            back += 1
            try:
                d.parent.rmdir()  # remove the folder if it's now empty
            except OSError:
                pass
    write_json("organise.json", [r for r in history if r["id"] != record_id])
    return back
