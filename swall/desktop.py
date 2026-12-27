"""Platform helpers shared by the scanner, review window and tray."""
from datetime import datetime
import json
import os
import re
import time
import uuid
from pathlib import Path
import subprocess
import sys

from . import locations
from .executable import ROOT


SCAN_FOCUS = "DOTBRIDGE_SCAN_FOCUS"
TRAY_OPEN = "DOTBRIDGE_TRAY_OPEN"
UNASKED_SCAN = "DOTBRIDGE_UNASKED_SCAN"   # main.py: a scan that only runs while Dot Bridge does
SCAN_ID = "DOTBRIDGE_SCAN_ID"             # main.py: the run ID that the tray gives the scan it starts
STARTING = 5   # seconds after its start in which opening it again means the same, not to put the sidebar away
SCAN_REQUEST = "scan-now.json"   # the windows ask the tray for a scan (scan_now)
SCAN_ASKED = "scan-asked.json"   # the tray: a scan that somebody asked for is under way or comes next (note_scan)
REQUEST_SECONDS = 60             # a request the tray has not taken by then says nothing about a scan
NOTE_HOLD, NOTE_BEAT = 30, 10    # seconds a note holds unless written again, and how often its scheduler writes it


def setup_complete(data):
    try:
        receipt = json.loads((data / "setup.json").read_text("utf-8"))
        if not isinstance(receipt, dict) or not isinstance(receipt.get("completed_at"), str):
            return False
        datetime.fromisoformat(receipt["completed_at"])
        return True
    except (OSError, ValueError):
        return False


def launch_setup(data, timeout=20):
    token = uuid.uuid4().hex
    ready = data / ("setup-ready-" + token)
    child = launch("setup", ready=token)
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if ready.is_file():
                return
            if child.poll() is not None:
                if ready.is_file():
                    return
                break
            time.sleep(0.1)
        raise RuntimeError("Setup window did not open")
    finally:
        ready.unlink(missing_ok=True)


def launch(command, *, wait=False, focus=None, ready=None, step=None, run_id=None):
    args = {"review": ["ui"], "drawer": ["ui"], "setup": ["setup"],
            "scan": ["scan"], "tray": ["tray"], "tray-open": ["tray"], "tray-review": ["tray"]}[command]
    if wait:
        if args[0] != "ui":
            raise ValueError("Only the review window can wait")
        args = [*args, "--wait"]
    exe = Path(sys.executable)
    if command == "tray" and sys.platform == "win32":
        args.append("--autostart")
    if command == "setup":
        exe = locations.interpreter(ROOT, windowed=True)   # portable, Dot Bridge.app (macOS) or the venv
    elif sys.platform == "darwin" and args[0] == "ui":
        exe = _mac_bundle_python() or exe
    flags = 0
    if os.name == "nt":
        exe = locations.twin(exe, windowed=True)
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    env = os.environ.copy()
    env.pop("DOTBRIDGE_SETUP_READY", None)
    env.pop("DOTBRIDGE_SETUP_STEP", None)
    if command == "setup" and step:
        env["DOTBRIDGE_SETUP_STEP"] = step
    if ready:
        env["DOTBRIDGE_SETUP_READY"] = ready
    env.pop(SCAN_FOCUS, None)
    env.pop(TRAY_OPEN, None)
    env.pop(UNASKED_SCAN, None)
    env.pop(SCAN_ID, None)
    if command == "scan":
        env[UNASKED_SCAN] = "1"
        if run_id:
            env[SCAN_ID] = run_id
    if command == "tray-open":
        env[TRAY_OPEN] = "1"
    if command in ("review", "tray-review"):
        env[SCAN_FOCUS] = json.dumps(focus)
    return subprocess.Popen([str(exe), "-I", str(ROOT / "main.py"), *args], cwd=ROOT, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=os.name != "nt", creationflags=flags)


def is_running(data):
    """The tray is there: Dot Bridge runs. Unless it has just been told to quit."""
    from . import running
    return running.look(data).kind == running.RUNNING


def stays_closed(data):
    """Dot Bridge is closed until the user opens it."""
    from . import running
    return running.stays_closed(data)


def ensure_tray(data):
    """Dot Bridge has no windows without its icon: they are put away there and come back from there."""
    if not is_running(data):
        launch("tray")


