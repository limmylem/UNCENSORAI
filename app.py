"""The app's servers. The main one serves the chat window and runs the AI, and is only reachable from this
computer. If the user turns on phone access, a second one (passcode protected) is reachable on the home Wi-Fi."""
import base64
import json
import re
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import backup
import briefing
import chats
import codehelp
import courses
import docs
import files
import health
import jobs
import library
import links
import memory
import organise
import phone
import pictures
import projects
import settings
import speech
import transcribe
import voice
from brain import CONFIG, HERE, PERSONAL, Brain

brain = Brain()
lock = threading.Lock()        # one answer at a time
stop = threading.Event()       # set by the Stop button
approvals = {}                 # code-run requests waiting for the user: id -> {"event", "run"}
threading.Thread(target=brain.warm_up, daemon=True).start()
PAGE = (HERE / "ui" / "index.html").read_bytes()
VERSION = (HERE / "VERSION").read_text().strip() if (HERE / "VERSION").exists() else "dev"
pick_folder_hook = None        # set by the Mac app: shows a "choose folder" window, returns a path or None
pick_file_hook = None          # same, for choosing a backup .zip
writer_done_hook = None        # set by the Mac app: hides the writing helper window
window_hooks = {}              # set by the Mac app: "hide" / "show" the main window (for screenshots)
# things a phone may not do: they act on the Mac itself (microphone, speakers, Finder, downloads, models, phone settings)
MAC_ONLY = ("/api/screenshot", "/api/writer", "/api/phone", "/api/voice/", "/api/speak", "/api/pick_folder", "/api/open", "/api/library/add", "/api/backup",
            "/api/library/remove", "/api/model/delete", "/api/pull", "/api/export", "/api/organise", "/api/code/",
            "/api/health", "/api/report")


def open_file(path):
    """Open a file in its usual app."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif sys.platform == "win32":
        import os
        os.startfile(str(path))
    else:
        webbrowser.open(Path(path).as_uri())


def reveal(path):
    """Show a file in Finder (Mac) or File Explorer (Windows)."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    elif sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(Path(path))])
    else:
        webbrowser.open(Path(path).parent.as_uri())


def index_all():
    """Bring every 'My files' folder up to date (only changed files are read again)."""
    for f in library.folders():
        brain.index_folder(f["id"])


def allowed_file(path):
    """Files the window may open or download: ones the AI saved, and ones in the user's 'My files' folders."""
    try:
        p = Path(path).resolve()
    except (OSError, ValueError):
        return False
    if not p.is_file():
        return False
    return docs.inside_folder(p) or any(p.is_relative_to(Path(f["path"]).resolve()) for f in library.folders())


def pick_folder(prompt="Choose a folder for Local AI to search"):
    if pick_folder_hook:
        return pick_folder_hook(prompt)
    if sys.platform == "darwin":
        r = subprocess.run(["osascript", "-e", f'POSIX path of (choose folder with prompt "{prompt}")'],
                           capture_output=True, text=True)
        return r.stdout.strip() or None
    return None


def pick_file():
    if pick_file_hook:
        return pick_file_hook()
    if sys.platform == "darwin":
        r = subprocess.run(["osascript", "-e", 'POSIX path of (choose file with prompt "Choose a Local AI backup '
                            '(.zip)" of type {"zip", "public.zip-archive"})'], capture_output=True, text=True)
        return r.stdout.strip() or None
    return None


