"""The app's local server: serves the chat window and runs the AI. Only reachable from this computer."""
import base64
import json
import re
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chats
import files
import memory
import projects
import settings
import voice
from brain import CONFIG, HERE, Brain

brain = Brain()
lock = threading.Lock()        # one answer at a time
stop = threading.Event()       # set by the Stop button
approvals = {}                 # code-run requests waiting for the user: id -> {"event", "run"}
threading.Thread(target=brain.warm_up, daemon=True).start()
PAGE = (HERE / "ui" / "index.html").read_bytes()
VERSION = (HERE / "VERSION").read_text().strip() if (HERE / "VERSION").exists() else "dev"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def start_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()

    def emit(self, ev):
        self.wfile.write((json.dumps(ev) + "\n").encode())
        self.wfile.flush()

    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/api/status":
            self.send_json({**brain.status(), "version": VERSION, "voice": voice.availability()})
        elif self.path == "/api/models":
            self.send_json({"current": brain.model, "installed": brain.installed_models()})
        elif self.path == "/api/settings":
            self.send_json({**settings.get(), "default_system_prompt": CONFIG["system_prompt"],
                            "memory": memory.all_items()})
        elif self.path.startswith("/api/file/"):
            f = files.load(self.path.rsplit("/", 1)[1])
            if not f or f.get("kind") != "image":
                self.send_error(404)
                return
            body = base64.b64decode(f["data"])
            self.send_response(200)
            self.send_header("Content-Type", f["mime"])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/speak/status":
            self.send_json({"speaking": bool(speaker and speaker.poll() is None)})
        elif self.path.startswith("/api/search?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            self.send_json(chats.search(q))
        elif self.path == "/api/projects":
            self.send_json(projects.all_projects())
        elif self.path == "/api/chats":
            self.send_json(chats.list_all())
        elif self.path.startswith("/api/chats/"):
            chat = chats.load(self.path.rsplit("/", 1)[1])
            self.send_json(chat) if chat else self.send_json({"error": "not found"}, 404)
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > 80 * 1024 * 1024:
            self.send_json({"error": "That file is too big (the limit is 50 MB)."}, 413)
            return
        data = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/api/stop":
            stop.set()
            for a in list(approvals.values()):
                a["event"].set()
            self.send_json({"ok": True})
        elif self.path == "/api/approve":
            a = approvals.get(data.get("id"))
            if a:
                a["run"] = bool(data.get("run"))
                a["event"].set()
            self.send_json({"ok": bool(a)})
        elif self.path == "/api/voice/listen":
            self.listen()
        elif self.path == "/api/voice/cancel":
            voice.cancel()
            self.send_json({"ok": True})
        elif self.path == "/api/project":
            self.send_json(projects.save(data))
        elif self.path == "/api/project/delete":
            projects.delete(data.get("id"))
            chats.unassign_project(data.get("id"))
            self.send_json({"ok": True})
        elif self.path == "/api/delete":
            chat = chats.load(data.get("id"))
            for turn in (chat or {}).get("turns", []):
                for f in turn.get("attachments", []):
                    files.delete(f["id"])
            chats.delete(data.get("id"))
            self.send_json({"ok": True})
        elif self.path == "/api/upload":
            try:
                item = files.save(str(data.get("name", "file"))[:200], base64.b64decode(data.get("data", "")))
                self.send_json(item)
            except files.FileError as e:
                self.send_json({"error": str(e)}, 400)
            except Exception as e:
                self.send_json({"error": f"Couldn't read that file ({e})."}, 400)
        elif self.path == "/api/settings":
            self.send_json(settings.update(data))
        elif self.path == "/api/speak":
            self.send_json({"ok": speak(data.get("text", ""))})
        elif self.path == "/api/speak/stop":
            speak("")
            self.send_json({"ok": True})
        elif self.path == "/api/export":
            self.send_json(export(data.get("title", "Chat"), data.get("html", "")))
        elif self.path == "/api/memory/add":
            memory.add(data.get("text", "")) if str(data.get("text", "")).strip() else None
            self.send_json(memory.all_items())
        elif self.path == "/api/memory/delete":
            memory.delete(data.get("id"))
            self.send_json(memory.all_items())
        elif self.path == "/api/memory/clear":
            memory.clear()
            self.send_json([])
        elif self.path == "/api/model":
            with lock:
                brain.set_model(data.get("model", brain.model))
            self.send_json(brain.status())
        elif self.path == "/api/pull":
            self.start_stream()
            for ev in brain.pull():
                self.emit(ev)
        elif self.path == "/api/chat":
            self.chat(data)
        else:
            self.send_error(404)

    def listen(self):
        """Listen for one spoken message and stream progress, ending with {'text': ...} or {'error': ...}."""
        self.start_stream()
        try:
            state = voice.availability()
            if state != "ok":
                msg = ("To use your voice, download the latest Local AI app once (see the README): the one you have "
                       "can't ask for the microphone." if state == "needs_new_app" else "Voice only works on a Mac.")
                self.emit({"error": msg})
                return
            if not voice.installed():
                self.emit({"status": "Installing voice tools (first time only, about a minute)…"})
                voice.install()
            if not voice.model_ready():
                self.emit({"status": "Loading speech recognition (first time downloads about 500 MB)…"})
                voice.load_model()
            self.emit({"status": "listening"})
            audio = voice.listen(on_start=lambda: self.emit({"status": "hearing"}))
            if audio is None:
                self.emit({"cancelled": True})
                return
            self.emit({"status": "transcribing"})
            self.emit({"text": voice.transcribe(audio)})
        except voice.VoiceError as e:
            self.emit({"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            voice.cancel()
        except Exception as e:
            self.emit({"error": f"Voice problem: {e}"})

    def chat(self, data):
        """Answer a message. Also handles regenerate (redo the last answer) and edit (change an earlier message)."""
        chat = chats.load(data.get("chat_id")) if data.get("chat_id") else None
        if not chat:
            chat = chats.new()
            if projects.get(data.get("project_id")):
                chat["project_id"] = data["project_id"]
        turns = chat["turns"]
        attached = []
        if data.get("regenerate"):
            while turns and turns[-1]["role"] == "assistant":
                turns.pop()
            last = turns.pop() if turns else {}
            text, attached = last.get("content", ""), last.get("attachments", [])
        else:
            if data.get("edit_index") is not None:
                del turns[int(data["edit_index"]):]
            text = data.get("text", "")
            for fid in data.get("attachments") or []:
                f = files.load(fid)
                if f:
                    attached.append({"id": f["id"], "name": f["name"], "pages": f.get("pages"),
                                     "kind": f.get("kind", "doc")})
            if attached and not text.strip():
                if all(f["kind"] == "image" for f in attached):
                    text = "Describe this picture in detail." if len(attached) == 1 else "Describe these pictures in detail."
                else:
                    text = "Summarise this." if len(attached) == 1 else "Summarise these files."
        if not text:
            self.send_json({"error": "empty message"}, 400)
            return
        if not chat["title"]:
            chat["title"] = text.strip().splitlines()[0][:60]
        mode, think = data.get("mode", "auto"), bool(data.get("think"))
        history = list(turns)
        user_turn = {"role": "user", "content": text}
        if attached:
            user_turn["attachments"] = attached
        turns.append(user_turn)
        project = projects.get(chat.get("project_id"))
        chat_files = (project["files"] if project else []) + [f for t in turns for f in t.get("attachments", [])]
        persona = next((p for p in settings.get()["personas"] if p["id"] == data.get("persona")), None)
        reply = {"role": "assistant", "content": "", "thinking": "", "tools": [], "mode": mode, "code": []}
        if persona:
            reply["persona"] = persona["name"]

        def approve(rid):  # wait for the Run / Skip click (or Stop)
            approvals[rid] = {"event": threading.Event(), "run": False}
            approvals[rid]["event"].wait(timeout=1800)
            return approvals.pop(rid)["run"] and not stop.is_set()

        self.start_stream()
        with lock:
            stop.clear()
            events = brain.ask(history, text, mode, think, chat_files, persona, project, approve,
                               bool(data.get("voice")))
            try:
                self.emit({"type": "chat", "id": chat["id"], "title": chat["title"], "project_id": chat.get("project_id")})
                for ev in events:
                    if stop.is_set():
                        reply["stopped"] = True
                        break
                    kind = ev["type"]
                    if kind == "token":
                        reply["content"] += ev["text"]
                    elif kind == "thinking":
                        reply["thinking"] += ev["text"]
                    elif kind == "tool":
                        reply["tools"].append({"name": ev["name"], "args": ev["args"]})
                        if mode == "auto":
                            reply["content"] = ""
                    elif kind == "error":
                        reply["error"] = ev["text"]
                    elif kind == "approve":
                        reply["code"].append({"id": ev["id"], "code": ev["code"]})
                    elif kind == "code_result":
                        for c in reply["code"]:
                            if c["id"] == ev["id"]:
                                c.update({k: ev.get(k) for k in ("ran", "ok", "output", "images")})
                    self.emit(ev)
            except (BrokenPipeError, ConnectionResetError):
                reply["stopped"] = True
            finally:
                events.close()
                turns.append(reply)
                chats.save(chat)


# ---------- read aloud (Mac voices) ----------
speaker = None


def speak(text):
    """Read text aloud with the Mac's built-in voice. Empty text just stops. Returns False where unsupported."""
    global speaker
    if speaker and speaker.poll() is None:
        speaker.terminate()
    if sys.platform != "darwin":
        return False
    if text.strip():
        speaker = subprocess.Popen(["say", "-r", "185"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        speaker.stdin.write(text.encode())
        speaker.stdin.close()
    return True


# ---------- export ----------
def export(title, html):
    """Save an exported chat into Downloads and open it in the web browser (where it can be printed to PDF)."""
    from pathlib import Path
    folder = Path.home() / "Downloads"
    folder.mkdir(exist_ok=True)
    safe = re.sub(r"[^\w\- ]+", "", title).strip()[:60] or "Chat"
    path = folder / f"{safe}.html"
    n = 2
    while path.exists():
        path = folder / f"{safe} ({n}).html"
        n += 1
    path.write_text(html, encoding="utf-8")
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        webbrowser.open(path.as_uri())
    return {"ok": True, "path": str(path)}


def make_server(port):
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    port = CONFIG.get("port", 7860)
    server = make_server(port)
    url = f"http://127.0.0.1:{port}"
    print(f"Chat window running at {url}  (close this window to stop it)")
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
