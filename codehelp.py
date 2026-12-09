"""🧑‍💻 Coding helper: the AI can look through one code folder the user chose (list, read and search files) and
suggest changes. Every change is shown first (what's removed and added) and only saved when the user clicks
Apply; the old version is kept so it can be undone."""
import difflib
import re
import shutil
import time
import uuid
from pathlib import Path

from storage import DATA, read_json, write_json

SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build", ".next", ".idea", ".vscode",
        "target", "Pods", ".build", "DerivedData", ".gradle", "vendor", ".mypy_cache", ".pytest_cache", "coverage"}
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".dmg", ".exe", ".so", ".dylib", ".o",
          ".a", ".class", ".jar", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".mov", ".pyc", ".sqlite", ".db",
          ".lock", ".icns", ".psd", ".webp", ".heic"}
BACKUPS = DATA / "code-backups"
HINT = ("You are a coding helper working in the user's project folder \"{name}\". Look before you answer: use "
        "list_files, search_code and read_file to find and read the relevant code (don't guess what a file "
        "contains). Explain things in plain language. To change code, use edit_file (replace an exact piece of "
        "existing text with new text; include a few lines around it so it's unique) or create_file for a new file. "
        "Each change is shown to the user, who clicks Apply or Skip, so make small, focused changes and say why. "
        "If a change was skipped, don't retry it: ask what they'd like instead. Finish with a short summary of "
        "what you found or changed and how to try it.")

TOOLS = [
    {"type": "function", "function": {"name": "list_files", "description": "List the files and folders in the project (or a sub-folder of it).",
     "parameters": {"type": "object", "properties": {"folder": {"type": "string", "description": "Sub-folder, relative to the project. Empty for the top."}}}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a file in the project, with line numbers.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Path relative to the project"},
                                                     "start_line": {"type": "integer", "description": "First line to show (default 1)"}},
                    "required": ["path"]}}},
    {"type": "function", "function": {"name": "search_code", "description": "Find lines containing some text (case-insensitive) in all project files.",
     "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}},
    {"type": "function", "function": {"name": "edit_file", "description": "Change a file: replace an exact piece of existing text with new text. The user approves it first.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string", "description": "Exact existing text, copied from read_file (without line numbers)"},
                                                     "new_text": {"type": "string"}, "reason": {"type": "string", "description": "One line: why"}},
                    "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {"name": "create_file", "description": "Create a new file in the project. The user approves it first.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}, "reason": {"type": "string"}},
                    "required": ["path", "content"]}}},
]
NAMES = {t["function"]["name"] for t in TOOLS}


class CodeError(Exception):
    pass


def root(folder):
    p = Path(folder or "").expanduser()
    if not folder or not p.is_dir():
        raise CodeError("Choose your code folder first (click 🧑‍💻 Code, then 'choose folder').")
    return p.resolve()


def inside(base, rel):
    p = (base / str(rel or "").strip().lstrip("/")).resolve()
    if not p.is_relative_to(base) or any(part in SKIP for part in p.relative_to(base).parts):
        raise CodeError(f"'{rel}' is outside the project folder.")
    return p


def _walk(base, limit=3000):
    out = []
    stack = [base]
    while stack and len(out) < limit:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            continue
        for e in entries:
            if e.name in SKIP or e.name.startswith(".") and e.name not in (".env.example", ".gitignore"):
                continue
            if e.is_dir():
                stack.append(e)
            elif e.suffix.lower() not in BINARY:
                out.append(e)
    return out


