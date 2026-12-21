"""Whether Dot Bridge is running, and why it is not.

It runs while its tray does: data/tray.lock is a lock of the system that its process holds, and it is free however that
process ends. Nothing else is kept as a state of its own. What the tray wrote into data/tray.json on its way out
(Tray.leave) only tells why it is gone: the user has quit, or it has gone without being told to.

Standard library and swall.health only. The scheduled scan asks before it loads anything else, and so does the report
at the start of a session."""
from collections import namedtuple
from pathlib import Path
import sys
import time

from . import health, locations

RUNNING = "running"
SYSTEM_QUIT = "system"
QUIT = "quit"           # the user has quit it
CLOSED = "closed"       # not opened since the user signed in, or never
UPDATING = "updating"   # it has made way for an installer
CRASHED = "crashed"     # gone unexpectedly (only macOS can relaunch from the schedule)
STARTS = 3              # so many starts within health.STARTS_WINDOW without one orderly end: starting again does not help
UPDATE_TIME = 900       # seconds an installer may take until it counts as one that has failed
ASKED = "tray-quit.json"   # the windows' process asks the tray in another process to go (desktop.quit_tray)

# kind: one of the above. at: wall time of the tray's last sign of life. idle: seconds since then, without those the
# computer slept; None if that was before the user signed in. starts: its starts within the last hour.
State = namedtuple("State", "kind at idle starts", defaults=(None, None, 0))


def sign_in():
    """What the system calls this sign-in, whatever has been done to its clock since. Windows: the number of the session
    and when the user signed in to it. Signing out and in again makes another one, even when Windows goes on running
    (its other clocks do, also over a shutdown with fast startup). macOS: this start of the Mac; signing out is written
    down by the tray. None if the system does not say."""
    try:
        import ctypes
        if sys.platform == "darwin":
            name, size = ctypes.create_string_buffer(64), ctypes.c_size_t(64)
            failed = ctypes.CDLL(None).sysctlbyname(b"kern.bootsessionuuid", name, ctypes.byref(size), None,
                                                    ctypes.c_size_t(0))
            return None if failed else name.value.decode("ascii") or None
        if sys.platform != "win32":
            return None
        from ctypes import wintypes

        class Info(ctypes.Structure):   # WTSINFOW
            _fields_ = [("state", ctypes.c_int), ("session", wintypes.DWORD), ("traffic", wintypes.DWORD * 6),
                        ("names", wintypes.WCHAR * (32 + 17 + 21)), ("connected", wintypes.LARGE_INTEGER),
                        ("disconnected", wintypes.LARGE_INTEGER), ("input", wintypes.LARGE_INTEGER),
                        ("signed_in", wintypes.LARGE_INTEGER), ("now", wintypes.LARGE_INTEGER)]

        wts = ctypes.WinDLL("wtsapi32")
        ask, free = wts.WTSQuerySessionInformationW, wts.WTSFreeMemory
        ask.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
                        ctypes.POINTER(wintypes.DWORD)]
        ask.restype, free.argtypes = wintypes.BOOL, [ctypes.c_void_p]
        found, size = ctypes.c_void_p(), wintypes.DWORD()
        # This computer, this session, WTSSessionInfo.
        if not ask(None, 0xFFFFFFFF, 24, ctypes.byref(found), ctypes.byref(size)):
            return None
        try:
            if size.value < ctypes.sizeof(Info):
                return None
            info = Info.from_address(found.value)
            return f"{info.session}:{info.signed_in}" if info.signed_in else None
        finally:
            free(found)
    except Exception:
        return None


def _this_sign_in(tray, last, now):
    """The record is from this sign-in. If the system names them, the clock on the wall does not count: setting it, or
    its drift over weeks, must not make Dot Bridge open again after the user has quit it."""
    here = sign_in()
    return health.same_boot(last, now, wall=here is None) and (here is None or here == tray.get("sign_in"))


def quitting(data, tray):
    """The tray whose record this is has been asked to go. It takes a moment: its doorbell waits a second."""
    asked = health.read(Path(data) / ASKED)
    return isinstance(asked, dict) and isinstance(asked.get("session"), str) and asked["session"] == tray.get("session")


def _going(data, tray):
    """Its lock may still be held, but it is on its way out: asked to go, or its last record is written. (Or the next
    one is just coming up and has not written its first.)"""
    return tray.get("left") is not None or quitting(data, tray)


