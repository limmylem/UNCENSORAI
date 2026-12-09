"""The app's local server: serves the chat window and runs the AI. Only reachable from this computer."""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chats
from brain import CONFIG, HERE, Brain

brain = Brain()
lock = threading.Lock()        # one answer at a time
stop = threading.Event()       # set by the Stop button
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
            self.send_json({**brain.status(), "version": VERSION})
        elif self.path == "/api/models":
            self.send_json({"current": brain.model, "installed": brain.installed_models()})
        elif self.path == "/api/chats":
            self.send_json(chats.list_all())
        elif self.path.startswith("/api/chats/"):
            chat = chats.load(self.path.rsplit("/", 1)[1])
            self.send_json(chat) if chat else self.send_json({"error": "not found"}, 404)
        else:
            self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/stop":
            stop.set()
            self.send_json({"ok": True})
        elif self.path == "/api/delete":
            chats.delete(data.get("id"))
            self.send_json({"ok": True})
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

    def chat(self, data):
        """Answer a message. Also handles regenerate (redo the last answer) and edit (change an earlier message)."""
        chat = chats.load(data.get("chat_id")) if data.get("chat_id") else None
        chat = chat or chats.new()
        turns = chat["turns"]
        if data.get("regenerate"):
            while turns and turns[-1]["role"] == "assistant":
                turns.pop()
            text = turns.pop()["content"] if turns else ""
        else:
            if data.get("edit_index") is not None:
                del turns[int(data["edit_index"]):]
            text = data.get("text", "")
        if not text:
            self.send_json({"error": "empty message"}, 400)
            return
        if not chat["title"]:
            chat["title"] = text.strip().splitlines()[0][:60]
        mode, think = data.get("mode", "auto"), bool(data.get("think"))
        history = list(turns)
        turns.append({"role": "user", "content": text})
        reply = {"role": "assistant", "content": "", "thinking": "", "tools": [], "mode": mode}

        self.start_stream()
        with lock:
            stop.clear()
            events = brain.ask(history, text, mode, think)
            try:
                self.emit({"type": "chat", "id": chat["id"], "title": chat["title"]})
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
                    self.emit(ev)
            except (BrokenPipeError, ConnectionResetError):
                reply["stopped"] = True
            finally:
                events.close()
                turns.append(reply)
                chats.save(chat)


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