def start_indexing(folder_id=None):
    target = (lambda: brain.index_folder(folder_id)) if folder_id else index_all
    threading.Thread(target=target, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    remote = False   # True on the phone server

    def log_message(self, *a):
        pass

    def allowed(self):
        """Block web pages from other sites talking to this server (they can't send the right Host/Origin)."""
        host = self.headers.get("Host", "")
        if not self.remote and host.split(":")[0] not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        if self.command == "POST" and origin and origin != f"http://{host}":
            return False
        if self.remote and self.path.split("?")[0].startswith(MAC_ONLY):
            return False
        return True

    def send_file(self, path, download=False):
        p = Path(path)
        body = p.read_bytes()
        mime = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".pdf": "application/pdf",
                ".csv": "text/csv; charset=utf-8", ".txt": "text/plain; charset=utf-8",
                ".md": "text/plain; charset=utf-8"}.get(p.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        disp = "attachment" if download else "inline"
        self.send_header("Content-Disposition", f"{disp}; filename*=UTF-8''{urllib.parse.quote(p.name)}")
        self.end_headers()
        self.wfile.write(body)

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
        if not self.allowed():
            self.send_json({"error": "Not allowed here."}, 403)
            return
        if self.path.split("?")[0] == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/api/status":
            self.send_json({**brain.status(), "version": VERSION, "remote": self.remote, "ollama_old": ollama_old(),
                            "platform": sys.platform,
                            "natural_voice": speech.ready() and settings.get().get("voice", "mac") != "mac",
                            "voice": "unsupported" if self.remote else voice.availability()})
        elif self.path == "/api/models":
            from brain import memory_gb
            self.send_json({"current": brain.model, "installed": brain.installed_models(),
                            "details": brain.installed_models(sizes=True), "catalog": CONFIG.get("catalog", []),
                            "memory_gb": round(memory_gb())})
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
            self.send_json({"speaking": bool(speaker and speaker.poll() is None) or speech.speaking()})
        elif self.path == "/api/voice/setup":
            self.send_json({"ready": speech.ready(), **speech.setup_status, "voices": speech.VOICES})
        elif self.path.startswith("/api/tts?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            st = settings.get()
            try:
                path = speech.synth(q.get("text", [""])[0][:1500], q.get("voice", [st["voice"]])[0],
                                    st.get("voice_speed", 1.0))
                body = path.read_bytes()
                path.unlink(missing_ok=True)
            except speech.SpeechError as e:
                self.send_json({"error": str(e)}, 409)
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/api/search?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            self.send_json(chats.search(q))
        elif self.path == "/api/library":
            self.send_json(library.folders())
        elif self.path == "/api/backup":
            self.send_json({"last": backup.last(), "where": backup.where()})
        elif self.path == "/api/writer":
            import writer
            self.send_json({"text": writer.state.get("text", ""), "grabbed": writer.state.get("grabbed", False),
                            "auto": writer.trusted()})
        elif self.path == "/api/briefing":
            self.send_json(briefing.latest())
        elif self.path == "/api/courses":
            self.send_json(courses.all_courses())
        elif self.path == "/api/jobs":
            st = settings.get()
            self.send_json({"jobs": st.get("jobs", []), "email": st.get("job_email", ""), "runs": jobs.all_states(),
                            "running": sorted(jobs.running)})
        elif self.path == "/api/organise/last":
            self.send_json(organise.last() or {})
        elif self.path.startswith("/api/download?"):
            path = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("path", [""])[0]
            if not allowed_file(path):
                self.send_error(404)
                return
            self.send_file(path, download=True)
        elif self.path == "/api/phone":
            urls = phone.addresses()
            self.send_json({"enabled": phone.enabled(), "has_passcode": phone.has_passcode(), "urls": urls,
                            "running": phone_server is not None, "problem": phone_problem,
                            "qr": phone.qr_svg(urls[0]) if urls else ""})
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
        if length > 220 * 1024 * 1024:
            self.send_json({"error": "That file is too big."}, 413)
            return
        data = json.loads(self.rfile.read(length) or b"{}")
        if not self.allowed():
            self.send_json({"error": "Not allowed here."}, 403)
            return
        if self.path == "/api/stop":
            stop.set()
            pictures.cancel()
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
            if self.remote:  # only the Mac itself chooses which folder the coding helper may change
                data.pop("code_folder", None)
            self.send_json(settings.update(data))
        elif self.path == "/api/health":
            self.start_stream()
            try:
                for r in health.run_all(health_context()):
                    self.emit(r)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif self.path == "/api/report":
            try:
                path, _ = health.report(health_context(), str(data.get("what", "")))
                reveal(path)
                self.send_json({"ok": True, "path": str(path), "name": path.name})
            except Exception as e:
                self.send_json({"error": f"Couldn't make the report ({e})."}, 500)
        elif self.path == "/api/course/new":
            try:
                with lock:
                    self.send_json(courses.create(brain, data.get("topic", ""), data.get("level", "beginner")))
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
            except Exception as e:
                self.send_json({"error": f"Couldn't plan the course ({e})."}, 500)
        elif self.path == "/api/course/update":
            chat = data.get("chat")
            self.send_json(courses.update(data.get("id"), data.get("done"),
                                          (int(chat[0]), str(chat[1])) if isinstance(chat, list) and len(chat) == 2 else None) or {})
        elif self.path == "/api/course/delete":
            c = courses.remove(data.get("id"))
            if c:
                projects.delete(c["project_id"])
                chats.unassign_project(c["project_id"])
            self.send_json({"ok": True})
        elif self.path == "/api/jobs":
            settings.update({k: data[k] for k in ("jobs", "job_email") if k in data})
            self.send_json({"ok": True})
        elif self.path == "/api/jobs/run":
            job = next((j for j in settings.get().get("jobs", []) if j["id"] == data.get("id")), None)
            if job:
                threading.Thread(target=jobs.run, args=(brain, lock, job, briefing.notify), daemon=True).start()
            self.send_json({"ok": bool(job)})
        elif self.path == "/api/organise/pick":
            self.send_json({"path": pick_folder("Choose a folder to tidy up")})
        elif self.path == "/api/organise/plan":
            try:
                with lock:
                    self.send_json(organise.plan(brain, data.get("path", ""), str(data.get("how", ""))))
            except organise.OrganiseError as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/organise/apply":
            try:
                rec = organise.apply(data.get("path", ""), data.get("groups") or {})
                self.send_json({"ok": True, "id": rec["id"], "moved": len(rec["moves"])})
            except (organise.OrganiseError, OSError) as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/organise/undo":
            try:
                self.send_json({"ok": True, "back": organise.undo(data.get("id"))})
            except (organise.OrganiseError, OSError) as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/code/folder":
            path = pick_folder("Choose your code folder")
            if path:
                settings.update({"code_folder": path})
            self.send_json({"path": settings.get().get("code_folder", "")})
        elif self.path == "/api/code/undo":
            try:
                self.send_json({"ok": codehelp.undo(data.get("id"))})
            except (codehelp.CodeError, OSError) as e:
                self.send_json({"error": str(e)}, 400)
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
            name = str(data.get("model", brain.model))[:120]
            with lock:
                brain.set_model(name)
            settings.update({"model": name})
            threading.Thread(target=brain.warm_up, daemon=True).start()
            self.send_json(brain.status())
        elif self.path == "/api/model/delete":
            try:
                brain.delete_model(data.get("name", ""))
                self.send_json({"ok": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/briefing/run":
            run_briefing_now()
            self.send_json({"ok": True})
        elif self.path == "/api/writer/rewrite":
            self.start_stream()
            with lock:
                try:
                    for piece in brain.rewrite(str(data.get("text", ""))[:20000], data.get("action", "fix"),
                                               str(data.get("lang", "English"))[:40]):
                        self.emit({"token": piece})
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as e:
                    self.emit({"error": str(e)})
        elif self.path == "/api/writer/replace":
            import writer
            text = str(data.get("text", ""))
            if writer_done_hook and writer.state.get("auto"):
                writer_done_hook()
            pasted = False
            try:
                pasted = writer.replace(text)
            except Exception as e:
                print("writer paste:", e)
            self.send_json({"pasted": pasted})
        elif self.path == "/api/writer/permission":
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])
            self.send_json({"ok": True})
        elif self.path == "/api/screenshot":
            import screen
            try:
                self.send_json(screen.capture(window_hooks.get("hide"), window_hooks.get("show")))
            except Exception as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/voice/setup":
            if speech.setup_status["state"] != "installing":
                speech.setup_status.update(state="installing", message="Starting…")
                threading.Thread(target=lambda: _quiet(speech.install), daemon=True).start()
            self.send_json({"ok": True})
        elif self.path == "/api/backup/create":
            try:
                path = backup.create()
                self.send_json({"ok": True, "path": str(path), "name": path.name})
            except Exception as e:
                self.send_json({"error": f"Backup failed ({e})."}, 500)
        elif self.path == "/api/backup/restore":
            path = pick_file()
            if not path:
                self.send_json({"cancelled": True})
                return
            try:
                with lock:
                    n = backup.restore(path)
                self.send_json({"ok": True, "files": n})
            except Exception as e:
                self.send_json({"error": f"Couldn't restore it ({e})."}, 400)
        elif self.path == "/api/pick_folder":
            self.send_json({"path": pick_folder()})
        elif self.path == "/api/library/add":
            try:
                item = library.add(data.get("path", ""))
                start_indexing(item["id"])
                self.send_json(library.folders())
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/library/remove":
            library.remove(data.get("id"))
            self.send_json(library.folders())
        elif self.path == "/api/library/reindex":
            if not any(f["status"]["state"] == "indexing" for f in library.folders()):
                start_indexing(data.get("id"))
            self.send_json({"ok": True})
        elif self.path == "/api/open":
            path = data.get("path", "")
            if not allowed_file(path):
                self.send_json({"error": "That file isn't there any more."}, 404)
            else:
                reveal(path) if data.get("reveal") else open_file(path)
                self.send_json({"ok": True})
        elif self.path == "/api/save_answer":
            try:
                title = str(data.get("title") or "Answer")[:60]
                path = docs.save(f"{title}.{data.get('format', 'docx')}", data.get("content", ""), title)
                self.send_json({"ok": True, "path": str(path), "name": path.name})
            except Exception as e:
                self.send_json({"error": f"Couldn't save it ({e})."}, 400)
        elif self.path == "/api/phone":
            try:
                phone.configure(bool(data.get("enabled")), data.get("passcode") or None)
                start_phone() if phone.enabled() else stop_phone()
                self.send_json({"ok": True, "problem": phone_problem})
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
        elif self.path == "/api/phone/signout":
            phone.sign_out_all()
            self.send_json({"ok": True})
        elif self.path == "/api/pull":
            self.start_stream()
            for ev in brain.pull(data.get("model") or None):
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

    def read_links(self, text, user_turn, reply):
        """YouTube videos and web pages linked in the message are read and attached to it like files."""
        have = {f["name"] for f in user_turn.get("attachments", [])}
        added = False
        for url in links.find(text):
            if stop.is_set():
                break
            yt = bool(links.YOUTUBE.search(url))
            self.emit({"type": "stage", "text": "Reading the video's captions…" if yt else "Reading the page…"})
            try:
                name, body = links.read(url)
                if name in have:
                    continue
                item = files.save(name, body.encode())
                user_turn.setdefault("attachments", []).append(
                    {"id": item["id"], "name": item["name"], "pages": None, "kind": "doc"})
                have.add(name)
                added = True
            except Exception as e:
                msg = str(e) if isinstance(e, (links.LinkError, files.FileError)) else f"Couldn't read {url} ({e})."
                reply.setdefault("notes", []).append(msg)
                self.emit({"type": "note", "text": msg})
        if added:
            self.emit({"type": "attached", "files": user_turn["attachments"]})

    def transcribe_recordings(self, user_turn, reply):
        """Attached recordings are turned into text (on this Mac) before the AI reads them."""
        for att in user_turn.get("attachments", []):
            f = files.load(att["id"])
            if not f or not f.get("audio") or stop.is_set():
                continue
            self.emit({"type": "stage", "text": f"Getting ready to transcribe {f['name']}…"})
            try:
                text = transcribe.run(files.DIR / f["audio"], lambda t: self.emit({"type": "stage", "text": t}), stop)
            except transcribe.TranscribeError as e:
                reply.setdefault("notes", []).append(f"{f['name']}: {e}")
                self.emit({"type": "note", "text": f"{f['name']}: {e}"})
                continue
            files.set_transcript(f["id"], text)
            att.update(kind="doc", chars=len(text))
            stem = f["name"].rsplit(".", 1)[0]
            try:
                path = docs.save(f"{stem} transcript.txt", text)
                reply["saved"].append({"path": str(path), "name": path.name})
                self.emit({"type": "saved", "path": str(path), "name": path.name})
            except Exception as e:
                print("transcript save:", e)
            self.emit({"type": "attached", "files": user_turn["attachments"]})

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
        persona = next((p for p in settings.get()["personas"] if p["id"] == data.get("persona")), None)
        summary = chat.get("summary")
        if summary and summary.get("upto", 0) > len(history):  # an edit removed summarised messages
            chat.pop("summary", None)
            summary = None
        reply = {"role": "assistant", "content": "", "thinking": "", "tools": [], "mode": mode, "code": [],
                 "found": [], "saved": [], "pictures": []}
        if persona:
            reply["persona"] = persona["name"]

        def approve(rid):  # wait for the Run / Skip click (or Stop)
            approvals[rid] = {"event": threading.Event(), "run": False}
            approvals[rid]["event"].wait(timeout=1800)
            return approvals.pop(rid)["run"] and not stop.is_set()

        self.start_stream()
        with lock:
            stop.clear()
            events = None
            try:
                self.emit({"type": "chat", "id": chat["id"], "title": chat["title"], "project_id": chat.get("project_id")})
                if not data.get("regenerate"):
                    self.read_links(text, user_turn, reply)
                self.transcribe_recordings(user_turn, reply)
                chat_files = (project["files"] if project else []) + [f for t in turns for f in t.get("attachments", [])]
                events = brain.ask(history, text, mode, think, chat_files, persona, project, approve,
                                   bool(data.get("voice")), summary)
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
                        if mode in ("auto", "agent", "code"):
                            reply["content"] = ""
                    elif kind == "error":
                        reply["error"] = ev["text"]
                        health.note_error(ev["text"])
                    elif kind == "change":
                        reply["content"] = ""
                        reply.setdefault("changes", []).append({k: ev[k] for k in ("id", "path", "diff", "new", "reason")})
                    elif kind == "change_result":
                        for c in reply.get("changes", []):
                            if c["id"] == ev["id"]:
                                c.update({k: ev.get(k) for k in ("applied", "undo", "error")})
                    elif kind == "found":
                        reply["found"] = ev["files"]
                    elif kind == "picture":
                        reply["pictures"].append({k: ev[k] for k in ("id", "prompt", "path", "shape")})
                        if not ev.get("edit"):  # (an edit's instruction isn't a description of the picture)
                            reply["picture_prompt"] = ev["prompt"]
                    elif kind == "stats":
                        reply["stats"] = {k: ev[k] for k in ("tokens", "seconds", "total")}
                    elif kind == "step":
                        reply.setdefault("steps", []).append(ev["text"])
                    elif kind == "summary":
                        chat["summary"] = {"upto": ev["upto"], "text": ev["text"]}
                        continue
                    elif kind == "added":
                        reply.setdefault("added", []).append({k: ev[k] for k in ("kind", "title", "when", "where")})
                    elif kind == "note":
                        reply.setdefault("notes", []).append(ev["text"])
                    elif kind == "saved":
                        reply["saved"].append({"path": ev["path"], "name": ev["name"]})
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
                if events:
                    events.close()
                turns.append(reply)
                chats.save(chat)
        if not reply.get("stopped") and not reply.get("error"):
            learn_later(text)


# ---------- read aloud (Mac voices) ----------
speaker = None


def _quiet(fn):
    try:
        fn()
    except Exception as e:
        print(e)


def speak(text):
    """Read text aloud: the natural voice if it's set up, else the Mac's built-in voice. Empty text just stops.
    Returns False where unsupported."""
    global speaker
    if speaker and speaker.poll() is None:
        speaker.terminate()
    speech.stop()
    if sys.platform not in ("darwin", "win32"):
        return False
    st = settings.get()
    if text.strip() and st.get("voice", "mac") != "mac" and speech.ready():
        speech.speak(text, st["voice"], st.get("voice_speed", 1.0))
        return True
    if text.strip():
        if sys.platform == "win32":  # Windows' built-in voice
            cmd = ["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Speech; "
                   "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = 1; "
                   "[Console]::InputEncoding = [Text.Encoding]::UTF8; $s.Speak([Console]::In.ReadToEnd())"]
            extra = {"creationflags": 0x08000000}
        else:
            cmd, extra = ["say", "-r", "185"], {}
        speaker = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   **extra)
        speaker.stdin.write(text.encode("utf-8"))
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


# ---------- phone access ----------
class PhoneHandler(Handler):
    """The same app, for a phone on the home Wi-Fi. Everything needs the passcode first."""
    remote = True

    def signed_in(self):
        return phone.valid(self.headers.get("Cookie"))

    def do_GET(self):
        if self.path.split("?")[0] == "/login":
            body = phone.LOGIN_PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif not self.signed_in():
            if self.path == "/":
                self.send_response(302)
                self.send_header("Location", "/login")
                self.end_headers()
            else:
                self.send_json({"error": "Sign in first."}, 401)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/login":
            length = min(int(self.headers.get("Content-Length", 0)), 4096)
            try:
                code = json.loads(self.rfile.read(length) or b"{}").get("passcode", "")
            except ValueError:
                code = ""
            if not self.allowed():
                self.send_json({"error": "Not allowed here."}, 403)
                return
            token, problem = phone.login(self.client_address[0], code)
            if not token:
                self.send_json({"ok": False, "error": problem}, 401)
                return
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", f"{phone.COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif not self.signed_in():
            self.send_json({"error": "Sign in first."}, 401)
        else:
            super().do_POST()


phone_server, phone_problem = None, ""


def start_phone():
    global phone_server, phone_problem
    if phone_server:
        return
    try:
        phone_server = ThreadingHTTPServer(("0.0.0.0", phone.PORT), PhoneHandler)
        phone_problem = ""
        threading.Thread(target=phone_server.serve_forever, daemon=True).start()
    except OSError as e:
        phone_server, phone_problem = None, f"Couldn't start phone access: port {phone.PORT} is busy ({e.strerror})."


def stop_phone():
    global phone_server
    if phone_server:
        server, phone_server = phone_server, None
        threading.Thread(target=lambda: (server.shutdown(), server.server_close()), daemon=True).start()


_ollama = {}


def ollama_old():
    """True if Ollama is older than 0.30, the version that runs models much faster on Apple silicon (MLX)."""
    if "old" not in _ollama:
        try:
            import requests
            v = requests.get(CONFIG["ollama_host"].rstrip("/") + "/api/version", timeout=3).json()["version"]
            nums = [int(x) for x in re.findall(r"\d+", v)[:3]]
            _ollama["old"] = nums < [0, 30, 0]
        except Exception:
            return False
    return _ollama["old"]


def learn_later(text):
    """'Learn about me automatically': after an answer, look for lasting facts the user said about themselves."""
    st = settings.get()
    if not (st.get("auto_memory", True) and st["use_memory"]) or len(text.split()) < 4 or not PERSONAL.search(text) \
            or memory.explicit_request(text):
        return

    def work():
        if not lock.acquire(timeout=1):  # busy with another answer: skip this time
            return
        try:
            for fact in brain.learn(text):
                memory.add(fact, learned=True)
        except Exception as e:
            print("learning:", e)
        finally:
            lock.release()
    threading.Thread(target=work, daemon=True).start()


def auto_backup():
    if backup.auto_due():
        try:
            backup.create(auto=True)
        except Exception as e:
            print("backup:", e)


def run_briefing_now():
    threading.Thread(target=briefing.run, args=(brain, lock), daemon=True).start()


def health_context():
    return {"brain": brain, "lock": lock, "version": VERSION, "ollama_old": ollama_old,
            "phone_running": lambda: phone_server is not None, "phone_problem": lambda: phone_problem}


def start_background():
    """Called once at launch: phone access (if on), the daily briefing and scheduled jobs clocks, and refreshing
    'My files'."""
    briefing.scheduler(brain, lock)
    jobs.scheduler(brain, lock, briefing.notify)
    threading.Timer(90, auto_backup).start()
    if phone.enabled():
        start_phone()
    if library.folders():
        threading.Timer(20, index_all).start()


def main():
    port = CONFIG.get("port", 7860)
    server = make_server(port)
    start_background()
    url = f"http://127.0.0.1:{port}"
    print(f"Chat window running at {url}  (close this window to stop it)")
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
