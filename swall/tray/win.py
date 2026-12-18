"""Native Windows notification icon, owned by a hidden top-level window."""
from contextlib import ExitStack, suppress
import ctypes as C
from ctypes import wintypes as W
import json
import os
from threading import Event, Thread

from .. import desktop, health
from ..state import Store
from .core import ASSETS, BLINK_SECONDS, CHECK_SECONDS, DEFAULT_HOTKEY, parse_hotkey

H = W.HANDLE
U = W.UINT
TEXT = W.LPCWSTR
PTR = C.c_void_p
UINT_PTR = C.c_size_t
LRESULT = C.c_ssize_t
PROC = C.WINFUNCTYPE(LRESULT, H, U, W.WPARAM, W.LPARAM)
WM_TRAY, WM_BELL = 0x8001, 0x8002
WM_DESTROY, WM_CLOSE, WM_ENDSESSION, WM_TIMER, WM_POWERBROADCAST = 2, 0x10, 0x16, 0x113, 0x218
WM_HOTKEY = 0x0312
WM_LBUTTONUP, WM_RBUTTONUP = 0x202, 0x205
CHECK, BLINK, FOCUS_SCAN = 1, 2, 3
FOCUS_SCAN_MS = 10_000
HOTKEY_ID = 1
_WIN_MODS = {"Alt": 0x0001, "Ctrl": 0x0002, "Shift": 0x0004}
MOD_NOREPEAT = 0x4000
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2


class WindowClass(C.Structure):
    _fields_ = [("style", U), ("proc", PROC), ("class_extra", C.c_int), ("window_extra", C.c_int),
                ("instance", H), ("icon", H), ("cursor", H), ("background", H), ("menu", TEXT), ("name", TEXT)]


class NotifyIcon(C.Structure):
    _fields_ = [("size", W.DWORD), ("hwnd", H), ("id", U), ("flags", U), ("message", U),
                ("icon", H), ("tip", W.WCHAR * 128), ("state", W.DWORD), ("mask", W.DWORD),
                ("info", W.WCHAR * 256), ("version", U), ("title", W.WCHAR * 64),
                ("info_flags", W.DWORD), ("guid", C.c_byte * 16), ("balloon", H)]


class Message(C.Structure):
    _fields_ = [("hwnd", H), ("message", U), ("wparam", W.WPARAM), ("lparam", W.LPARAM),
                ("time", W.DWORD), ("point", W.POINT), ("private", W.DWORD)]


