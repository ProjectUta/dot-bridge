"""Dot Bridge's Git/gh process boundary. Never mutate os.environ."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from io import BytesIO
from threading import Event, Timer

from .executable import ROOT, resolve_executable

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GITHUB = re.compile(r"https://github\.com/[a-z0-9_-]+/[a-z0-9_.-]+/?", re.I | re.ASCII)


# Child processes inherit the process error mode on Windows. Keep these flags
# enabled across concurrent spawns, preserving all existing process bits.
_CHILD_ERROR_MODE = 0x0001 | 0x0002 | 0x8000  # FAILCRITICALERRORS, NOGPFAULTERRORBOX, NOOPENFILEERRORBOX


_SECURITY = "/usr/bin/security"
_KEYCHAIN = re.compile(r'^\s*"(/[^"\x00-\x1f]+\.keychain(?:-db)?)"\s*$')
_KEYCHAIN_TIMEOUT = 5
_keychains_tried = set()


def _keychain_state(home, account):
    """Return (search list, default) for HOME, keeping only this account's keychains."""
    env = dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(home))

    def read(*args):
        done = subprocess.run([_SECURITY, *args, "-d", "user"], env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=_KEYCHAIN_TIMEOUT)
        if done.returncode:
            return []
        own = account / "Library/Keychains"
        return [m[1].removesuffix("-db") for line in done.stdout.decode("utf-8", "replace").splitlines()
                if (m := _KEYCHAIN.match(line)) and Path(m[1]).is_relative_to(own)]

    default = read("default-keychain")
    return read("list-keychains"), default[0] if len(default) == 1 else None


