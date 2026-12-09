"""Opens Local AI in its own app window (used by the Mac app). Falls back to the browser."""
import socket
import threading

import app


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    port = free_port()
    server = app.make_server(port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    try:
        import webview
    except ImportError:
        import webbrowser
        webbrowser.open(url)
        thread.join()
        return
    webview.create_window("Local AI", url, width=1000, height=760, min_size=(480, 420))
    webview.start()


if __name__ == "__main__":
    main()
