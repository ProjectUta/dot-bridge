"""Dot Bridge's Git/gh process boundary. Never mutate os.environ."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from contextlib import contextmanager, suppress
from io import BytesIO
from threading import Event, Lock, Timer

from .locations import bundled, config_path, gh_dir, gitconfig, read_config, runtime_dir
from .portable import environment
from .executable import ROOT, resolve_executable

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GITHUB = re.compile(r"https://github\.com/[a-z0-9_-]+/[a-z0-9_.-]+/?", re.I | re.ASCII)


# Child processes inherit the process error mode on Windows. Keep these flags
# enabled across concurrent spawns, preserving all existing process bits.
_CHILD_ERROR_MODE = 0x0001 | 0x0002 | 0x8000  # FAILCRITICALERRORS, NOGPFAULTERRORBOX, NOOPENFILEERRORBOX


_SECURITY = "/usr/bin/security"
_KEYCHAIN = re.compile(r'^\s*"(/[^"\x00-\x1f]+\.keychain(?:-db)?)"\s*$')
_KEYCHAIN_TIMEOUT = 5    # seconds for all of it: a keychain that does not answer must not hold up Git
_KEYCHAIN_RETRY = 600    # seconds until a process tries again after a failure
_keychain_lock = Lock()
_keychain_next = {}      # by private HOME: when to look again (time.monotonic), None once it is as it should be


def _security(home, deadline, *args):
    left = deadline - time.monotonic()
    if left <= 0:
        raise subprocess.TimeoutExpired(_SECURITY, _KEYCHAIN_TIMEOUT)
    return subprocess.run([_SECURITY, *args], env=dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(home)),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=left)


def _keychain_state(home, account, deadline):
    """(search list, default) for HOME, keeping only the keychains in this account's own folder."""
    own = account / "Library/Keychains"

    def read(command):
        done = _security(home, deadline, command, "-d", "user")
        if done.returncode:
            return []
        paths = [m[1] for line in done.stdout.decode("utf-8", "replace").splitlines() if (m := _KEYCHAIN.match(line))]
        return [path.removesuffix("-db") for path in paths
                if Path(path).is_relative_to(own) and Path(path).resolve().is_relative_to(own.resolve())]

    default = read("default-keychain")
    return read("list-keychains"), default[0] if len(default) == 1 else None


def _mirror_keychains(home, deadline):
    """Whether the private HOME has the account's own list and default now."""
    import pwd
    account = Path(pwd.getpwuid(os.getuid()).pw_dir)
    wanted = _keychain_state(account, account, deadline)
    if not wanted[0] or wanted[1] is None:
        return False
    if _keychain_state(home, account, deadline) == wanted:
        return True
    preferences = home / "Library/Preferences"
    for folder in (home / "Library", preferences):
        if os.path.lexists(folder) and (folder.is_symlink() or not folder.is_dir()):
            return False
        folder.mkdir(mode=0o700, exist_ok=True)
    if (preferences / "com.apple.security.plist").is_symlink():   # `security` would write through it
        return False
    _security(home, deadline, "list-keychains", "-d", "user", "-s", *wanted[0])
    _security(home, deadline, "default-keychain", "-d", "user", "-s", wanted[1])
    return _keychain_state(home, account, deadline) == wanted


def _mac_keychains(home):
    """macOS reads the user's keychains from $HOME/Library/Preferences.

    In the private HOME the search list and the default keychain are empty, so gh
    can neither read the token it stored in the login keychain (401) nor store a
    new one. Mirror the account's own list and default into the private HOME,
    repairing a stale or partial copy. Once per process when it works; a failure
    leaves gh logged out, as before, and is tried again after a while. Other threads
    wait for the first one, so that gh never starts on half of it.
    """
    key = str(home)
    with _keychain_lock:
        due = _keychain_next.get(key, 0)
        if due is None or time.monotonic() < due:
            return
        done = False
        with suppress(OSError, KeyError, RuntimeError, subprocess.SubprocessError):
            done = _mirror_keychains(home, time.monotonic() + _KEYCHAIN_TIMEOUT)
        _keychain_next[key] = None if done else time.monotonic() + _KEYCHAIN_RETRY


def _suppress_dialogs():
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        mode = kernel.GetErrorMode()
        if mode & _CHILD_ERROR_MODE != _CHILD_ERROR_MODE:
            kernel.SetErrorMode(mode | _CHILD_ERROR_MODE)


def configuration(root):
    try:
        return read_config(config_path(root))
    except FileNotFoundError:
        return {}


def system_dirs():
    if os.name == "nt":
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        if not ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf)):
            raise OSError("无法确定 Windows 系统目录")
        system = Path(buf.value)
        return [str(system), str(system.parent), str(system / "OpenSSH")]
    return ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]


