"""Backend shared by the setup wizard and the installed client."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Event, Lock, Thread
import uuid

from install_snapshot import install_command

from . import apibackends, backends, ghauth, identity, runtime, toolrun
from .state import FileLock, _mutex


def cli_status(config, name):
    option = backends.option(config, name)
    row = dict(id=name, label=option["label"], installed=option["available"], version=None,
               logged_in=None, install_command=install_command(name), login_command=name)
    if not row["installed"]:
        return row
    env = {k: os.environ[k] for k in backends.COMMON_ENV | backends.AUTH_ENV[name] if k in os.environ}

    def probe(*args):
        return subprocess.run([*prefix, *args], cwd=toolrun.ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3,
                              creationflags=toolrun.NO_WINDOW)

    try:
        prefix = backends.command_prefix(config, name)
        result = probe("--version")
        match = re.search(rb"\b\d+\.\d+\.\d+\b", result.stdout)
        if not result.returncode and match:
            row["version"] = match[0].decode("ascii")
        if name == "claude":
            auth = json.loads(probe("auth", "status", "--json").stdout)
            if isinstance(auth, dict) and isinstance(auth.get("loggedIn"), bool):
                row["logged_in"] = auth["loggedIn"]
        elif name == "codex":
            status = probe("login", "status")
            if status.returncode in (0, 1):
                row["logged_in"] = status.returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return row


def open_cli(name, action, confirmed):
    if confirmed is not True or name not in ("claude", "codex", "agy") or action not in ("install", "login"):
        return dict(ok=False, error="请确认有效的终端命令")
    command = install_command(name) if action == "install" else name
    try:
        if os.name == "nt":
            shell = Path(toolrun.system_dirs()[0]) / "WindowsPowerShell/v1.0/powershell.exe"
            subprocess.Popen([str(shell), "-NoExit", "-Command", command], cwd=Path.home(),
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        elif sys.platform == "darwin":
            script = 'on run argv\ntell application "Terminal"\nactivate\ndo script (item 1 of argv)\nend tell\nend run'
            subprocess.run(["/usr/bin/osascript", "-e", script, command], timeout=10, check=True,
                           stdin=subprocess.DEVNULL, capture_output=True)
        else:
            return dict(ok=False, error="暂不支持此平台")
    except (OSError, subprocess.SubprocessError):
        return dict(ok=False, error="无法打开终端，请检查权限")
    return dict(ok=True)


def _required_status(root, config, *, initialize):
    python = runtime.python_status(root)
    git = runtime.detect(root, config, "git")
    gh = runtime.detect(root, config, "gh")
    tools = toolrun.Tools(config, root=root)
    login = (ghauth.status(tools) if gh["available"]
             else dict(logged_in=False, login=None, plaintext=None))
    account = login["login"] if login["logged_in"] and login["plaintext"] is False else None
    author = identity.MISSING.copy()
    if git["available"]:
        author = identity.ensure(tools, account) if initialize else identity.existing(tools)
    ready = (author["source"] != "missing" and python["available"] and git["available"] and gh["available"]
             and login["logged_in"] and login["plaintext"] is False)
    return dict(ok=True, ready=ready, python=python, git=git, gh=gh, github=login, identity=author)


def required_ready(root, config=None):
    """Read-only probes for reports, upgrades and the final completion check."""
    if not (root / "data/gitconfig").is_file():
        return False
    if config is None:
        config = toolrun.configuration(root)
    return _required_status(root, config, initialize=False)["ready"]


def summary(root, config):
    return dict(_required_status(root, config, initialize=True),
                cli=[cli_status(config, name) for name in backends.LABELS],
                api=[apibackends.status(config, name) for name in apibackends.LABELS])


class Job:
    """A single in-memory job per client. Never persist device codes or child output."""
    def __init__(self, kind):
        self.kind = kind
        self.cancel = Event()
        self.lock = Lock()
        self.state = dict(ok=True, job=uuid.uuid4().hex, done=False, phase="starting")

    def report(self, **values):
        with self.lock:
            self.state.update(values)

    def poll(self):
        with self.lock:
            return self.state.copy()

    def start(self, worker):
        def run():
            try:
                result = worker(self)
                self.report(done=True, phase="done", **result)
            except runtime.Cancelled:
                self.report(done=True, ok=False, phase="cancelled")
            except Exception as exc:
                error = str(exc) if isinstance(exc, runtime.SetupError) else "操作失败，请检查网络、磁盘或权限"
                self.report(done=True, ok=False, phase="failed", error=error, code=None, url=None)

        initial = self.poll()
        Thread(target=run, daemon=self.kind == "login").start()
        return initial


class SetupApi:
    _setup_job = None
    _setup_lock = Lock()

    def client_setup_status(self):
        return summary(self._group_config_path().parent.resolve(), self._config)

    def _start_setup(self, kind, worker):
        with self._setup_lock:
            if self._setup_job and not self._setup_job.poll()["done"]:
                return dict(ok=False, error="已有引导操作正在进行")
            self._setup_job = Job(kind)
            return self._setup_job.start(worker)

    def _poll_setup(self, kind, job, cancel=False):
        task = self._setup_job
        if not task or task.kind != kind or task.state["job"] != job:
            return dict(ok=False, error="无效的引导任务")
        if cancel is True:
            task.cancel.set()
        return task.poll()

    def client_setup_install(self, tool, confirmed=False):
        if tool not in ("git", "gh") or confirmed is not True:
            return dict(ok=False, error="请确认安装 Git 或 gh")

        @contextmanager
        def guard():
            with self._write_lock, FileLock(self._store.data / "scan.lock"), _mutex(self._store.guard):
                yield

        def worker(job):
            root = self._group_config_path().parent.resolve()
            config = runtime.install(root, tool, report=job.report, cancelled=job.cancel.is_set, guard=guard)
            self._config[tool + "_path"] = config[tool + "_path"]
            self._config["runtime_versions"] = config["runtime_versions"]
            return dict(tool=tool)

        return self._start_setup("install", worker)

    def client_setup_install_poll(self, job, cancel=False):
        return self._poll_setup("install", job, cancel)

    def client_setup_gh_login(self, confirmed=False):
        if confirmed is not True:
            return dict(ok=False, error="请确认使用共享的 GitHub 登录")

        def worker(job):
            tools = toolrun.Tools(self._config, root=self._group_config_path().parent)
            login = ghauth.login(tools, job.report)
            if login.get("error"):
                return dict(github=login, ok=False, error=login["error"])
            author = identity.ensure(tools, login["login"])
            return dict(github=login, identity=author, ok=True)

        return self._start_setup("login", worker)

    def client_setup_gh_poll(self, job):
        return self._poll_setup("login", job)

    def client_setup_open_cli(self, backend, action, confirmed=False):
        return open_cli(backend, action, confirmed)