def launch_review(focus):
    """A scan has something to show and there are no windows. Only macOS launches review from a scan. None, and
    nothing is started, if Dot Bridge is closed until the user opens it: somebody has run the scan by hand, or the user
    has quit during its last step."""
    from . import running
    data = locations.data_dir(ROOT)
    state = running.look(data)
    there = state.kind == running.RUNNING
    if not there and not running.wanted(data, state):
        return None
    if sys.platform == "win32":
        return None
    if not there:
        launch("tray")
    return launch("review", focus=focus)


def retry_status(data):
    """An explicit scan also retries failed status checks, even when queued behind another scan."""
    from .state import Store
    try:
        store = Store(data)
        if any(row.get("status_pending") for row in store.read()["repos"].values()):
            with store.edit() as state:
                state["retry_status"] = True
    except (ValueError, OSError, AttributeError):
        pass  # Let the scan itself report unreadable state.


def scan_now(data, *, start=True):
    """"Scan now" in the windows, and opening Dot Bridge while it runs. The tray starts a scan at once, or right after
    the one that runs or holds scan.lock: a request is never dropped. What happened, for the windows to say:
    "started", "queued" (after the one under way), "setup" (Setup is not complete: nothing scans) or "closed" (Dot Bridge
    is not running: nothing scans). Without its tray (it has crashed) the windows of macOS start it, if start: it scans
    first."""
    from . import health
    from .state import FileLock, write_json
    if not setup_complete(data):
        return "setup"
    if not is_running(data):
        if sys.platform == "win32" or not start:
            return "closed"   # Windows: its windows live in its process, and it is on its way out
        retry_status(data)
        launch("tray")
        return "started"
    record = health.read(data / "tray.json")
    session = record.get("session") if isinstance(record, dict) else None
    if not isinstance(session, str):
        return "closed"   # its record cannot be read: there is no tray to ask
    now = health.now()
    busy = FileLock(data / "scan.lock").observed_active() or _answering(data, session, now) is True
    if start:   # The button, not scan_on_open.
        retry_status(data)
    write_json(data / SCAN_REQUEST, {"session": session, "at": now["wall"]})
    health.ring(data)
    return "queued" if busy else "started"


def scan_on_open(data):
    """Dot Bridge has been opened while it runs (the Start menu, Dot Bridge.exe or .app again, the tray, the shortcut):
    it scans at once, as it does when it starts. Opening never fails because of it."""
    try:
        scan_now(data, start=False)   # a tray that is not running is started by what opens it, and scans then
    except (OSError, ValueError):
        pass


def note_scan(data, session, since, *, run=None, again=False, hold=NOTE_HOLD):
    """The tray (or its scheduler) shows the windows that a scan somebody asked for at since (wall time) is under way:
    run is the scan that answers it, again that another one comes after it (asked for while that one ran). The note
    holds for hold seconds: who keeps it writes it again before then, so that one that has stopped (its thread has
    died) leaves the windows to the last result and the verdict."""
    from . import health
    from .state import write_json
    try:
        write_json(data / SCAN_ASKED, {"session": session, "at": since, "run": run, "again": again,
                                       "until": health.now()["wall"] + hold})
    except OSError:
        pass   # the windows show the last line a little longer; the scan itself is not held up


def scan_answered(data, session):
    """What was asked for has been scanned (or cannot be any more): the windows show the result."""
    from . import health
    path = data / SCAN_ASKED
    record = health.read(path)
    if isinstance(record, dict) and record.get("session") == session:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _noted(data, session, now, name, seconds):
    from . import health
    found = health.read(data / name)
    at = found.get("at") if isinstance(found, dict) else None
    if type(at) not in (int, float) or found.get("session") != session:
        return None
    return found if 0 <= now["wall"] - at < seconds else None


def _answering(data, session, now):
    """What the tray of this run has noted (note_scan): True while the scan answering a request runs or another one is
    to follow, "waiting" while it waits for the scan under way, None when nothing has been asked for. A note that
    has not been written again in time says nothing (nor does one from a clock that has since been set back)."""
    from . import health
    asked = health.read(data / SCAN_ASKED)
    until = asked.get("until") if isinstance(asked, dict) else None
    if (type(until) not in (int, float) or asked.get("session") != session
            or not 0 < until - now["wall"] <= health.T_STALE):
        return None
    if not isinstance(asked.get("run"), str):
        return "waiting"
    if asked.get("again"):
        return True
    report = health.read(data / health.HEALTH)
    last = report.get("last_end") if isinstance(report, dict) else None
    return None if isinstance(last, dict) and last.get("run") == asked["run"] else True


