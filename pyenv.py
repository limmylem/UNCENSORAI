"""Private Python 3.12 environments for extras that need a newer Python than the app itself
(the picture tools and the natural voice). Set up once with 'uv', inside the app's data folder."""
import os
import subprocess
import sys

from storage import DATA


class EnvError(Exception):
    pass


def _run(cmd, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        out = (r.stderr or r.stdout).strip()
        raise EnvError(out.splitlines()[-1] if out else f"{cmd[0]} failed")


def python(name):
    if os.name == "nt":
        return DATA / name / "Scripts" / "python.exe"
    return DATA / name / "bin" / "python"


def ensure(name, packages, status):
    """Create DATA/<name> (Python 3.12) if needed and install `packages` into it."""
    try:
        import uv  # noqa: F401
    except ImportError:
        status("Getting the installer…")
        _run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "uv"])
    uv = [sys.executable, "-m", "uv"]
    env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(DATA / "python")}
    if not python(name).exists():
        status("Getting Python 3.12 (first time only)…")
        _run(uv + ["venv", "--python", "3.12", str(DATA / name)], env)
    _run(uv + ["pip", "install", "--python", str(python(name)), *packages], env)
