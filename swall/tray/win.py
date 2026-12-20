"""Native Windows notification icon, owned by a hidden top-level window."""
from contextlib import ExitStack, suppress
import ctypes as C
from ctypes import wintypes as W
import os
from threading import Event, Thread
import time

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
WM_HOTKEY, WM_CONTEXTMENU = 0x0312, 0x7B
WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x202, 0x203, 0x205
CHECK, BLINK, CLICK = 1, 2, 4
WM_QUERYENDSESSION = 0x11
WM_WTSSESSION_CHANGE, WTS_SESSION_UNLOCK = 0x2B1, 8
HOTKEY_ID = 1
_WIN_MODS = {"Alt": 0x0001, "Ctrl": 0x0002, "Shift": 0x0004}
MOD_NOREPEAT = 0x4000
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETFOCUS, NIM_SETVERSION = 0, 1, 2, 3, 4
# NOTIFYICON_VERSION_4: the event is in LOWORD(lParam), and wParam holds the point it refers to (the icon's corner when
# it comes from the keyboard). Its standard tooltip shows only with NIF_SHOWTIP.
NOTIFYICON_VERSION_4 = 4
NIF_INFO, NIF_SHOWTIP = 0x10, 0x80
ICON_FLAGS = 0x7 | NIF_SHOWTIP   # NIF_MESSAGE | NIF_ICON | NIF_TIP
NIN_SELECT, NIN_KEYSELECT, NIN_BALLOONUSERCLICK = 0x400, 0x401, 0x405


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


wts = C.WinDLL("wtsapi32", use_last_error=True)
register_session = bind(wts, "WTSRegisterSessionNotification", W.BOOL, H, W.DWORD)
unregister_session = bind(wts, "WTSUnRegisterSessionNotification", W.BOOL, H)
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
        ("UnregisterHotKey", W.BOOL, [H, C.c_int]),
        ("GetDoubleClickTime", U, [])):
    bind(user, name, result, *args)


def _point(wp):
    """GET_X_LPARAM and GET_Y_LPARAM of a version 4 callback's wParam: signed screen coordinates."""
    return tuple(C.c_short(wp >> shift & 0xFFFF).value for shift in (0, 16))


def popup(hwnd, entries, at=None):
    """The menu at point at, or where the mouse is."""
    menu = user.CreatePopupMenu()
    try:
        for command, (_, label) in enumerate(entries, 1):
            user.AppendMenuW(menu, 0, command, label)
        pt = W.POINT(*at) if at else W.POINT()
        if not at:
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
        self.windows = None   # their ClientApi once they run here (webui._run_locked); None: they run elsewhere

    def sidebar_open(self):
        """Whether the windows in this process show the sidebar: a click on it waits for a double click, and is sent
        only if they still do then (_run_icon). False while nobody here knows, and while it is tucked away at its
        edge (a click brings it out at once)."""
        windows = self.windows
        dock = getattr(windows, "_dock", None)
        return windows is not None and windows._drawer_open is True and not (dock is not None and dock.tucked)

    def quit(self):
        """The windows have quit Dot Bridge: the icon goes, too."""
        self.tray.request_exit()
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

    from .scheduler import Scheduler
    tray.scheduler = Scheduler(tray.data, tray.session)

    def icon():
        try:
            _run_icon(tray, bell, resident.sidebar_open)
        except Exception as error:
            tray.error = str(error)[:200]
        finally:
            tray.scheduler.request_stop()
            resident.stopped.set()
            with suppress(Exception):
                from .win_wake import signal
                signal(lock.token)

    # Do not publish a second, icon-only resident while the previous windows drain.
    if not webui._own_windows(lock, lambda: False):
        tray.error = "ui.lock"
        return
    with ExitStack() as held:
        held.push(lock)
        thread = Thread(target=icon, name="Dot Bridge tray")
        tray.scheduler.thread.start()
        held.callback(tray.scheduler.close)
        thread.start()
        try:
            if not resident.stopped.is_set():
                webui._run_locked(load_config(), Store(tray.data), lock.token, focus, resident=resident,
                                  config_path=ROOT / "config.json")
        except Exception as error:
            tray.error = str(error)[:200]
        finally:
            # An unexplained end of the UI is a crash too. The icon may still be starting.
            while thread.is_alive():
                hwnd = user.FindWindowW(_class_name(tray.data), None)
                if hwnd:
                    user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                thread.join(0.1)


