"""Using Local AI from a phone or tablet on the same Wi-Fi. Off until the user turns it on in Settings.
A passcode protects it: the phone signs in once and stays signed in (a long random cookie).
Wrong passcodes are slowed down, so it can't be guessed."""
import hashlib
import hmac
import secrets
import socket
import subprocess
import sys
import threading
import time

from storage import read_json, write_json

PORT = 8765
COOKIE = "localai_session"
_fails = {}          # ip -> (count, locked_until)
_lock = threading.Lock()


def _state():
    return read_json("phone.json", {"enabled": False, "salt": "", "hash": "", "tokens": {}})


def _hash(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), 200_000).hex()


def enabled():
    s = _state()
    return bool(s["enabled"] and s["hash"])


def has_passcode():
    return bool(_state()["hash"])


def configure(on, passcode=None):
    """Turn phone access on or off, optionally setting a new passcode (which signs out every phone)."""
    with _lock:
        s = _state()
        if passcode:
            passcode = str(passcode).strip()
            if len(passcode) < 6:
                raise ValueError("Use a passcode of at least 6 characters.")
            s["salt"] = secrets.token_hex(16)
            s["hash"] = _hash(passcode, s["salt"])
            s["tokens"] = {}
        if on and not s["hash"]:
            raise ValueError("Choose a passcode first.")
        s["enabled"] = bool(on)
        write_json("phone.json", s)


def sign_out_all():
    with _lock:
        s = _state()
        s["tokens"] = {}
        write_json("phone.json", s)


def login(ip, passcode):
    """Returns (token, None) on success, or (None, message)."""
    now = time.time()
    count, until = _fails.get(ip, (0, 0))
    if until > now:
        return None, f"Too many wrong tries. Wait {int(until - now) + 1} seconds."
    s = _state()
    if s["hash"] and hmac.compare_digest(_hash(str(passcode), s["salt"]), s["hash"]):
        _fails.pop(ip, None)
        token = secrets.token_urlsafe(32)
        with _lock:
            s = _state()
            s["tokens"][hashlib.sha256(token.encode()).hexdigest()] = now
            write_json("phone.json", s)
        return token, None
    count += 1
    wait = 0 if count < 5 else min(3600, 30 * 2 ** (count - 5))
    _fails[ip] = (count, now + wait)
    return None, "Wrong passcode." + (f" Wait {wait} seconds before trying again." if wait else "")


def valid(cookie_header):
    if not cookie_header:
        return False
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE and value:
            return hashlib.sha256(value.encode()).hexdigest() in _state()["tokens"]
    return False


def addresses():
    """Web addresses the phone can use: the Mac's name (works on most home networks) and its Wi-Fi IP."""
    out = []
    if sys.platform == "darwin":
        try:
            name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True,
                                  timeout=3).stdout.strip()
            if name:
                out.append(f"http://{name}.local:{PORT}")
        except Exception:
            pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # picks the network the Mac is on; nothing is actually sent
            ip = s.getsockname()[0]
        if not ip.startswith("127."):
            out.append(f"http://{ip}:{PORT}")
    except OSError:
        pass
    return out


def qr_svg(text):
    try:
        import segno
        return segno.make(text, error="m").svg_inline(scale=5, border=2, dark="#000", light="#fff")
    except Exception:
        return ""


LOGIN_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Local AI</title>
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Local AI">
<style>
 body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#15161a;color:#e6e6e6;
      font:16px/1.5 -apple-system,system-ui,sans-serif}
 form{width:min(340px,88vw);text-align:center} h1{font-size:24px;margin:0 0 4px} p{color:#8b8f98;margin:0 0 22px}
 input{width:100%;box-sizing:border-box;font:inherit;font-size:20px;padding:12px;border-radius:10px;border:1px solid #2a2d34;
       background:#1d1f24;color:inherit;text-align:center;letter-spacing:.15em}
 button{margin-top:12px;width:100%;font:inherit;padding:12px;border:0;border-radius:10px;background:#6b9cff;color:#0b1020;font-weight:600}
 #err{color:#ff7b7b;min-height:24px;margin-top:12px}
</style></head><body><form id="f"><h1>Local AI</h1><p>Enter the passcode you chose on your Mac.</p>
<input id="code" type="password" autocomplete="current-password" autofocus placeholder="Passcode">
<button>Sign in</button><div id="err"></div></form>
<script>
document.getElementById("f").onsubmit = async e => {
  e.preventDefault();
  const r = await fetch("/login", {method: "POST", headers: {"Content-Type": "application/json"},
                                   body: JSON.stringify({passcode: document.getElementById("code").value})});
  const j = await r.json();
  if (j.ok) location.href = "/"; else document.getElementById("err").textContent = j.error;
};
</script></body></html>"""
