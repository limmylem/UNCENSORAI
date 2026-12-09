"""Backups of everything that matters (chats, attached files, memory, settings, projects, folder list,
briefings) as one .zip file: in iCloud Drive if it's set up (so it's safe if the Mac is lost), else in Downloads.
Models, the search index and installed tools aren't included: they can be downloaded or rebuilt."""
import datetime
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

import settings
from storage import DATA, read_json, write_json

KEEP = ["chats", "files", "memory.json", "settings.json", "projects.json", "folders.json", "briefing.json"]
ICLOUD = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
AUTO_KEEP = 5  # automatic backups kept


def folder():
    base = ICLOUD if ICLOUD.is_dir() else Path.home() / "Downloads"
    return base / "Local AI Backups"


def where():
    return "iCloud Drive › Local AI Backups" if ICLOUD.is_dir() else "Downloads › Local AI Backups"


def create(auto=False):
    """Make a backup now. Returns its Path."""
    dest = folder()
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H.%M")
    path = dest / f"Local AI backup {stamp}{' (auto)' if auto else ''}.zip"
    tmp = path.with_suffix(".partial")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("LOCAL-AI-BACKUP.txt", f"Local AI backup made {stamp}. Restore it from Settings > Backup.\n")
        for name in KEEP:
            p = DATA / name
            if p.is_file():
                z.write(p, name)
            elif p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file() and not f.name.endswith(".tmp"):
                        z.write(f, f.relative_to(DATA).as_posix())
    tmp.replace(path)
    state = read_json("backup.json", {})
    state["last"] = time.time()
    write_json("backup.json", state)
    if auto:
        olds = sorted(dest.glob("Local AI backup * (auto).zip"))
        for old in olds[:-AUTO_KEEP]:
            old.unlink(missing_ok=True)
    return path


def last():
    return read_json("backup.json", {}).get("last")


def restore(zip_path):
    """Replace the current chats, memory and settings with the ones in a backup (a backup of the current
    state is made first, so this can be undone)."""
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if "LOCAL-AI-BACKUP.txt" not in names:
            raise ValueError("That isn't a Local AI backup file.")
        safe = [n for n in names if n.split("/")[0] in KEEP and ".." not in n.split("/") and not n.startswith("/")]
        create()  # undo point
        with tempfile.TemporaryDirectory() as td:
            for n in safe:
                z.extract(n, td)
            for name in KEEP:
                src, dst = Path(td) / name, DATA / name
                if not src.exists():
                    continue
                if dst.is_dir():
                    shutil.rmtree(dst)
                elif dst.exists():
                    dst.unlink()
                shutil.move(str(src), str(dst))
    return len(safe)


def auto_due():
    st = settings.get()
    if not st.get("auto_backup", True):
        return False
    t = last()
    return not t or time.time() - t > 7 * 24 * 3600
