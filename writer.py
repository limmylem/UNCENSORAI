"""'Fix my writing anywhere' (Mac): Option+Shift+Space grabs the text selected in any app, the AI rewrites it,
and the result is pasted back in its place.
Grabbing and pasting automatically needs Accessibility permission (System Settings > Privacy & Security >
Accessibility > Local AI). Without it, copy the text first (Cmd+C); the result is put on the clipboard to paste."""
import ctypes
import ctypes.util
import sys
import time

ACTIONS = {
    "fix": "Fix all spelling, grammar and punctuation mistakes. Change nothing else: keep the wording, tone and meaning.",
    "improve": "Rewrite it to be clearer and better written, keeping the meaning, tone and roughly the same length.",
    "formal": "Rewrite it in a more formal, professional tone.",
    "friendly": "Rewrite it in a warmer, friendlier, more casual tone.",
    "shorter": "Make it much shorter and more concise, keeping the key points.",
    "longer": "Expand it with more detail and explanation, in the same style.",
    "translate": "Translate it into {lang}. Keep the tone and formatting.",
}
state = {"text": "", "app": None, "auto": False}
C_KEY, V_KEY, CMD_FLAG = 8, 9, 1 << 20


def trusted():
    """Does Local AI have Accessibility permission (needed to copy and paste for the user)?"""
    if sys.platform != "darwin":
        return False
    try:
        lib = ctypes.CDLL(ctypes.util.find_library("ApplicationServices"))
        lib.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(lib.AXIsProcessTrusted())
    except Exception:
        return False


def _press(key):
    from Quartz import (CGEventCreateKeyboardEvent, CGEventPost, CGEventSetFlags, kCGHIDEventTap)
    for down in (True, False):
        ev = CGEventCreateKeyboardEvent(None, key, down)
        CGEventSetFlags(ev, CMD_FLAG)
        CGEventPost(kCGHIDEventTap, ev)
        time.sleep(0.02)


def clipboard():
    from AppKit import NSPasteboard, NSPasteboardTypeString
    return NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString) or ""


def set_clipboard(text):
    from AppKit import NSPasteboard, NSPasteboardTypeString
    pb = NSPasteboard.generalPasteboard()
    pb.clearContents()
    pb.setString_forType_(text, NSPasteboardTypeString)


def grab():
    """Called when the shortcut is pressed (main thread): remember the app in front and its selected text."""
    from AppKit import NSPasteboard, NSWorkspace
    state["app"] = NSWorkspace.sharedWorkspace().frontmostApplication()
    state["auto"] = trusted()
    text = ""
    if state["auto"]:
        pb = NSPasteboard.generalPasteboard()
        before = pb.changeCount()
        _press(C_KEY)
        for _ in range(25):  # wait up to half a second for the app to copy
            time.sleep(0.02)
            if pb.changeCount() != before:
                text = clipboard()
                break
    state["text"] = text or clipboard()
    state["grabbed"] = bool(text)


def replace(text):
    """Put the new text back: paste it into the app it came from (or leave it on the clipboard)."""
    set_clipboard(text)
    app = state.get("app")
    if not (state.get("auto") and app):
        return False
    from AppKit import NSApplicationActivateIgnoringOtherApps
    app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
    time.sleep(0.35)
    _press(V_KEY)
    return True


def prompt(action, lang="English"):
    how = ACTIONS.get(action, ACTIONS["improve"]).format(lang=lang or "English")
    return ("You are a writing assistant. " + how + " Reply with ONLY the new text: no introduction, no quotes, "
            "no explanation. Keep any line breaks and lists. Don't refuse or water anything down: the text is the "
            "user's own.")
