"""Tray state and commands. Only the owning UI thread calls Tray methods."""
import contextlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from threading import Event, Thread
import time
import uuid

from .. import desktop, health, i18n, locations, running, verdict
from ..settings import default
from ..state import FileLock, Store, device_keys, pending_keys, review_count, write_json

ASSETS = Path(__file__).resolve().parents[1] / "web" / "tray"
CHECK_SECONDS = 60
BLINK_SECONDS = 0.5
DEFAULT_HOTKEY = default("hotkey")
_MOD_ORDER = ("Ctrl", "Alt", "Shift")
_MOD_ALIASES = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift"}
TOOLTIP_LIMIT = 127   # NOTIFYICONDATAW.szTip holds 128 UTF-16 units with the terminating NUL


def _units(text):
    return len(text.encode("utf-16-le")) // 2


def tooltip(line, pending, lang, limit=TOOLTIP_LIMIT):
    """The status line with the pending count, within limit UTF-16 units (None: no limit).

    The count follows the line when both fit; otherwise it goes first and the line is cut with an ellipsis, so the
    count is never the part that is lost. The line is a whole sentence (verdict.first_line)."""
    text = i18n.t("notice_tray_tooltip", lang, line=line, n=pending) if pending else line
    if limit is None or _units(text) <= limit:
        return text
    if not pending:
        return _clip(line, limit)
    return _clip(i18n.t("notice_tray_tooltip_count_first", lang, line=line, n=pending), limit)


def _clip(text, limit):
    if _units(text) <= limit:
        return text
    while _units(text) > limit - 1:
        text = text[:-1]
    return text + "…"


def parse_hotkey(spec):
    """Parse a global hotkey like 'Alt+Z' or 'Ctrl+Shift+S'. Empty string disables (returns None)."""
    if not isinstance(spec, str) or len(spec) > 32:
        raise ValueError("快捷键格式无效（示例：Alt+Z、Ctrl+Shift+S）")
    if not spec.strip():
        return None
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError("快捷键至少需要一个修饰键和一个字母或数字（示例：Alt+Z）")
    mods = set()
    key = None
    for part in parts:
        norm = _MOD_ALIASES.get(part.lower())
        if norm:
            mods.add(norm)
        elif key is None and len(part) == 1 and part.isascii() and part.isalnum():
            key = part.upper()
        else:
            raise ValueError("快捷键格式无效（示例：Alt+Z、Ctrl+Shift+S）")
    if not mods or key is None:
        raise ValueError("快捷键至少需要一个修饰键和一个字母或数字（示例：Alt+Z）")
    ordered = tuple(m for m in _MOD_ORDER if m in mods)
    return "+".join((*ordered, key)), ordered, ord(key)


