"""Runs Python code the AI wrote (only after the user clicks Run), for exact maths, data analysis and charts.
Files attached to the chat are copied into a fresh temporary folder, so the code can open them by name.
Charts drawn with matplotlib are saved as pictures and shown in the chat."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import files

TIMEOUT = 60
PREAMBLE = '''
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as _plt
_chart_n = [0]
def _save_show(*a, **k):
    for num in _plt.get_fignums():
        _chart_n[0] += 1
        _plt.figure(num).savefig(f"chart_{_chart_n[0]}.png", dpi=130, bbox_inches="tight")
    _plt.close("all")
_plt.show = _save_show
plt = _plt  # common names, in case the AI's code forgets to import them
try:
    import numpy as np
    import pandas as pd
except ImportError:
    pass
'''
EPILOGUE = '''
_save_show()
'''


def safe_name(name):
    return re.sub(r"[^\w.\- ]+", "_", name).strip() or "file"


def run(code, attachments):
    """Returns {'output': text, 'images': [file items], 'ok': bool}."""
    with tempfile.TemporaryDirectory(prefix="localai-") as tmp:
        folder = Path(tmp)
        for a in attachments or []:
            f = files.load(a["id"])
            if f and f.get("raw"):
                (folder / safe_name(f["name"])).write_bytes(files.raw_bytes(f))
            elif f and f.get("text") and f.get("kind") != "image":
                (folder / (safe_name(f["name"]) + ".txt")).write_text(f["text"])
        script = folder / "script.py"
        script.write_text(PREAMBLE + "\n" + code + "\n" + EPILOGUE)
        try:
            p = subprocess.run([sys.executable, "-I", str(script)], cwd=folder, capture_output=True, text=True,
                               timeout=TIMEOUT)
            output = (p.stdout + ("\n" + p.stderr if p.stderr.strip() else "")).strip()
            ok = p.returncode == 0
        except subprocess.TimeoutExpired:
            output, ok = f"Stopped: the code took longer than {TIMEOUT} seconds.", False
        if len(output) > 6000:
            output = output[:3000] + "\n…(output shortened)…\n" + output[-2500:]
        images = []
        for png in sorted(folder.glob("chart_*.png"), key=lambda x: int(re.sub(r"\D", "", x.stem) or 0))[:6]:
            images.append(files.save(png.name, png.read_bytes()))
        return {"output": output, "images": images, "ok": ok}
