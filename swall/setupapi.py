"""Backend shared by the setup wizard and the installed client."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import shlex
import shutil
import sys
import time
from threading import Event, Lock, Thread
import uuid
import webbrowser

from install_snapshot import install_command

from . import apibackends, backends, ghauth, identity, i18n, leaving, locations, runtime, toolrun
from . import tools as ai_tools
from .state import FileLock, _mutex


SETUP_STEPS = ("prefs", "tools", "github", "ai", "finish")
HEALTH_TTL = 30
DESKTOP_DOWNLOADS = {"claude": "https://claude.com/download",
                     "codex": "https://chatgpt.com/codex/download/",
                     "agy": "https://antigravity.google/download/"}
GUIDES = {"codex": "https://developers.openai.com/codex/cli/",
          "claude": "https://code.claude.com/docs/en/setup",
          "agy": "https://antigravity.google/cli"}


def prerequisites(name):
    tools = ("node", "npm") if name == "codex" else (() if os.name == "nt" else ("curl", "bash"))
    return [tool for tool in tools if not shutil.which(tool)]


def login_command(prefix):
    if not all(part.isprintable() for part in prefix) or (
            os.name == "nt" and any(re.search("[‘’‚‛]", part) for part in prefix)):
        raise ValueError("无效的命令路径")
    if os.name == "nt":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in prefix)
    return shlex.join(prefix)


def cli_status(config, name):
    """A command line as the setup pages show it: what swall.tools finds and asks it (version, sign-in), and the
    commands that install it or sign in."""
    row = dict(id=name, label=backends.LABELS[name], installed=ai_tools.cli(config, name).installed, version=None,
               logged_in=None, install_command=install_command(name), login_command=None,
               guide=GUIDES[name], missing=prerequisites(name), ready=False)
    if not row["installed"]:
        return row
    try:
        prefix = backends.command_prefix(config, name)
        row["login_command"] = login_command(prefix)
    except (OSError, ValueError):
        return row
    row["version"], row["logged_in"] = ai_tools.probe(name, prefix)
    row["ready"] = backends.cli_usable(row)[0]   # what can be chosen (backends.selectable)
    return row


def backend_ready(config, name):
    return name != "none" and backends.selectable(config, name)[0]


def choice_ready(config, data):
    name, error = backends.selection(config, data)
    return not error and (backends.confirmed_skip(data) if name == "none" else backend_ready(config, name))


def open_cli(name, action, confirmed, config, expected):
    if confirmed is not True or name not in ai_tools.IDS or action not in ("install", "login"):
        return dict(ok=False, error="请确认有效的终端命令")
    try:
        if action == "install":
            if prerequisites(name):
                return dict(ok=False, error="缺少安装依赖")
            command = install_command(name)
        else:
            command = login_command(backends.command_prefix(config, name))
        if expected != command:
            return dict(ok=False, error="命令已变化，请重新检测")
        if os.name == "nt":
            shell = Path(toolrun.system_dirs()[0]) / "WindowsPowerShell/v1.0/powershell.exe"
            subprocess.Popen([str(shell), "-NoProfile", "-NoExit", "-Command", command], cwd=Path.home(),
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        elif sys.platform == "darwin":
            script = 'on run argv\ntell application "Terminal"\nactivate\ndo script (item 1 of argv)\nend tell\nend run'
            subprocess.run(["/usr/bin/osascript", "-e", script, command], timeout=10, check=True,
                           stdin=subprocess.DEVNULL, capture_output=True)
        else:
            return dict(ok=False, error="暂不支持此平台")
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(ok=False, error="无法打开终端，请检查权限")
    return dict(ok=True)


def _required_status(root, config, *, initialize):
    python = runtime.python_status(root)
    git = runtime.detect(root, config, "git")
    gh = runtime.detect(root, config, "gh")
    tools = toolrun.Tools(config, root=root)
    login = (ghauth.status(tools) if gh["available"] and git["available"]
             else dict(logged_in=False, login=None, plaintext=None))
    if login.get("plaintext") is True:
        args = ["auth", "logout", "--hostname", "github.com"]
        if login.get("login"):
            args.extend(["--user", login["login"]])
        try:
            login["logout"] = login_command([tools.path("gh"), *args])
        except (OSError, ValueError):
            pass  # Keep setup blocked if the executable changed during detection.
    account = login["login"] if login["logged_in"] and login["plaintext"] is False else None
    author = identity.MISSING.copy()
    if git["available"]:
        author = identity.ensure(tools, account) if initialize else identity.existing(tools)
    ready = (author["source"] != "missing" and python["available"] and git["available"] and gh["available"]
             and login["logged_in"] and login["plaintext"] is False)
    return dict(ok=True, code="ok", portable=locations.bundled(root), ready=ready, python=python, git=git, gh=gh, github=login, identity=author)


def required_ready(root, config=None):
    """Read-only probes for upgrades and the final completion check."""
    if not locations.gitconfig(root).is_file():
        return False
    if config is None:
        config = toolrun.configuration(root)
    return _required_status(root, config, initialize=False)["ready"]


def unfinished(root, config=None):
    """Whether something the setup gives is known to be missing, for the reports: read-only probes. A program that did
    not answer in time (a computer at its limit) and a sign-in that could not be asked about (no network) are not."""
    if not locations.gitconfig(root).is_file():
        return True
    if config is None:
        config = toolrun.configuration(root)
    found = _required_status(root, config, initialize=False)
    git, gh, login, author = (found[k] for k in ("git", "gh", "github", "identity"))
    return bool(any(not found[k]["available"] and not found[k].get("late") for k in ("python", "git", "gh"))
                or git["available"] and author["source"] == "missing" and not author.get("late")
                or git["available"] and gh["available"] and (login["plaintext"] is not False
                                                             or not login["logged_in"] and not login.get("offline")))


def summary(root, config):
    return dict(_required_status(root, config, initialize=True),
                cli=[dict(cli_status(config, name), desktop_installed=ai_tools.app_installed(name))
                     for name in backends.LABELS],
                catalog=apibackends.CATALOG,
                api=[apibackends.status(config, name) for name in apibackends.entries(config)])


class Job:
    """A single in-memory job per client. Never persist device codes or child output."""
    def __init__(self, kind):
        self.kind = kind
        self.cancel = Event()
        self.sign_in = ghauth.SignIn(self.cancel)
        self.lock = Lock()
        self.state = dict(ok=True, job=uuid.uuid4().hex, done=False, phase="starting")

    def report(self, **values):
        with self.lock:
            if self.cancel.is_set() and values.get("code"):
                values.update(code=None, url=None)   # a device code read while the sign-in was being cancelled
            self.state.update(values)

    def poll(self):
        with self.lock:
            return self.state.copy()

    def stop_sign_in(self, closing=False):
        """Once this returns, the sign-in's gh is gone. How it ended still comes through poll(). closing: see
        SignIn.cancel."""
        self.cancel.set()
        self.report(code=None, url=None)
        self.sign_in.cancel(closing)

    def start(self, worker, ended=lambda: None):
        def run():
            try:
                result = worker(self)
                self.report(done=True, phase="done", **result)
            except runtime.Cancelled:
                self.report(done=True, ok=False, phase="cancelled")
            except Exception as exc:
                error = str(exc) if isinstance(exc, runtime.SetupError) else "操作失败，请检查网络、磁盘或权限"
                self.report(done=True, ok=False, phase="failed", error=error, code=None, url=None)
            finally:
                ended()

        initial = self.poll()
        Thread(target=run, daemon=self.kind == "login").start()
        return initial


class SetupApi:
    _setup_job = None
    _setup_lock = Lock()
    _leaving = leaving.Leaving()   # each window process has its own (webui.Api)
    _health_cache = None

    def _cache_health(self, tools, login, cli):
        problems = [("tools", name + "_missing") for name in ("git", "gh") if not tools[name]["available"]]
        if not problems and login.get("logged_in") is False and not login.get("offline"):
            problems.append(("github", "gh_login"))
        if cli:
            if not cli["installed"]:
                problems.append(("ai", "cli_missing"))
            elif cli.get("logged_in") is False:
                problems.append(("ai", "cli_login"))
        self._health_cache = (time.monotonic() + HEALTH_TTL, cli and cli["id"], tuple(problems))
        return problems

    def client_setup_health(self):
        # Skip identity initialization and unrelated CLI/key probes.
        backend, _ = backends.selection(self._config, self._store.data)
        cli = backend if backend in backends.LABELS else None
        cache = self._health_cache
        if cache and cache[0] > time.monotonic() and cache[1] == cli:
            problems = list(cache[2])
        else:
            root = locations.root_of_config(self._group_config_path())
            tools = {name: runtime.detect(root, self._config, name) for name in ("git", "gh")}
            login = {}
            if all(tool["available"] for tool in tools.values()):
                login = ghauth.status(toolrun.Tools(self._config, root=root), timeout=2)
            problems = self._cache_health(tools, login, cli_status(self._config, cli) if cli else None)
        if apibackends.is_entry_id(backend) and not apibackends.status(self._config, backend)["configured"]:
            problems.append(("ai", "key_missing"))
        lang = self._lang()
        label = backends.label(backend, lang, self._config)
        return [dict(step=step, code=code, message=i18n.t("health_" + code, lang, label=label))
                for step, code in problems]

    def client_setup_status(self):
        status = summary(locations.root_of_config(self._group_config_path()), self._config)
        options = backends.analysis_options(self._config, self._store.data, status=status)
        lang = self._lang()
        status["options"] = [dict(o, detail=i18n.diagnostic(o["detail"], lang)) for o in options["options"]]
        # For the wizard's note while this device has none of the AI tools, neither a desktop app nor a command line.
        status["supported"] = list(ai_tools.NAMES.values())
        status["none_detected"] = not any(tool.installed for tool in ai_tools.detect(self._config, fresh=True))
        status["project_folders"] = self.client_group_project_folders()
        cli = next((row for row in status["cli"] if row["id"] == options["backend"]), None)
        self._cache_health(status, status["github"], cli)
        return status

    def _start_setup(self, kind, worker):
        with self._setup_lock:
            if self._setup_job and not self._setup_job.poll()["done"]:
                return dict(ok=False, error="已有引导操作正在进行")
            if kind == "login":   # nothing to wait for: closing the window cancels it
                self._setup_job = Job(kind)
                return self._setup_job.start(worker)
            running = self._leaving.begin("client_setup_" + kind)
            if running is None:
                return dict(ok=False, error="已有引导操作正在进行")
            job = self._setup_job = Job(kind)
            return job.start(worker, lambda: self._leaving.finish(running, ok=job.poll()["ok"]))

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
            root = locations.root_of_config(self._group_config_path())
            config = runtime.install(root, tool, report=job.report, cancelled=job.cancel.is_set, guard=guard)
            self._config[tool + "_path"] = config[tool + "_path"]
            self._config["runtime_versions"] = config["runtime_versions"]
            return dict(tool=tool)

        return self._start_setup("install", worker)

    def client_setup_install_poll(self, job, cancel=False):
        return self._poll_setup("install", job, cancel)

    def client_settings_gh_status(self):
        """Probe just the selected gh, without setup's installer, identity or AI checks."""
        root = locations.root_of_config(self._group_config_path())
        tools = toolrun.Tools(self._config, root=root)
        result = dict(ok=True, login=None, can_logout=ghauth.can_logout(tools))
        try:
            tools.path("gh")
        except (OSError, ValueError, runtime.SetupError):
            return dict(result, state="missing")
        account = ghauth.status(tools, timeout=2)
        result["login"] = account["login"]
        if account["plaintext"] is not False:
            return dict(result, state="insecure", detail=i18n.diagnostic(account["error"], self._lang()))
        if account["offline"]:
            return dict(result, state="offline")
        if account.get("invalid"):
            return dict(result, state="invalid")
        return dict(result, state="signed_in" if account["logged_in"] else "signed_out")

    def client_settings_gh_logout(self, confirmed=False):
        root = locations.root_of_config(self._group_config_path())
        tools = toolrun.Tools(self._config, root=root)
        if confirmed is not True or not ghauth.can_logout(tools):
            return dict(ok=False, error=i18n.t("bad_args", self._lang()))
        with self._setup_lock:
            if self._setup_job and not self._setup_job.poll()["done"]:
                return dict(ok=False, error=i18n.t("已有引导操作正在进行", self._lang()))
            try:
                ghauth.logout(tools)
            except (OSError, ValueError, runtime.SetupError):
                return dict(ok=False, error=i18n.t("操作失败，请检查网络、磁盘或权限", self._lang()))
            self._health_cache = None
            return dict(ok=True)

    def client_setup_gh_login(self, confirmed=False, reauthenticate=False):
        if confirmed is not True:
            return dict(ok=False, error="请确认使用共享的 GitHub 登录")

        def worker(job):
            root = locations.root_of_config(self._group_config_path(), resolve=False)
            if not all(runtime.detect(root, self._config, tool)["available"] for tool in ("git", "gh")):
                raise runtime.SetupError("请先准备 Git 和 gh")
            tools = toolrun.Tools(self._config, root=root)
            job.sign_in.reauthenticate = reauthenticate is True
            try:
                login = ghauth.login(tools, job.report, job.sign_in)
            finally:
                self._health_cache = None
            if login.get("error"):
                return dict(github=login, ok=False, error=login["error"])
            author = identity.ensure(tools, login["login"])
            return dict(github=login, identity=author, ok=True)

        return self._start_setup("login", worker)

    def client_setup_gh_poll(self, job):
        return self._poll_setup("login", job)

    def _stop_sign_in(self, closing=False):
        """Whether there was a sign-in to stop."""
        job = self._setup_job
        running = bool(job and job.kind == "login" and not job.poll()["done"])
        if running:
            job.stop_sign_in(closing)
        return running

    def client_setup_gh_cancel(self):
        """Not an error when no sign-in runs: it may have ended a moment ago, or been cancelled already."""
        return dict(ok=True, running=self._stop_sign_in())

    def client_setup_open_desktop(self, backend):
        """Only open a known product download page. The renderer never supplies a URL."""
        if not isinstance(backend, str) or backend not in DESKTOP_DOWNLOADS:
            return dict(ok=False)
        return dict(ok=webbrowser.open(DESKTOP_DOWNLOADS[backend]))

    def client_setup_open_cli(self, backend, action, confirmed=False, expected=None):
        with self._leaving.work("client_setup_open_cli") as running:
            if not running:
                return dict(ok=False, error="已有引导操作正在进行")
            return open_cli(backend, action, confirmed, getattr(self, "_config", {}), expected)
