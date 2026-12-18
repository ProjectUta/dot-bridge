"""Tray state and commands. Only the owning UI thread calls Tray methods."""
import contextlib
import os
from pathlib import Path
import socket
import subprocess
import sys
from threading import Event, Thread
import time
import uuid

from .. import desktop, health, i18n, verdict
from ..state import device_keys, pending_keys, write_json

ASSETS = Path(__file__).resolve().parents[1] / "web" / "tray"
CHECK_SECONDS = 60
BLINK_SECONDS = 0.5
DEFAULT_HOTKEY = "Alt+Z"
_MOD_ORDER = ("Ctrl", "Alt", "Shift")
_MOD_ALIASES = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift"}
TOOLTIP_LIMIT = 127   # NOTIFYICONDATAW.szTip holds 128 UTF-16 units with the terminating NUL


def _units(text):
    return len(text.encode("utf-16-le")) // 2


def tooltip(line, pending, lang, limit=TOOLTIP_LIMIT):
    """The status line with the pending count, within limit UTF-16 units (None: no limit).

    The count follows the line when both fit (the Chinese tooltip is unchanged); otherwise it goes first
    and the line is cut with an ellipsis, so the count is never the part that is lost."""
    text = line + i18n.t("notice_tray_pending_suffix", lang, n=pending) if pending else line
    if limit is None or _units(text) <= limit:
        return text
    if not pending:
        return _clip(line, limit)
    return _clip(i18n.t("notice_tray_pending_prefix", lang, n=pending) + line, limit)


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
        self.exit_for_update = False
        self.code = health.install_code(self.data.parent)
        self.icon_ok = False
        self.error = None
        self.icon = "normal"
        self.tooltip = ""
        self.blinking = False
        self.show_icon = True
        record = self._record()
        seen = record.get("seen")
        self.seen = {k for k in seen if isinstance(k, str)} if isinstance(seen, list) else set()
        self.current = self.seen.copy()  # Preserve acknowledgements across an unreadable first snapshot.
        starts = record.get("starts")
        self.starts = list(starts) if isinstance(starts, list) else []
        now = health.now()
        self.starts.append(now["wall"])
        self.refresh(now)

    def _lang(self):
        """The saved language; before one is saved (first run), the system language like the first window.

        An unreadable settings.json gives Chinese, as in the review window."""
        settings = health.read(self.data / "settings.json")
        if settings is None or isinstance(settings, dict) and "language" not in settings:
            return i18n.system_language()
        return i18n.language(settings)

    def group_notice(self, lang=None):
        from ..notices import pop_notice, render
        from ..state import Store
        try:
            lang = lang or self._lang()
            row = pop_notice(Store(self.data), full=True)
            message = render(row, lang)["text"] if row else None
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
        record.update(session=self.session, status="ok", last_check=now, starts=self.starts, icon_ok=self.icon_ok,
                      code=self.code, seen=sorted(self.seen), blinking=self.blinking)
        if self.port is None:
            record.pop("port", None)
        else:
            record["port"] = self.port
        if self.error is not None:
            record.update(status="import_error", error=self.error)
        else:
            record.pop("error", None)
        write_json(self.path, record)

    def set_icon_ok(self, ok):
        if self.icon_ok != ok:
            self.icon_ok = ok
            self._save(health.now())

    def refresh(self, now=None, *, acknowledge=False, lang=None):
        now = now or health.now()
        # TODO(B1): tray-owned wake anchors, confirmation and hysteresis.
        result = verdict.one_shot(self.data, now)

        state = health.read(self.data / "state.json")
        if isinstance(state, dict):
            update = state.get("update")
            self.exit_for_update = isinstance(update, dict) and update.get("exit_tray") == self.session
            try:
                self.current = pending_keys(state) | device_keys(state)
            except (ValueError, TypeError, KeyError, AttributeError):
                pass  # Keep the last readable set until the next scan.
        elif state is None:
            self.current.clear()
        self.seen.intersection_update(self.current)
        if acknowledge:
            self.seen = self.current.copy()

        self.icon = "red" if result.red else "normal"
        blinking = not result.red and not self.current.issubset(self.seen)
        if not blinking or not self.blinking:
            self.show_icon = True
        self.blinking = blinking
        lang = lang or self._lang()
        # Only the Windows notification area has a length limit; the macOS menu bar shows the whole text.
        self.tooltip = tooltip(verdict.first_line(result, now, lang=lang).removeprefix("[bridge] "),
                               result.pending, lang, TOOLTIP_LIMIT if sys.platform == "win32" else None)
        self._save(now)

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
        return [(key, i18n.t("tray_" + key, lang)) for key in ("open", "scan", "update", "quit")]

    def act(self, action):
        if action == "quit":
            return  # Native menu handlers exit their event loop for this session.
        elif action in ("click", "open", "hotkey"):
            blinking = self.blinking
            desktop.open_review(self.data, "menu" if action == "open" else action, blinking=blinking)
            with contextlib.suppress(OSError):  # An unavailable tray record must not swallow the click.
                self.refresh(acknowledge=True)
        elif action == "scan":
            desktop.launch("scan")
        elif action == "update":
            Thread(target=_check_updates, args=(self.data,), daemon=True).start()


