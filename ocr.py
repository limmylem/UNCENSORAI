"""Reading text in pictures and scanned PDFs with the Mac's built-in text recognition (Apple Vision).
Works offline. On other computers these return '' (nothing found) instead of failing."""
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_PDF_PAGES = 60


_tried_install = False


def available():
    """True on a Mac where Apple's text recognition can be used (its Python bridge is installed on first use)."""
    global _tried_install
    if sys.platform != "darwin":
        return False
    try:
        import Vision  # noqa: F401  (pyobjc-framework-Vision)
        return True
    except Exception:
        pass
    if _tried_install:
        return False
    _tried_install = True
    try:  # matches the pyobjc version pywebview already installed
        import objc
        subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q",
                        f"pyobjc-framework-Vision=={objc.__version__}"], capture_output=True, timeout=300)
        import importlib
        importlib.invalidate_caches()
        import Vision  # noqa: F401
        return True
    except Exception as e:
        print("text recognition unavailable:", e)
        return False


def image_text(data):
    """All the text Vision can find in a picture (PNG/JPEG/HEIC… bytes), top to bottom."""
    if not available():
        return ""
    try:
        import Vision
        from Foundation import NSData
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
            NSData.dataWithBytes_length_(data, len(data)), {})
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(True)
        if hasattr(req, "setAutomaticallyDetectsLanguage_"):
            req.setAutomaticallyDetectsLanguage_(True)
        handler.performRequests_error_([req], None)
        found = []
        for obs in req.results() or []:
            cands = obs.topCandidates_(1)
            if cands:
                box = obs.boundingBox()  # origin is bottom-left, values 0..1
                found.append((-round(box.origin.y + box.size.height, 2), box.origin.x, str(cands[0].string())))
        found.sort()
        lines, last_y = [], None
        for y, _, text in found:  # words on the same row go on one line
            if last_y is not None and abs(y - last_y) <= 0.01 and lines:
                lines[-1] += "  " + text
            else:
                lines.append(text)
            last_y = y
        return "\n".join(lines).strip()
    except Exception as e:
        print("ocr:", e)
        return ""


def pdf_text(data, on_page=None):
    """Text of a scanned PDF, page by page: renders each page as a picture and reads it."""
    if not available():
        return []
    try:
        import pypdfium2 as pdfium
    except Exception as e:
        print("ocr pdf:", e)
        return []
    import io
    pdf = pdfium.PdfDocument(data)
    pages = []
    for i in range(min(len(pdf), MAX_PDF_PAGES)):
        img = pdf[i].render(scale=2).to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        pages.append(image_text(buf.getvalue()))
        if on_page:
            on_page(i + 1)
    return pages


def to_jpeg(data, ext):
    """Convert an iPhone HEIC (or TIFF) photo to JPEG with the Mac's built-in 'sips'. Returns bytes or None."""
    if sys.platform != "darwin":
        return None
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / f"in{ext}", Path(d) / "out.jpg"
        src.write_bytes(data)
        r = subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "85", "-Z", "2560", str(src),
                            "--out", str(dst)], capture_output=True)
        return dst.read_bytes() if r.returncode == 0 and dst.exists() else None
