"""Opens Local AI in its own app window (used by the Mac app). Falls back to the browser.
On the Mac, Option+Space brings the window to the front from any app (and hides it again)."""
import socket
import sys
import threading

import app
import settings


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def setup_shortcut(window):
    """Register Option+Space. Runs once the window is up."""
    if sys.platform != "darwin" or not settings.get().get("quick_key", True):
        return
    try:
        from AppKit import NSApplication
        from PyObjCTools import AppHelper
        import hotkey
    except Exception as e:
        print("shortcut unavailable:", e)
        return

    def bring_up():  # pywebview's window calls are meant for other threads, not the main one
        for step in (window.restore, window.show, lambda: window.evaluate_js("window.focusInput && focusInput()")):
            try:
                step()
            except Exception as e:
                print("shortcut:", e)

    def toggle():  # runs on the main thread
        ns_app = NSApplication.sharedApplication()
        if ns_app.isActive():
            ns_app.hide_(None)
            return
        ns_app.unhide_(None)
        ns_app.activateIgnoringOtherApps_(True)
        threading.Thread(target=bring_up, daemon=True).start()

    def register():
        print("Option+Space shortcut:", "on" if hotkey.register(toggle) else "couldn't register (another app may use it)")

    AppHelper.callAfter(register)


def main():
    port = free_port()
    server = app.make_server(port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    app.start_background()
    url = f"http://127.0.0.1:{port}"
    try:
        import webview
    except ImportError:
        import webbrowser
        webbrowser.open(url)
        thread.join()
        return
    window = webview.create_window("Local AI", url, width=1000, height=760, min_size=(480, 420))

    def pick():
        r = window.create_file_dialog(webview.FOLDER_DIALOG)
        return (r[0] if isinstance(r, (list, tuple)) else r) if r else None
    app.pick_folder_hook = pick
    webview.start(setup_shortcut, window)


if __name__ == "__main__":
    main()