def list_files(base, folder=""):
    d = inside(base, folder)
    if not d.is_dir():
        raise CodeError(f"There's no folder called '{folder}'.")
    lines = []
    for e in sorted(d.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
        if e.name in SKIP or e.name.startswith("."):
            continue
        if e.is_dir():
            n = sum(1 for _ in e.iterdir()) if e.is_dir() else 0
            lines.append(f"{e.relative_to(base)}/  ({n} items)")
        else:
            lines.append(f"{e.relative_to(base)}  ({e.stat().st_size:,} bytes)")
    total = len(_walk(base))
    return (f"Project '{base.name}' ({total} text files in all). Contents of '{folder or '.'}':\n" +
            "\n".join(lines[:300]) or "(empty)")


def read_file(base, path, start_line=1):
    p = inside(base, path)
    if not p.is_file():
        raise CodeError(f"There's no file called '{path}'. Use list_files or search_code to find it.")
    if p.suffix.lower() in BINARY:
        raise CodeError("That isn't a text file.")
    text = p.read_text(errors="replace")
    lines = text.splitlines()
    start = max(1, int(start_line or 1))
    chunk = lines[start - 1:start - 1 + 400]
    body = "\n".join(f"{i:5} | {l}" for i, l in enumerate(chunk, start))
    more = f"\n(… {len(lines) - start + 1 - len(chunk)} more lines: read_file with start_line={start + len(chunk)})" \
        if start - 1 + len(chunk) < len(lines) else ""
    return f"{path} ({len(lines)} lines)\n{body}{more}"


def search_code(base, text):
    text = str(text or "").strip()
    if not text:
        raise CodeError("Give some text to search for.")
    low, hits = text.lower(), []
    for f in _walk(base):
        try:
            if f.stat().st_size > 500_000:
                continue
            for i, line in enumerate(f.read_text(errors="replace").splitlines(), 1):
                if low in line.lower():
                    hits.append(f"{f.relative_to(base)}:{i}: {line.strip()[:200]}")
                    if len(hits) >= 80:
                        return "\n".join(hits) + "\n(more matches not shown)"
        except OSError:
            continue
    return "\n".join(hits) or f"No lines contain '{text}'."


def propose(base, name, args):
    """Work out a change without saving it. Returns {'path', 'new', 'diff', 'content', 'reason'}."""
    rel = str(args.get("path", "")).strip().lstrip("/")
    p = inside(base, rel)
    if name == "create_file":
        if p.exists():
            raise CodeError(f"{rel} already exists: use edit_file to change it.")
        content = str(args.get("content", ""))
        old = ""
    else:
        if not p.is_file():
            raise CodeError(f"There's no file called '{rel}'.")
        old = p.read_text(errors="replace")
        find, repl = str(args.get("old_text", "")), str(args.get("new_text", ""))
        if not find:
            raise CodeError("old_text is empty: copy the exact text to replace from read_file.")
        n = old.count(find)
        if n == 0:
            stripped = "\n".join(l.rstrip() for l in find.splitlines())
            if stripped and old.count(stripped) == 1:
                find, n = stripped, 1
        if n == 0:
            raise CodeError(f"That text isn't in {rel} exactly as written. read_file it again and copy it exactly "
                            "(without the line numbers).")
        if n > 1:
            raise CodeError(f"That text appears {n} times in {rel}: include more lines around it so it's unique.")
        content = old.replace(find, repl, 1)
    diff = "".join(difflib.unified_diff(old.splitlines(True), content.splitlines(True), f"{rel} (before)",
                                        f"{rel} (after)", n=2))
    return {"path": rel, "new": name == "create_file", "diff": diff[:20000], "content": content,
            "reason": " ".join(str(args.get("reason", "")).split())[:200]}


def apply(base, change):
    """Save an approved change, keeping the old version for undo. Returns the change id."""
    p = inside(base, change["path"])
    cid = uuid.uuid4().hex[:12]
    backup = None
    if p.exists():
        backup = BACKUPS / cid / p.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, backup)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(change["content"])
    log = read_json("code-changes.json", [])[-199:]
    write_json("code-changes.json", log + [{"id": cid, "path": str(p), "backup": str(backup) if backup else None,
                                             "at": time.time()}])
    return cid


def undo(cid):
    log = read_json("code-changes.json", [])
    rec = next((r for r in log if r["id"] == cid), None)
    if not rec:
        raise CodeError("That change can't be undone any more.")
    p = Path(rec["path"])
    if rec["backup"]:
        shutil.copy2(rec["backup"], p)
    else:
        p.unlink(missing_ok=True)  # it was a new file
    write_json("code-changes.json", [r for r in log if r["id"] != cid])
    return True


def short(text):
    return re.sub(r"\s+", " ", text)[:120]
