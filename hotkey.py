"""A global keyboard shortcut on macOS (Option+Space by default), using the Carbon hot-key API.
This works from any app and needs no Accessibility permission."""
import ctypes
import ctypes.util
import sys

KEY_SPACE = 49
OPTION = 1 << 11
_keep = []  # stop Python from freeing the callback


def _fourcc(s):
    return int.from_bytes(s.encode(), "big")


def register(callback, key_code=KEY_SPACE, modifiers=OPTION):
    """Call `callback` (on the main thread) whenever the shortcut is pressed. Must be called on the main thread.
    Returns True if the shortcut was registered."""
    if sys.platform != "darwin":
        return False
    carbon = ctypes.CDLL(ctypes.util.find_library("Carbon"))

    class EventTypeSpec(ctypes.Structure):
        _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]

    class EventHotKeyID(ctypes.Structure):
        _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

    HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def on_hotkey(_next, _event, _data):
        try:
            callback()
        except Exception as e:  # never let an error escape into Carbon
            print("hotkey error:", e)
        return 0

    handler = HANDLER(on_hotkey)
    carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
    carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, HANDLER, ctypes.c_ulong,
                                           ctypes.POINTER(EventTypeSpec), ctypes.c_void_p, ctypes.c_void_p]
    carbon.InstallEventHandler.restype = ctypes.c_int32
    carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, EventHotKeyID, ctypes.c_void_p,
                                           ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    carbon.RegisterEventHotKey.restype = ctypes.c_int32

    target = carbon.GetApplicationEventTarget()
    spec = EventTypeSpec(_fourcc("keyb"), 5)  # kEventClassKeyboard, kEventHotKeyPressed
    if carbon.InstallEventHandler(target, handler, 1, ctypes.byref(spec), None, None) != 0:
        return False
    ref = ctypes.c_void_p()
    if carbon.RegisterEventHotKey(key_code, modifiers, EventHotKeyID(_fourcc("LcAI"), 1), target, 0,
                                  ctypes.byref(ref)) != 0:
        return False
    _keep.extend([carbon, handler, ref])
    return True