def scan_asked(data, now=None):
    """Whether a scan that somebody asked for is under way or about to start, for the windows to say "scanning": the
    request has not been taken yet, or the tray of this run has noted it and the scan answering it has not ended
    (health.json's last_end, written before the tray learns of it). Only while Dot Bridge runs."""
    from . import health, running
    data = Path(data)
    record = health.read(data / "tray.json")
    session = record.get("session") if isinstance(record, dict) else None
    if not isinstance(session, str):
        return False
    now = now or health.now()
    if (_noted(data, session, now, SCAN_REQUEST, REQUEST_SECONDS) is None
            and _answering(data, session, now) is None):
        return False
    return running.look(data, now).kind == running.RUNNING


def quit_tray(data, reason=None):
    """The windows have a process of their own (macOS): ask the tray to go as well."""
    from . import health, running
    from .state import write_json
    tray = health.read(data / "tray.json")
    if isinstance(tray, dict) and isinstance(tray.get("session"), str):
        request = {"session": tray["session"]}
        if reason:
            request["reason"] = reason
        write_json(data / running.ASKED, request)
        health.ring(data)


def _mac_bundle_python():
    """Dot Bridge.app 里指向本安装 venv 的 python（swall.locations.mac_app_python）；对不上时 None。"""
    return locations.mac_app_python(ROOT)


def _owns_review(root, pid):
    # Use the installer's matcher, including the Windows venv launcher and its child.
    if sys.platform == "win32":
        if os.name == "nt" and _canonical_windows_owner(root, pid):
            return True
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        cmd = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "swall/tray/startup_windows.ps1"), "-Operation", "owns-review",
               "-Root", str(root), "-ReviewPid", str(pid)]
    elif sys.platform == "darwin":
        cmd = ["/bin/bash", str(ROOT / "install_mac.sh"), "--owns-review", str(root), str(pid)]
    else:
        return False
    return subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=5,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).returncode == 0


def _canonical_windows_owner(root, pid, *, setup=False):
    """Fast path for the absolute command line produced by the installer and launch()."""
    import ctypes as c
    import _winapi
    from ctypes import wintypes as w

    class UnicodeString(c.Structure):
        _fields_ = [("length", w.USHORT), ("maximum", w.USHORT), ("buffer", c.c_void_p)]

    try:
        handle = _winapi.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    except OSError:
        return False
    try:
        image = c.create_unicode_buffer(32768)
        size = w.DWORD(len(image))
        h = w.HANDLE(handle)
        if not c.windll.kernel32.QueryFullProcessImageNameW(h, 0, image, c.byref(size)):
            return False
        if Path(image.value).name.lower() != "pythonw.exe":
            return False
        buf = c.create_string_buffer(131072)
        # ProcessCommandLineInformation returns a UNICODE_STRING inside the caller's buffer.
        if c.windll.ntdll.NtQueryInformationProcess(h, 60, buf, len(buf), None) != 0:
            return False
        value = UnicodeString.from_buffer(buf)
        command = c.wstring_at(value.buffer, value.length // 2)
        # Match the complete canonical invocation, including the installer's
        # quotes around paths without spaces. Legacy launchers use the fallback.
        main = re.escape(str(root / "main.py"))
        mode = "setup" if setup else r"(?:ui(?:\s+--wait)?|tray(?:\s+--autostart)?)"
        return bool(re.fullmatch(rf'\s*(?:"[^"]+"|\S+)\s+-I\s+(?:"{main}"|{main})\s+{mode}\s*',
                                 command, re.IGNORECASE))
    finally:
        _winapi.CloseHandle(handle)


def _focus_windows(pid):
    # The validated shell handles Show/Activate on its UI thread. Give it the
    # foreground permission from this user gesture, including when both HWNDs
    # are hidden or the drawer has a localized window title.
    import ctypes as C
    from ctypes import wintypes as W
    user = C.WinDLL("user32", use_last_error=True)
    user.AllowSetForegroundWindow.argtypes = [W.DWORD]
    user.AllowSetForegroundWindow.restype = W.BOOL
    return bool(user.AllowSetForegroundWindow(pid))


def _focus_mac(pid):
    from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return bool(app and app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps))