def bind(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn


user = C.WinDLL("user32", use_last_error=True)
module_handle = bind(C.WinDLL("kernel32"), "GetModuleHandleW", H, TEXT)
notify = bind(C.WinDLL("shell32"), "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(NotifyIcon))
for name, result, args in (
        ("RegisterClassW", W.ATOM, [C.POINTER(WindowClass)]),
        ("UnregisterClassW", W.BOOL, [TEXT, H]),
        ("RegisterWindowMessageW", U, [TEXT]),
        ("FindWindowW", H, [TEXT, TEXT]),
        ("CreateWindowExW", H, [W.DWORD, TEXT, TEXT, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, H, H, H, PTR]),
        ("DestroyWindow", W.BOOL, [H]),
        ("DefWindowProcW", LRESULT, [H, U, W.WPARAM, W.LPARAM]),
        ("PostMessageW", W.BOOL, [H, U, W.WPARAM, W.LPARAM]),
        ("SetTimer", UINT_PTR, [H, UINT_PTR, U, PTR]),
        ("KillTimer", W.BOOL, [H, UINT_PTR]),
        ("GetSystemMetrics", C.c_int, [C.c_int]),
        ("SetProcessDPIAware", W.BOOL, []),
        ("LoadImageW", H, [H, TEXT, U, C.c_int, C.c_int, U]),
        ("DestroyIcon", W.BOOL, [H]),
        ("GetCursorPos", W.BOOL, [C.POINTER(W.POINT)]),
        ("SetForegroundWindow", W.BOOL, [H]),
        ("CreatePopupMenu", H, []),
        ("AppendMenuW", W.BOOL, [H, U, UINT_PTR, TEXT]),
        ("TrackPopupMenu", U, [H, U, C.c_int, C.c_int, C.c_int, H, PTR]),
        ("DestroyMenu", W.BOOL, [H]),
        ("GetMessageW", C.c_int, [C.POINTER(Message), H, U, U]),
        ("TranslateMessage", W.BOOL, [C.POINTER(Message)]),
        ("DispatchMessageW", LRESULT, [C.POINTER(Message)]),
        ("PostQuitMessage", None, [C.c_int]),
        ("RegisterHotKey", W.BOOL, [H, C.c_int, U, U]),
        ("UnregisterHotKey", W.BOOL, [H, C.c_int])):
    bind(user, name, result, *args)


def popup(hwnd, entries):
    menu = user.CreatePopupMenu()
    try:
        for command, (_, label) in enumerate(entries, 1):
            user.AppendMenuW(menu, 0, command, label)
        pt = W.POINT()
        user.GetCursorPos(C.byref(pt))
        user.SetForegroundWindow(hwnd)
        cmd = user.TrackPopupMenu(menu, 0x102, pt.x, pt.y, 0, hwnd, None)  # RETURNCMD | RIGHTBUTTON
        user.PostMessageW(hwnd, 0, 0, 0)
        return entries[cmd - 1][0] if 1 <= cmd <= len(entries) else None
    finally:
        user.DestroyMenu(menu)


class ResidentTray:
    """The icon, as the windows in this process see it."""
    def __init__(self, tray):
        self.tray = tray
        self.stopped = Event()
        self.detached = False   # the windows have been told that it has stopped (webui._watch_ui)
        self.open_on_start = os.environ.pop(desktop.TRAY_OPEN, None) == "1"

    def quit(self):
        """The windows have quit Dot Bridge: the icon goes, too."""
        self.tray.exit_asked = True
        hwnd = user.FindWindowW(_class_name(self.tray.data), None)
        if hwnd:
            user.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def _class_name(data):
    return "DotBridgeTray_" + health.install_hash(data)


def run(tray, bell):
    # pywebview requires Python's main thread. The icon has an independent Win32
    # message queue so warming the two controllers cannot block tray input.
    from main import ROOT, load_config
    from .. import webui
    from ..state import FileLock
    resident = ResidentTray(tray)
    lock = FileLock(tray.data / "ui.lock", None)
    # Taken out, as TRAY_OPEN is: an update started from here would hand it on to the tray that comes afterwards.
    focus = os.environ.pop(desktop.SCAN_FOCUS, None)

    def icon():
        try:
            _run_icon(tray, bell)
        except Exception as error:
            tray.error = str(error)[:200]
        finally:
            try:
                tray.release_icon()
            finally:
                resident.stopped.set()
                with suppress(Exception):
                    from .win_wake import signal
                    signal(lock.token)   # the windows go with the icon, not at their next look

    def ask():
        # Windows that were closed before this tray came may still finish something in a process of their own. They
        # stay there if they are wanted, and this tray is only an icon. One that has just ended is waited for.
        owner = health.read(lock.path)
        if resident.stopped.is_set():
            return True
        if not isinstance(owner, dict) or owner.get("closing"):
            return False
        if focus is not None:
            return desktop.queue_ui_request(tray.data, owner, "scan", json.loads(focus))
        return not resident.open_on_start or desktop.focus_review(tray.data, action="show") is not None

    thread = Thread(target=icon, name="Dot Bridge tray")
    thread.start()
    with suppress(OSError):   # then the schedule's next scan is the first
        tray.act("scan")      # letters may have come while Dot Bridge was closed
    try:
        with ExitStack() as held:
            if webui._own_windows(lock, ask):
                held.push(lock)
                if not resident.stopped.is_set():
                    webui._run_locked(load_config(), Store(tray.data), lock.token, focus, resident=resident,
                                      config_path=ROOT / "config.json")
    except Exception as error:
        tray.error = str(error)[:200]
    thread.join()


def _run_icon(tray, bell):
    user.SetProcessDPIAware()
    suffix = "-dark" if desktop.dark_mode("SystemUsesLightTheme", missing=True) else ""
    size = user.GetSystemMetrics(49) or 16  # SM_CXSMICON
    icons = {}
    nid = NotifyIcon(size=C.sizeof(NotifyIcon), id=1, flags=7, message=WM_TRAY)
    recreated = user.RegisterWindowMessageW("TaskbarCreated")
    blinking = False
    added = False
    active_hotkey = None
    registration_failure = None
    focus_timer = False

    def sync_hotkey():
        nonlocal active_hotkey, focus_timer, registration_failure
        if not nid.hwnd:
            return
        settings = health.read(tray.data / "settings.json")
        want_focus = isinstance(settings, dict) and settings.get("reminder_mode") == "focus"
        if want_focus != focus_timer:
            if want_focus:
                user.SetTimer(nid.hwnd, FOCUS_SCAN, FOCUS_SCAN_MS, None)
            else:
                user.KillTimer(nid.hwnd, FOCUS_SCAN)
            focus_timer = want_focus
        raw = settings.get("hotkey", DEFAULT_HOTKEY) if isinstance(settings, dict) else DEFAULT_HOTKEY
        try:
            parsed = parse_hotkey(raw)
        except ValueError:
            parsed = parse_hotkey(DEFAULT_HOTKEY)
        if parsed == active_hotkey:
            registration_failure = None
            return
        if active_hotkey is not None:
            user.UnregisterHotKey(nid.hwnd, HOTKEY_ID)
            active_hotkey = None
        if parsed is not None:
            name, mods, vk = parsed
            flags = MOD_NOREPEAT
            for m in mods:
                flags |= _WIN_MODS[m]
            if user.RegisterHotKey(nid.hwnd, HOTKEY_ID, flags, vk):
                active_hotkey = parsed
                registration_failure = None
            else:
                error = C.get_last_error()
                if registration_failure != (name, error):
                    try:
                        Store(tray.data).log_event("快捷键注册失败", hotkey=name, winerror=error)  # i18n: log
                        registration_failure = (name, error)
                    except OSError:
                        pass  # Retry registration even when the log is unavailable.

    def draw(*, add=False):
        nonlocal added, blinking
        key = tray.visible_icon
        if not icons.get(key):
            name = "blank.ico" if key == "blank" else f"{key}{suffix}.ico"
            icons[key] = user.LoadImageW(None, str(ASSETS / name), 1, size, size, 0x10)
        nid.icon = icons[key]
        # szTip's limit counts UTF-16 code units, including a final NUL.
        nid.tip = tray.tooltip.encode("utf-16-le", "replace")[:254].decode("utf-16-le", "ignore")
        added = bool(nid.icon and notify(NIM_ADD if add or not added else NIM_MODIFY, C.byref(nid)))
        tray.set_icon_ok(added)
        if blinking != tray.blinking:
            if tray.blinking:
                user.SetTimer(nid.hwnd, BLINK, int(1000 * BLINK_SECONDS), None)
            else:
                user.KillTimer(nid.hwnd, BLINK)
            blinking = tray.blinking

    @PROC
    def proc(hwnd, msg, wp, lp):
        if msg == recreated and recreated and nid.hwnd:
            draw(add=True)
        elif msg == WM_TRAY:
            action = None
            if lp == WM_LBUTTONUP:
                action = "click"
            elif lp == WM_RBUTTONUP:
                action = popup(hwnd, tray.menu())
            if action == "quit":
                tray.act(action)
                user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            elif action:
                tray.act(action)
                draw()
        elif msg == WM_HOTKEY and wp == HOTKEY_ID and active_hotkey is not None:
            tray.act("hotkey")
            draw()
        elif msg == WM_BELL or (msg == WM_TIMER and wp == CHECK) or (msg == WM_POWERBROADCAST and wp == 18):
            tray.refresh()
            if tray.exit_for_update or tray.exit_asked:
                user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                return 1
            notice = tray.group_notice() if added else None
            if notice:
                nid.flags = 0x10  # NIF_INFO
                nid.info = notice[1].encode("utf-16-le")[:510].decode("utf-16-le", "ignore")
                nid.title = notice[0]
                nid.info_flags = 1
                notify(NIM_MODIFY, C.byref(nid))
                nid.flags = 7
            sync_hotkey()
            draw()
            return 1
        elif msg == WM_TIMER and wp == BLINK:
            tray.blink()
            draw()
        elif msg == WM_TIMER and wp == FOCUS_SCAN:
            tray.act("scan")
        elif msg == WM_ENDSESSION:
            if wp:   # signing out or shutting down: this process may end at any moment from here on
                with suppress(OSError):
                    tray.leave("session")
        elif msg == WM_CLOSE:
            user.DestroyWindow(hwnd)
        elif msg == WM_DESTROY:
            if focus_timer:
                user.KillTimer(hwnd, FOCUS_SCAN)
            if active_hotkey is not None:
                user.UnregisterHotKey(hwnd, HOTKEY_ID)
            notify(NIM_DELETE, C.byref(nid))
            nid.hwnd = None
            user.PostQuitMessage(0)
        else:
            return user.DefWindowProcW(hwnd, msg, wp, lp)
        return 0

    instance = module_handle(None)
    name = _class_name(tray.data)
    wc = WindowClass(proc=proc, instance=instance, name=name)
    if not user.RegisterClassW(C.byref(wc)):
        raise C.WinError(C.get_last_error())
    try:
        hwnd = user.CreateWindowExW(0, name, "Dot Bridge", 0, 0, 0, 0, 0, None, None, instance, None)
        if not hwnd:
            raise C.WinError(C.get_last_error())
        nid.hwnd = hwnd
        try:
            sync_hotkey()
            draw(add=True)
            if not user.SetTimer(hwnd, CHECK, CHECK_SECONDS * 1000, None):
                raise C.WinError(C.get_last_error())
            bell.start(lambda: user.PostMessageW(hwnd, WM_BELL, 0, 0))
            msg = Message()
            while True:
                result = user.GetMessageW(C.byref(msg), None, 0, 0)
                if result == -1:
                    raise C.WinError(C.get_last_error())
                if result == 0:
                    break
                user.TranslateMessage(C.byref(msg))
                user.DispatchMessageW(C.byref(msg))
        finally:
            if nid.hwnd:
                user.DestroyWindow(hwnd)
    finally:
        user.UnregisterClassW(name, instance)
        for icon in icons.values():
            if icon:
                user.DestroyIcon(icon)
