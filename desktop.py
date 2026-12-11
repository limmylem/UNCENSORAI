"""Opens Local AI in its own app window (used by the Mac and Windows apps). Falls back to the browser.
On Windows: Ctrl+Alt+Space shows or hides Local AI from any app, and Ctrl+Alt+S asks about the screen.
On the Mac: Option+Space brings the window to the front from any app (and hides it again), Option+Shift+Space
opens the writing helper on the text selected in any app, and a Local AI icon in the menu bar offers Show,
New chat, Fix my writing, Daily briefing and Quit."""
import socket
import sys
import threading

import app
import settings

_keep = []  # menu-bar objects must stay alive, or the icon disappears
_writer = {}  # the writing helper window, once opened
win_status = {"hotkeys": 0}  # Windows: how many shortcuts are working (for the health check)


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

    def hide_window():
        NSApplication.sharedApplication().hide_(None)

    def show_window():
        from PyObjCTools import AppHelper
        AppHelper.callAfter(show)

    app.window_hooks.update(hide=lambda: AppHelper.callAfter(hide_window), show=show_window)

    def look_at_screen():  # runs on the main thread: grab the screen as it is now, then bring Local AI up
        def go():
            import json
            import screen
            try:
                item = screen.capture()
                js = f"window.addScreenshot && addScreenshot({json.dumps(item)})"
            except Exception as e:
                js = f"window.alertBanner && alertBanner({json.dumps(str(e))})"
            AppHelper.callAfter(lambda: show(js))
        threading.Thread(target=go, daemon=True).start()

    def fix_writing():  # runs on the main thread
        def go():
            import writer
            try:
                writer.grab()
            except Exception as e:
                print("writer grab:", e)
            open_writer(window)
        threading.Thread(target=go, daemon=True).start()

    def register():
        st = settings.get()
        if st.get("quick_key", True):
            try:
                import hotkey
                print("Option+Space shortcut:", "on" if hotkey.register(toggle) else "couldn't register (another app may use it)")
                if st.get("writer_key", True):
                    ok = hotkey.register(fix_writing, hotkey.KEY_SPACE, hotkey.OPTION | hotkey.SHIFT)
                    print("Option+Shift+Space writing helper:", "on" if ok else "couldn't register")
                if st.get("screen_key", True):
                    ok = hotkey.register(look_at_screen, hotkey.KEY_S, hotkey.OPTION | hotkey.SHIFT)
                    print("Option+Shift+S look at screen:", "on" if ok else "couldn't register")
            except Exception as e:
                print("shortcut unavailable:", e)
        if st.get("menu_bar", True):
            try:
                menu_bar(window, show, fix_writing, look_at_screen)
            except Exception as e:
                print("menu bar icon unavailable:", e)

    AppHelper.callAfter(register)


def setup_windows(window):
    """Runs once the window is up (Windows): the Ctrl+Alt+Space and Ctrl+Alt+S shortcuts."""
    import ctypes
    import ctypes.wintypes as wt
    user32 = ctypes.windll.user32

    def hwnd():
        return user32.FindWindowW(None, "Local AI")

    def show(js="window.focusInput && focusInput()"):
        try:
            window.restore()
            window.show()
            h = hwnd()
            if h:
                user32.ShowWindow(h, 9)  # SW_RESTORE
                user32.SetForegroundWindow(h)
            window.evaluate_js(js)
        except Exception as e:
            print("window:", e)

    def toggle():
        h = hwnd()
        if h and user32.GetForegroundWindow() == h:
            window.minimize()
        else:
            show()

    def look_at_screen():
        import json
        import screen
        try:
            item = screen.capture(window.minimize, None)
            js = f"window.addScreenshot && addScreenshot({json.dumps(item)})"
        except Exception as e:
            js = f"window.alertBanner && alertBanner({json.dumps(str(e))})"
        show(js)

    app.window_hooks.update(hide=window.minimize, show=lambda: show(""))
    st = settings.get()
    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, VK_SPACE, VK_S, WM_HOTKEY = 1, 2, 0x4000, 0x20, 0x53, 0x0312
    keys = {}
    if st.get("quick_key", True):
        keys[1] = (VK_SPACE, toggle, "Ctrl+Alt+Space")
    if st.get("screen_key", True):
        keys[2] = (VK_S, look_at_screen, "Ctrl+Alt+S")

    def loop():  # shortcuts must be registered on the thread that waits for them
        for hk_id, (vk, _, label) in keys.items():
            ok = user32.RegisterHotKey(None, hk_id, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk)
            win_status["hotkeys"] += bool(ok)
            print(f"{label} shortcut:", "on" if ok else "couldn't register (another app may use it)")
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in keys:
                threading.Thread(target=keys[msg.wParam][1], daemon=True).start()
    if keys:
        threading.Thread(target=loop, daemon=True).start()


