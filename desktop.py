"""Opens Local AI in its own app window (used by the Mac app). Falls back to the browser.
On the Mac: Option+Space brings the window to the front from any app (and hides it again), and a Local AI
icon in the menu bar offers Show, New chat, Daily briefing and Quit."""
import socket
import sys
import threading

import app
import settings

_keep = []  # menu-bar objects must stay alive, or the icon disappears


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def setup_mac(window):
    """Runs once the window is up: the Option+Space shortcut and the menu-bar icon."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication
        from PyObjCTools import AppHelper
    except Exception as e:
        print("Mac extras unavailable:", e)
        return

    def in_background(*steps):  # pywebview's window calls are meant for other threads, not the main one
        def go():
            for step in steps:
                try:
                    step()
                except Exception as e:
                    print("window:", e)
        threading.Thread(target=go, daemon=True).start()

    def show(js="window.focusInput && focusInput()"):  # runs on the main thread
        ns_app = NSApplication.sharedApplication()
        ns_app.unhide_(None)
        ns_app.activateIgnoringOtherApps_(True)
        in_background(window.restore, window.show, lambda: window.evaluate_js(js))

    def toggle():
        ns_app = NSApplication.sharedApplication()
        if ns_app.isActive():
            ns_app.hide_(None)
        else:
            show()

    def register():
        st = settings.get()
        if st.get("quick_key", True):
            try:
                import hotkey
                print("Option+Space shortcut:", "on" if hotkey.register(toggle) else "couldn't register (another app may use it)")
            except Exception as e:
                print("shortcut unavailable:", e)
        if st.get("menu_bar", True):
            try:
                menu_bar(window, show)
            except Exception as e:
                print("menu bar icon unavailable:", e)

    AppHelper.callAfter(register)


def menu_bar(window, show):
    from AppKit import NSImage, NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength
    from Foundation import NSObject

    class LocalAIMenuTarget(NSObject):
        def show_(self, sender):
            show()

        def newChat_(self, sender):
            show("window.newChat && newChat(); window.focusInput && focusInput()")

        def briefing_(self, sender):
            app.run_briefing_now()
            show()

        def quit_(self, sender):
            threading.Thread(target=window.destroy, daemon=True).start()

    target = LocalAIMenuTarget.alloc().init()
    item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
    image = None
    if hasattr(NSImage, "imageWithSystemSymbolName_accessibilityDescription_"):
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_("sparkles", "Local AI")
    if image:
        image.setTemplate_(True)
        item.button().setImage_(image)
    else:
        item.button().setTitle_("AI")
    item.button().setToolTip_("Local AI")
    menu = NSMenu.alloc().init()
    for title, action, key in (("Show Local AI", "show:", ""), ("New chat", "newChat:", ""),
                               ("Daily briefing now", "briefing:", ""), (None, None, None),
                               ("Quit Local AI", "quit:", "q")):
        if title is None:
            menu.addItem_(NSMenuItem.separatorItem())
            continue
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
        mi.setTarget_(target)
        menu.addItem_(mi)
    item.setMenu_(menu)
    _keep.extend([target, item, menu])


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

    def pick_zip():
        r = window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Local AI backup (*.zip)",))
        return (r[0] if isinstance(r, (list, tuple)) else r) if r else None
    app.pick_file_hook = pick_zip
    webview.start(setup_mac, window)


if __name__ == "__main__":
    main()
