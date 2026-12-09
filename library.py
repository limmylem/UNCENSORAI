"""'My files': folders on this Mac that the AI can search. Each folder's documents are split into passages and
turned into vectors by a small local embedding model, so a question finds the passages that mean the same
thing, even with different words. Everything stays on this computer."""
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import numpy as np

import files
from storage import DATA, read_json, write_json

INDEX = DATA / "index"
TYPES = {".pdf", ".docx", ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".html", ".htm", ".xlsx", ".rtf",
         ".py", ".js", ".ts", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".sh", ".sql",
         ".yaml", ".yml", ".toml", ".tex", ".log"}
SKIP_DIRS = {"node_modules", "Library", "__pycache__", "venv", ".venv", "site-packages"}
MAX_FILES, MAX_BYTES = 5000, 40 * 1024 * 1024

status = {}            # folder id -> {"state", "done", "total", "message"}
_lock = threading.Lock()


def folders():
    items = read_json("folders.json", [])
    for f in items:
        f["status"] = status.get(f["id"], {"state": "ready" if f.get("chunks") else "new"})
    return items


def _save_folders(items):
    write_json("folders.json", [{k: v for k, v in f.items() if k != "status"} for f in items])


def add(path):
    p = Path(path).expanduser()
    if not p.is_dir():
        raise ValueError("That folder doesn't exist.")
    if p == Path.home() or p == Path("/"):
        raise ValueError("That's too big to search. Choose a specific folder, like Documents or a project folder.")
    items = folders()
    if any(Path(f["path"]) == p for f in items):
        raise ValueError("That folder is already added.")
    item = {"id": uuid.uuid4().hex[:12], "path": str(p), "name": p.name or str(p), "files": 0, "chunks": 0}
    _save_folders(items + [item])
    return item


def remove(folder_id):
    _save_folders([f for f in folders() if f["id"] != folder_id])
    d = INDEX / folder_id
    for name in ("meta.json", "vectors.npy"):
        (d / name).unlink(missing_ok=True)
    status.pop(folder_id, None)


def _scan(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS and not d.endswith(".app")]
        for name in filenames:
            if name.startswith(".") or name.startswith("~$"):
                continue
            p = Path(dirpath) / name
            if p.suffix.lower() in TYPES:
                try:
                    st = p.stat()
                except OSError:
                    continue
                if st.st_size <= MAX_BYTES:
                    out.append((str(p), st.st_mtime))
                    if len(out) >= MAX_FILES:
                        return out
    return out


def _passages(text, size=1100):
    """Split a document into ~size-character passages, keeping track of PDF page numbers."""
    out, page = [], None
    for page_no, chunk in files._chunks(text, size):
        clean = re.sub(r"\[Page \d+\]\s*", "", chunk).strip()
        if len(clean) > 40:
            out.append((page_no, clean))
    return out


def _embed(client, model, texts):
    vecs = []
    for i in range(0, len(texts), 32):
        r = client.embed(model=model, input=texts[i:i + 32], keep_alive="10m")
        vecs.extend(r.embeddings)
    v = np.array(vecs, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def index_folder(client, model, folder_id):
    """(Re)build a folder's index. Only new or changed files are read again."""
    with _lock:
        items = folders()
        f = next((x for x in items if x["id"] == folder_id), None)
        if not f:
            return
        st = status[folder_id] = {"state": "indexing", "done": 0, "total": 0, "message": "Looking through the folder…"}
        try:
            d = INDEX / folder_id
            d.mkdir(parents=True, exist_ok=True)
            old_meta = read_json(f"index/{folder_id}/meta.json", {"files": {}, "chunks": []})
            old_vecs = np.load(d / "vectors.npy") if (d / "vectors.npy").exists() and old_meta["chunks"] else None
            found = _scan(f["path"])
            st["total"] = len(found)
            keep_files = {p: m for p, m in found if old_meta["files"].get(p) == m}
            chunks, vec_parts = [], []
            if old_vecs is not None:
                keep_idx = [i for i, c in enumerate(old_meta["chunks"]) if c["file"] in keep_files]
                chunks = [old_meta["chunks"][i] for i in keep_idx]
                if keep_idx:
                    vec_parts.append(old_vecs[keep_idx])
            file_mtimes = dict(keep_files)
            st["done"] = len(keep_files)
            for path, mtime in found:
                if path in keep_files:
                    continue
                st["message"] = "Reading " + Path(path).name
                try:
                    text, _ = files.extract(Path(path).name, Path(path).read_bytes())
                    ps = _passages(text)
                    if ps:
                        rel = os.path.relpath(path, f["path"])
                        vecs = _embed(client, model, [f"search_document: {rel}\n{t}" for _, t in ps])
                        vec_parts.append(vecs)
                        chunks += [{"file": path, "page": pg, "text": t} for pg, t in ps]
                except Exception as e:  # unreadable file: skip it, but remember it so it isn't retried every time
                    print("index skip", path, e)
                file_mtimes[path] = mtime
                st["done"] += 1
            vectors = np.concatenate(vec_parts) if vec_parts else np.zeros((0, 1), dtype=np.float32)
            np.save(d / "vectors.npy", vectors)
            write_json(f"index/{folder_id}/meta.json", {"files": file_mtimes, "chunks": chunks})
            f.update(files=len(file_mtimes), chunks=len(chunks), indexed=time.time())
            _save_folders(items)
            status[folder_id] = {"state": "ready", "message": f"{len(file_mtimes)} files ready"}
        except Exception as e:
            status[folder_id] = {"state": "error", "message": str(e)}


def search(client, model, query, k=8):
    """The k passages across all folders that best match the query."""
    q = _embed(client, model, [f"search_query: {query}"])[0]
    results = []
    for f in folders():
        d = INDEX / f["id"]
        if not (d / "vectors.npy").exists():
            continue
        vecs = np.load(d / "vectors.npy")
        if not len(vecs) or vecs.shape[1] != len(q):
            continue
        meta = read_json(f"index/{f['id']}/meta.json", {"chunks": []})
        scores = vecs @ q
        words = {w for w in re.findall(r"[a-z0-9]{4,}", query.lower())}
        for i in np.argsort(-scores)[:k * 3]:
            c = meta["chunks"][i]
            bonus = 0.02 * sum(w in c["text"].lower() for w in words)  # a little help for exact words and names
            results.append((float(scores[i]) + bonus, {**c, "folder": f["name"]}))
    results.sort(key=lambda x: -x[0])
    out, per_file = [], {}
    for score, c in results:
        if per_file.get(c["file"], 0) >= 3:  # don't let one file crowd out the rest
            continue
        per_file[c["file"]] = per_file.get(c["file"], 0) + 1
        out.append({**c, "score": round(score, 3)})
        if len(out) >= k:
            break
    return out