def _run_icon(tray, bell, sidebar_open=lambda: False):
    user.SetProcessDPIAware()
    suffix = "-dark" if desktop.dark_mode("SystemUsesLightTheme", missing=True) else ""
    size = user.GetSystemMetrics(49) or 16  # SM_CXSMICON
    icons = {}
    nid = NotifyIcon(size=C.sizeof(NotifyIcon), id=1, flags=ICON_FLAGS, message=WM_TRAY, version=NOTIFYICON_VERSION_4)
    recreated = user.RegisterWindowMessageW("TaskbarCreated")
    blinking = False
    added = False
    version4 = False      # the shell speaks NOTIFYICON_VERSION_4 to this icon
    menu_by_mouse = False   # the context menu that comes next follows a right click (not Shift+F10 or the menu key)
    double_click = None   # when the icon was double-clicked: the click that the second release makes is not one
    click_waits = False   # a click on the open sidebar, until the double click time has passed (CLICK)
    active_hotkey = None
    registration_failure = None
    listening = False
    pending_notice = None

    def sync_session():
        # At sign-in the session service may still be starting. Retry on the regular check timer.
        nonlocal listening
        if tray.scheduler and not listening:
            listening = bool(register_session(nid.hwnd, 0))

    def sync_hotkey():
        nonlocal active_hotkey, registration_failure
        if not nid.hwnd:
            return
        settings = health.read(tray.data / "settings.json")
        raw = settings.get("hotkey", DEFAULT_HOTKEY) if isinstance(settings, dict) else DEFAULT_HOTKEY
        try:
            parsed = parse_hotkey(raw)
        except ValueError:
            parsed = parse_hotkey(DEFAULT_HOTKEY)
        if parsed == active_hotkey:
            registration_failure = None
            tray.set_hotkey_failed(None)
            return
        if active_hotkey is not None:
            user.UnregisterHotKey(nid.hwnd, HOTKEY_ID)
            active_hotkey = None
        if parsed is None:
            tray.set_hotkey_failed(None)
        else:
            name, mods, vk = parsed
            flags = MOD_NOREPEAT
            for m in mods:
                flags |= _WIN_MODS[m]
            if user.RegisterHotKey(nid.hwnd, HOTKEY_ID, flags, vk):
                active_hotkey = parsed
                registration_failure = None
                tray.set_hotkey_failed(None)
            else:
                error = C.get_last_error()
                tray.set_hotkey_failed(name)   # another program holds it: the sidebar does not offer it (drawer_data)
                if registration_failure != (name, error):
                    try:
                        Store(tray.data).log_event("快捷键注册失败", hotkey=name, winerror=error)  # i18n: log
                        registration_failure = (name, error)
                    except OSError:
                        pass  # Retry registration even when the log is unavailable.

    def put():
        # Explorer also announces TaskbarCreated when the display scale changes, and then the icon is still there:
        # NIM_ADD fails while NIM_MODIFY works.
        nonlocal version4
        if not (notify(NIM_ADD, C.byref(nid)) or notify(NIM_MODIFY, C.byref(nid))):
            return False
        version4 = bool(notify(NIM_SETVERSION, C.byref(nid)))   # after every NIM_ADD
        return True

    def draw(*, add=False):
        nonlocal added, blinking
        key = tray.visible_icon
        if not icons.get(key):
            name = "blank.ico" if key == "blank" else f"{key}{suffix}.ico"
            icons[key] = user.LoadImageW(None, str(ASSETS / name), 1, size, size, 0x10)
        nid.icon = icons[key]
        # szTip's limit counts UTF-16 code units, including a final NUL.
        nid.tip = tray.tooltip.encode("utf-16-le", "replace")[:254].decode("utf-16-le", "ignore")
        added = bool(nid.icon and (put() if add or not added else notify(NIM_MODIFY, C.byref(nid))))
        tray.set_icon_ok(added)
        if blinking != tray.blinking:
            if tray.blinking:
                user.SetTimer(nid.hwnd, BLINK, int(1000 * BLINK_SECONDS), None)
            else:
                user.KillTimer(nid.hwnd, BLINK)
            blinking = tray.blinking

    def asked(event, wp):
        """What the shell's event on the icon asks for: an action, or None."""
        nonlocal menu_by_mouse, double_click, click_waits
        if event == NIN_BALLOONUSERCLICK:
            return "notice"
        if event == WM_LBUTTONDBLCLK:
            # Open, or bring to the front. The first click of the two has opened a closed sidebar, and an open one it
            # has not put away yet: it is called off, as a toggle would undo what the double click asks for.
            if click_waits:
                user.KillTimer(nid.hwnd, CLICK)
                click_waits = False
            double_click, menu_by_mouse = time.monotonic(), False
            return "show"
        if event == (NIN_SELECT if version4 else WM_LBUTTONUP):
            second = double_click is not None and time.monotonic() - double_click < user.GetDoubleClickTime() / 1000
            double_click = None
            menu_by_mouse = False
            if second:
                return None   # the release that ends a double click is not a click of its own
            if click_waits:
                # Two clicks within the double click time that the shell did not take for a double click: the sidebar
                # would go and come back. It stays.
                user.KillTimer(nid.hwnd, CLICK)
                click_waits = False
                return None
            if sidebar_open():
                # Put away once the double click time has passed without a double click, as Explorer does with its
                # own icons; at once, it would slide out and back when a double click follows.
                click_waits = bool(user.SetTimer(nid.hwnd, CLICK, user.GetDoubleClickTime(), None))
                if click_waits:
                    return None
            return "click"
        if not version4:
            return popup(nid.hwnd, tray.menu()) if event == WM_RBUTTONUP else None   # keyboard sends it, too
        if event == NIN_KEYSELECT:   # Enter or Space on the icon chosen with the keyboard
            # Shown, as with a double click (Enter comes twice: a toggle would put it away again); a sidebar it
            # opens scans, as after a click.
            menu_by_mouse = False
            return "key"
        if event == WM_RBUTTONUP:
            menu_by_mouse = True
        elif event == WM_CONTEXTMENU:   # after a right click, or Shift+F10 and the menu key: the menu at the icon
            by_mouse, menu_by_mouse = menu_by_mouse, False
            action = popup(nid.hwnd, tray.menu(), _point(wp))
            if action is None and not by_mouse:
                notify(NIM_SETFOCUS, C.byref(nid))   # cancelled from the keyboard: back to the notification area
            return action
        return None

    @PROC
    def proc(hwnd, msg, wp, lp):
        nonlocal click_waits, pending_notice
        if msg == recreated and recreated and nid.hwnd:
            draw(add=True)
        elif msg == WM_TRAY:
            action = asked(lp & 0xFFFF, wp)
            if action in ("quit", "restart"):
                tray.act(action)
                user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            elif action:
                tray.act(action)
                draw()
        elif msg == WM_HOTKEY and wp == HOTKEY_ID and active_hotkey is not None:
            tray.act("hotkey")
            draw()
        elif ((msg == WM_POWERBROADCAST and wp == 18)
              or (msg == WM_WTSSESSION_CHANGE and wp == WTS_SESSION_UNLOCK)):
            if tray.scheduler:
                tray.scheduler.wake.set()
            tray.refresh()
            draw()
            return 1
        elif msg == WM_BELL or (msg == WM_TIMER and wp == CHECK):
            tray.refresh()
            if tray.exit_for_update or tray.exit_asked:
                tray.request_exit("update" if tray.exit_for_update else "quit")
                user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                return 1
            if msg == WM_TIMER:
                sync_session()
            if added and not pending_notice:
                pending_notice = tray.group_notice()
            if added and pending_notice:
                notice = pending_notice
                nid.flags = NIF_INFO | NIF_SHOWTIP
                nid.info = notice[1].encode("utf-16-le")[:510].decode("utf-16-le", "ignore")
                nid.title = notice[0]
                nid.info_flags = 1
                if notify(NIM_MODIFY, C.byref(nid)):
                    pending_notice = None
                nid.flags = ICON_FLAGS
            sync_hotkey()
            draw()
            return 1
        elif msg == WM_TIMER and wp == BLINK:
            tray.blink()
            draw()
        elif msg == WM_TIMER and wp == CLICK:
            user.KillTimer(hwnd, CLICK)
            if click_waits:   # no double click has come: the click puts the sidebar away (a tick queued before is not)
                click_waits = False
                if sidebar_open():
                    tray.act("click")
                else:
                    # Meanwhile the pointer, gone to this icon, has tucked a docked sidebar away at its edge (or it
                    # has been closed): put away, as asked. A toggle now would bring it out again, to stay.
                    with suppress(OSError):
                        tray.refresh(acknowledge=True)   # the click has been seen, as by act
                draw()
        elif msg == WM_QUERYENDSESSION:
            return 1  # Never veto shutdown. A cancelled shutdown leaves normal operation intact.
        elif msg == WM_ENDSESSION:
            if wp:   # signing out or shutting down: this process may end at any moment from here on
                with suppress(OSError):
                    tray.request_exit("session")
                    tray.leave("session")
                user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        elif msg == WM_CLOSE:
            user.DestroyWindow(hwnd)
        elif msg == WM_DESTROY:
            if listening:
                unregister_session(hwnd)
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
            sync_session()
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
