"""Attached files: pulls the text out of PDFs, Word documents and text files, stores it,
and picks the parts that matter for a question when a file is too long to fit."""
import base64
import io
import re
import time
import uuid

from storage import DATA, read_json, write_json

DIR = DATA / "files"
TEXT_TYPES = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".log", ".rtf",
              ".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".rb", ".php", ".swift",
              ".sh", ".sql", ".yaml", ".yml", ".toml", ".ini", ".css", ".tex"}
STOP = set("the a an and or of to in on for is are was were be it this that with as at by from what which who how why "
           "does do did can could should would about into than then there their them they you your me my our we "
           "page pages file document say says said tell give".split())


IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".bmp": "image/bmp"}


DATA_TYPES = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".json"}  # also kept as-is so code can open them


SUMMARY = re.compile(r"summar|overview|tl;?dr|main points|key points|takeaways|what(?:'s| is) (?:this|it) about|gist"
                     r"|explain (?:this|it)|in short|recap", re.I)


class FileError(Exception):
    pass


def extract(name, data):
    """Return (text, pages). PDFs get [Page N] markers so the AI can refer to pages."""
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    if ext == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                reader.decrypt("")
            pages = [(p.extract_text() or "").strip() for p in reader.pages]
        except Exception as e:
            raise FileError(f"Couldn't read this PDF ({e}).")
        if sum(len(t) for t in pages) < 30 * len(pages):  # little or no text: probably scanned pages
            import ocr
            scanned = ocr.pdf_text(data)
            if any(scanned):
                n = len(pages)
                note = "" if n <= ocr.MAX_PDF_PAGES else f"\n\n(Only the first {ocr.MAX_PDF_PAGES} of {n} pages were read.)"
                return "\n\n".join(f"[Page {i}]\n{t}" for i, t in enumerate(scanned, 1) if t) + note, n
        if not any(pages):
            raise FileError("This PDF has no readable text (it's probably scanned pages). Scanned PDFs can "
                            "only be read on a Mac.")
        return "\n\n".join(f"[Page {i}]\n{t}" for i, t in enumerate(pages, 1) if t), len(pages)
    if ext == ".docx":
        import docx
        try:
            d = docx.Document(io.BytesIO(data))
        except Exception as e:
            raise FileError(f"Couldn't read this Word document ({e}).")
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n\n".join(parts), None
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:
            raise FileError(f"Couldn't read this spreadsheet ({e}).")
        parts = []
        for ws in wb.worksheets:
            rows = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= 300:
                    rows.append("…(more rows; use run_python to analyse the whole sheet)")
                    break
                if any(v is not None for v in row):
                    rows.append(", ".join("" if v is None else str(v) for v in row))
            parts.append(f"[Sheet: {ws.title}]\n" + "\n".join(rows))
        return "\n\n".join(parts), None
    if ext == ".xls":
        raise FileError("Old .xls spreadsheets aren't supported. Save it as .xlsx or CSV first.")
    if ext == ".doc":
        raise FileError("Old .doc files aren't supported. Open it in Word or Pages and save it as .docx or PDF.")
    if ext in TEXT_TYPES or not ext:
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                return data.decode(enc), None
            except UnicodeDecodeError:
                continue
    raise FileError(f"I can't read {ext or 'this kind of'} files yet. Try a PDF, Word (.docx), text file or picture.")


def ext_of(name):
    return ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""


def save(name, data, read_text=True):
    ext = ext_of(name)
    if ext in (".heic", ".heif", ".tif", ".tiff"):  # iPhone photos: convert to JPEG
        import ocr
        converted = ocr.to_jpeg(data, ext)
        if not converted:
            raise FileError("Couldn't open this photo. Open it in Preview and use File > Export as JPEG.")
        data, ext = converted, ".jpg"
    import transcribe
    if ext in transcribe.AUDIO_TYPES:  # a recording: kept as-is, and turned into text when the message is sent
        if len(data) > transcribe.MAX_MB * 1024 * 1024:
            raise FileError(f"That recording is too big (the limit is {transcribe.MAX_MB} MB).")
        if len(data) < 1000:
            raise FileError("This recording looks empty.")
        item = {"id": uuid.uuid4().hex, "name": name, "kind": "audio", "chars": 0, "pages": None, "created": time.time()}
        DIR.mkdir(parents=True, exist_ok=True)
        (DIR / f"{item['id']}{ext}").write_bytes(data)
        write_json(f"files/{item['id']}.json", {**item, "text": "", "audio": f"{item['id']}{ext}"})
        return item
    if ext in IMAGE_TYPES:
        if len(data) < 32:
            raise FileError("This picture looks empty or damaged.")
        import ocr
        text = ocr.image_text(data) if read_text and ext != ".gif" else ""  # any writing in the picture, read on the Mac
        item = {"id": uuid.uuid4().hex, "name": name, "kind": "image", "mime": IMAGE_TYPES[ext],
                "chars": len(text), "pages": None, "created": time.time()}
        write_json(f"files/{item['id']}.json", {**item, "data": base64.b64encode(data).decode(), "text": text})
        return item
    text, pages = extract(name, data)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise FileError("This file looks empty.")
    item = {"id": uuid.uuid4().hex, "name": name, "pages": pages, "chars": len(text), "created": time.time(),
            "kind": "data" if ext in DATA_TYPES else "doc"}
    stored = {**item, "text": text}
    if ext in DATA_TYPES:
        stored["raw"] = base64.b64encode(data).decode()
    write_json(f"files/{item['id']}.json", stored)
    return item


