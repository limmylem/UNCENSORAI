"""Saving the AI's work as real files: Word (.docx), Excel (.xlsx), CSV, Markdown or text,
in ~/Downloads/Local AI. Markdown from the AI (headings, lists, bold, tables) becomes proper formatting."""
import csv
import io
import re
from pathlib import Path

FOLDER = Path.home() / "Downloads" / "Local AI"
FORMATS = {".docx", ".xlsx", ".csv", ".md", ".txt"}


def inside_folder(path):
    try:
        return Path(path).resolve().is_relative_to(FOLDER.resolve())
    except (OSError, ValueError):
        return False


def _target(filename, default_ext=".docx"):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(filename)).strip(" .")[:80] or "Document"
    stem, ext = (name.rsplit(".", 1)[0], "." + name.rsplit(".", 1)[1].lower()) if "." in name else (name, "")
    if ext not in FORMATS:
        stem, ext = name, default_ext
    FOLDER.mkdir(parents=True, exist_ok=True)
    path, n = FOLDER / f"{stem}{ext}", 2
    while path.exists():
        path, n = FOLDER / f"{stem} ({n}){ext}", n + 1
    return path


def _tables(md):
    """Markdown tables in the text, as lists of rows."""
    tables, cur = [], []
    for line in md.splitlines():
        if line.strip().startswith("|") or (cur and "|" in line):
            if re.match(r"^\s*\|?\s*:?-{2,}", line):
                continue
            cur.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif cur:
            tables.append(cur)
            cur = []
    if cur:
        tables.append(cur)
    return tables


def _number(v):
    t = v.replace(",", "").replace("£", "").replace("$", "").replace("€", "").strip()
    if t.endswith("%"):
        t = t[:-1]
    try:
        return float(t) if "." in t else int(t)
    except ValueError:
        return v


def _runs(par, text):
    """Add text to a Word paragraph, turning **bold** and *italic* into real formatting."""
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            par.add_run(part[1:-1]).font.name = "Menlo"
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            par.add_run(part[1:-1]).italic = True
        else:
            par.add_run(re.sub(r"\[([^\]]+)\]\((https?:[^)]+)\)", r"\1 (\2)", part))


def to_docx(md, path, title=None):
    import docx
    d = docx.Document()
    if title:
        d.add_heading(title, 0)
    lines, i, in_code, code = md.splitlines(), 0, False, []
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            if in_code:
                p = d.add_paragraph("\n".join(code))
                for r in p.runs:
                    r.font.name = "Menlo"
                code = []
            in_code = not in_code
            i += 1
            continue
        if in_code:
            code.append(line)
            i += 1
            continue
        if line.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            block = []
            while i < len(lines) and "|" in lines[i]:
                block.append(lines[i])
                i += 1
            rows = _tables("\n".join(block))[0]
            t = d.add_table(rows=len(rows), cols=max(len(r) for r in rows))
            t.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, val in enumerate(row):
                    cell = t.cell(r, c)
                    cell.text = ""
                    _runs(cell.paragraphs[0], val)
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            continue
        h = re.match(r"^(#{1,6})\s+(.*)", line)
        if h:
            d.add_heading(h.group(2).strip("# "), min(len(h.group(1)), 4))
        elif re.match(r"^\s*[-*+]\s+", line):
            _runs(d.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*+]\s+", "", line))
        elif re.match(r"^\s*\d+[.)]\s+", line):
            _runs(d.add_paragraph(style="List Number"), re.sub(r"^\s*\d+[.)]\s+", "", line))
        elif line.strip():
            _runs(d.add_paragraph(), line.strip())
        i += 1
    d.save(path)


def to_xlsx(content, path):
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    tables = _tables(content)
    if not tables:  # maybe CSV text
        rows = list(csv.reader(io.StringIO(content.strip())))
        tables = [rows] if rows and len(rows[0]) > 1 else [[[line] for line in content.splitlines() if line.strip()]]
    for n, rows in enumerate(tables):
        ws = wb.active if n == 0 else wb.create_sheet(f"Table {n + 1}")
        if n == 0:
            ws.title = "Sheet1" if len(tables) == 1 else "Table 1"
        for r, row in enumerate(rows, 1):
            for c, val in enumerate(row, 1):
                cell = ws.cell(row=r, column=c, value=val.replace("**", "") if r == 1 else _number(val.replace("**", "")))
                if r == 1:
                    cell.font = Font(bold=True)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(50, max(10, max(len(str(c.value or "")) for c in col) + 2))
    wb.save(path)


def save(filename, content, title=None):
    """Write content to a new file in ~/Downloads/Local AI. Returns the path."""
    path = _target(filename)
    ext = path.suffix
    if ext == ".docx":
        to_docx(content, path, title)
    elif ext == ".xlsx":
        to_xlsx(content, path)
    elif ext == ".csv":
        tables = _tables(content)
        if tables:
            with open(path, "w", newline="") as f:
                csv.writer(f).writerows(tables[0])
        else:
            path.write_text(content)
    else:
        path.write_text(content)
    return path


def save_bytes(relative_name, data):
    """Save raw bytes (e.g. a picture) under Downloads/Local AI, without overwriting. Returns the Path."""
    sub, _, name = relative_name.rpartition("/")
    folder = FOLDER / sub if sub else FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    stem, ext = (name.rsplit(".", 1)[0], "." + name.rsplit(".", 1)[1]) if "." in name else (name, "")
    path, n = folder / name, 2
    while path.exists():
        path, n = folder / f"{stem} ({n}){ext}", n + 1
    path.write_bytes(data)
    return path