def _record(data):
    tray = health.read(Path(data) / "tray.json")
    return tray if isinstance(tray, dict) else {}


def crashed(tray):
    return tray.get("left") == "error" or (not tray.get("left") and "port" in tray)


def look(data, now=None):
    data = Path(data)
    now = now or health.now()
    tray = _record(data)
    last = tray.get("last_check")
    at = last.get("wall") if isinstance(last, dict) else None
    at = at if type(at) in (int, float) else None
    # A lock that cannot be asked counts as held: a scan too many does less harm than letters nobody checks.
    if health.lock_held(data / health.TRAY_LOCK) is not False and not _going(data, tray):
        return State(RUNNING, at)
    if sys.platform == "win32":
        asked = health.read(data / ASKED)
        reason = asked.get("reason") if isinstance(asked, dict) and quitting(data, tray) else None
        if tray.get("left") == "session" or reason == "session":
            return State(SYSTEM_QUIT, at)
        if tray.get("left") == "update" or reason == "update":
            return State(UPDATING, at)
        if crashed(tray) and not quitting(data, tray):
            return State(CRASHED, at)
    if not _this_sign_in(tray, last, now):
        return State(CLOSED, at)
    left = tray.get("left")
    if left == "quit" or quitting(data, tray):   # also asked for when the tray was already gone
        kind = QUIT
    elif left == "update":
        kind = UPDATING if now["cont"] - last["cont"] < UPDATE_TIME else CRASHED
    elif left == "session" or (left is None and "port" not in tray):   # versions without this record took the port out
        kind = CLOSED
    else:
        kind = CRASHED
    starts = tray.get("starts") if isinstance(tray.get("starts"), list) else []
    return State(kind, at, now["awake"] - last["awake"],
                 sum(type(t) in (int, float) and 0 <= now["wall"] - t < health.STARTS_WINDOW for t in starts))


def autostart(data, saved):
    """A shortcut removed outside Dot Bridge stays off."""
    if sys.platform != "win32" or not saved:
        return saved
    receipt = Path(data) / "startup.sha256"
    try:
        if not receipt.is_file():
            return saved
        import ctypes
        import hashlib
        folder = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, folder) or not folder.value:
            return saved
        link = Path(folder.value) / "Dot Bridge.lnk"
        return hashlib.sha256(link.read_bytes()).hexdigest() == receipt.read_text("ascii").strip().lower()
    except FileNotFoundError:
        return False
    except (OSError, UnicodeError, AttributeError):
        return saved


def authorized(data, token):
    if not token:
        return False
    data = Path(data)
    tray = _record(data)
    return (tray.get("session") == token and not _going(data, tray)
            and health.lock_held(data / health.TRAY_LOCK) is True)


def wanted(data, state):
    """It should be running although it is not: it has crashed, or it starts at sign-in and has not."""
    if sys.platform == "win32":
        return False
    if state.kind != CLOSED:
        return state.kind == CRASHED
    settings = health.read(locations.settings_file(data))
    return isinstance(settings, dict) and settings.get("tray_enabled") is True


def stays_closed(data):
    """It is not running, and only the user opens it: they have quit it, or not opened it since they signed in."""
    state = look(data)
    return state.kind != RUNNING and not wanted(data, state)


def scan_may_run(data, *, start=None):
    """For the scans that the system's schedule or Dot Bridge itself starts (main.py): they check, send and show
    nothing unless it is running. If it should be, it is started instead; it scans first thing then."""
    if sys.platform == "win32":
        return False  # Windows only admits a token or --manual (main.entry).
    state = look(data)
    if state.kind == RUNNING:
        return True
    if wanted(data, state):
        _start(data, state, start)
    return False


def _start(data, state, start):
    from .desktop import launch
    from .state import Store
    result = "launched"
    try:
        (start or launch)("tray")
    except OSError:
        result = "launch_failed"
    try:
        Store(Path(data)).log_event("托盘重新启动", reason=state.kind, starts=state.starts, result=result)  # i18n: log
    except (OSError, TimeoutError):
        pass   # A log that cannot be written must not keep the tray from coming back.


def wait_until_gone(data, hold, seconds=10):
    """hold() takes the tray's lock or gives None. A tray that is on its way out is waited for."""
    lock, deadline = hold(), time.monotonic() + seconds
    while lock is None and _going(data, _record(data)) and time.monotonic() < deadline:
        time.sleep(0.1)
        lock = hold()
    return lock