def _mac_keychains(home):
    """macOS reads the user's keychains from $HOME/Library/Preferences.

    In the private HOME the search list and the default keychain are empty, so gh
    can neither read the token it stored in the login keychain (401) nor store a
    new one. Mirror the account's own list and default into the private HOME,
    repairing a stale or partial copy. Try once per process: a failure leaves gh
    logged out, as before, without delaying every later Git command.
    """
    key = str(home)
    if key in _keychains_tried:
        return
    _keychains_tried.add(key)
    try:
        import pwd
        account = Path(pwd.getpwuid(os.getuid()).pw_dir)
        wanted, default = _keychain_state(account, account)
        if not wanted or default is None:
            return
        if _keychain_state(home, account) == (wanted, default):
            return
        for folder in (home / "Library", home / "Library/Preferences"):
            if os.path.lexists(folder) and (folder.is_symlink() or not folder.is_dir()):
                return
            folder.mkdir(mode=0o700, exist_ok=True)
        env = dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=key)
        for args in (["list-keychains", "-d", "user", "-s", *wanted], ["default-keychain", "-d", "user", "-s", default]):
            subprocess.run([_SECURITY, *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=_KEYCHAIN_TIMEOUT)
    except (OSError, KeyError, subprocess.SubprocessError):
        pass


def _suppress_dialogs():
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        mode = kernel.GetErrorMode()
        if mode & _CHILD_ERROR_MODE != _CHILD_ERROR_MODE:
            kernel.SetErrorMode(mode | _CHILD_ERROR_MODE)


def configuration(root):
    try:
        return json.loads((root / "config.json").read_text("utf-8-sig"))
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


class Tools:
    def __init__(self, config=None, *, root=None, repos=()):
        self.root = (root or ROOT).resolve()
        self.config = configuration(self.root) if config is None else config
        self.repos = tuple(repos) + tuple(
            self.root / Path(os.path.expandvars(row[field])).expanduser()
            for row in self.config.get("repos", ()) for field in ("path", "workdir") if row.get(field))
        self._paths = {}

    def path(self, name):
        if name not in ("git", "gh"):
            raise ValueError("工具名称无效")
        if name not in self._paths:
            key = name + "_path"
            value = self.config.get(key, name)
            if not isinstance(value, str) or (key in self.config and not Path(value).is_absolute()):
                raise FileNotFoundError(f"{key} 需要绝对路径")
            if key not in self.config and (self.root / "runtime").is_dir():
                # Legacy installs may lack a path. Never bypass a broken private
                # package by substituting a system binary.
                from .runtime import private_entry
                value = private_entry(self.root, name) or name
            path = resolve_executable(value, self.repos, literal=True)
            # Apple's shim may start an interactive Command Line Tools install.
            if name == "git" and sys.platform == "darwin" and path == "/usr/bin/git":
                raise FileNotFoundError("请安装 Dot Bridge 私有 Git 或使用独立发行包")
            if name == "git" and sys.platform == "darwin" and Path(value).is_relative_to(self.root / "runtime"):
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
            if sys.platform == "darwin" and git.is_relative_to(self.root / "runtime"):
                env["GIT_EXEC_PATH"] = str(git.parent.parent / "libexec/git-core")
        private = self.root / "data/gitconfig"
        if private.resolve() != private:
            raise PermissionError("Dot Bridge 的 Git 配置不允许链接")
        # Only the two local 'git config --global --get user.*' probes need
        # the original profile. Network commands and their helpers never do.
        if not import_identity:
            from .ghauth import hosts_file
            home = private.parent / "git-home"
            if home.resolve() != home or any(os.path.lexists(home / f) for f in (".netrc", "_netrc")):
                raise PermissionError("私有 Git 主目录不允许链接或 netrc")
            # A snapshot preview can run before the destination exists.
            if private.parent.is_dir():
                home.mkdir(mode=0o700, exist_ok=True)
                if sys.platform == "darwin":
                    _mac_keychains(home)
            env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home),
                       GH_CONFIG_DIR=str(hosts_file().parent))
            if os.name == "nt":
                env["HOMEDRIVE"], env["HOMEPATH"] = os.path.splitdrive(home)
        env.update(PATH=os.pathsep.join(paths), GIT_CONFIG_GLOBAL=str(private),
                   GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
                   GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", GH_NO_EXTENSION_UPDATE_NOTIFIER="1",
                   GIT_LITERAL_PATHSPECS="1", GIT_NO_REPLACE_OBJECTS="1",
                   GIT_EDITOR="false", GIT_SEQUENCE_EDITOR="false", GIT_OPTIONAL_LOCKS="0")
        return env

    def credentials(self, url):
        if not GITHUB.fullmatch(url):
            return []
        # Git evaluates ! helpers with sh. Escape even literal $ and backticks in install paths.
        gh = Path(self.path("gh")).as_posix()
        quoted = re.sub(r'(["\\$`])', r'\\\1', gh)
        return ["-c", "credential.helper=", "-c",
                f'credential.https://github.com.helper=!"{quoted}" auth git-credential',
                "-c", "credential.interactive=false", "-c", "http.extraHeader="]

    def run(self, name, args, *, timeout, cwd=None, env=None, **kwargs):
        program = self.path(name)
        if env is None:
            env = self.environment(require_git=name == "git" or (args != ["--version"] and args[-1:] != ["--help"]))
        if kwargs.get("input") is None:
            kwargs.setdefault("stdin", subprocess.DEVNULL)
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
        _suppress_dialogs()
        return subprocess.run([program, *args], cwd=cwd or ROOT, env=env, timeout=timeout,
                              creationflags=NO_WINDOW, **kwargs)

    def login(self, cwd):
        _suppress_dialogs()
        return subprocess.Popen([self.path("gh"), "auth", "login", "--hostname", "github.com",
                                 "--git-protocol", "https", "--web"], cwd=cwd, env=self.environment(),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=NO_WINDOW)


def read_prefix(command, env, limit, timeout, stdin=subprocess.DEVNULL):
    """关闭足够长的输出流；大对象和单行 diff 都不需要完整存入内存或临时文件。"""
    _suppress_dialogs()
    with subprocess.Popen(command, cwd=ROOT, env=env, stdin=stdin,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=NO_WINDOW) as process:
        expired = Event()

        def expire():
            expired.set()
            process.kill()

        timer = Timer(timeout, expire)
        timer.start()
        try:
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
            if expired.is_set():
                raise subprocess.TimeoutExpired(command, timeout)
            return subprocess.CompletedProcess(command, 0 if len(data) > limit else code, data[:limit], b"")
        finally:
            timer.cancel()
            timer.join()