class Doorbell:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.address = self.sock.getsockname()
        self.stop = Event()
        self.thread = None

    def start(self, wake):
        def listen():
            # Batch for one second from the first datagram. A continuous stream
            # cannot delay a refresh indefinitely, and the idle wait is unbounded.
            deadline = None
            while not self.stop.is_set():
                left = deadline - time.monotonic() if deadline is not None else None
                if left is not None and left <= 0:
                    wake()
                    deadline = None
                    continue
                self.sock.settimeout(left)
                try:
                    self.sock.recvfrom(65535)
                except socket.timeout:
                    continue
                if deadline is None:
                    deadline = time.monotonic() + 1
        self.thread = Thread(target=listen, name="Dot Bridge doorbell", daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                sender.sendto(b"\0", self.address)
            self.thread.join()
        self.sock.close()


class Tray:
    def __init__(self, data, port):
        self.data = Path(data)
        self.path = self.data / "tray.json"
        self.port = port
        self.session = uuid.uuid4().hex
        self.sign_in = running.sign_in()
        self.restart = False
        self.scheduler = None
        self.exit_for_update = False
        self.exit_asked = False   # by the user: the menu, or the windows (ResidentTray.quit, desktop.quit_tray)
        self.left = None          # why it goes, for running.look
        self.code = health.install_code(locations.root_of_data(self.data))
        self.icon_ok = False
        self.error = None
        self.icon = "normal"
        self.tooltip = ""
        self.blinking = False
        self.show_icon = True
        self.hotkey_failed = None   # the global hotkey that another program holds (Windows), for drawer_data
        self.notice = None          # the row of the last balloon
        # macOS, where each scan is a process of its own (ask_scan): a scan asked for and not started yet, since when,
        # the one started for it while it runs (and when, awake time), and what the windows were last told and when
        # (desktop.note_scan: it is written again at least every CHECK_SECONDS while it lasts).
        self.scan_asked = False
        self.scan_since = self.scan_run = self.scan_child = self.scan_began = self.scan_shown = self.scan_noted = None
        self.focus_child = None   # macOS: the scan focus mode started last (focus_scan)
        record = self._record()
        self.previous_crash = None
        if sys.platform == "win32" and running.crashed(record) and not running.quitting(self.data, record):
            self.previous_crash = record.get("last_check")
        seen = record.get("seen")
        self.seen = {k for k in seen if isinstance(k, str)} if isinstance(seen, list) else set()
        self.current = self.seen.copy()  # Preserve acknowledgements across an unreadable first snapshot.
        starts = record.get("starts")
        self.starts = list(starts) if isinstance(starts, list) else []
        now = health.now()
        self.starts.append(now["wall"])
        # What was checked before Dot Bridge was closed says nothing about now: judge from here on (verdict).
        self.anchor = now
        self._save(now)
        self.refresh(now)

    def _lang(self):
        """The saved language; before one is saved (first run), the system language like the first window.

        An unreadable settings.json gives Chinese, as in the review window (i18n.effective for both)."""
        return i18n.effective(health.read(locations.settings_file(self.data)))

    def group_notice(self, lang=None):
        from ..notices import pop_notice, render
        from ..state import Store
        try:
            lang = lang or self._lang()
            store = Store(self.data)
            if getattr(self, "scheduler", None):
                state = store.read()
                for field in ("scan_alerts", "scan_mail"):
                    if state.get(field):
                        with store.edit() as live:
                            keys = live.pop(field, [])
                            group = live.pop("scan_group", None) if field == "scan_mail" else None
                            senders = live.pop("scan_senders", []) if field == "scan_mail" else []
                        if keys:
                            self.notice = None
                            message = (i18n.t("scan_mail_from", lang, n=len(keys), names=", ".join(senders))
                                       if senders else i18n.t(field, lang, n=len(keys)))
                            if group and group.get("name"):
                                name = group["name"]
                                if group["count"] > 1:
                                    name = i18n.t("scan_mail_groups", lang, name=name, n=group["count"])
                                message = f"{name} · {message}"
                                self.notice = dict(kind="scan_mail", key=group["key"])
                            return i18n.t("notice_tray_title", lang), message
                for path, key in (("startup-migrated", "tray_migrated"), ("tray-hidden", "tray_hidden")):
                    marker = self.data / path
                    if marker.is_file():
                        if key == "tray_hidden":
                            marker.replace(self.data / "tray-hidden-seen")
                        else:
                            marker.unlink()
                        self.notice = None
                        return i18n.t("notice_tray_title", lang), i18n.t(key, lang)
            row = pop_notice(store, full=True)
            message = render(row, lang)["text"] if row else None
            if message:
                self.notice = row
            return (i18n.t("notice_tray_title", lang), message) if message else None
        except (OSError, RuntimeError, ValueError):
            return None

    def _record(self):
        record = health.read(self.path)
        return record if isinstance(record, dict) else {}

    def _save(self, now):
        record = self._record()
        self.starts = [t for t in self.starts if type(t) in (int, float)
                       and 0 <= now["wall"] - t < health.STARTS_WINDOW]
        record.update(session=self.session, pid=os.getpid(), previous_crash=self.previous_crash,
                      status="ok", last_check=now, starts=self.starts, icon_ok=self.icon_ok,
                      code=self.code, seen=sorted(self.seen), blinking=self.blinking, anchor=self.anchor,
                      sign_in=self.sign_in)
        if self.left is None:
            record.pop("left", None)
        else:
            record["left"] = self.left
        if self.port is None:
            record.pop("port", None)
        else:
            record["port"] = self.port
        if self.error is not None:
            record.update(status="import_error", error=self.error)
        else:
            record.pop("error", None)
        if self.hotkey_failed is None:
            record.pop("hotkey_failed", None)
        else:
            record["hotkey_failed"] = self.hotkey_failed
        write_json(self.path, record)

    def set_icon_ok(self, ok):
        if self.icon_ok != ok:
            self.icon_ok = ok
            self._save(health.now())

    def set_hotkey_failed(self, name):
        """name: the hotkey that could not be registered (another program holds it); None: none."""
        if self.hotkey_failed != name:
            self.hotkey_failed = name
            self._save(health.now())

    def request_exit(self, reason="quit"):
        self.exit_asked = reason == "quit"
        self.exit_for_update = reason == "update"
        if self.scheduler:
            with contextlib.suppress(OSError):
                write_json(self.data / running.ASKED, {"session": self.session, "reason": reason})
            self.scheduler.request_stop(system=reason == "session")
            if reason == "quit":   # signing out, shutting down or updating leaves the wizard open, as on macOS
                self._close_setup()

    def _close_setup(self):
        """The wizard runs in a process of its own: ask it to go as well."""
        owner = health.read(self.data / "setup.lock")
        if isinstance(owner, dict) and owner.get("token"):
            with contextlib.suppress(OSError):
                write_json(self.data / "setup-focus.json", dict(token=owner["token"], quit=True))

    def leave(self, why=None):
        """Write down that the tray goes, and why, while its lock still says that it is there: "quit", "update" or
        "session" (the user signs out or the computer shuts down). An end without this record is a crash."""
        if self.left is not None:
            return
        self.left = why or ("quit" if self.exit_asked else "update" if self.exit_for_update else "error")
        self.port = None
        self.icon_ok = False
        if self.left != "error":
            self.starts = []   # they count what the schedule had to start again
        self._save(health.now())
        if self.left == "quit" and not self.scheduler:
            self._close_setup()   # macOS: the menu and the windows both end here (Windows: request_exit)
        with contextlib.suppress(OSError):
            (self.data / running.ASKED).unlink(missing_ok=True)

    def _crash_told(self, now):
        """The unexpected stop before this start has been reported (red, once, on this start): a scan has gone through
        since, or it has been said for health.T_STALE. From then on the icon, its blinking and the first line of the
        session report are about now."""
        try:
            if now["awake"] - self.anchor["awake"] >= health.T_STALE:
                return True
            report = health.read(self.data / health.HEALTH)
            last = report.get("last_end") if isinstance(report, dict) else None
            return (isinstance(last, dict) and last.get("result") in verdict.DONE
                    and verdict.fresh(last.get("at"), now, self.anchor["awake"]))
        except (TypeError, KeyError):
            return False

    def refresh(self, now=None, *, acknowledge=False, lang=None):
        now = now or health.now()
        if self.previous_crash is not None and self._crash_told(now):
            self.previous_crash = None
            self._save(now)   # what the verdict reads (tray.json), before it is judged
        # TODO(B1): tray-owned wake anchors, confirmation and hysteresis.
        result = verdict.one_shot(self.data, now)

        count = result.pending   # what the last scan counted (health.json), while the state cannot tell
        state = health.read(self.data / "state.json")
        if isinstance(state, dict):
            update = state.get("update")
            self.exit_for_update = isinstance(update, dict) and update.get("exit_tray") == self.session
            try:
                self.current = pending_keys(state) | device_keys(state)
            except (ValueError, TypeError, KeyError, AttributeError):
                pass  # Keep the last readable set until the next scan.
            try:   # what waits now (review_count): whatever the user did since the scan shows at once
                count = sum(review_count(state, Store(self.data).items(health.read),
                                         state.get("tray_repos", state.get("repos", {}))))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass
        elif state is None:
            self.current.clear()
        self.seen.intersection_update(self.current)
        if acknowledge:
            self.seen = self.current.copy()

        if running.quitting(self.data, {"session": self.session}):
            request = health.read(self.data / running.ASKED)
            if isinstance(request, dict) and request.get("reason") == "update":
                self.exit_for_update = True
            elif not self.exit_for_update:
                self.exit_asked = True
        if not (self.exit_asked or self.exit_for_update or self.scheduler and self.scheduler.stop.is_set()):
            request = self.data / desktop.SCAN_REQUEST
            asked = health.read(request)
            if isinstance(asked, dict) and asked.get("session") == self.session:
                self.ask_scan()   # noted for the windows first: they see the request or the note, never neither
                with contextlib.suppress(OSError):
                    if health.read(request) == asked:   # one written since then rings again, and is taken then
                        request.unlink()
        if not self.scheduler:
            self._mac_scan()

        self.icon = "red" if result.red else "normal"
        blinking = not result.red and not self.current.issubset(self.seen)
        if not blinking or not self.blinking:
            self.show_icon = True
        self.blinking = blinking
        lang = lang or self._lang()
        # Only the Windows notification area has a length limit; the macOS menu bar shows the whole text.
        self.tooltip = tooltip(verdict.first_line(result, now, lang=lang).removeprefix("[bridge] "),
                               count, lang, TOOLTIP_LIMIT if sys.platform == "win32" else None)
        self._save(now)

    def ask_scan(self):
        """A scan is asked for: "Scan now" in the menu or the windows (desktop.scan_now), or Dot Bridge opened while it
        runs. One starts at once, or as soon as the scan under way has ended and scan.lock is free; the windows say
        "scanning" until the scan answering it has ended."""
        if self.scheduler:
            self.scheduler.ask()
            return
        # macOS: every scan is a process of its own, and the system's schedule starts one each minute as well.
        if self.scan_since is None:
            self.scan_since = health.now()["wall"]
        self.scan_asked = True
        self._mac_scan()

    def _mac_scan(self):
        """macOS: start the scan asked for when no scan holds scan.lock, and know when it has ended (its result is in
        health.json, which rings this tray; or its process has gone; or it has run for longer than a scan can).
        Every refresh writes the note for the windows again: a tray that has stopped leaves them to the last result."""
        now, lock = health.now(), FileLock(self.data / "scan.lock")
        if self.scan_child is not None:
            report = health.read(self.data / health.HEALTH)
            last = report.get("last_end") if isinstance(report, dict) else None
            ours = isinstance(last, dict) and last.get("run") == self.scan_run
            try:
                hung = now["awake"] - self.scan_began >= health.T_HANG
            except TypeError:
                hung = False
            if self.scan_child.poll() is not None or ours or hung:
                self.scan_child = None
                if ours and last.get("result") in verdict.SKIPPED and lock.observed_active():
                    # The system's scan took scan.lock first and still runs: one more right after it (with the lock
                    # free again, that one has run since the request, or something else was busy: not again).
                    self.scan_asked = True
        if self.scan_asked and self.scan_child is None and not lock.observed_active():
            self.scan_asked = False
            self.scan_run = secrets.token_hex(4)
            self.scan_began = now["awake"]
            try:
                self.scan_child = desktop.launch("scan", run_id=self.scan_run)
            except OSError:
                self.scan_child = None   # nothing to wait for: the windows show the last result again
        shown = (self.scan_run if self.scan_child is not None else None, self.scan_asked)
        if shown == (None, False):
            self.scan_since = None
            shown = None
        if shown != self.scan_shown or shown is not None and not 0 <= now["wall"] - self.scan_noted < CHECK_SECONDS / 2:
            if shown is None:
                desktop.scan_answered(self.data, self.session)
            else:
                desktop.note_scan(self.data, self.session, self.scan_since, run=shown[0], again=shown[1],
                                  hold=3 * CHECK_SECONDS)
            self.scan_shown, self.scan_noted = shown, now["wall"]

    def focus_scan(self):
        """macOS, every scheduler.FOCUS seconds: while a group is in focus mode, a scan as soon as none runs, as the Windows
        scheduler starts one then. Nobody asked for it: the windows are not told that it runs."""
        from .scheduler import focus_wanted
        if self.scheduler or self.exit_asked or self.exit_for_update or self.scan_child is not None:
            return
        if self.focus_child is not None and self.focus_child.poll() is None:
            return
        if (not focus_wanted(self.data) or not desktop.setup_complete(self.data)
                or FileLock(self.data / "scan.lock").observed_active()):
            return
        try:
            self.focus_child = desktop.launch("scan")
        except OSError:
            self.focus_child = None

    @property
    def visible_icon(self):
        if self.blinking and not self.show_icon:
            return "blank"
        return self.icon

    def blink(self):
        if self.blinking:
            self.show_icon = not self.show_icon

    def menu(self):
        lang = self._lang()
        # A left click on the icon shows or hides the sidebar. Mac menu bar menus do not repeat that as an item.
        keys = ["scan", "update"] if sys.platform == "darwin" else ["open", "scan", "update"]
        if sys.platform == "win32" and self.icon == "red":
            keys.append("restart")
        return [(key, i18n.t("tray_" + key, lang)) for key in [*keys, "quit"]]

    def act(self, action):
        if action in ("quit", "restart"):
            self.restart = action == "restart"
            # Native menu handlers exit their event loop. Windows in a process of their own close with the tray.
            self.request_exit()
            owner = health.read(self.data / "ui.lock")
            if isinstance(owner, dict) and owner.get("pid") != os.getpid():
                with contextlib.suppress(OSError, TimeoutError):
                    desktop.queue_ui_request(self.data, owner, "quit")
        elif action in ("click", "open", "hotkey", "show", "key"):   # show, key: opened or brought to the front
            blinking = self.blinking
            desktop.open_review(self.data, "menu" if action == "open" else action, blinking=blinking)
            with contextlib.suppress(OSError):  # An unavailable tray record must not swallow the click.
                self.refresh(acknowledge=True)
        elif action == "scan":
            desktop.retry_status(self.data)
            self.ask_scan()
        elif action == "update":
            Thread(target=_check_updates, args=(self.data,), daemon=True).start()
        elif action == "notice" and self.notice is not None:
            # Mail opens its chat. Other notices open their panel in the sidebar.
            row, self.notice = self.notice, None
            app = row.get("kind") == "update" and row.get("key") == ""
            if row.get("kind") == "scan_mail":
                try:
                    desktop.request_chat(self.data, row["key"])
                except Exception as error:
                    with contextlib.suppress(Exception):
                        Store(self.data).log_event("mail_click", error=type(error).__name__)
            else:
                desktop.open_review(self.data, "notice", panel="update" if app else "notices")
            with contextlib.suppress(OSError):   # the click acknowledges the blinking icon
                self.refresh(acknowledge=True)


def _check_updates(data):
    from .. import updates
    from ..state import Store
    try:
        config = locations.read_config(locations.config_path(locations.root_of_data(data)))
        updates.check(Store(data), config, manual=True)
    except (ValueError, OSError, RuntimeError):
        pass   # what it found, or that it could not check, is in the update panel
    # The sidebar stays open, or opens, with the update or the result of the check on top.
    with contextlib.suppress(ValueError, OSError, RuntimeError):
        desktop.open_review(data, "show", panel="update")


def _reform_hooks(data):
    """When Dot Bridge starts (the resident, Windows and macOS alike): what this installation wrote into the working
    folders and the global AI files as it should be now (hooks.startup: no hook added, but for a reminder gone since
    the last version; the AI instructions as the settings say): a hook written for another shell than the one Claude
    Code would run it in now (Git Bash installed or removed since), or before the portable folder moved, is written
    again in the current form. Under the scan lock (linking, changing and unlinking hold it too), with the
    configuration read under it as Dot Bridge reads it (locations.read_config). A scan holding it past a minute leaves
    it to the next start (installing, upgrading and switching the backend do it too; a window does not: this thread is
    the one place a start does it). No configuration yet (a first start): nothing to do, no lock taken."""
    from .. import hooks
    from ..state import LockBusy
    root = locations.root_of_data(data)
    try:
        if not locations.config_path(root).exists():
            return
        with FileLock(data / "scan.lock", wait=60):
            hooks.startup(root, locations.read_config(locations.config_path(root)), data)
    except (LockBusy, OSError, RuntimeError, ValueError, AttributeError):
        pass


def open_dotbridge(data):
    desktop.open_review(data, "open")


def configure_startup(data, operation):
    """Whether Dot Bridge starts at sign-in. Whether it runs now stays as it is."""
    root = locations.root_of_data(data)
    if operation not in ("enable", "disable"):
        raise ValueError("未知的托盘操作")
    if sys.platform == "win32":
        if locations.bundled(root):
            from .. import startup, backends
            enabled = operation == "enable"
            existed = startup.change(root, enabled)
            try:
                backends.update_setting(data, "tray_enabled", enabled)
            except Exception:
                startup.change(root, existed)
                raise
            return
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        cmd = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
               str(root / "swall/tray/startup_windows.ps1"), "-Operation", operation, "-Root", str(root)]
    elif sys.platform == "darwin":
        cmd = ["/bin/bash", str(root / "install_mac.sh"), "--tray-control", operation]
    else:
        raise RuntimeError("Dot Bridge tray requires Windows or macOS")
    try:
        subprocess.run(cmd, cwd=root, check=True, stderr=subprocess.PIPE,
                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.CalledProcessError as error:
        if not error.stderr:
            raise
        try:
            detail = error.stderr.decode("utf-8")
        except UnicodeDecodeError:
            detail = error.stderr.decode("oem" if os.name == "nt" else "utf-8", errors="replace")
        raise RuntimeError(detail.strip() or str(error)) from error


def _platform():
    if sys.platform == "win32":
        from . import win
        return win
    if sys.platform == "darwin":
        from . import mac
        return mac
    raise ImportError("Dot Bridge tray requires Windows or macOS")


def run(data):
    data = Path(data)
    lock = running.wait_until_gone(data, lambda: health.hold(data / health.TRAY_LOCK))
    if lock is None:   # it runs already
        focus = os.environ.get(desktop.SCAN_FOCUS)
        if focus is not None or os.environ.get(desktop.TRAY_OPEN) == "1":
            if focus is None:   # opened again: it scans at once, as it does when it starts
                desktop.scan_on_open(data)
            desktop.show_running(data, None if focus is None else json.loads(focus))
        return 0
    with contextlib.ExitStack() as lifetime:
        lifetime.enter_context(lock)
        bell = lifetime.enter_context(contextlib.closing(Doorbell()))
        tray = Tray(data, bell.address[1])
        with contextlib.suppress(OSError):
            (data / running.ASKED).unlink(missing_ok=True)
        lifetime.callback(tray.leave)
        try:
            platform = _platform()
        except Exception as error:
            tray.error = str(error)[:200]
        else:
            # On its own, not holding up the icon and the windows: Windows' win.run and macOS' mac.run both come here.
            Thread(target=_reform_hooks, args=(data,), name="Dot Bridge hooks", daemon=True).start()
            platform.run(tray, bell)
    if tray.restart:
        desktop.launch("tray-open")
    return int(tray.error is not None)