def raw_bytes(f):
    return base64.b64decode(f["raw"])


def load(file_id):
    if not re.fullmatch(r"[0-9a-f]{32}", file_id or ""):
        return None
    return read_json(f"files/{file_id}.json", None)


def delete(file_id):
    if re.fullmatch(r"[0-9a-f]{32}", file_id or ""):
        f = load(file_id)
        if f and f.get("audio"):
            (DIR / f["audio"]).unlink(missing_ok=True)
        (DIR / f"{file_id}.json").unlink(missing_ok=True)


def set_transcript(file_id, text):
    """Store a recording's transcript as its text, and delete the audio (it isn't needed any more)."""
    f = load(file_id)
    if not f:
        return None
    if f.get("audio"):
        (DIR / f["audio"]).unlink(missing_ok=True)
    f.update(text=text, chars=len(text), audio=None, kind="doc")
    write_json(f"files/{file_id}.json", f)
    return f


def _chunks(text, size=1500):
    """Split into ~size-character pieces at paragraph breaks, remembering which page each starts on."""
    out, cur, page = [], "", None
    cur_page = None
    for para in text.split("\n\n"):
        m = re.match(r"\[Page (\d+)\]", para)
        if m:
            page = int(m.group(1))
        if cur and len(cur) + len(para) > size:
            out.append((cur_page, cur))
            cur = ""
        if not cur:
            cur_page = page
        cur += para + "\n\n"
        while len(cur) > size * 2:  # one huge paragraph
            out.append((cur_page, cur[:size]))
            cur = cur[size:]
    if cur.strip():
        out.append((cur_page, cur))
    return out


def context_for(file_items, question, budget):
    """Text of the attached files for the prompt, within `budget` characters.
    Short files go in whole; for long ones, the parts most related to the question are chosen."""
    docs = [f for f in (load(i["id"]) for i in file_items) if f and (f.get("kind") != "image" or f.get("text"))]
    if not docs:
        return ""
    share = budget // len(docs)
    words = {w for w in re.findall(r"[a-z0-9]{3,}", question.lower()) if w not in STOP}
    wanted_pages = {int(n) for n in re.findall(r"page\s*(\d+)", question.lower())}
    blocks = []
    for d in docs:
        label = f"{d['name']}" + (f", {d['pages']} pages" if d.get("pages") else "")
        if d.get("kind") == "image":
            label += " (text read from the picture; the picture itself is also attached)"
        if len(d["text"]) <= share:
            blocks.append(f"=== File: {label} ===\n{d['text']}\n=== End of {d['name']} ===")
            continue
        chunks = _chunks(d["text"])
        scored = []
        for idx, (page, chunk) in enumerate(chunks):
            low = chunk.lower()
            score = sum(low.count(w) for w in words)
            if page in wanted_pages:
                score += 1000
            if idx == 0:
                score += 3  # the start usually says what the document is
            scored.append((score, idx))
        if SUMMARY.search(question) and not wanted_pages:  # an overview: spread evenly over the whole file
            n_fit = max(1, int(share / (sum(len(c) for _, c in chunks) / len(chunks))) - 1)
            step = len(chunks) / n_fit
            scored = [(1 if any(int(i * step) == idx for i in range(n_fit)) else 0, idx) for _, idx in scored]
        chosen, used = set(), 0
        for score, idx in sorted(scored, key=lambda x: (-x[0], x[1])):
            n = len(chunks[idx][1])
            if used + n > share:
                continue
            chosen.add(idx)
            used += n
        parts, last = [], -1
        for idx in sorted(chosen):
            if idx != last + 1:
                parts.append("[…]")
            parts.append(chunks[idx][1].strip())
            last = idx
        blocks.append(f"=== File: {label} (too long to include in full: these are the parts most related "
                      f"to the question; […] marks skipped parts) ===\n" + "\n\n".join(parts) +
                      f"\n=== End of {d['name']} ===")
    return "\n\n".join(blocks)


def images_for(file_items, limit=4):
    """Base64 data of the pictures attached in a chat (the most recent `limit`)."""
    imgs = [f for f in (load(i["id"]) for i in file_items) if f and f.get("kind") == "image"]
    return [f["data"] for f in imgs[-limit:]]
