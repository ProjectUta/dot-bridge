"""GitHub device login. Keep only typed status fields and the short-lived device code."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import webbrowser
from threading import Event, Lock, Thread, Timer

from . import credstore, locations, portable
from .state import _mutex
from .runtime import Cancelled, SetupError

DEVICE_URL = "https://github.com/login/device"
CODE_TIMEOUT = 60
AUTH_TIMEOUT = 90
STOP_TIMEOUT = 5
CLOSE_TIMEOUT = .25
STATUS = ["auth", "status", "--active", "--hostname", "github.com", "--json", "hosts"]
INVALID_TOKEN = re.compile(r"invalid token|token.*(?:invalid|expired)|expired token|bad credentials|http 401", re.I)
TOKEN = re.compile(r"(?i)(?:gh[pousr]_|github_pat_)[\w-]+|(?:bearer|oauth_token|token)\s*[:= ]\s*\S+")
# gh before 2.106: "First copy your one-time code: ABCD-1234"; later: "One-time code (ABCD-1234) copied to clipboard".
CODE = re.compile(r"(?i)\bone[- ]time code(?::\s*|\s*\(\s*)([A-Z0-9]{4}-[A-Z0-9]{4})\b")


def hosts_file():
    if locations.bundled(portable.ROOT):
        return locations.gh_dir(portable.ROOT) / "hosts.yml"
    # toolrun pins GH_CONFIG_DIR to this location before isolating Git's HOME.
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / "gh/hosts.yml"
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "GitHub CLI/hosts.yml"
    return Path.home() / ".config/gh/hosts.yml"


def plaintext(login=None):
    # Inspect only the active github.com user and the legacy host-level field.
    host = users = False
    user = None
    with_user = login.casefold() if login else None
    try:
        with hosts_file().open("rb") as hosts:
            for raw in hosts:
                line = raw.decode("utf-8")
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                indent = len(line) - len(line.lstrip())
                key, _, value = line.strip().partition(":")
                key = key.strip(" '\"").casefold()
                if not indent:
                    host = key == "github.com"
                    users = False
                    user = None
                elif host:
                    if users and indent <= users:
                        users, user = False, None
                    if key == "users":
                        users = indent
                    elif key == "oauth_token" and value.strip() and (
                            not users or not with_user or user == with_user):
                        return True
                    elif users and not value.strip():
                        user = key
        return False
    except FileNotFoundError:
        return False
    except (OSError, UnicodeError):
        return None


def _login_name(row):
    login = row.get("login")
    if isinstance(login, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", login) and not TOKEN.search(login):
        return login


def _active(raw):
    try:
        document = json.loads(raw)
    except (ValueError, TypeError):
        return None
    hosts = document.get("hosts") if isinstance(document, dict) else None
    rows = hosts.get("github.com") if isinstance(hosts, dict) else None
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict) or row.get("active") is not True or row.get("state") != "success":
            continue
        login = _login_name(row)
        if login:
            return login, row.get("tokenSource")
    return None


def parse_status(raw):
    account = _active(raw)
    return account[0] if account else None


def _portable(tools):
    return isinstance(tools.root, Path) and locations.bundled(tools.root)


def status(tools, *, timeout=20):
    private = _portable(tools)
    if private:
        signed_out = dict(logged_in=False, login=None, plaintext=False, offline=False)
        try:
            if not credstore._access("github", "load", root=tools.root):
                return signed_out
        except ValueError:
            return dict(signed_out, invalid=True, error="无法解密 GitHub 凭据，请重新登录")
    login = source = None
    invalid = None
    offline = True
    try:
        result = tools.run("gh", STATUS, timeout=timeout, cwd=tools.root)
        account = _active(result.stdout)
        if result.returncode == 0 and account:
            login, source = account
            offline = False
        else:
            # gh reports account failures in JSON even with exit code zero.
            # Unknown/transport failures must never look like a clean logout.
            signed_out = b"not logged" in result.stderr.lower()
            if result.stdout:
                hosts = json.loads(result.stdout).get("hosts")
                if isinstance(hosts, dict):
                    rows = hosts.get("github.com", [])
                    invalid = next((r for r in rows if isinstance(r, dict)
                                    and INVALID_TOKEN.search(str(r.get("error", "")))), None)
                    signed_out = not rows or invalid is not None
            offline = not signed_out
    except (OSError, SetupError, subprocess.SubprocessError, ValueError, AttributeError, TypeError):
        pass
    row = dict(logged_in=bool(login), login=login, plaintext=False, offline=offline)
    if invalid is not None:
        row.update(invalid=True, login=_login_name(invalid))
    if private:
        if offline:
            row["error"] = "无法验证 GitHub 登录，请检查网络后重新检测"
        return row
    insecure = plaintext(login)
    if isinstance(source, str) and source.lower().endswith("hosts.yml"):
        insecure = True
    elif login and source != "keyring" and not insecure:
        insecure = None
    row["plaintext"] = insecure
    if insecure:
        row["error"] = "gh 已将令牌明文写入 hosts.yml，请修复系统凭据库后重新登录"
    elif insecure is None:
        row["error"] = "无法确认 gh 凭据存储方式，请检查 hosts.yml 权限"
    elif offline:
        row["error"] = "无法验证 GitHub 登录，请检查网络后重新检测"
    return row


def device_code(line):
    # Never send even sanitized free text to the client or logs.
    text = TOKEN.sub("[redacted]", line.decode("utf-8", "replace"))
    match = CODE.search(text)
    return match[1].upper() if match else None


class SignIn:
    """One login and the request to give it up, which may come from any thread before, while or after gh runs."""

    def __init__(self, cancelled=None):
        self.cancelled = cancelled or Event()
        self.reauthenticate = False
        self.closing = False
        self._lock = Lock()
        self._child = None
        self._over = Event()
        self._over.set()

    def __enter__(self):
        with self._lock:
            if self.cancelled.is_set():
                raise Cancelled
            self._over.clear()
        return self

    def __exit__(self, *exc):
        with self._lock:
            self._child = None
        self._over.set()

    def follow(self, child):
        with self._lock:
            self._child = child
            if self.cancelled.is_set():
                child.kill()

    def cancel(self, closing=False):
        """Stops gh at once, then waits for the login's thread: no gh of this login is left, none will start, and
        its folder is gone. With closing, the caller is a window about to go, which must not stand still: it waits
        a moment only, and as nobody is left to see how the login ended, the account is not looked up again."""
        with self._lock:
            self.closing = self.closing or closing
            self.cancelled.set()
            if self._child:
                self._child.kill()
        self._over.wait(CLOSE_TIMEOUT if closing else STOP_TIMEOUT)


def _open_device_page(browse, cancelled):
    """Run in a thread of its own: a browser that is not running yet can take many seconds to start, and neither
    cancelling the login nor closing the window waits for it."""
    if cancelled.is_set():
        return
    try:
        browse(DEVICE_URL)
    except (OSError, webbrowser.Error):
        pass  # The device panel retains the manual URL.


def cleanup_login(root):
    """Recover if the app was terminated after gh wrote its login result."""
    folder = locations.gh_dir(root)
    hosts = folder / "hosts.yml"
    if hosts.is_file() and hosts.resolve() == hosts:
        try:
            with _mutex(folder / ".login.guard", wait=0.01):
                hosts.unlink(missing_ok=True)
        except TimeoutError:
            pass  # Active login in another process.


@contextmanager
def _private_hosts(tools):
    folder = locations.gh_dir(tools.root)
    hosts = folder / "hosts.yml"
    guard = folder / ".login.guard"
    if folder.resolve() != folder or hosts.resolve() != hosts or guard.resolve() != guard:
        raise SetupError("私有 gh 配置不允许链接")
    with _mutex(guard, wait=0):
        # Discard stale output from an interrupted login. Never import a
        # shared hosts file or reuse its token after a failed login.
        hosts.unlink(missing_ok=True)
        try:
            yield hosts
        finally:
            hosts.unlink(missing_ok=True)


@contextmanager
def _capture_login(tools, sign_in):
    if not _portable(tools):
        yield
        return
    with _private_hosts(tools) as hosts:
        completed = Event()
        yield completed
        if completed.is_set() and not sign_in.cancelled.is_set():
            output = hosts.read_bytes() if hosts.is_file() and hosts.resolve() == hosts else b""
            tokens = set(re.findall(rb"(?m)^ +oauth_token: *([A-Za-z0-9_-]+) *\r?$", output))
            if len(tokens) != 1:
                raise SetupError("GitHub 登录未完成，请检查网络或重新登录")
            credstore._access("github", "save", tokens.pop(), root=tools.root)


def can_logout(tools):
    return sys.platform == "win32" and _portable(tools)


def logout(tools):
    """Drop only this install's sealed token. gh auth logout could touch a shared keyring."""
    if not can_logout(tools):
        raise ValueError
    with _private_hosts(tools):
        credstore._local_access("github", "delete", root=tools.root)