def _check_updates(data):
    import json
    from .. import updates
    from ..state import Store
    try:
        config = json.loads((data.parent / "config.json").read_text("utf-8-sig"))
        updates.check(Store(data), config, manual=True)
        desktop.open_review(data, "menu")
    except (ValueError, OSError, RuntimeError):
        pass


def open_dotbridge(data):
    desktop.open_review(data, "open")


def configure_startup(data, operation, *, leaving=False, keep_process=False):
    root = data.parent
    if operation not in ("enable", "disable"):
        raise ValueError("未知的托盘操作")
    # A tray launched manually from an unpacked or file-only copy has no
    # registered job to unload. Closing it still records the user's choice.
    record = data / "dotbridge-desktop.json" if sys.platform == "win32" else root / ".safety-wall-install"
    if sys.platform == "win32" and not record.exists():
        record = data / "sage-desktop.json"
    if leaving and not record.exists():
        from ..backends import update_setting
        update_setting(data, "tray_enabled", False)
        return
    if sys.platform == "win32":
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        cmd = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
               str(root / "swall/tray/startup_windows.ps1"), "-Operation", operation, "-Root", str(root)]
    elif sys.platform == "darwin":
        cmd = ["/bin/bash", str(root / "install_mac.sh"), "--tray-control", operation]
    else:
        raise RuntimeError("Dot Bridge tray requires Windows or macOS")
    if leaving and sys.platform == "darwin":
        # The LaunchAgent must exit successfully before bootout reaps its
        # process group. Wait until the helper has committed the preference and
        # removed the login plist. It will unload the job after our normal exit.
        child = subprocess.Popen([*cmd, str(os.getpid())], cwd=root, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        with child.stdout:
            for line in child.stdout:
                if line.strip() == b"DOTBRIDGE_DISABLED":
                    return
        raise RuntimeError(f"关闭托盘失败（退出码 {child.wait()}）")
    if leaving or keep_process:
        cmd.append("-MenuQuit")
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
    lock = health.hold(Path(data) / health.TRAY_LOCK)
    if lock is None:
        if os.environ.get(desktop.TRAY_OPEN) == "1":
            desktop.open_review(Path(data), "click")
        return 0
    with contextlib.ExitStack() as lifetime:
        lifetime.enter_context(lock)
        bell = lifetime.enter_context(contextlib.closing(Doorbell()))
        tray = Tray(data, bell.address[1])
        def retire():
            tray.port = None
            tray.icon_ok = False
            tray._save(health.now())
        lifetime.callback(retire)
        tray.release_icon = lifetime.close
        try:
            platform = _platform()
        except Exception as error:
            tray.error = str(error)[:200]
        else:
            platform.run(tray, bell)
    return int(tray.error is not None)