def _jobs():
    """A private kernel32 function table for job objects."""
    import ctypes as c
    from ctypes import wintypes as w
    kernel = c.WinDLL("kernel32", use_last_error=True)
    for name, result, *args in (
            ("CreateJobObjectW", w.HANDLE, c.c_void_p, w.LPCWSTR),
            ("SetInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD),
            ("QueryInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.c_void_p),
            ("AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE),
            ("TerminateJobObject", w.BOOL, w.HANDLE, w.UINT),
            ("CloseHandle", w.BOOL, w.HANDLE)):
        function = getattr(kernel, name)
        function.restype, function.argtypes = result, args
    return kernel


def _own_job(process):
    """A Windows job with process and all it starts from now on, or None. Closing its handle ends them, and the
    system closes it when this process ends, however that happens."""
    import ctypes as c
    from ctypes import wintypes as w

    class Limits(c.Structure):   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", c.c_int64 * 2), ("flags", w.DWORD), ("working_set", c.c_size_t * 2),
                    ("processes", w.DWORD), ("affinity", c.c_size_t), ("classes", w.DWORD * 2),
                    ("io", c.c_uint64 * 6), ("memory", c.c_size_t * 4)]

    kernel = _jobs()
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        return None
    limits = Limits(flags=0x2000)   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
            and kernel.AssignProcessToJobObject(job, int(process._handle))):
        kernel.CloseHandle(job)
        return None
    return job


def _resume(process):
    import ctypes as c
    from ctypes import wintypes as w
    resume = c.WinDLL("ntdll").NtResumeProcess
    resume.restype, resume.argtypes = c.c_long, [w.HANDLE]
    if resume(int(process._handle)) < 0:
        raise OSError("NtResumeProcess")


def _job_running(kernel, job):
    import ctypes as c
    from ctypes import wintypes as w

    class Accounting(c.Structure):   # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
        _fields_ = [("times", c.c_int64 * 4), ("faults", w.DWORD), ("total", w.DWORD), ("active", w.DWORD),
                    ("ended", w.DWORD)]

    state = Accounting()
    return bool(kernel.QueryInformationJobObject(job, 1, c.byref(state), c.sizeof(state), None) and state.active)


class _Tree(subprocess.Popen):
    """A program and everything it starts: a package manager's gh may be a launcher that runs the real one.
    kill() ends all of them and nothing else, and leaving the with block leaves none behind. On Windows they
    also end with this process, however it ends. Only if it is killed in the fraction of a millisecond between
    starting the program and putting it in the job, the program stays, suspended before its first instruction."""

    def __init__(self, command, **kwargs):
        self._job, self._job_lock = None, Lock()
        if os.name != "nt":
            super().__init__(command, start_new_session=True, **kwargs)
            return
        # Suspended (CREATE_SUSPENDED) until the job holds it: what it starts is in the job from the first one on.
        super().__init__(command, creationflags=NO_WINDOW | 0x4, **kwargs)
        try:
            self._job = _own_job(self)   # None: kill() ends the program only; it still has to run
            _resume(self)
        except BaseException:
            self.kill()
            self.__exit__(None, None, None)
            raise

    def kill(self):
        with self._job_lock:
            if self._job:
                _jobs().TerminateJobObject(self._job, 1)
            elif os.name == "nt":
                super().kill()
            elif self.returncode is None:
                # Not waited for yet, so the number of its process group cannot have gone to another one.
                with suppress(ProcessLookupError, PermissionError):
                    os.killpg(self.pid, signal.SIGKILL)

    def __exit__(self, *exc):
        try:
            super().__exit__(*exc)
        finally:
            with self._job_lock:
                job, self._job = self._job, None
            if job:
                # What it started may end a moment after it, and holds the working folder until then.
                kernel = _jobs()
                kernel.TerminateJobObject(job, 1)
                deadline = time.monotonic() + 2
                while _job_running(kernel, job) and time.monotonic() < deadline:
                    time.sleep(0.01)
                kernel.CloseHandle(job)


@contextmanager
def _timed_tree(command, timeout, **kwargs):
    # Cover blocking stdin writes and prefix reads as well as waiting for exit.
    with _Tree(command, **kwargs) as process:
        expired = Event()

        def expire():
            expired.set()
            process.kill()

        timer = Timer(timeout, expire)
        timer.start()
        try:
            yield process
        except BaseException:
            process.kill()
            raise
        finally:
            timer.cancel()
            timer.join()
            if expired.is_set():
                raise subprocess.TimeoutExpired(command, timeout)


def _run_tree(command, *, timeout, input=None, check=False, **kwargs):
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    with _timed_tree(command, timeout, **kwargs) as process:
        stdout, stderr = process.communicate(input)
        result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    if check:
        result.check_returncode()
    return result


class Tools:
    def __init__(self, config=None, *, root=None, repos=()):
        self.root = (root or ROOT).resolve()
        self.config = configuration(self.root) if config is None else config
        from .locations import group_folders
        self.repos = tuple(repos) + group_folders(self.config, self.root)
        self._paths = {}

    def path(self, name):
        if name not in ("git", "gh"):
            raise ValueError("工具名称无效")
        if name not in self._paths:
            key = name + "_path"
            value = self.config.get(key, name)
            if bundled(self.root):
                from .runtime import private_entry
                value = private_entry(self.root, name)
                if not value:
                    raise FileNotFoundError(f"Missing bundled {name}")
            elif not isinstance(value, str) or (key in self.config and not Path(value).is_absolute()):
                raise FileNotFoundError(f"{key} 需要绝对路径")
            elif key not in self.config and runtime_dir(self.root).is_dir():
                # Legacy installs may lack a path. Never bypass a broken private
                # package by substituting a system binary.
                from .runtime import private_entry
                value = private_entry(self.root, name) or name
            path = resolve_executable(value, self.repos, literal=True)
            # Apple's shim may start an interactive Command Line Tools install.
            if name == "git" and sys.platform == "darwin" and path == "/usr/bin/git":
                raise FileNotFoundError("请安装 Dot Bridge 私有 Git 或使用独立发行包")
            if name == "git" and sys.platform == "darwin" and Path(value).is_relative_to(runtime_dir(self.root)):
                # A dugite bin/git link must keep its bin directory on gh's PATH.
                entry = Path(value)
                if not Path(path).is_relative_to(entry.parent.parent):
                    raise PermissionError("私有 Git 链接指向包外")
                path = str(entry)
            if os.pathsep in str(Path(path).parent):
                raise ValueError("程序目录含 PATH 分隔符")
            self._paths[name] = path
        return self._paths[name]

    def environment(self, *, require_git=True, import_identity=False):
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("GIT_", "GH_", "GITHUB_", "GCM_", "DYLD_", "LD_"))
               and k.upper() not in {"SSH_ASKPASS", "BASH_ENV", "ENV", "CDPATH", "PATH", "BROWSER", "NETRC"}}
        paths = system_dirs()
        try:
            git = Path(self.path("git"))
        except FileNotFoundError:
            if require_git:
                raise
        else:
            paths.insert(0, str(git.parent))
            # Direct Git-for-Windows mingw*/bin builds need their own sh for
            # helpers and local transports. cmd/git.exe sets this up itself.
            if (os.name == "nt" and git.parent.name.lower() == "bin"
                    and git.parent.parent.name.lower() in ("mingw64", "mingw32", "clangarm64")):
                bundle = git.parents[2]
                shell = bundle / "usr/bin/sh.exe"
                if shell.is_file() and shell.resolve() == shell:
                    paths.insert(1, str(shell.parent))
            if sys.platform == "darwin" and git.is_relative_to(runtime_dir(self.root)):
                env["GIT_EXEC_PATH"] = str(git.parent.parent / "libexec/git-core")
        private = gitconfig(self.root)
        if private.resolve() != private:
            raise PermissionError("Dot Bridge 的 Git 配置不允许链接")
        # Only the two local 'git config --global --get user.*' probes need
        # the original profile. Network commands and their helpers never do.
        if not import_identity:
            home = private.parent / "git-home"
            if home.resolve() != home or any(os.path.lexists(home / f) for f in (".netrc", "_netrc")):
                raise PermissionError("私有 Git 主目录不允许链接或 netrc")
            # A snapshot preview can run before the destination exists.
            if private.parent.is_dir():
                home.mkdir(mode=0o700, exist_ok=True)
                if sys.platform == "darwin":
                    _mac_keychains(home)
            env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home))
            if os.name == "nt":
                env["HOMEDRIVE"], env["HOMEPATH"] = os.path.splitdrive(home)
        env.update(PATH=os.pathsep.join(paths), GIT_CONFIG_GLOBAL=str(private),
                   GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
                   GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", GH_NO_EXTENSION_UPDATE_NOTIFIER="1",
                   GIT_LITERAL_PATHSPECS="1", GIT_NO_REPLACE_OBJECTS="1",
                   GIT_EDITOR="false", GIT_SEQUENCE_EDITOR="false", GIT_OPTIONAL_LOCKS="0")
        if bundled(self.root):
            folder = gh_dir(self.root)
            for path in (folder, folder / "config.yml", folder / "hosts.yml"):
                if path.resolve() != path:
                    raise PermissionError("私有 gh 配置不允许链接")
            env.update(environment(self.root))
            # Reset helpers inherited from repositories, including for Git
            # children started by gh. Network commands add the scoped helper.
            env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="credential.helper",
                       GIT_CONFIG_VALUE_0="")
            if require_git:
                env["PATH"] = str(Path(self.path("gh")).parent) + os.pathsep + env["PATH"]
        elif not import_identity:
            from .ghauth import hosts_file
            env["GH_CONFIG_DIR"] = str(hosts_file().parent)
        return env

    def credentials(self, url, *, env):
        if not GITHUB.fullmatch(url):
            return []
        # Git evaluates ! helpers with sh. Escape even literal $ and backticks in install paths.
        gh = Path(self.path("gh")).as_posix()
        if bundled(self.root):
            self.authorize(env)
            env["GIT_ALLOW_PROTOCOL"] = "https"
        quoted = re.sub(r'(["\\$`])', r'\\\1', gh)
        return ["-c", "credential.helper=", "-c",
                f'credential.https://github.com.helper=!"{quoted}" auth git-credential',
                "-c", "credential.interactive=false", "-c", "http.extraHeader="]

    def authorize(self, env):
        from .credstore import _access
        token = _access("github", "load", root=self.root)
        if token is None:
            raise ValueError("请先登录 GitHub")
        env["GH_TOKEN"] = token.decode("ascii")

    def run(self, name, args, *, timeout, cwd=None, env=None, **kwargs):
        program = self.path(name)
        if env is None:
            env = self.environment(require_git=name == "git" or (args != ["--version"] and args[-1:] != ["--help"]))
        if name == "gh" and bundled(self.root) and args != ["--version"] and args[-1:] != ["--help"]:
            self.authorize(env)
        if kwargs.get("input") is None:
            kwargs.setdefault("stdin", subprocess.DEVNULL)
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
        _suppress_dialogs()
        result = _run_tree([program, *args], cwd=cwd or ROOT, env=env, timeout=timeout, **kwargs)
        if name == "gh" and env.get("GH_TOKEN"):
            token = env["GH_TOKEN"]
            for stream in ("stdout", "stderr"):
                output = getattr(result, stream)
                if isinstance(output, bytes):
                    setattr(result, stream, output.replace(token.encode(), b"[redacted]"))
                elif isinstance(output, str):
                    setattr(result, stream, output.replace(token, "[redacted]"))
        return result

    def import_windows_login(self):
        """Bootstrap the local login before run() can authorize gh with a stored token."""
        _suppress_dialogs()
        env = self.environment()
        source = env.copy()
        source["GH_CONFIG_DIR"] = str(Path(os.environ["APPDATA"]) / "GitHub CLI")
        gh = self.path("gh")
        result = subprocess.run([gh, "auth", "token", "--hostname", "github.com"],
                                stdin=subprocess.DEVNULL, capture_output=True, env=source,
                                cwd=self.root, timeout=15, creationflags=NO_WINDOW)
        token = result.stdout.strip()
        if result.returncode or not re.fullmatch(rb"[A-Za-z0-9_-]+", token):
            raise ValueError("github")
        login = subprocess.run([gh, "auth", "login", "--hostname", "github.com",
                               "--git-protocol", "https", "--with-token", "--insecure-storage"],
                              input=token + b"\n", env=env, cwd=self.root, timeout=45,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=NO_WINDOW)
        if login.returncode:
            raise ValueError("github")
        return token

    def login(self, cwd):
        _suppress_dialogs()
        return _Tree([self.path("gh"), "auth", "login", "--hostname", "github.com",
                      "--git-protocol", "https", "--web",
                      *(["--insecure-storage"] if bundled(self.root) else [])], cwd=cwd, env=self.environment(),
                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def read_prefix(command, env, limit, timeout, stdin=subprocess.DEVNULL):
    """关闭足够长的输出流；大对象和单行 diff 都不需要完整存入内存或临时文件。"""
    _suppress_dialogs()
    with _timed_tree(command, timeout, cwd=ROOT, env=env, stdin=stdin,
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        # A batch budget covers many possible full-size letters. Allocate for
        # the bytes Git actually returns, even if the configured limit is huge.
        output = BytesIO()
        while output.tell() <= limit:
            chunk = process.stdout.read(min(65536, limit + 1 - output.tell()))
            if not chunk:
                break
            output.write(chunk)
        data = output.getvalue()
        if len(data) > limit:
            process.kill()
        code = process.wait()
        return subprocess.CompletedProcess(command, 0 if len(data) > limit else code, data[:limit], b"")