def login(tools, report, sign_in=None):
    sign_in = sign_in or SignIn()
    prior = status(tools)
    if (prior["logged_in"] and not sign_in.reauthenticate) or prior["plaintext"] is not False or prior["offline"]:
        return prior
    data = locations.data_dir(tools.root)
    data.mkdir(exist_ok=True)
    with sign_in, _capture_login(tools, sign_in) as completed, tempfile.TemporaryDirectory(dir=data) as cwd, tools.login(cwd) as child:
        sign_in.follow(child)
        expired = Event()

        def expire():
            if child.poll() is None:
                expired.set()
                child.kill()

        timer = Timer(CODE_TIMEOUT, expire)
        timer.start()
        try:
            opened = False
            while line := child.stdout.readline(4096):
                code = device_code(line)
                if code and not opened:
                    # Retire the first deadline before publishing a code or starting the next one.
                    timer.cancel()
                    timer.join()
                    if expired.is_set():
                        break
                    opened = True
                    timer = Timer(AUTH_TIMEOUT, expire)
                    timer.start()
                    report(phase="device", code=code, url=DEVICE_URL)
                    if sign_in.cancelled.is_set():
                        break
                    Thread(target=_open_device_page, args=(webbrowser.open, sign_in.cancelled),
                           name="dotbridge-browser", daemon=True).start()
            success = child.wait() == 0
            if success and completed is not None:
                completed.set()
        finally:
            timer.cancel()
            timer.join()
            if child.poll() is None:
                child.kill()
    report(phase="recheck", code=None, url=None)
    if sign_in.closing:
        raise Cancelled   # The gh that looks the account up would outlive the window.
    if expired.is_set() and not sign_in.cancelled.is_set():
        if opened:
            raise SetupError("等待 GitHub 授权超时。请重新登录，在浏览器中输入新验证码并完成授权。")
        raise SetupError("获取 GitHub 验证码超时。请检查网络和代理设置后重新登录。")
    # A failed retry leaves the previous account intact. Its presence cannot prove success.
    if prior["logged_in"] and (not success or sign_in.cancelled.is_set()):
        if sign_in.cancelled.is_set():
            raise Cancelled
        raise SetupError("GitHub 登录未完成，请检查网络或重新登录")
    # Whether gh finished just before it was stopped is for gh to say, not for the request to cancel.
    final = status(tools)
    if not final["logged_in"] and "error" not in final:
        if sign_in.cancelled.is_set():
            raise Cancelled
        raise SetupError("GitHub 登录未完成，请检查网络或重新登录")
    return final


def import_windows_login(root):
    """Read the old active account with the bundled CLI. Never change the shared login."""
    from .toolrun import Tools
    tools = Tools(root=root)
    if credstore._access("github", "load", root=root):
        return
    with _capture_login(tools, SignIn()) as completed:
        if credstore._access("github", "load", root=root):
            return
        token = tools.import_windows_login()
        completed.set()
    if credstore._access("github", "load", root=root) != token:
        raise ValueError("github")
