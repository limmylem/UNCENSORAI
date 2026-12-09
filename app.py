"""Chat window: starts a private server on your laptop and opens it in your browser."""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from brain import CONFIG, HERE, Brain

brain = Brain()
lock = threading.Lock()
PAGE = (HERE / "ui" / "index.html").read_bytes()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/api/models":
            self.send_json({"current": brain.model, "installed": brain.installed_models()})
        elif self.path == "/api/status":
            self.send_json(brain.status())
        else:
            self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/reset":
            with lock:
                brain.reset()
            self.send_json({"ok": True})
        elif self.path == "/api/model":
            with lock:
                brain.set_model(data.get("model", brain.model))
            self.send_json(brain.status())
        elif self.path == "/api/pull":
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            for ev in brain.pull():
                self.wfile.write((json.dumps(ev) + "\n").encode())
                self.wfile.flush()
        elif self.path == "/api/chat":
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            with lock:
                for ev in brain.ask(data.get("text", ""), data.get("mode", "auto"), bool(data.get("think"))):
                    self.wfile.write((json.dumps(ev) + "\n").encode())
                    self.wfile.flush()
        else:
            self.send_error(404)


def make_server(port):
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)  # only reachable from this computer


def main():
    port = CONFIG.get("port", 7860)
    server = make_server(port)
    url = f"http://127.0.0.1:{port}"
    print(f"Chat window running at {url}  (close this window to stop it)")
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