def _mac_in_sight(pid):
    """Whether a window of that process is on the screen now, in the space of some display. Windows left on the
    desktop are not while another app's full-screen space is in front. None: cannot tell."""
    try:
        import Quartz
        rows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
        if rows is None:
            return None
        return any(row.get("kCGWindowOwnerPID") == pid and row.get("kCGWindowAlpha", 1) > 0 for row in rows)
    except Exception:  # noqa: BLE001 - then the click toggles, as without this check
        return None


def queue_ui_request(data, owner, action, focus=None, *, started_ms=None, panel=None, in_sight=None, opens=False):
    """Atomically address one running shell. A replacement shell ignores the old token. panel goes with "show": what
    the sidebar shows on top ("notices", "update"). in_sight: see _mac_in_sight; left out when it is not known.
    opens goes with "show" as well: it opens Dot Bridge (open_review), and a sidebar it brings into sight scans.

    True means that it will act: a shell about to end looks for requests and marks its lock as closing under the
    same guard (webui._last_look), so a request is either seen by it or refused here."""
    from .state import _mutex, read_json, write_json
    if not isinstance(owner, dict) or not owner.get("token") or owner.get("closing"):
        return False
    path = data / "ui-requests" / f"{time.time_ns():020}-{uuid.uuid4().hex}.json"
    request = dict(token=owner["token"], action=action, focus=focus)
    if started_ms is not None:
        request["started_ms"] = started_ms
    if panel is not None:
        request["panel"] = panel
    if in_sight is not None:
        request["in_sight"] = in_sight
    if opens:
        request["opens"] = True
    with _mutex(data / ".locks.guard"):
        if read_json(data / "ui.lock") != owner:
            return False
        write_json(path, request)
    if sys.platform == "win32" and os.name == "nt":
        from .tray.win_wake import signal
        signal(owner["token"])
    return True


def request_chat(data, group, *, automatic=None):
    """Use the same scan envelope for a resident shell, a cold start, or a race between them.
    A balloon click needs only a group. An automatic request must still match the original letter."""
    from .state import FileLock, read_json
    if automatic and sys.platform == "win32":
        from .win_dock import full_screen
        if full_screen():
            return
    focus = dict(group=group, automatic=automatic)
    lock = FileLock(data / "ui.lock", None)
    if lock.active() and queue_ui_request(data, read_json(lock.path), "scan", focus):
        return
    if automatic and sys.platform == "darwin":
        return  # starting AppKit can activate it
    if is_running(data):
        launch("review", focus=focus)


def focus_review(data, *, started_ms=None, action="toggle", panel=None, opens=False):
    """Toggle the verified drawer. None means the window is closing or has just gone: a new one can be opened."""
    from . import health
    if started_ms is None:
        started_ms = time.time_ns() // 1_000_000
    try:
        lock = data / "ui.lock"
        record = health.read(lock)
        if record is None:
            return None
        pid = record.get("pid") if isinstance(record, dict) else None
        if type(pid) is not int or pid <= 0:
            return False
        if not health.alive(record):
            return None
        if pid != os.getpid() and not _owns_review(locations.root_of_data(data), pid):
            return False
        live = health.read(lock)
        if live != record:   # it may have marked itself as closing, or gone, while its process was being checked
            return None if live is None or live.get("closing") else False
        if record.get("closing"):
            return None
        extra = {}
        if sys.platform == "win32":
            _focus_windows(pid)
        elif sys.platform == "darwin":
            seen = _mac_in_sight(pid)   # first: activating it can already switch to the space of its windows
            if seen is not None:
                extra["in_sight"] = seen
            _focus_mac(pid)
        if queue_ui_request(data, record, action, started_ms=started_ms, panel=panel, opens=opens, **extra):
            return True
        live = health.read(lock)
        if live is None or (live.get("token") == record.get("token") and live.get("closing")):
            return None
        return False
    except Exception:
        # The window can close or the desktop can deny activation during a click.
        return False


