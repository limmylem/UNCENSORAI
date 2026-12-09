"""Global keyboard shortcuts on macOS (Option+Space, Option+Shift+Space), using the Carbon hot-key API.
They work from any app and need no Accessibility permission."""
import ctypes
import ctypes.util
import sys

KEY_SPACE = 49
KEY_S = 1
OPTION = 1 << 11
SHIFT = 1 << 9
_keep = []        # stop Python from freeing the callbacks
_callbacks = {}   # hot-key id -> function
_state = {}


def _fourcc(s):
    return int.from_bytes(s.encode(), "big")


class EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def _setup():
    """Install one event handler for all our shortcuts (it looks up which one was pressed)."""
    if "carbon" in _state:
        return _state["carbon"]
    carbon = ctypes.CDLL(ctypes.util.find_library("Carbon"))
    carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
    carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, HANDLER, ctypes.c_ulong,
                                           ctypes.POINTER(EventTypeSpec), ctypes.c_void_p, ctypes.c_void_p]
    carbon.InstallEventHandler.restype = ctypes.c_int32
    carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, EventHotKeyID, ctypes.c_void_p,
                                           ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    carbon.RegisterEventHotKey.restype = ctypes.c_int32
    carbon.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                         ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
    carbon.GetEventParameter.restype = ctypes.c_int32

    def on_hotkey(_next, event, _data):
        try:
            hk = EventHotKeyID()
            carbon.GetEventParameter(event, _fourcc("----"), _fourcc("hkid"), None, ctypes.sizeof(hk), None,
                                     ctypes.cast(ctypes.pointer(hk), ctypes.c_void_p))
            fn = _callbacks.get(hk.id) or (next(iter(_callbacks.values())) if len(_callbacks) == 1 else None)
            if fn:
                fn()
        except Exception as e:  # never let an error escape into Carbon
            print("hotkey error:", e)
        return 0

    handler = HANDLER(on_hotkey)
    spec = EventTypeSpec(_fourcc("keyb"), 5)  # kEventClassKeyboard, kEventHotKeyPressed
    if carbon.InstallEventHandler(carbon.GetApplicationEventTarget(), handler, 1, ctypes.byref(spec), None, None) != 0:
        return None
    _keep.extend([carbon, handler])
    _state["carbon"] = carbon
    return carbon


def register(callback, key_code=KEY_SPACE, modifiers=OPTION):
    """Call `callback` (on the main thread) whenever the shortcut is pressed. Must be called on the main thread.
    Returns True if the shortcut was registered."""
    if sys.platform != "darwin":
        return False
    carbon = _setup()
    if not carbon:
        return False
    hk_id = len(_callbacks) + 1
    ref = ctypes.c_void_p()
    if carbon.RegisterEventHotKey(key_code, modifiers, EventHotKeyID(_fourcc("LcAI"), hk_id),
                                  carbon.GetApplicationEventTarget(), 0, ctypes.byref(ref)) != 0:
        return False
    _callbacks[hk_id] = callback
    _keep.append(ref)
    return True