def already_running():
    """Windows: if Local AI is already open, bring it to the front and return True."""
    if sys.platform != "win32":
        return False
    import ctypes
    kernel32, user32 = ctypes.windll.kernel32, ctypes.windll.user32
    _keep.append(kernel32.CreateMutexW(None, False, "LocalAI-SingleInstance"))
    if kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return False
    h = user32.FindWindowW(None, "Local AI")
    if h:
        user32.ShowWindow(h, 9)
        user32.SetForegroundWindow(h)
    return True


def on_start(window):
    if sys.platform == "win32":
        setup_windows(window)
    else:
        setup_mac(window)


def open_writer(main_window):
    """Show the small writing helper window (made the first time)."""
    import webview
    from AppKit import NSApplication
    from PyObjCTools import AppHelper
    w = _writer.get("window")
    if w is None:
        url = main_window.get_current_url() or ""
        base = url.split("#")[0].split("?")[0].rstrip("/")
        w = webview.create_window("Fix my writing", base + "/?writer=1", width=560, height=560, on_top=True,
                                  min_size=(420, 380))
        _writer["window"] = w

        def hide():
            try:
                w.hide()
            except Exception as e:
                print("writer hide:", e)
        app.writer_done_hook = hide
        w.events.closing += lambda: _writer.pop("window", None)
    else:
        try:
            w.show()
            w.evaluate_js("window.loadWriter && loadWriter()")
        except Exception as e:
            print("writer show:", e)
    AppHelper.callAfter(lambda: NSApplication.sharedApplication().activateIgnoringOtherApps_(True))


def menu_bar(window, show, fix_writing, look_at_screen):
    from AppKit import NSImage, NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength
    from Foundation import NSObject

    class LocalAIMenuTarget(NSObject):
        def show_(self, sender):
            show()

        def newChat_(self, sender):
            show("window.newChat && newChat(); window.focusInput && focusInput()")

        def writing_(self, sender):
            fix_writing()

        def screen_(self, sender):
            look_at_screen()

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
                               ("Ask about my screen (⌥⇧S)", "screen:", ""),
                               ("Fix my writing (⌥⇧Space)", "writing:", ""),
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
    if already_running():
        return
    port = free_port()
    server = app.make_server(port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    app.start_background()
    url = f"http://127.0.0.1:{port}"
    try:
        from storage import DATA
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "port.txt").write_text(str(port))
    except OSError:
        pass
    try:
        import webview
    except ImportError:
        import webbrowser
        webbrowser.open(url)
        thread.join()
        return
    window = webview.create_window("Local AI", url, width=1000, height=760, min_size=(480, 420))

    def pick(prompt=None):
        r = window.create_file_dialog(webview.FOLDER_DIALOG)
        return (r[0] if isinstance(r, (list, tuple)) else r) if r else None
    app.pick_folder_hook = pick

    def pick_zip():
        r = window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Local AI backup (*.zip)",))
        return (r[0] if isinstance(r, (list, tuple)) else r) if r else None
    app.pick_file_hook = pick_zip
    try:
        webview.start(on_start, window)
    except Exception as e:  # e.g. Windows without the Edge WebView2 runtime: use the web browser instead
        print("app window unavailable, using the browser:", e)
        import webbrowser
        webbrowser.open(url)
        thread.join()


if __name__ == "__main__":
    sys.modules.setdefault("desktop", sys.modules[__name__])  # so the health check can find this module
    main()