def open_review(data, trigger, *, blinking=False, panel=None):
    """trigger: "open" is the desktop, the Start menu, Dot Bridge.app and main.py open; "setup" the wizard that has just
    been completed. Both start Dot Bridge if it is not running: its tray, and on Windows the windows in that process.
    The others come from the tray itself; "show" (a double click, a finished update check) opens the sidebar or brings
    it to the front, and does not put it away; so do "key" (Enter on the icon) and "notice" (a clicked balloon), which
    open Dot Bridge as a click does. panel: what it shows on top then, if its windows are there."""
    started_ms = time.time_ns() // 1_000_000
    from . import health
    from .state import FileLock, Store
    if trigger not in ("open", "setup", "menu", "click", "hotkey", "show", "key", "notice"):
        raise ValueError("Unknown review trigger")
    if not setup_complete(data):
        if trigger == "open" and sys.platform == "win32":
            ensure_tray(data)
        return launch_setup(data)
    start_tray = False
    show = trigger in ("show", "key", "notice")
    if trigger in ("open", "setup"):
        start_tray = not is_running(data)
        tray = None if start_tray else health.read(data / "tray.json")
        tray = tray if isinstance(tray, dict) else {}
        blinking = tray.get("blinking") is True
        started = tray.get("anchor")
        started = started.get("wall") if isinstance(started, dict) else None
        # Started anew, done with setup, or clicked again because nothing was there yet: the windows are wanted,
        # also if they are on the screen by now.
        show = (sys.platform == "win32" or start_tray or trigger == "setup"
                or type(started) in (int, float) and 0 <= time.time() - started < STARTING)
    # Opened while it runs: it scans at once, as a tray that starts does. A switch on windows that are there is left to
    # them: only when it opens the sidebar does it scan (webui._watch_ui), and so is a show from the keyboard or a
    # balloon: only when it brings the sidebar into sight. Setup has just started a tray that scans.
    opening = not start_tray and trigger in ("open", "menu", "click", "hotkey", "key", "notice")
    if opening and trigger == "open" and show:
        scan_on_open(data)   # first: the sidebar that comes up says "scanning" from its first snapshot on
        opening = False      # asked for: not once more below

    result = "launch_failed"
    try:
        if sys.platform == "win32" and start_tray and health.lock_held(data / health.TRAY_LOCK):
            launch("tray-open")
            result = "queued"
            return
        if FileLock(data / "ui.lock", None).observed_active(read=health.read):
            result = "focus_failed"
            if trigger == "hotkey":
                focused = focus_review(data, started_ms=started_ms, action="hotkey")
            elif show:
                extra = {"panel": panel} if panel else {}
                if opening:
                    extra["opens"] = True
                focused = focus_review(data, started_ms=started_ms, action="show", **extra)
            else:
                focused = focus_review(data, started_ms=started_ms)
            if focused is not None:
                result = "focused" if focused else result
                if start_tray:
                    launch("tray")
                return
            # The previous window is still closing: open the new one once it has.
            result = "launch_failed"
            if start_tray and sys.platform == "win32":
                launch("tray-open")   # waits for it as well
            else:
                if start_tray:
                    launch("tray")
                launch("drawer", wait=True)
            result = "queued"
            if opening:
                scan_on_open(data)
            return
        if start_tray and sys.platform == "win32":
            launch("tray-open")
        else:
            if start_tray:
                launch("tray")
            # Nobody has windows now. If somebody does by the time the new process is up, it has them shown.
            launch("drawer", wait=True)
        result = "launched"
        if opening:
            scan_on_open(data)
    finally:
        try:
            Store(data).log_event("托盘打开", trigger=trigger, blinking=blinking, mode="drawer", result=result)  # i18n: log
        except OSError:
            pass  # Logging must not prevent a click or mask its original error.


def show_running(data, focus=None, seconds=10):
    """A tray that was started to show something has found another one running: that one shows it, as soon as it has
    its windows."""
    from . import health
    deadline = time.monotonic() + seconds
    while True:
        if focus is None:
            done = focus_review(data, action="show") is not None
        else:
            done = queue_ui_request(data, health.read(data / "ui.lock"), "scan", focus)
        if done or time.monotonic() >= deadline:
            return done
        time.sleep(0.1)


def dark_mode(setting, missing):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, setting)[0] == 0
    except OSError:
        return missing
