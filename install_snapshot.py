"""配置 Dot Bridge，在 Windows 上从已审阅的 Git 提交或解压目录安装。"""

import argparse
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import errno
from functools import lru_cache
import io
import json
import os
import plistlib
from pathlib import Path
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile


CLI_BACKENDS = ("claude", "codex", "agy")
BACKENDS = (*CLI_BACKENDS, "none")
LANGS = ("zh", "en", "ja")   # swall.i18n.LANGS, before swall is importable (tests.test_language checks)
MARKER = ".safety-wall-install"
# 设计文档运行用不到，不装（README 留着：里面有卸载办法）。
NOT_INSTALLED = ("docs", "SPEC.md", "release", "CONTRIBUTING.md", "AGENTS.md", "CLAUDE.md")
MARKER_HEAD = "GroupchatSafetyWall install"
WINDOWS_FILES = (
    "main.py", "swall", "bridge-template", "config.example.json", "README.md",
    "install_windows.ps1", "uninstall_windows.ps1", "install_mac.sh", "uninstall_mac.sh",
    "requirements-ui.txt", "requirements-ui-build.txt", "install_venv.py", "install_snapshot.py",
    "LICENSE", "NOTICE",
)


# 首次安装时，目录里只允许有这些（安装器自己会留下或复用的；同 Mac 安装脚本的规矩）。
FIRST_INSTALL_ALLOWED = {"config.json", "data", "empty-hooks", "venv", ".install.lock"}
STAGING_PREFIX = ".install-staging-"
INSTALL_SIGNATURE = ("installed_commit.txt", "main.py")


def existing_install(destination):
    return all((destination / name).is_file() for name in INSTALL_SIGNATURE)


def _plain_entry(path, kind):
    info = path.lstat()
    return kind(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def check_destination(destination, release_names=()):
    """只有标记与本目录相符的安装可以跳过检查；旧安装只额外接受发行文件。"""
    if not os.path.lexists(destination):
        return
    if not destination.is_dir():
        raise ValueError(_installer_text(f"安装目录 {destination} 已存在，但不是目录",
                                         f"The installation folder {destination} exists but is not a folder",
                                         f"インストール先 {destination} は存在しますが、フォルダーではありません"))
    allowed = FIRST_INSTALL_ALLOWED
    legacy = existing_install(destination)
    if legacy:
        marker = destination / MARKER
        try:
            if _plain_entry(marker, stat.S_ISREG) and marker.read_text("utf-8") == marker_text(destination):
                return
        except (FileNotFoundError, UnicodeDecodeError):
            pass
        allowed = allowed.union(INSTALL_SIGNATURE, {MARKER}, (name.lower() for name in release_names))

    def owned_entry(entry):
        if entry.name.lower() == "runtime":
            # The bootstrap has already published PBS. Never claim an arbitrary runtime/
            # (including other packages alongside ours) on a first or unmarked install.
            python = Path(sys.executable)
            receipt = python.parent / ".pbs-sha256"
            return (python.parent.parent == entry and python.name.lower() == "python.exe"
                    and _plain_entry(entry, stat.S_ISDIR) and list(entry.iterdir()) == [python.parent]
                    and _plain_entry(python.parent, stat.S_ISDIR)
                    and receipt.is_file() and _plain_entry(receipt, stat.S_ISREG))
        if entry.name.lower().startswith(STAGING_PREFIX):
            return _plain_entry(entry, stat.S_ISDIR)
        return entry.name.lower() in allowed

    foreign = sorted(entry.name for entry in destination.iterdir() if not owned_entry(entry))
    if foreign:
        shown = _installer_text("、", ", ", "、").join(foreign[:5])
        if len(foreign) > 5:
            shown += _installer_text(f" 等 {len(foreign)} 项", f", {len(foreign)} items in all", f" など {len(foreign)} 項目")
        if legacy:
            raise ValueError(_installer_text(
                f"旧安装 {destination} 缺少与本目录匹配的安装标记，并含有发行文件以外的项目（{shown}）。"
                "请核对这些项目，将自己的文件移出安装目录，或删除确认不需要的文件后再更新。",
                f"The old installation {destination} has no installation marker that matches this folder and holds "
                f"items other than release files ({shown}). Check them, then move your own files out of the "
                "installation folder or delete the ones you are sure you do not need, and update again.",
                f"古いインストール {destination} には、このフォルダーと一致するインストールマーカーがなく、"
                f"リリースファイル以外の項目があります（{shown}）。これらを確認し、ご自身のファイルをインストール先の外へ"
                "移すか、不要と確認できたファイルを削除してから更新してください。"))
        raise ValueError(_installer_text(
            f"安装目录 {destination} 里已经有别的文件（{shown}），又不是安全墙的安装目录。"
            "卸载时带 -RemoveFiles 会删除整个安装目录，所以不装进这里，什么都没有改动。"
            "请换一个不存在或空的目录；如果这些是安全墙上次没装完留下的，核对后删掉再装。",
            f"The installation folder {destination} already holds other files ({shown}) and is not a safety wall "
            "installation folder. Uninstalling with -RemoveFiles deletes the whole installation folder, so nothing "
            "is installed here and nothing was changed. Choose a folder that does not exist or is empty. If these "
            "files were left by an unfinished safety wall install, check them, delete them and install again.",
            f"インストール先 {destination} にはほかのファイル（{shown}）があり、安全ウォールのインストール先でもありません。"
            "-RemoveFiles を付けてアンインストールするとインストール先全体を削除するため、ここにはインストールせず、"
            "何も変更していません。存在しないフォルダーか空のフォルダーを選んでください。安全ウォールの前回の"
            "インストールが途中で終わって残ったファイルなら、確認して削除してからインストールし直してください。"))


def marker_text(destination):
    """Windows 安装标记：第一行固定，第二行是安装目录本身；目录被整个复制或挪走后就对不上。"""
    return "".join(line + "\n" for line in (MARKER_HEAD, str(destination)))


def configured_path(root, value):
    """A folder as config.json has it, resolved (swall.locations.resolve_config_value)."""
    return _locations().resolve_config_value(value, root)


def find_program(command, root, search_path, repos, *, keep_link=False):
    command = os.path.expandvars(os.path.expanduser(command))
    if os.path.dirname(command):
        candidates = [root / command]
    else:
        # Windows 也仅从明确的 PATH 目录查找，避免在共享仓库中执行同名文件。
        paths = os.get_exec_path() if search_path is None else search_path.split(os.pathsep)
        candidates = [Path(p) / command for p in paths if Path(p).is_absolute()]
    for candidate in candidates:
        found = shutil.which(str(candidate))
        if found:
            program = Path(found).resolve()
            if any(program.is_relative_to(repo) for repo in repos):
                continue
            if os.name != "nt" or program.suffix.lower() in (".exe", ".com"):
                return os.path.abspath(found) if keep_link else str(program)


def git_command(repo, root=None):
    # -I omits the script directory. Import only from this release.
    if __name__ == "__main__" and str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from swall.toolrun import Tools
    tools = Tools(root=root, repos=(repo,)) if root else Tools(repos=(repo,))
    options = ["-C", str(repo), "-c", "core.fsmonitor=false",
               "-c", f"core.hooksPath={((root or tools.root) / 'empty-hooks').as_posix()}"]

    def output(*args):
        return tools.run("git", [*options, *args], check=True, timeout=120).stdout
    return output


def revision_sha(repo, root, revision):
    return git_command(repo, root)("rev-parse", "--verify", "--end-of-options",
                                   revision + "^{commit}").decode("ascii").strip()


def install_command(backend):
    windows = os.name == "nt"
    if backend == "claude":
        return ("irm https://claude.ai/install.ps1 | iex" if windows else
                "curl -fsSL https://claude.ai/install.sh | bash")
    if backend == "agy":
        return ("irm https://antigravity.google/cli/install.ps1 | iex" if windows else
                "curl -fsSL https://antigravity.google/cli/install.sh | bash")
    if backend == "codex":
        return "npm i -g @openai/codex"
    raise ValueError(_installer_text("无效的 AI 后端", "Invalid AI backend", "AI バックエンドが無効です"))


def find_cli(config, backend, root, search_path):
    """(path, whether config.json already names it). None: not installed, or not a command line Dot Bridge can start
    (startable): on Windows a .cmd or .bat wrapper, which it refuses, only Codex's npm shim
    taken. The path as found, links kept (a tool's own updates move what they point to)."""
    command = config.get(backend + "_path")
    found = []
    if isinstance(command, str) and command:
        command = os.path.expandvars(os.path.expanduser(command))
        if os.path.dirname(command):
            command = str(root / command)
        found.append((_which(command, backend, search_path), True))
    found.append((_which(backend, backend, search_path), False))
    found += [(str(path), False) for path in _swall().tools.cli_fallbacks(backend)   # where Dot Bridge looks too
              if path.is_file() and os.access(path, os.X_OK)]
    for path, configured in found:
        if path and startable(config, backend, path, search_path):
            return os.path.abspath(path), configured
    return None, False


def _beside():
    """Puts this file's folder on sys.path: run with -I, the script's folder is not, and Dot Bridge's own package is
    there."""
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))


def _which(command, backend, search_path):
    """shutil.which, on Windows only for the kinds of program Dot Bridge starts as backend's command line (a native
    executable; for Codex also npm's .cmd shim, swall.backends._npm_prefix): a wrapper earlier on PATH does not hide
    the program after it."""
    if os.name != "nt":
        return shutil.which(command, path=search_path)
    saved = os.environ.get("PATHEXT")
    os.environ["PATHEXT"] = ".COM;.EXE;.CMD" if backend == "codex" else ".COM;.EXE"
    try:
        return shutil.which(command, path=search_path)
    finally:
        if saved is None:
            os.environ.pop("PATHEXT", None)
        else:
            os.environ["PATHEXT"] = saved


def startable(config, backend, path, search_path=None):
    """Whether Dot Bridge would start path as backend's command line: its own rule, the one place
    (swall.backends.command_prefix), with PATH as search_path (where Codex's shim finds node)."""
    _swall()
    from swall import backends
    saved = os.environ.get("PATH")
    if search_path is not None:
        os.environ["PATH"] = search_path
    try:
        backends.command_prefix(dict(config, **{backend + "_path": path}), backend)
        return True
    except ValueError:
        return False
    finally:
        if saved is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = saved


def cli_label(backend):
    """The name of backend's command line as Dot Bridge shows it (swall.backends.LABELS, the one table)."""
    _swall()
    from swall.backends import LABELS
    return LABELS[backend]


def _swall():
    """Dot Bridge's own package beside this file."""
    _beside()
    import swall.tools
    return swall


def _locations():
    """swall.locations beside this file: where an installation keeps its things (standard library only); _Bare where
    it cannot be imported (this installation's swall gone or broken), so that uninstalling still takes back the
    settings (unmerge_all)."""
    _beside()
    try:
        from swall import locations
    except Exception as error:
        return _Bare(error)
    return locations


class _Bare:
    """The few of swall.locations' answers uninstalling needs (unmerge_all: the data folder, config.json, a folder
    as config.json has it, the Python the hooks run), spelled out as before swall.locations, for when it cannot be
    imported; tests.test_locations checks they agree. Asked anything else, it fails as importing it did."""

    def __init__(self, error):
        self._error = error

    def __getattr__(self, name):
        raise ImportError(f"swall.locations.{name}: {self._error}") from self._error

    @staticmethod
    def data_dir(root):
        return Path(root) / "data"

    @staticmethod
    def config_path(root):
        return Path(root) / "config.json"

    @staticmethod
    def resolve_config_value(value, root):
        return (Path(root) / Path(os.path.expandvars(value)).expanduser()).resolve()

    @staticmethod
    def venv_python(root, *, windowed=False, platform=None):
        if (sys.platform if platform is None else platform) != "win32":
            return Path(root) / "venv/bin/python"
        return Path(root) / ("venv/Scripts/pythonw.exe" if windowed else "venv/Scripts/python.exe")

    def interpreter(self, root):
        portable = (Path(root) / "runtime/portable.json").is_file()
        return Path(root) / "runtime/cpython/python.exe" if portable else self.venv_python(root)


def _mac_claude():
    """Where Claude's own installer puts its command line on macOS, as config.json keeps it (with ~)."""
    return _swall().tools.CLI_FALLBACKS["claude"]["darwin"][0]


def available_backends(root, search_path=None):
    """The CLIs an interactive install offers: those it would find once chosen, and Dot Bridge start (find_cli)."""
    try:
        config = json.loads(_locations().config_path(root).read_text("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    return [backend for backend in CLI_BACKENDS if find_cli(config, backend, root, search_path)[0]]


def warn_if_missing(config, backend, root, search_path, *, resolve_default=False):
    found, configured = find_cli(config, backend, root, search_path)
    if found:
        if resolve_default or not configured:
            config[backend + "_path"] = found
        return
    print(_installer_text(f"尚未安装 {backend}，请在安装引导中设置。", f"{backend} is not installed yet. Set it up in Setup.",
                          f"{backend} はまだインストールされていません。セットアップで設定してください。"), file=sys.stderr)


def _json_object_error(path):
    return ValueError(_installer_text(f"需要 JSON 对象：{path}", f"Expected a JSON object · {path}",
                                      f"JSON オブジェクトが必要です · {path}"))


def _valid_backend(value):
    # The snapshot helper can run before swall is importable. Include legacy credential ids on upgrades.
    return value in BACKENDS or isinstance(value, str) and bool(re.fullmatch(r"api-(?:[0-9a-f]{8}|openai|anthropic|gemini)", value))


def _backend_arg(value):
    if not _valid_backend(value):
        raise argparse.ArgumentTypeError(_installer_text("无效的 ai_backend", "Invalid ai_backend", "ai_backend が無効です"))
    return value


def prepare_config(root, template, backend, output, search_path=None):
    if not _valid_backend(backend):
        raise ValueError(_installer_text("无效的 ai_backend", "Invalid ai_backend", "ai_backend が無効です"))
    config = _locations().config_path(root)
    example = json.loads(template.read_text(encoding="utf-8-sig"))
    if not isinstance(example, dict):
        raise _json_object_error(template)
    if os.path.lexists(config):
        if not _plain_entry(config, stat.S_ISREG):
            raise ValueError(_installer_text(f"需要普通配置文件：{config}", f"Expected a regular configuration file · {config}",
                                             f"通常の構成ファイルが必要です · {config}"))
        data = json.loads(config.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise _json_object_error(config)
    else:
        # Even an older release template may contain a sample group.
        data = dict(example, repos=[])
    repos = data.setdefault("repos", [])
    if not isinstance(repos, list) or not all(isinstance(entry, dict) for entry in repos):
        raise ValueError(_installer_text("repos 必须是仓库配置对象的数组", "repos must be an array of repository configuration objects",
                                         "repos はリポジトリ構成オブジェクトの配列にしてください"))
    key = backend + "_path"
    old_cli = data.get(key)
    discover_cli = key not in data or old_cli == example.get(key)
    if sys.platform == "darwin" and backend == "claude" and discover_cli:
        data[key] = _mac_claude()
    if backend in CLI_BACKENDS and discover_cli:
        warn_if_missing(data, backend, root, search_path, resolve_default=old_cli == example.get(key))
        if not config.exists() and data.get(key) in (example.get(key), _mac_claude()):
            data.pop(key, None)
    folders = [configured_path(root, entry[field]) for entry in repos for field in ("path", "workdir")
               if isinstance(entry.get(field), str) and entry[field]]
    old_tools = {name + "_path": data.get(name + "_path") for name in ("git", "gh")}
    for field, previous in old_tools.items():
        name = field.removesuffix("_path")
        if field not in data or previous == name:
            # Pin PATH discoveries for scheduled tasks, LaunchAgent and uninstall.
            path = find_program(name, root, search_path, folders, keep_link=True)
            if path and not (sys.platform == "darwin" and Path(path).resolve() == Path("/usr/bin/git")):
                data[field] = path
    data["ai_backend"] = backend
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if output is None:
        print(_installer_text("配置预览 config.json：\n", "Configuration preview config.json:\n",
                              "構成のプレビュー config.json：\n") + content)
        report_setup(root, data, preview=True)
        return
    atomic_write(output, content.encode("utf-8"), temp_dir=output.parent)
    changed = []
    if data.get(key) != old_cli:
        changed.append(key)
    changed.extend(k for k, v in old_tools.items() if data.get(k) != v)
    print(_installer_text("自动补全的配置项：" + ("、".join(changed) or "无"),
                          "Configuration items filled in automatically · " + (", ".join(changed) or "none"),
                          "自動で補った構成項目 · " + ("、".join(changed) or "なし")))


def atomic_write(output, content, *, temp_dir):
    tmp = tempfile.NamedTemporaryFile(dir=temp_dir, delete=False)
    temp = Path(tmp.name)
    try:
        with tmp:
            tmp.write(content)
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)


def write_settings_file(path, content):
    try:
        atomic_write(path, content, temp_dir=None)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        # 原子替换不能跨卷。同目录重试，atomic_write 会在失败时清理临时文件。
        atomic_write(path, content, temp_dir=path.parent)


def quote_path(path):
    if os.name == "nt":
        return "'" + path.as_posix().replace("'", "'\\''") + "'"
    return shlex.quote(str(path))


REPORT = "session-report"
HANDOFF = "handoff-inbox"
WAKE = "handoff-wake"
PERMIT = "handoff-permit"
ASK_SECONDS = 86400   # how long PERMIT may wait for the user's answer from another computer (swall.session_ask)
# The Claude Code hooks this installation writes into a working folder, by event, each as its main.py subcommand, in
# their order: the session report, and the five that hand letters to a running session (swall.session_inbox). Each
# event's go into a group without a matcher, but for WAKE, whose groups name the folder's bell (_wake_groups).
HOOK_EVENTS = (("SessionStart", (REPORT, "session-start")), ("UserPromptSubmit", (HANDOFF,)),
               ("SessionEnd", ("session-end",)), ("FileChanged", (WAKE,)), ("PermissionRequest", (PERMIT,)))
HOOK_SUBCOMMANDS = tuple(sub for _, subs in HOOK_EVENTS for sub in subs)
# The letter reminder is the session report. The hooks for running sessions go in only once the user ticks them
# (swall.hooks), and stay as long as the one that takes handoffs in (HANDOFF) is there.
RUNNING = ("session-start", HANDOFF, "session-end", WAKE, PERMIT)
# How WAKE's command ends, in sh and in PowerShell: a FileChanged hook in the background (asyncRewake) that exits 2
# wakes the session, and so would Python (no such file) and an older main.py (no such subcommand), which exit 2 on
# their own errors. So WAKE exits 75 (session_inbox.RUNG) for that, only 75 becomes 2, and everything else 0. In
# PowerShell the test is inside a quoted word: sh, too, parses it then and exits 0 (_ps_command); written out, sh
# exits 2 on it, a syntax error.
_SH_RUNG = "; [ $? -eq 75 ] && exit 2; exit 0"
_PS_RUNG = "; Invoke-Expression 'if ($LASTEXITCODE -eq 75) { exit 2 }'"
# How a hook without a shell runs main.py (hook_entry): Claude Code starts the Python itself, with this program. As in
# the shells, only WAKE's 75 becomes 2, and it is 0 with main.py gone or an older one that does not know the subcommand.
NO_SHELL = "none"
_RUN = """import runpy, sys
sys.argv, code = sys.argv[1:], 0
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as end:
    code = end.code
except Exception as error:
    print(error, file=sys.stderr)
sys.exit(2 if code == 75 else 0)"""
_RUNS = (_RUN,)   # and every text it had in a version that is out: any other is the user's (_command_text)
_PS_QUOTES = "'‘’‚‛"   # PowerShell takes the typographic single quotes for quotes as well
# Where Claude Code looks for Git Bash when CLAUDE_CODE_GIT_BASH_PATH names none (its install troubleshooting page):
# Git for Windows' default folders, then the Git installation of the git on PATH.
GIT_FOLDERS = (r"C:\Program Files\Git", r"C:\Program Files (x86)\Git")
_BASH_NAMES = ("bash.exe", "sh.exe", "bash", "sh")


def _ps_quote(text):
    # A PowerShell literal string: each quote doubled. sh reads it as one word too (a doubled quote closes and opens).
    return "'" + re.sub(f"([{_PS_QUOTES}])", r"\1\1", text) + "'"


class _NotSure:
    """git_bash where it cannot tell: false, as none."""

    def __bool__(self):
        return False

    def __repr__(self):
        return "NOT_SURE"


NOT_SURE = _NotSure()


def git_bash(environ=None):
    """The Git Bash Claude Code runs a hook in on Windows, found as it finds it, or None (then it runs a hook in
    PowerShell): CLAUDE_CODE_GIT_BASH_PATH when it is an absolute path to a file named bash or sh; else bin/bash.exe
    of Git for Windows in its default folders; else of the Git installation of the first git.exe on PATH, in its cmd/
    or bin/. A Git with no bin/bash.exe, as MinGit (Dot Bridge's own Git is one), has no Git Bash; nor is any other
    bash on PATH Git Bash (System32's starts WSL). Where it is not sure, NOT_SURE, false as none: the first git in
    mingw64/bin (a Git Bash terminal's PATH) of a Git that has bin/bash.exe, as Claude Code may not go up from there
    (a new hook written for sh would then run nowhere; one written for PowerShell names its shell; one already there
    keeps its shell: swall.hooks). Read each time it is asked: installing or removing Git changes it."""
    environ = os.environ if environ is None else environ
    named = environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if named and Path(named).is_absolute() and Path(named).name.lower() in _BASH_NAMES and Path(named).is_file():
        return Path(named)
    for folder in GIT_FOLDERS:
        if (Path(folder) / "bin/bash.exe").is_file():
            return Path(folder) / "bin/bash.exe"
    for directory in environ.get("PATH", "").split(os.pathsep):
        directory = directory.strip().strip('"')
        if not directory or not Path(directory).is_absolute() or not (Path(directory) / "git.exe").is_file():
            continue
        place = Path(directory)
        bash = place.parent / "bin/bash.exe"
        if place.parent.name.lower() in ("mingw64", "mingw32", "clangarm64"):
            return NOT_SURE if (place.parent.parent / "bin/bash.exe").is_file() else None
        return bash if place.name.lower() in ("cmd", "bin") and bash.is_file() else None
    return None


@lru_cache(maxsize=4)
def claude_version(root):
    """Claude Code's version here, as numbers, or None when it cannot be asked (none on PATH: the desktop app brings its
    own): that counts as new. () when it did not answer in time (a busy computer): takes_args. Asked once."""
    from swall import backends, locations, tools
    try:
        config = locations.read_config(locations.config_path(root))   # what it names, and never one from a group's folder
        version = tools.version_of(tools.runner("claude", backends.command_prefix(config, "claude")))
    except subprocess.TimeoutExpired:
        return ()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return version and tuple(map(int, version.split(".")))


def knows_file_changed(root):
    """Whether Claude Code here knows the FileChanged hook (since 2.1.83). Before 2.1.101 it ignored a settings file whole
    for one hook event it did not know, and the user's permission rules in it: an older one gets no WAKE, and its
    sessions take handoffs in at the next prompt; nor PERMIT, whose event came with 2.0.45. Asked only where the hook is
    not there yet (_merge_wake, merge_settings)."""
    version = claude_version(root)
    return not version or version >= (2, 1, 83)


def takes_args(root):
    """Whether Claude Code here starts a hook that has args itself, without a shell (since 2.1.139). Not one that did not
    answer in time: written for a shell a hook works in either, and the next start asks again (swall.hooks.current),
    while one with args is not asked about any more."""
    version = claude_version(root)
    return version is None or version >= (2, 1, 139)


def hook_shell(root):
    """The shell this installation (root) writes its hooks for: "bash" on macOS and Linux (sh). On Windows none
    (NO_SHELL): one Claude Code runs in Git Bash or in PowerShell by the terminal it was opened from (it finds no Git
    Bash from a Git Bash terminal), and a hook written for the one does nothing in the other. For a Claude Code too
    old for that (takes_args), "bash" where it finds Git Bash, which a hook naming no shell runs in, else
    "powershell" (the hook names it: hook_entry)."""
    if os.name != "nt":
        return "bash"
    return NO_SHELL if takes_args(root) else "bash" if git_bash() else "powershell"


def hook_shell_sure(root):
    """Whether hook_shell knows what Claude Code runs a hook in: not where git_bash has to tell and cannot (NOT_SURE)."""
    return os.name != "nt" or takes_args(root) or git_bash() is not NOT_SURE


def entry_shell(entry):
    """The shell a hook entry of this installation's is written for: NO_SHELL with args (_runs_main), "powershell"
    when it names it or is in PowerShell's form (_ps_command), else "bash"."""
    if isinstance(entry, dict) and _runs_main(entry.get("args")):
        return NO_SHELL
    named = isinstance(entry, dict) and entry.get("shell") == "powershell"
    return "powershell" if named or _PS_HOOK.match(_command_text(entry)) else "bash"


def hook_command(root, folder, sub=REPORT, shell=None):
    """The command of a hook this installation writes (sub: its main.py subcommand), for the shell Claude Code runs it
    in (shell: hook_shell's, found now when not given): PowerShell's (hook_entry names it), else sh's; without a shell,
    the text it is known by (_command_text). It runs the installation's own Python (venv_python: the bundled one of a
    portable install). It never exits 2, with which a UserPromptSubmit hook blocks the prompt: with this installation's
    folder deleted by hand it does nothing (without a shell Claude Code says it cannot start it, and goes on); with a
    main.py that does not know sub (an older version after a downgrade), or none, it exits 0 all the same. Only WAKE's
    exits 2, when WAKE says to wake the session (_SH_RUNG)."""
    form = {"powershell": _ps_command, NO_SHELL: _unguarded_command}.get(shell or hook_shell(root), _sh_command)
    return form(root, folder, sub)


def _sh_command(root, folder, sub=REPORT, python=None):
    # Run only while this installation is there; a session report always exits 0 by itself (and was written so before).
    tail = "" if sub == REPORT else _SH_RUNG if sub == WAKE else " || exit 0"
    return f"[ -f {quote_path(root / 'main.py')} ] || exit 0; {_unguarded_command(root, folder, sub, python)}{tail}"


def _unguarded_command(root, folder, sub=REPORT, python=None):
    # The session report as versions before the guard wrote it: still recognised as this installation's, and replaced.
    # python: the interpreter as written (_hook_forms), else root's.
    python = python or venv_python(root)
    return f"{quote_path(python)} -I {quote_path(root / 'main.py')} {sub} --repo {quote_path(folder)}"


def _ps_command(root, folder, sub=REPORT, python=None):
    # PowerShell that sh, too, parses and exits 0 with (should an older Claude Code run it in Git Bash after all): no
    # call operator, braces or parentheses, every path one quoted word, an alias naming the interpreter. A missing
    # interpreter or main.py, or any exit code of it, ends in exit 0 (but for WAKE's one: _PS_RUNG).
    return (f"Set-Alias dotbridge-python {_ps_quote((python or venv_python(root)).as_posix())}; dotbridge-python -I "
            f"{_ps_quote((root / 'main.py').as_posix())} {sub} --repo {_ps_quote(Path(folder).as_posix())}"
            f"{_PS_RUNG if sub == WAKE else ''}; exit 0")


def hook_entry(root, folder, sub=REPORT, shell=None):
    """One hook as it goes into the settings, for the shell found now (hook_shell) unless given. Without one, command is
    the Python and args the rest (_RUN). Only one written for PowerShell names its shell: Claude Code runs a hook naming
    none in Git Bash when it finds one (older versions on Windows always did), where the sh form runs, as this
    installation's session report always has; on Windows without Git Bash it would run it in PowerShell, but
    "shell": "powershell" says so for any version that knows the field.
    (Before Claude Code 2.1.310 that field started PowerShell 7 only, with no fallback to Windows PowerShell: so it is
    not written where Git Bash is.) WAKE runs in the background and wakes the session when it exits 2. PERMIT says
    "onFailure": "continue": on Windows without Git Bash, Claude Code else denies what it was about to ask when such a
    hook fails (one written for a Git Bash that has gone since) or takes too long."""
    shell = shell or hook_shell(root)
    entry = {"type": "command", "command": hook_command(root, folder, sub, shell)}
    if shell == NO_SHELL:
        entry.update(command=venv_python(root).as_posix(), args=[
            "-I", "-c", _RUN, (root / "main.py").as_posix(), sub, "--repo", Path(folder).as_posix()])
    if shell == "powershell":
        entry["shell"] = "powershell"
    if sub == WAKE:
        entry["asyncRewake"] = True
    if sub == PERMIT:
        entry.update(onFailure="continue", timeout=ASK_SECONDS)
    return entry


def hook_groups(root, folder, *, running=True, shell=None):
    """{event: [group, ...]} of the hooks this installation writes into folder: the session report, and with running
    the five for running sessions; an event with none of them is left out."""
    rows = {}
    for event, subs in HOOK_EVENTS:
        entries = [hook_entry(root, folder, sub, shell) for sub in subs if running or sub not in RUNNING]
        if entries:
            rows[event] = _wake_groups(root, folder, *entries) if WAKE in subs else [{"hooks": entries}]
    return {event: groups for event, groups in rows.items() if groups}


def _wake_groups(root, folder, entry):
    """The FileChanged groups with WAKE's entry. A matcher there does two things (Claude Code's hooks page): its parts
    between | are the files to watch, and the whole, a regular expression, picks the hooks to run by the name of the
    file that changed: the bell's path, then its name. (Named with watchPaths instead, the bell is watched no more
    once the session has been in another folder.) A path a regular expression would read otherwise (C++) makes the
    matcher none at all: then one group names the path, with a hook that does nothing, and WAKE's has no matcher, which
    runs for every file watched. One with a | (macOS) cannot be named: no WAKE there, and handoffs are taken in at the
    next prompt."""
    bell = _bell(root, folder)
    if "|" in bell:
        return []
    if re.search(r"[\\^$*+?()\[\]{}]", bell):
        return [{"matcher": bell, "hooks": [{"type": "command", "command": "exit 0"}]}, {"hooks": [entry]}]
    return [{"matcher": f"{bell}|{bell.rpartition('/')[2]}", "hooks": [entry]}]


def _bell(root, folder):
    """The bell of folder in the installation at root (swall.session_inbox.bell_path), as a matcher names it."""
    data = _locations().data_dir(root)
    from swall import session_inbox
    return Path(session_inbox.bell_path(data, folder)).as_posix()


_BELL = re.compile(r"(.+)/handoff/bells/[0-9a-f]{16}/dot-bridge\.bell")


def _bell_root(path):
    """The installation whose bell (_bell) path is, or None. Spelled out here: uninstalling knows its own without
    swall."""
    found = _BELL.fullmatch(path)
    data = Path(found[1]) if found else None
    return data.parent if found and data == _locations().data_dir(data.parent) else None


def _watch_root(group):
    """The installation whose group that only names the bell to watch this is (_wake_groups: a matcher that is nothing
    but its path, a hook that does nothing), or None: a user's own exit 0 under any other matcher is none."""
    matcher, entries = (group.get("matcher"), group.get("hooks")) if isinstance(group, dict) else (None, None)
    if (not isinstance(matcher, str) or not isinstance(entries, list) or not entries
            or any(_command_text(entry) != "exit 0" for entry in entries)):
        return None
    return _bell_root(matcher)


def _hook_forms(root, folder, aliases=()):
    """{subcommand: every command this installation writes, or wrote, for it}: the PowerShell and the sh form (which
    one is written follows the shell found: hook_shell) and, for older versions' hooks, the sh form without the guard;
    for each spelling of the install folder, with the interpreter that spelling has now and the one where this
    installation keeps it (a portable folder moved away from a spelling leaves no runtime/ there to tell by)."""
    live = venv_python(root).relative_to(root)
    return {sub: {form(r, folder, sub, python) for r in (root, root.resolve(), *aliases)
                  for python in {venv_python(r), r / live}
                  for form in (_ps_command, _sh_command, _unguarded_command)} for sub in HOOK_SUBCOMMANDS}


def _hook_commands(root, folder, aliases=()):
    return set().union(*_hook_forms(root, folder, aliases).values())


def _hook_texts(root, folder, aliases=(), parsed=False):
    """How this installation's hooks show in the text of a settings file: each command as written or escaped as JSON;
    without a shell, main.py's path as a string of its own (not of a file that was parsed: its entries tell)."""
    texts = {text for command in _hook_commands(root, folder, aliases)
             for text in (command, json.dumps(command)[1:-1], json.dumps(command, ensure_ascii=False)[1:-1])}
    return texts if parsed else texts | {json.dumps((r / "main.py").as_posix(), ensure_ascii=ascii)
                                         for r in (root, root.resolve(), *aliases) for ascii in (True, False)}


def _runs_main(args):
    """Whether a hook's args are those of an installation's hook without a shell (hook_entry), perhaps with more of the
    user's after them."""
    return (isinstance(args, list) and len(args) > 4 and all(isinstance(arg, str) for arg in args)
            and args[:2] == ["-I", "-c"] and Path(args[3]).name == "main.py" and args[4] in HOOK_SUBCOMMANDS)


def _command_text(entry):
    """What a command hook runs, as text. An installation's without a shell reads as sh would have it
    (_unguarded_command), for _hook_call and _hook_forms; one whose program (_RUN) the user changed, as with commands
    of theirs after it; of another with args, the user's, only the program."""
    if not (isinstance(entry, dict) and entry.get("type", "command") == "command" and isinstance(entry.get("command"), str)):
        return ""
    if not _runs_main(entry.get("args")):
        return entry["command"]
    words = [arg if re.fullmatch("[a-z-]+", arg) else quote_path(Path(arg)) for arg in entry["args"][3:]]
    changed = () if entry["args"][2] in _RUNS else ("&&", "-c")
    return " ".join([quote_path(Path(entry["command"])), "-I", *words, *changed])


def _no_shell_there(hooks, roots):
    """Whether settings' hooks have one of this installation's without a shell: Claude Code here takes those."""
    def rows(value):
        return value if isinstance(value, list) else ()
    return any(entry_shell(entry) == NO_SHELL and _hook_call(_command_text(entry), roots)[0] in roots
               for event, _ in HOOK_EVENTS for group in rows(hooks.get(event)) if isinstance(group, dict)
               for entry in rows(group.get("hooks")))


_PS_WORD = f"'((?:[^{_PS_QUOTES}]|" + "|".join(q + q for q in _PS_QUOTES) + ")*)'"
_PS_HOOK = re.compile(f"Set-Alias dotbridge-python {_PS_WORD}; dotbridge-python -I {_PS_WORD} ([a-z-]+) --repo "
                      f"{_PS_WORD}(?:{re.escape(_PS_RUNG)})?; exit 0")
_PYTHON_NAME = r"(?:py|pythonw?(?:\d+(?:\.\d+)*)?)(?:\.exe)?"


def _hook_call(command, roots):
    """(install folder, subcommand, extended) of a hook command that runs some installation's main.py with one of
    HOOK_SUBCOMMANDS, else (None, None, False). extended: the shell command goes on with commands of its own after it
    (the user's: then it is theirs)."""
    if not any(sub in command for sub in HOOK_SUBCOMMANDS):
        return None, None, False
    found = _PS_HOOK.match(command)
    if found:   # _ps_command's form, perhaps with commands of the user's after it
        python, script = (re.sub(f"([{_PS_QUOTES}])\\1", r"\1", found[i]) for i in (1, 2))
        sub, path = found[3], Path(script)
        if (sub not in HOOK_SUBCOMMANDS or not path.is_absolute() or path.name != "main.py"
                or not re.fullmatch(_PYTHON_NAME, os.path.normcase(Path(python).name))):
            return None, None, False
        return path.parent, sub, found.end() != len(command)
    try:
        args = _sh_words(command)
    except ValueError:
        return None, None, False
    guard = None
    if args[:2] == ["[", "-f"] and args[3:8] == ["]", "||", "exit", "0", ";"]:
        guard, args = args[2], args[8:]   # _sh_command's "run only while the installation is there"
    match args:
        case [script, sub, *tail] if sub in HOOK_SUBCOMMANDS:
            pass
        case ([python, "-I", script, sub, *tail] | [python, script, sub, *tail]) if sub in HOOK_SUBCOMMANDS:
            executable = Path(python)
            if not re.fullmatch(_PYTHON_NAME, os.path.normcase(executable.name)):
                return None, None, False
            if Path(script) == Path("main.py"):
                script = next((r / "main.py" for r in roots if executable == venv_python(r)), script)
        case _:
            return None, None, False
    path = Path(script)
    if not path.is_absolute() or path != path.parent / "main.py" or guard not in (None, script):
        return None, None, False
    # Only check shell metacharacters against the filesystem when quoted literally.
    if any(char in str(path) for char in "$*?[`") and quote_path(path) not in command:
        return None, None, False
    if tail[:1] == ["--repo"] and len(tail) >= 2:
        tail = tail[2:]
    if sub != REPORT and tail == (_sh_words(_SH_RUNG) if sub == WAKE else ["||", "exit", "0"]):
        tail = []   # _sh_command's "never exit 2", and WAKE's one way to
    return path.parent, sub, bool(tail)


def _sh_words(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&`")
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def _report_hook(command, roots):
    """Return the install root and whether the shell command continues after its report (a session report hook)."""
    root, sub, extended = _hook_call(command, roots)
    return (root, extended) if sub == REPORT else (None, False)


def _missing_report(root):
    try:
        return not stat.S_ISREG((root / "main.py").stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return False


def venv_python(root):
    """The installation's own Python, which its hooks run (swall.locations.interpreter: a portable install's,
    else the venv's)."""
    return _locations().interpreter(root)


def invalid_constant(value):
    raise ValueError(_installer_text(f"JSON 含无效的数值：{value}", f"JSON has an invalid number · {value}",
                                     f"JSON に無効な数値があります · {value}"))


def _merge_event(event, groups, entries, forms, roots, path, kept=None):
    """One event's hook groups with this installation's hooks (entries: {subcommand: entry}) in the current form:
    each where its older form was (in a group without a matcher), the missing ones after them, or in a group of their
    own; what the user set on the entry found first (a timeout) stays, its shell as the current form has it. kept:
    {shell: {subcommand: entry}} when the ones there keep the shell they are written for (merge_settings), each
    written in its own shell's current form, the missing ones as entries has them. A hook of another installation
    stays (a stale one, its main.py gone, goes); so does one of this installation with the user's commands after it.
    Returns (groups, whether one of this installation's was there)."""
    merged, placed, home, ours, first, shells = [], [], None, False, {}, {}
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            raise ValueError(_installer_text(f"{event} 条目缺少 hooks 数组", f"A {event} entry has no hooks array",
                                             f"{event} の項目に hooks 配列がありません"))
        for entry in group["hooks"]:
            command = _command_text(entry)
            target, sub, extended = _hook_call(command, roots)
            mine = next((s for s in entries if _same_command(command, forms[s])), None)
            if mine is None and sub in entries and target in roots and not extended:
                mine = sub
            if mine is not None and mine not in first and isinstance(entry, dict):
                first[mine] = {key: value for key, value in entry.items() if key not in _FORM}
                shells[mine] = entry_shell(entry)
    written = {sub: dict(first.get(sub, {}), **(kept or {}).get(shells.get(sub), entries)[sub])
               for sub in entries}
    for group in groups:
        keep = []
        for entry in group["hooks"]:
            command = _command_text(entry)
            target, sub, extended = _hook_call(command, roots)
            mine = next((s for s in entries if _same_command(command, forms[s])), None)
            if mine is None and sub in entries and target in roots and not extended:
                mine = sub
            if mine is not None:
                ours = True
                if mine not in placed and not group.get("matcher"):
                    keep.append(written[mine])
                    placed.append(mine)
                    home = len(merged) if home is None else home
                continue
            if target in roots and extended and sub == REPORT:
                print(_installer_text(f"保留本安装追加了命令的钩子，报告会运行两次：{target}",
                                      f"Keeping this installation's hook with added commands; the report will run twice · {target}",
                                      f"コマンドが追加されたこのインストールのフックを残します。レポートは 2 回実行されます · {target}"))
            elif target in roots and extended:
                print(_installer_text(f"保留本安装追加了命令的 {event} 钩子：{target}",
                                      f"Keeping this installation's {event} hook with added commands · {target}",
                                      f"コマンドが追加されたこのインストールの {event} フックを残します · {target}"))
            elif target in roots:
                pass   # one of this installation's commands under another event, put there by the user: it stays
            elif target is not None:
                if _missing_report(target):
                    if not extended:
                        print(_installer_text(f"移除失效的 {event} 钩子：{target / 'main.py'}",
                                              f"Removing a stale {event} hook · {target / 'main.py'}",
                                              f"無効になった {event} フックを削除します · {target / 'main.py'}"))
                        continue
                    print(_installer_text(f"保留追加了命令的失效钩子：{target / 'main.py'}。请手动核对追加的操作。",
                                          f"Keeping a stale hook with added commands · {target / 'main.py'}. "
                                          "Check the added commands by hand.",
                                          f"コマンドが追加された無効なフックを残します · {target / 'main.py'}。"
                                          "追加された操作を手動で確認してください。"))
                else:
                    print(_installer_text(f"保留其他安装的 {event} 钩子：{target}。如需移除，请在 {path} "
                                          f"的 hooks.{event} 中删除调用 {target / 'main.py'} 的命令条目。",
                                          f"Keeping another installation's {event} hook · {target}. To remove it, "
                                          f"delete the command entry that calls {target / 'main.py'} under "
                                          f"hooks.{event} in {path}.",
                                          f"別のインストールの {event} フックを残します · {target}。削除するには、{path} の "
                                          f"hooks.{event} で {target / 'main.py'} を呼ぶコマンド項目を削除してください。"))
            keep.append(entry)
        if keep or not group["hooks"]:
            merged.append(dict(group, hooks=keep))
    missing = [written[sub] for sub in entries if sub not in placed]
    if missing and home is None:
        merged.append({"hooks": missing})
    elif missing:
        hooks = merged[home]["hooks"]
        last = max(index for index, entry in enumerate(hooks) if any(entry is written[s] for s in placed))
        hooks[last + 1:last + 1] = missing
    return merged, ours


def _merge_wake(groups, root, folder, forms, roots, path, shell, keep_shells=False):
    """The FileChanged groups with WAKE in the current form (_wake_groups), as _merge_event does the other events: its
    groups have matchers of their own, so it stays where it is only in the right one, and is written again there (what
    the user set on it stays; in its own shell's form with keep_shells), else where the first of them was. Hooks the
    user put into one of those groups stay in it, its matcher naming the bell as it is now; no other is touched."""
    groups, _ = _merge_event("FileChanged", groups, {}, forms, roots, path)   # another installation's, as elsewhere

    def mine(entry):
        command = _command_text(entry)
        target, sub, extended = _hook_call(command, roots)
        return _same_command(command, forms[WAKE]) or (sub == WAKE and target in roots and not extended)

    found = next((entry for group in groups for entry in group["hooks"] if mine(entry)), None)
    if found is None and not knows_file_changed(root):
        return groups
    kept = entry_shell(found) if keep_shells and found else NO_SHELL
    entry = hook_entry(root, folder, WAKE, shell if kept == NO_SHELL else kept)
    if found:
        entry = dict({key: value for key, value in found.items() if key not in _FORM}, **entry)
    missing, merged, place = _wake_groups(root, folder, entry), [], None
    for group in groups:
        watched = _watch_root(group)
        first = next((index for index, row in enumerate(group["hooks"]) if mine(row)), None)
        if watched in roots or first is not None:
            place = len(merged) if place is None else place
        if watched is not None:   # this installation's while it is the one written now, another's while that is there
            if group in missing:
                missing.remove(group)
            elif watched in roots or _missing_report(watched):
                continue
        elif first is not None:
            hooks = [row for row in group["hooks"] if not mine(row)]
            right = {"hooks": [entry]} if not group.get("matcher") else {"matcher": group["matcher"], "hooks": [entry]}
            if right in missing:
                missing.remove(right)
                hooks.insert(first, entry)
            elif group.get("matcher"):
                group = dict(group, matcher="|".join(_bell(root, folder) if _bell_root(part) in roots else part
                                                     for part in str(group["matcher"]).split("|")))
            if not hooks:
                continue
            group = dict(group, hooks=hooks)
        merged.append(group)
    place = len(merged) if place is None else place
    merged[place:place] = missing
    return merged


def _running_there(hooks, forms, roots):
    """Whether settings' hooks have this installation's hook that takes handoffs in (HANDOFF, any form of it, no
    command of the user's after it): then the hooks for running sessions are on."""
    groups = hooks.get("UserPromptSubmit") if isinstance(hooks, dict) else None
    for group in groups if isinstance(groups, list) else ():
        for entry in group.get("hooks", ()) if isinstance(group, dict) and isinstance(group.get("hooks"), list) else ():
            command = _command_text(entry)
            target, sub, extended = _hook_call(command, roots)
            if _same_command(command, forms[HANDOFF]) or (sub == HANDOFF and target in roots and not extended):
                return True
    return False


def _only_ours(settings, root, folder, aliases, me):
    """Whether Claude settings (as read) hold this installation's hooks (any spelling of root: aliases) and nothing
    else of anyone's but a BRIDGE_ME of me."""
    stripped, removed = strip_settings(settings, _hook_commands(root, folder, aliases), False,
                                       roots=(root, root.resolve(), *aliases))
    env = stripped.get("env")
    if isinstance(env, dict) and env.get("BRIDGE_ME") == me:
        stripped = dict(stripped, env={k: v for k, v in env.items() if k != "BRIDGE_ME"})
        if not stripped["env"]:
            del stripped["env"]
    return removed and not stripped


def merge_settings(root, folder, me, preview, *, keep_me=False, running=None, aliases=(), keep_shells=False):
    """Merges this installation's hooks (the session report; with running the five for running sessions) in the
    current form (hook_shell; what the user set on an entry, a timeout, stays) and env.BRIDGE_ME into folder's Claude
    settings. keep_me: a BRIDGE_ME of another value already there stays as it is (rewriting the hooks to keep what is
    there). running: the hooks for running sessions too (the user ticked them); None keeps them as they are, written
    again in the current form where the one taking handoffs in is there (_running_there), never added where it is
    not. aliases: other spellings of root its hooks there were written with (through a link, before a portable
    folder moved: recorded, swall.hooks.aliases), each such hook this installation's, written again where it is with
    root's spelling (not kept as another installation's with a second one added). keep_shells: the hooks already
    there keep the shell they are written for (entry_shell; only the install folder and the form are written again),
    the new ones follow hook_shell (swall.hooks: where Git Bash cannot be told)."""
    path = folder / ".claude/settings.local.json"
    shell = hook_shell(root)
    snippet = {"env": {"BRIDGE_ME": me}, "hooks": hook_groups(root, folder, running=bool(running), shell=shell)}
    original = None
    try:
        for item in (path.parent, path):
            if os.path.lexists(item):
                info = item.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError(_installer_text("设置路径含链接", "The settings path contains a link",
                                                     "設定のパスにリンクが含まれています"))
        if path.exists():
            if not path.is_file():
                raise ValueError(_installer_text("需要普通设置文件", "Expected a regular settings file", "通常の設定ファイルが必要です"))
            original = path.read_bytes()
        settings = ({} if original is None else
                    json.loads(original.decode("utf-8-sig"), parse_constant=invalid_constant))
        if not isinstance(settings, dict):
            raise ValueError(_installer_text("需要 JSON 对象", "Expected a JSON object", "JSON オブジェクトが必要です"))
        roots = (root, root.resolve(), *aliases)
        before = _identity_before(settings, me, folder, _hook_commands(root, folder, aliases), roots)
        env = settings.setdefault("env", {})
        hooks = settings.setdefault("hooks", {})
        if not isinstance(env, dict) or not isinstance(hooks, dict):
            raise ValueError(_installer_text("env 和 hooks 必须是对象", "env and hooks must be objects",
                                             "env と hooks はオブジェクトにしてください"))
        forms = _hook_forms(root, folder, aliases)
        running = bool(running) or (running is None and _running_there(hooks, forms, roots))
        snippet["hooks"] = hook_groups(root, folder, running=running, shell=shell)
        for event, subs in HOOK_EVENTS:
            subs = [sub for sub in subs if running or sub not in RUNNING]
            if not subs:
                continue   # none of this installation's hooks to write there: what is there stays as it is
            groups = hooks.setdefault(event, [])
            if not isinstance(groups, list):
                raise ValueError(_installer_text(f"{event} 必须是数组", f"{event} must be an array",
                                                 f"{event} は配列にしてください"))
            if WAKE in subs:
                hooks[event] = _merge_wake(groups, root, folder, forms, roots, path, shell, keep_shells)
                if not hooks[event]:
                    del hooks[event]   # a bell that cannot be named (_wake_groups), and nothing else there
                continue
            entries = {sub: hook_entry(root, folder, sub, shell) for sub in subs}
            by_shell = ({form: {sub: hook_entry(root, folder, sub, form) for sub in subs}
                         for form in ("bash", "powershell")} if keep_shells else None)
            merged, there = _merge_event(event, groups, entries, forms, roots, path, by_shell)
            if PERMIT in subs and not there and not knows_file_changed(root):
                if not groups:
                    del hooks[event]
                continue
            hooks[event] = merged
        kept = keep_me and isinstance(env.get("BRIDGE_ME"), str) and env["BRIDGE_ME"] != me
        if not kept:
            if "BRIDGE_ME" in env and env["BRIDGE_ME"] != me:
                print(_installer_text(f"将更新 Claude 设置中的 BRIDGE_ME 为 {me}", f"Updating BRIDGE_ME in the Claude settings to {me}",
                                      f"Claude 設定の BRIDGE_ME を {me} に更新します"))
            env["BRIDGE_ME"] = me
        content = json.dumps(settings, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    except (ValueError, OSError) as error:
        print(_installer_text(f"警告：{path} 无法自动合并（{error}）。请手动合并以下内容：",
                              f"Warning: {path} cannot be merged automatically ({error}). Merge the following by hand:",
                              f"警告：{path} を自動で統合できません（{error}）。次の内容を手動で統合してください："))
        print(json.dumps(snippet, ensure_ascii=False, indent=2))
        return _installer_text("Claude 设置需要手动合并", "Merge the Claude settings by hand", "Claude 設定を手動で統合してください")
    if preview:
        print(_installer_text(f"Claude 设置合并预览 {path}：\n{content}", f"Claude settings merge preview {path}:\n{content}",
                              f"Claude 設定の統合プレビュー {path}：\n{content}"))
        return _installer_text("已预览 Claude 设置", "Previewed the Claude settings", "Claude 設定をプレビューしました")
    if not kept:
        _remember_identity(root, folder, before, me)
    if running:
        try:
            Path(_bell(root, folder)).parent.mkdir(parents=True, exist_ok=True)   # there for a session that opens next
        except OSError:
            pass   # made when the bell rings (session_inbox.ring)
    if original is None or settings != json.loads(original.decode("utf-8-sig")):
        path.parent.mkdir(exist_ok=True)
        backup = path.with_suffix(".json.bak")
        # Writing the hook again (another form of it, another BRIDGE_ME) keeps the backup made before it first went
        # in: that one, not a copy that already holds this installation's hook, is what the user may want back. A
        # file of that name that is already there is never overwritten either (it may be the user's own). Nor is a
        # backup made of a file that holds this installation's hook and nothing of the user's (written again from
        # where a moved portable folder was): there is nothing in it to want back, and uninstalling would leave it.
        if original is not None and not os.path.lexists(backup) and not _only_ours(
                json.loads(original.decode("utf-8-sig")), root, folder, aliases, me):
            write_settings_file(backup, original)
        write_settings_file(path, content.encode("utf-8"))
    return _installer_text("Claude 设置已合并", "Merged the Claude settings", "Claude 設定を統合しました")


_FORM = ("shell", "args")   # what goes with the form a hook is written in (hook_entry), besides its command


def _same_form(entry, now):
    """Whether a hook in the settings is written as now (hook_entry) is, what the user set on it aside."""
    def form(hook):
        return json.dumps([hook.get(key) for key in ("command", *_FORM)])
    return _same_command(form(entry), {form(now)})


def _same_command(command, ours):
    # Windows 的路径不分大小写；别的平台逐字比较。
    if os.name == "nt":
        return command.casefold() in {c.casefold() for c in ours}
    return command in ours


def strip_settings(settings, commands, drop_identity, *, notice_roots=(), roots=()):
    """去掉本安装合并的钩子（HOOK_EVENTS 里的每一类）：命令与安装器生成的那条（commands 之一）完全相同才算；
    用户在后面接了自己的操作的，原样保留。roots（安装目录的各种写法）：只写铃的路径的那一组（_watch_root）也去掉。
    可选去掉 env.BRIDGE_ME。
    只整理因此变空的容器；用户自己的其他设置原样保留。返回 (新设置, 是否改动)。"""
    data = json.loads(json.dumps(settings))
    changed = False
    hooks = data.get("hooks")
    for event, _ in HOOK_EVENTS if isinstance(hooks, dict) else ():
        if not isinstance(hooks.get(event), list):
            continue
        groups, removed = [], False
        for group in hooks[event]:
            if _watch_root(group) in roots:
                removed = True
                continue
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                keep = []
                for entry in group["hooks"]:
                    command = _command_text(entry)
                    if _same_command(command, commands):
                        continue
                    if notice_roots and _hook_call(command, notice_roots)[0] in notice_roots:
                        print(_installer_text(f"保留仍调用本安装的自定义钩子，请核对：{command}",
                                              f"Keeping a custom hook that still calls this installation. Check it · {command}",
                                              f"このインストールをまだ呼ぶカスタムフックを残します。確認してください · {command}"))
                    keep.append(entry)
                if len(keep) != len(group["hooks"]):
                    removed = True
                    if not keep:
                        continue
                    group = dict(group, hooks=keep)
            groups.append(group)
        if removed:
            changed = True
            if groups:
                hooks[event] = groups
            else:
                del hooks[event]
    if changed and isinstance(hooks, dict) and not hooks:
        del data["hooks"]
    env = data.get("env")
    if drop_identity and isinstance(env, dict) and "BRIDGE_ME" in env:
        changed = True
        del env["BRIDGE_ME"]
        if not env:
            del data["env"]
    return data, changed


def _identity(settings):
    env = settings.get("env") if isinstance(settings, dict) else None
    value = env.get("BRIDGE_ME") if isinstance(env, dict) else None
    return value if isinstance(value, str) else None


# 本安装第一次往某个工作目录写 BRIDGE_ME 时，记下写之前那里的 BRIDGE_ME（升级时跟着数据目录留下）：
# {"folders": [{"folder": 路径, "before": "absent" | "same" | "other" | "unknown", "value": 原值（只有 other 有）,
#               "me": 最近一次写入的值}]}。before 和 value 记下后不再改（只有 same、unknown 在 me 换成别的名字时
# 改写成 other，value 是原来的 me）；收回后删掉这一条，拿不准而留下的除外。
IDENTITY_RECORDS = "claude-identity.json"   # in the data folder; uninstall_mac.sh looks for this name
IDENTITY_STATES = ("absent", "same", "other", "unknown")


def identity_records(root):
    return _locations().data_dir(root) / IDENTITY_RECORDS


def portable_paths(path, value, loading):
    """A data file's paths as the portable layout stores them (inside the install folder: relative to it, so that
    the folder can be moved); as they are elsewhere, and where swall cannot be imported."""
    try:
        from swall.portable import paths
    except ImportError:
        return value
    return paths(path, value, loading=loading)


def _load_identity_records(root):
    """记录的条目列表：文件不在时是空列表；读不了或格式不对时是 None（那就不写，也当没有记录）。"""
    path = identity_records(root)
    try:
        data = portable_paths(path, json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=invalid_constant),
                              True)
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError):
        return None
    folders = data.get("folders") if isinstance(data, dict) else None
    if not isinstance(folders, list) or not all(
            isinstance(r, dict) and isinstance(r.get("folder"), str) and r.get("before") in IDENTITY_STATES
            and isinstance(r.get("me"), str) and (r["before"] != "other" or "value" in r) for r in folders):
        return None
    return folders


def _save_identity_records(root, folders):
    path = identity_records(root)
    if not folders:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(portable_paths(path, {"folders": folders}, False), ensure_ascii=False, indent=2,
                         allow_nan=False) + "\n"
    write_settings_file(path, content.encode("utf-8"))


def _identity_record(folders, folder):
    key = os.path.normcase(os.path.normpath(str(folder)))
    return next((r for r in folders or () if os.path.normcase(os.path.normpath(r["folder"])) == key), None)


def _remember_identity(root, folder, before, me):
    """merge_settings 写 BRIDGE_ME 之前：这个文件夹还没有记录时记下 before；已有记录时只跟着改 me。
    记着“原来就是这个值”或“不知道”的，原来那个值就是记录里的 me：换成别的名字时改记成“原来是别的值”，
    收回时放回它，不把本安装后写的名字留下。"""
    folders = _load_identity_records(root)
    if folders is None:
        return
    record = _identity_record(folders, folder)
    if record is None:
        folders.append({"folder": str(folder), **before, "me": me})
    elif record["me"] != me:
        if record["before"] in ("same", "unknown"):
            record.update(before="other", value=record["me"])
        record["me"] = me
    else:
        return
    _save_identity_records(root, folders)


def forget_identity(root, folder):
    """收回之后（或文件夹里已没有本安装的东西时）删掉这个文件夹的记录。"""
    folders = _load_identity_records(root)
    record = _identity_record(folders, folder)
    if record is not None:
        folders.remove(record)
        _save_identity_records(root, folders)


def _added_here(settings, removed, me, folder):
    """没有记录时，能否确定 BRIDGE_ME（等于 me）是本安装加的。只看这次确实去掉了本安装钩子的文件，先看安装器
    留下的备份（合并前的原件）：备份里没有 BRIDGE_ME，或是别的值（合并把它改成了 me），才算；备份里也是 me
    （使用者自己写的也是这样）、读不了、是链接都拿不准。没有备份（合并前没有这个文件）时，去掉本安装的钩子后
    只剩 env.BRIDGE_ME 才算。settings 是已去掉本安装钩子的设置。"""
    if not removed:
        return False
    backup = folder / ".claude/settings.local.json.bak"
    try:
        info = backup.lstat()
    except FileNotFoundError:
        return settings == {"env": {"BRIDGE_ME": me}}
    except OSError:
        return False
    try:
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        saved = json.loads(backup.read_bytes().decode("utf-8-sig"), parse_constant=invalid_constant)
    except (OSError, ValueError, RecursionError):
        return False
    env = saved.get("env", {}) if isinstance(saved, dict) else None
    return isinstance(env, dict) and env.get("BRIDGE_ME") != me


def _identity_before(settings, me, folder, commands, roots):
    """merge_settings 写入之前，这个文件夹里 BRIDGE_ME 的状态。已经等于 me、又带着本安装的钩子时，
    多半是以前的版本写的：能确定是本安装加的记成原来没有，否则记成不知道，不当成原来就有。"""
    env = settings.get("env")
    if not isinstance(env, dict) or "BRIDGE_ME" not in env:
        return {"before": "absent"}
    if env["BRIDGE_ME"] != me:
        return {"before": "other", "value": env["BRIDGE_ME"]}
    stripped, removed = strip_settings(settings, commands, False, roots=roots)
    if not removed:
        return {"before": "same"}
    return {"before": "absent" if _added_here(stripped, removed, me, folder) else "unknown"}


def reclaim_identity(root, folder, settings, me, removed):
    """收回本安装写进 folder 的 env.BRIDGE_ME。卸载、解除关联、更换文件夹和移除群都用它。
    settings 是已去掉本安装钩子的设置，removed 表示这次去掉了钩子；me 是配置里的身份，没有记录时用。
    有记录时照记录：现值不是本安装最近写的那个（使用者后来改过）就不动；原来没有就删，原来就是这个值就留，
    原来是别的值就改回。没有记录、文件里也没有本安装的钩子时不动（看不出是谁写的，也不提）；没有记录或记着
    不知道时，只在 _added_here 能确定时删。
    返回 (新设置, 动作)：动作是 None（不动）、"delete"、"restore" 或 "uncertain"（拿不准，留着）。"""
    data = json.loads(json.dumps(settings))
    env = data.get("env")
    if not isinstance(env, dict) or "BRIDGE_ME" not in env:
        return data, None
    record = _identity_record(_load_identity_records(root), folder)
    if record is None and not removed:
        return data, None
    if env["BRIDGE_ME"] != (record["me"] if record else me):
        return data, None
    before = record["before"] if record else "unknown"
    if before == "unknown":
        if not _added_here(data, removed, env["BRIDGE_ME"], folder):
            return data, "uncertain"
        before = "absent"
    if before == "same":
        return data, None
    if before == "other":
        env["BRIDGE_ME"] = record["value"]
        return data, "restore"
    del env["BRIDGE_ME"]
    if not env:
        del data["env"]
    return data, "delete"


def _identity_hint(root, folder, path):
    """自动收回不了时（链接、读不懂）：按记录说该怎么手动处理 BRIDGE_ME；没有可说的就是空串。"""
    record = _identity_record(_load_identity_records(root), folder)
    if record and record["before"] == "absent":
        hint = _installer_text(f"{path} 中的 env.BRIDGE_ME 是本安装加的，也请删掉",
                               f"The env.BRIDGE_ME in {path} was added by this installation. Delete it too",
                               f"{path} の env.BRIDGE_ME はこのインストールが追加したものです。これも削除してください")
    elif record and record["before"] == "other":
        value = json.dumps(record["value"], ensure_ascii=False)
        hint = _installer_text(f"{path} 中的 env.BRIDGE_ME 原来是 {value}，请改回",
                               f"The env.BRIDGE_ME in {path} was {value} before. Set it back",
                               f"{path} の env.BRIDGE_ME は元は {value} でした。元に戻してください")
    else:
        return ""
    return _installer_text("；", "; ", "。") + hint


def unmerge_settings(root, folder, me, preview, *, aliases=()):
    """撤销 merge_settings：卸载、解除关联和更换文件夹时调用。返回一行说明。
    me：配置里这个文件夹的身份（没有记录时收回 BRIDGE_ME 要用，见 reclaim_identity）。
    aliases：安装目录的其他写法（例如解析链接前的路径），安装时可能用它生成了钩子命令。"""
    path = folder / ".claude/settings.local.json"
    backup = path.with_suffix(".json.bak")
    commands, roots = _hook_commands(root, folder, aliases), (root, root.resolve(), *aliases)
    for item in (path.parent, path, backup):
        if os.path.lexists(item):
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return _installer_text(f"警告：{item} 是链接，未自动清理，请手动检查",
                                       f"Warning: {item} is a link and was not cleaned up automatically. Check it by hand",
                                       f"警告：{item} はリンクのため自動では片付けていません。手動で確認してください"
                                       ) + _identity_hint(root, folder, path)
    notes = []
    current = None
    installed_me = None
    action = None
    if path.is_file():
        try:
            settings = json.loads(path.read_bytes().decode("utf-8-sig"), parse_constant=invalid_constant)
            if not isinstance(settings, dict):
                raise ValueError(_installer_text("需要 JSON 对象", "Expected a JSON object", "JSON オブジェクトが必要です"))
        except (ValueError, OSError) as error:
            return _installer_text(f"警告：{path} 无法解析（{error}），未自动清理；请手动删掉其中指向 {root} 的钩子"
                                   f"（{'、'.join(event for event, _ in HOOK_EVENTS)} 下的）",
                                   f"Warning: {path} cannot be parsed ({error}) and was not cleaned up automatically. "
                                   f"Delete the hooks in it that point to {root} (under "
                                   f"{', '.join(event for event, _ in HOOK_EVENTS)}) by hand",
                                   f"警告：{path} を解析できないため（{error}）、自動では片付けていません。"
                                   f"その中の {root} を指すフック（{'、'.join(event for event, _ in HOOK_EVENTS)} の下）を"
                                   "手動で削除してください"
                                   ) + _identity_hint(root, folder, path)
        installed_me = _identity(settings)
        current, removed = strip_settings(settings, commands, False, notice_roots=roots, roots=roots)
        current, action = reclaim_identity(root, folder, current, me, removed)
        if not removed and action in (None, "uncertain"):
            notes.append(_installer_text(f"{path}：没有本安装合并的项", f"{path} · nothing merged by this installation",
                                         f"{path} · このインストールが統合した項目はありません"))
        elif not current:
            notes.append(_installer_text(f"删除 {path}（去掉本安装合并的项后为空）",
                                         f"Deleting {path} (empty without the items merged by this installation)",
                                         f"{path} を削除します（このインストールが統合した項目を除くと空になります）"))
            if not preview:
                path.unlink()
        else:
            if action == "delete" and not removed:
                notes.append(_installer_text(f"从 {path} 去掉本安装加的 BRIDGE_ME",
                                             f"Removing the BRIDGE_ME this installation added from {path}",
                                             f"{path} から、このインストールが追加した BRIDGE_ME を削除します"))
            elif action == "delete":
                notes.append(_installer_text(f"从 {path} 去掉本安装合并的项和 BRIDGE_ME",
                                             f"Removing the items merged by this installation and BRIDGE_ME from {path}",
                                             f"{path} から、このインストールが統合した項目と BRIDGE_ME を削除します"))
            elif action == "restore" and not removed:
                value = json.dumps(current["env"]["BRIDGE_ME"], ensure_ascii=False)
                notes.append(_installer_text(f"把 {path} 中的 BRIDGE_ME 改回原来的 {value}",
                                             f"Setting BRIDGE_ME in {path} back to {value}",
                                             f"{path} の BRIDGE_ME を元の {value} に戻します"))
            elif action == "restore":
                value = json.dumps(current["env"]["BRIDGE_ME"], ensure_ascii=False)
                notes.append(_installer_text(f"从 {path} 去掉本安装合并的项，BRIDGE_ME 改回原来的 {value}",
                                             f"Removing the items merged by this installation from {path} and setting "
                                             f"BRIDGE_ME back to {value}",
                                             f"{path} から、このインストールが統合した項目を削除し、BRIDGE_ME を元の {value} "
                                             "に戻します"))
            else:
                notes.append(_installer_text(f"从 {path} 去掉本安装合并的项",
                                             f"Removing the items merged by this installation from {path}",
                                             f"{path} から、このインストールが統合した項目を削除します"))
            if not preview:
                content = json.dumps(current, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
                write_settings_file(path, content.encode("utf-8"))
        if action == "uncertain":
            notes.append(_installer_text(f"保留 {path} 中的 BRIDGE_ME（{installed_me}）：无法确认是 Dot Bridge 加的。"
                                         "不需要时请自己删掉该文件中的 env.BRIDGE_ME",
                                         f"Keeping BRIDGE_ME ({installed_me}) in {path}: Dot Bridge cannot confirm that "
                                         "it added it. If you no longer need it, delete env.BRIDGE_ME from that file "
                                         "yourself",
                                         f"{path} の BRIDGE_ME（{installed_me}）を残します。Dot Bridge が追加したものか"
                                         "確認できません。不要であれば、そのファイルの env.BRIDGE_ME をご自身で削除してください"))
    if backup.is_file():
        try:
            saved = json.loads(backup.read_bytes().decode("utf-8-sig"), parse_constant=invalid_constant)
            # 身份也要对得上：安装前若是别的 BRIDGE_ME、收回后又没改回它，这份备份是唯一的记录，不能删。
            redundant = (isinstance(saved, dict) and strip_settings(saved, commands, True, roots=roots)[0]
                         == strip_settings(current or {}, commands, True, roots=roots)[0]
                         and _identity(saved) in (None, installed_me, _identity(current)))
        except (ValueError, OSError):
            redundant = False
        if redundant:
            notes.append(_installer_text(f"删除安装器留下的备份 {backup}（与现有设置相同，只差本安装的项）",
                                         f"Deleting the installer's backup {backup} (the same as the current settings "
                                         "apart from this installation's items)",
                                         f"インストーラーが残したバックアップ {backup} を削除します（このインストールの項目"
                                         "以外は現在の設定と同じです）"))
            if not preview:
                backup.unlink()
        else:
            notes.append(_installer_text(f"保留 {backup}：它和现有设置不同，可能含你自己的改动，请自行核对后删除",
                                         f"Keeping {backup}: it differs from the current settings and may hold your own "
                                         "changes. Check it and delete it yourself",
                                         f"{backup} を残します。現在の設定と異なり、ご自身の変更が含まれている可能性があります。"
                                         "確認してからご自身で削除してください"))
    if not preview and action != "uncertain":
        # 拿不准而留下的，记录也留着：重装后再合并时不会把它当成“原来就是这个值”。
        forget_identity(root, folder)
    return (_installer_text("；", "; ", "。").join(notes)
            or _installer_text(f"{path}：不存在，跳过", f"{path} · does not exist, skipped", f"{path} · ありません。スキップします"))


def hook_folder(root, entry, *, uninstall=False):
    # Older installs wrote hooks at path. Never create new ones there implicitly.
    value = entry.get("workdir")
    if uninstall and "workdir" not in entry and entry.get("scope") != "bridge":
        value = entry.get("path")
    if not isinstance(value, str) or not value.strip():
        return None
    folder = configured_path(root, value)
    if folder.is_relative_to(_locations().data_dir(root).resolve()) or root.resolve().is_relative_to(folder):
        return None
    return folder


def _startup_residue(root, preview):
    """Only remove an old Startup link whose target and arguments identify this install."""
    if os.name != "nt" or not os.getenv("APPDATA"):
        return []
    path = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Dot Bridge.lnk"
    if not os.path.lexists(path):
        return []
    try:
        if path.resolve() != path or not path.is_file():
            raise ValueError(_installer_text("无法核实快捷方式归属", "Could not verify shortcut ownership",
                                             "ショートカットの作成元を確認できません"))
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = ("$l=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DB_LINK);"
                  "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                  "ConvertTo-Json -Compress @($l.TargetPath,$l.Arguments)")
        raw = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
                             env=dict(os.environ, DB_LINK=str(path)), capture_output=True, check=True,
                             timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        target, args = json.loads(raw.decode("utf-8-sig"))
        if Path(target) == _locations().venv_python(root, windowed=True, platform="win32"):
            owned = args in (f'-I "{root / "main.py"}" tray', f'-I "{root / "main.py"}" review')
        else:
            owned = Path(target) == root / "Dot Bridge.exe" and args in ("", "tray")
        if not owned:
            raise ValueError(_installer_text("快捷方式不属于本安装或参数已修改，已保留",
                                             "Kept a shortcut for another installation or with modified arguments",
                                             "別のインストール用、または引数が変更されたショートカットを残しました"))
        print(_installer_text(f"移除启动快捷方式 {path}", f"Removing startup shortcut {path}",
                              f"スタートアップのショートカット {path} を削除します"))
        if not preview:
            path.unlink()
            if os.path.lexists(path):
                raise OSError(_installer_text("快捷方式仍在", "The shortcut remains", "ショートカットが残っています"))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return [dict(path=str(path), reason=str(error))]
    return []


def _workdir_hooks():
    """swall.hooks, which writes into and takes back from the working folders and the global AI instruction files
    (and keeps what it writes out of Git); None when this installation's swall cannot be imported (uninstalling still
    takes back the settings)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from swall import hooks
    except Exception:
        return None
    return hooks


def _hook_left(root, folder, aliases):
    """Why this installation's hook is still in folder's Claude settings after taking it back, or None: the hook as
    it writes it (one the user added commands to is theirs), or settings it could not read, parse or write through a
    link that name it."""
    path = folder / ".claude/settings.local.json"
    try:
        if not path.is_file():
            return None
        raw = path.read_bytes()
        linked = any(os.path.lexists(item) and (stat.S_ISLNK(item.lstat().st_mode) or getattr(
            item.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT) for item in (path.parent, path))
    except OSError as error:
        return str(error)
    remains = _installer_text("本安装的钩子仍在", "This installation's hooks remain", "このインストールのフックが残っています")
    try:
        settings = json.loads(raw.decode("utf-8-sig"), parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        settings = None
    if isinstance(settings, dict) and not linked:
        return remains if strip_settings(settings, _hook_commands(root, folder, aliases), False,
                                         roots=(root, root.resolve(), *aliases))[1] else None
    text, forms = raw.decode("utf-8-sig", "replace").replace("\\/", "/"), _hook_texts(root, folder, aliases)
    if os.name == "nt":
        text, forms = text.casefold(), {form.casefold() for form in forms}
    return remains if any(form in text for form in forms) else None


def unmerge_all(root, preview, aliases=(), *, portable=False):
    """Takes back what this installation wrote outside its folder, for every kind of uninstall (the portable app, the
    Windows and macOS scripts): through swall.hooks, the hooks and BRIDGE_ME in each working folder (linked, or
    recorded: one a group was left or unlinked from), CLAUDE.local.md, the sections in the global AI instruction
    files, and the exclude lines added for them; what still waits for a running session is taken back. Prints what it
    does. Returns what is left that has to be done by hand
    before the installation goes (the hook still in settings that are a link or cannot be read, parsed or written; a
    section it could not take out): a backup kept because it differs from the settings, BRIDGE_ME it cannot tell is
    its own and exclude lines kept for files still there are only said. portable: the Windows portable app, which has
    no old Startup link."""
    residue = [] if portable else _startup_residue(root, preview)
    hooks = _workdir_hooks()
    recorded_here = _locations().data_dir(root) / "hook_folders.json"
    if hooks is None and recorded_here.is_file():
        # Without swall.hooks the sections in CLAUDE.local.md and the global AI files and the exclude lines stay; their
        # record goes with the data folder: say so, and what it holds, while it is still there.
        print(_installer_text(f"警告：无法载入 swall.hooks，CLAUDE.local.md 和全局 AI 说明文件里 Dot Bridge 写的段落、"
                              f"Git 排除文件里它加的行没有撤掉。记录在 {recorded_here}（内容见下），请手动删掉："
                              "<!-- BEGIN Dot Bridge --> 与 <!-- END Dot Bridge --> 之间的内容和 lines 里的行",
                              f"Warning: swall.hooks cannot be loaded, so the sections Dot Bridge wrote in CLAUDE.local.md "
                              f"and the global AI instruction files and the lines it added to Git exclude files were "
                              f"not taken back. They are recorded in {recorded_here} (shown below). Delete by hand what "
                              f"is between <!-- BEGIN Dot Bridge --> and <!-- END Dot Bridge --> and the lines listed "
                              f"under lines",
                              f"警告：swall.hooks を読み込めないため、CLAUDE.local.md とグローバルな AI 説明ファイルに "
                              f"Dot Bridge が書いた説明と、Git の除外ファイルに追加した行を元に戻していません。記録は "
                              f"{recorded_here} にあります（内容は下記）。<!-- BEGIN Dot Bridge --> と "
                              f"<!-- END Dot Bridge --> の間と、lines にある行を手動で削除してください"))
        try:
            print(recorded_here.read_bytes().decode("utf-8-sig", "replace"))
        except OSError as error:
            print(error)
    registry = _locations().data_dir(root) / "projects.json"
    if registry.is_file():
        try:
            for key in json.loads(registry.read_bytes()).get("created", {}):
                print(_installer_text("你的 GitHub 项目仓库（保留）", "Your project repositories on GitHub (kept)",
                                      "GitHub のプロジェクトリポジトリを残します"), key)
        except (ValueError, OSError) as error:
            # Only said: nothing of it is outside the installation (the repositories on GitHub are kept anyway).
            print(_installer_text(f"无法读取 {registry}（{error}）：你在 GitHub 上的项目仓库保留",
                                  f"Cannot read {registry} ({error}); your project repositories on GitHub are kept",
                                  f"{registry} を読み取れません（{error}）。GitHub のプロジェクトリポジトリは残します"))
    try:
        path = _locations().config_path(root)
        data = portable_paths(path, json.loads(path.read_text("utf-8-sig")), True)
    except FileNotFoundError:
        data = {}   # no configuration: no folder is linked
    except (OSError, ValueError) as error:
        residue.append(dict(path=str(_locations().config_path(root)), reason=str(error)))
        data = {}   # the recorded folders are still taken back
    folders = set()

    def take_back(folder, me, linked):
        key = os.path.normcase(os.path.normpath(str(folder)))
        if key in folders:
            return
        folders.add(key)
        if hooks is None:
            print(unmerge_settings(root, folder, me, preview, aliases=aliases))
        else:
            # A folder still linked keeps its record: installing over the kept files writes the hook again.
            for line in hooks.remove(root, folder, me, preview=preview, aliases_given=aliases, keep=linked):
                print(line)
        reason = None if preview else _hook_left(root, folder, (*aliases, *(hooks.aliases(root, folder) if hooks
                                                                              else ())))
        if reason:
            residue.append(dict(path=str(folder / ".claude/settings.local.json"), reason=reason))

    for entry in data.get("repos", []):
        if isinstance(entry, dict):
            folder = hook_folder(root, entry, uninstall=True)
            if folder:
                me = entry.get("me")
                take_back(folder, me if isinstance(me, str) else None, True)
    # 不再关联、但本安装写过 BRIDGE_ME 或钩子的文件夹（例如退群时没能收回的）也一并收回。
    recorded = [(Path(r["folder"]), r["me"]) for r in _load_identity_records(root) or ()]
    recorded += [(folder, None) for folder in (hooks.folders(root) if hooks else ())]
    for folder, me in recorded:
        if (not folder.is_absolute() or not folder.is_dir()
                or folder.resolve().is_relative_to(_locations().data_dir(root).resolve())
                or root.resolve().is_relative_to(folder)):
            continue
        take_back(folder, me, False)
    if not preview:
        _withdraw_deliveries(root)
    if hooks is not None:
        # CLAUDE.local.md in the working folders and the sections in the global AI instruction files.
        residue += hooks.clear(root, preview=preview)
    # Exclude lines that stay because the files they keep out of Git are still there: say which and why, as they
    # outlive the installation's data (removing the files deletes their record).
    for exclude, lines, folder in (hooks.left_in_git(root) if hooks and not preview else ()):
        shown = ", ".join(lines)
        print(_installer_text(f"保留 {exclude} 里 Dot Bridge 加的忽略规则（{shown}）：{folder} 里还有对应的文件，"
                              "留着这些规则它们才不会出现在 git status 里。不需要时请自己删掉这几行",
                              f"Keeping the ignore rules Dot Bridge added in {exclude} ({shown}): {folder} still has "
                              "the files they name, and the rules keep them out of git status. Delete those lines "
                              "yourself once you no longer need them",
                              f"{exclude} に Dot Bridge が追加した除外ルール（{shown}）を残します。{folder} に対応する"
                              "ファイルがまだあり、git status に出ないようにするためです。不要になったら、これらの行を"
                              "ご自身で削除してください"))
    return residue


def _withdraw_deliveries(root):
    """Uninstalling, the files kept or not: what still waits for a running session leaves the inbox at once
    (swall.session_inbox.withdraw_folder), so that no session takes it in should the hooks come back (installing over
    the kept files writes them again); the app settles it as taken back then, with no notice."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from swall import session_inbox
        data = _locations().data_dir(root)
        count = sum(not (session_inbox.read(session_inbox.left(data, name, "off")) or {}).get("moved")   # one only tells
                    for name in session_inbox.withdraw_folder(data))
    except Exception:
        return   # an older or broken swall: nothing of it waits, or nothing can be done here
    if count:
        print(_installer_text(f"撤回了 {count} 份还没被会话领取的交接单", f"Took back {count} handoff(s) no session had picked up",
                              f"セッションがまだ受け取っていない引き継ぎを {count} 件取り消しました"))


def report_setup(root, config, *, preview, hooks=True, check=True):
    backend = config["ai_backend"]
    if hooks:
        # Keep what is there (swall.hooks.sync): a folder with this installation's hook has it again in the current
        # form, kept out of Git; one without it, the user's choice, stays without it, whatever the backend is.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from swall import hooks as workdir_hooks
        for line in workdir_hooks.sync(root, config, preview=preview):
            print(line)
    if not check:
        return
    ok = True
    if not preview:
        try:
            ok = subprocess.run([str(venv_python(root)), "-I", str(root / "main.py"),
                                 "selftest", "--install"], cwd=root).returncode == 0
        except OSError as error:
            print(_installer_text(f"无法运行自检：{error}", f"Cannot run the self-test · {error}",
                                  f"自己テストを実行できません · {error}"), file=sys.stderr)
            ok = False
    print(_installer_text("干跑汇总", "Dry run summary", "プレビューの概要") if preview else
          _installer_text("安装汇总", "Installation summary", "インストールの概要"))
    if backend in CLI_BACKENDS:
        path = config.get(backend + '_path', '')
        print(_installer_text(f"{backend} 路径：{path}", f"{backend} path · {path}", f"{backend} のパス · {path}"))
    elif backend == "none":
        print(_installer_text("先跳过 AI 分析，本地检查照常运行。可在安装引导或设置中选择后端。",
                              "Skipping AI analysis for now; local checks run as usual. Choose a backend in Setup or Settings.",
                              "AI 分析はいったんスキップし、ローカルのチェックは通常どおり実行します。"
                              "バックエンドはセットアップまたは設定で選べます。"))
    else:
        print(_installer_text(f"AI 后端：{backend}", f"AI backend · {backend}", f"AI バックエンド · {backend}"))
    if not config["repos"]:
        print(_installer_text("打开 Dot Bridge，选择“添加群组”加入群聊。", 'Open Dot Bridge and choose "Add group" to join a group chat.',
                              "Dot Bridge を開き、「グループを追加」を選んでグループチャットに参加してください。"))
    elif backend not in ("none", "claude"):
        print(_installer_text("每次开始新会话时，请对助手说“看看群聊”。",
                              'At the start of each new session, say "check the group chat" to your assistant.',
                              "新しいセッションを始めるたびに、アシスタントに「グループチャットを見て」と伝えてください。"))
    if not ok:
        raise ValueError(_installer_text("自检未通过，请按上面的提示修正后重跑安装",
                                         "The self-test failed. Fix the problems shown above and run the installation again",
                                         "自己テストに失敗しました。上の表示に従って修正してから、インストールをやり直してください"))


def snapshot_archive(git, sha, *paths):
    raw = git("archive", "--format=zip", sha, "--", *paths)
    return zipfile.ZipFile(io.BytesIO(raw))


def unchanged_docs(repo, destination, prefix):
    """只撤掉与原安装提交逐字节相同的普通文件；链接和无法核实的文件留在原处。"""
    if repo is None:
        return
    try:
        sha = (destination / "installed_commit.txt").read_text("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
            return
        git = git_command(repo, destination)
    except (OSError, UnicodeError):
        return
    for name in NOT_INSTALLED:
        root = destination / name
        if not os.path.lexists(root):
            continue
        try:
            archive = snapshot_archive(git, sha + "^{commit}", prefix + name)
        except (OSError, subprocess.CalledProcessError, zipfile.BadZipFile):
            continue
        with archive:
            pending = [root]
            while pending:
                path = pending.pop()
                entry = prefix + path.relative_to(destination).as_posix()
                try:
                    info = path.lstat()
                    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        archive.getinfo(entry + "/")  # Skip user-added directories wholesale.
                        pending.extend(path.iterdir())
                    elif stat.S_ISREG(info.st_mode):
                        old = archive.getinfo(entry)
                        if (not stat.S_ISLNK(old.external_attr >> 16) and info.st_size == old.file_size
                                and path.read_bytes() == archive.read(old)):
                            yield path
                except (OSError, KeyError, zipfile.BadZipFile):
                    continue


def publish(stage, destination, backup, repo, prefix):
    """Restore the previous code if Windows refuses a replacement (e.g. a locked file).
    Retired files stay in backup until the staged replacements succeed."""
    replaced = []
    retired_dirs = set()
    try:
        for target in unchanged_docs(repo, destination, prefix):
            name = target.relative_to(destination)
            previous = backup / name
            previous.parent.mkdir(parents=True, exist_ok=True)
            target.rename(previous)
            replaced.append(target)
            retired_dirs.update(parent for parent in name.parents if parent != Path("."))
        for source in sorted(stage.iterdir()):
            target = destination / source.name
            if os.path.lexists(target):
                target.rename(backup / target.name)
            replaced.append(target)
            source.rename(target)
    except OSError:
        for target in reversed(replaced):
            if target.exists():
                target.rename(stage / target.name)
            previous = backup / target.relative_to(destination)
            if previous.exists():
                previous.rename(target)
        raise
    for directory in sorted(retired_dirs, key=lambda path: len(path.parts), reverse=True):
        try:
            (destination / directory).rmdir()
        except OSError:
            pass  # Includes directories that still contain user files.


def archive_prefix(tree):
    return "" if tree == "." else tree + "/"


def release_entries(archive, tree, include=None):
    """Select release files from the commit archive, including on older bytecode-tracking revisions."""
    files = {}
    dirs = set()
    prefix = archive_prefix(tree)
    excluded = {".gitignore", "config.json", "data", "venv", "tests", "tools", "installed_commit.txt", ".install.lock", MARKER,
                *(name.lower() for name in NOT_INSTALLED)}
    is_reserved = getattr(os.path, "isreserved", lambda name: Path(name).is_reserved())
    for member in archive.infolist():
        if not member.filename.startswith(prefix):
            continue
        path = Path(member.filename[len(prefix):])
        if not path.parts or path.parts[0].lower() in excluded or (include is not None and path.parts[0] not in include):
            continue
        if any(part.lower() == "__pycache__" for part in path.parts) or path.suffix.lower() in (".pyc", ".pyo"):
            continue
        if (path.anchor or ".." in path.parts or any(
            p.endswith((".", " ")) or ":" in p or is_reserved(p) for p in path.parts
        ) or stat.S_ISLNK(member.external_attr >> 16)):
            raise ValueError(_installer_text(f"不支持的归档路径：{member.filename}", f"Unsupported archive path · {member.filename}",
                                             f"対応していないアーカイブのパスです · {member.filename}"))
        dirs.update(path.parents)
        if member.is_dir():
            dirs.add(path)
        else:
            files[path] = member
    return files, dirs


def extract_release(archive, files, dirs, stage):
    for path in sorted(dirs):
        (stage / path).mkdir(exist_ok=True)
    for path, member in files.items():
        target = stage / path
        with archive.open(member) as source, target.open("wb") as output:
            shutil.copyfileobj(source, output)
        if os.name != "nt" and (member.external_attr >> 16) & stat.S_IXUSR:
            target.chmod(target.stat().st_mode | stat.S_IXUSR)


def program_archive(repo, sha, tree, include, root=None):
    """Restrict git archive itself, including when the program is at the repository root."""
    git = git_command(repo, root)
    prefix = archive_prefix(tree)
    obj = sha if not prefix else f"{sha}:{tree}"
    names = git("ls-tree", "-z", "--name-only", obj).split(b"\0")
    paths = [prefix + name for name in include if name.encode() in names]
    if not paths:
        raise ValueError(_installer_text("提交中没有程序文件", "The commit has no program files",
                                         "コミットにプログラムファイルがありません"))
    return snapshot_archive(git, sha, *paths)


def extracted_archive(source, include):
    """Feed a standalone release through the same validation and staging as a Git snapshot."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        pending = [source / name for name in include if os.path.lexists(source / name)]
        while pending:
            path = pending.pop()
            if path.name.lower() == "__pycache__" or path.suffix.lower() in (".pyc", ".pyo"):
                continue
            if _plain_entry(path, stat.S_ISDIR):
                pending.extend(path.iterdir())
            elif _plain_entry(path, stat.S_ISREG):
                archive.write(path, path.relative_to(source))
            else:
                raise ValueError(_installer_text(f"不支持的发行文件或链接：{path}", f"Unsupported release file or link · {path}",
                                                 f"対応していないリリースファイルまたはリンクです · {path}"))
    return zipfile.ZipFile(buffer)


def stage_mac_release(repo, sha, source, stage, include, root=None):
    tree = source.relative_to(repo).as_posix()
    with program_archive(repo, sha, tree, include, root) as archive:
        files, dirs = release_entries(archive, tree, set(include))
        extract_release(archive, files, dirs, stage)


def install(source, destination, revision, dry_run, backend="none", *, desktop=False, transaction=None):
    source = source.resolve()
    repo = next((p for p in (source, *source.parents) if (p / ".git").exists()), None)
    # Match the path spelling passed by PowerShell to --finish, including junctions.
    requested_destination = destination.absolute()
    destination = destination.resolve()
    origin = repo or source
    if destination.is_relative_to(origin) or origin.is_relative_to(destination):
        raise ValueError(_installer_text(f"安装目录必须与工作树分开：{destination}",
                                         f"The installation folder must be separate from the working tree · {destination}",
                                         f"インストール先は作業ツリーと別にしてください · {destination}"))
    if not existing_install(destination):
        check_destination(destination)

    if repo:
        sha = revision_sha(repo, destination, revision)
        tree = source.relative_to(repo).as_posix()
        print(_installer_text(f"安装提交 {sha} 到 {destination}", f"Installing commit {sha} to {destination}",
                              f"コミット {sha} を {destination} にインストールします"))
        archive = program_archive(repo, sha, tree, WINDOWS_FILES, destination)
    else:
        if revision != "HEAD":
            raise ValueError(_installer_text("解压目录不能指定 Git 提交", "A Git commit cannot be given for an extracted folder",
                                             "展開したフォルダーには Git コミットを指定できません"))
        sha, tree = "", "."
        print(_installer_text(f"从解压目录 {source} 安装到 {destination}",
                              f"Installing from the extracted folder {source} to {destination}",
                              f"展開したフォルダー {source} から {destination} にインストールします"))
        archive = extracted_archive(source, WINDOWS_FILES)
    with archive:
        prefix = archive_prefix(tree)
        files, dirs = release_entries(archive, tree, WINDOWS_FILES)
        pages = ("swall/web/v2/drawer.html", "swall/web/v2/chat.html")
        if Path("swall/web/v2") not in dirs:
            pages = ("swall/web/index.html",)  # Installing an explicitly selected pre-v2 release.
        templates = ("PROTOCOL.md", "TEMPLATE.md", "contracts.md", "README.md", "VERSION", "status.md")
        for name in ("main.py", "swall/__init__.py", *pages, "config.example.json",
                     "install_snapshot.py", "uninstall_windows.ps1", *("bridge-template/" + t for t in templates),
                     "requirements-ui.txt", "requirements-ui-build.txt", "install_venv.py", "install_windows.ps1"):
            if Path(name) not in files:
                raise ValueError(_installer_text(f"发行文件缺少 {name}", f"The release is missing {name}",
                                                 f"リリースファイルに {name} がありません"))
        tray_script = Path("swall/tray/startup_windows.ps1")
        if desktop and tray_script not in files:
            raise ValueError(_installer_text("发行文件没有 Dot Bridge 登录启动支持；请使用对应版本的安装脚本",
                                             "This release cannot start Dot Bridge at sign-in. Use the install script of the "
                                             "matching version",
                                             "このリリースはログイン時の Dot Bridge の起動に対応していません。"
                                             "対応するバージョンのインストールスクリプトを使ってください"))

        # Replace top-level code directories as units to retire stale modules and bytecode.
        top_level = {p for p in dirs | files.keys() if len(p.parts) == 1} | {Path("installed_commit.txt")}
        # 旧版装过、现已不装的文档也算发行文件；publish 只撤掉与原安装提交相同的。
        check_destination(destination, (*(p.name for p in top_level), *NOT_INSTALLED))
        for path in sorted(top_level):
            target = destination / path
            if os.path.lexists(target) and getattr(target.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(_installer_text(f"安装目录含意外链接：{target}",
                                                 f"Unexpected link in the installation folder · {target}",
                                                 f"インストール先に予期しないリンクがあります · {target}"))
            if path in dirs:
                print(_installer_text(f"替换目录 {path}/", f"Replacing folder {path}/", f"フォルダー {path}/ を置き換えます"))
        for path in sorted(files):
            print(_installer_text(f"复制 {path}", f"Copying {path}", f"{path} をコピーします"))
        for name in NOT_INSTALLED:
            if repo and os.path.lexists(destination / name):
                print(_installer_text(f"核对 {name}，只撤掉与原安装提交相同的文档",
                                      f"Checking {name}; removing only documents identical to the installed commit",
                                      f"{name} を確認し、インストール済みのコミットと同じ文書だけを外します"))
        print(_installer_text("保留 data/，按已审阅的依赖创建或复用 venv/",
                              "Keeping data/; creating or reusing venv/ from the reviewed dependencies",
                              "data/ を残し、レビュー済みの依存関係で venv/ を作成または再利用します"))
        if existing_install(destination):
            print(_installer_text("替换程序文件前，停止本安装的审核窗口和 WebView2。",
                                  "Stopping this installation's review window and WebView2 before replacing program files.",
                                  "プログラムファイルを置き換える前に、このインストールの確認画面と WebView2 を終了します。"))
        if sha:
            print(_installer_text(f"记录 installed_commit.txt = {sha}", f"Recording installed_commit.txt = {sha}",
                                  f"installed_commit.txt = {sha} を記録します"))
        else:
            print(_installer_text("清空 installed_commit.txt", "Clearing installed_commit.txt", "installed_commit.txt を空にします"))
        if os.name == "nt":
            print(_installer_text(f"写安装标记 {MARKER}", f"Writing the installation marker {MARKER}",
                                  f"インストールマーカー {MARKER} を書き込みます"))
        if dry_run:
            prepare_config(requested_destination, zipfile.Path(archive, prefix + "config.example.json"),
                           backend, None)
            return

        if __name__ == "__main__" and str(Path(__file__).resolve().parent) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
        from swall import private_dir
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            private_dir.create(destination)
        # Windows drops this exclusive lock on close, including after process termination.
        def open_lock(path, flags):
            return os.open(path, flags | os.O_TEMPORARY)

        with (
            open(destination / ".install.lock", "xb", opener=open_lock),
            (nullcontext(transaction) if transaction else private_dir.staging(destination, STAGING_PREFIX)) as temp,
        ):
            stage = Path(temp) / "new"
            backup = Path(temp) / "old"
            backup.mkdir()
            extract_release(archive, files, dirs, stage)
            (stage / "installed_commit.txt").write_text(sha + "\n" if sha else "", encoding="ascii")
            if os.name == "nt":
                # 卸载脚本只在这个标记写着自己的目录时才删整个目录（macOS 的安装脚本另有标记与记录）。
                (stage / MARKER).write_text(marker_text(destination), encoding="utf-8")
            prepare_config(destination, stage / "config.example.json", backend,
                           _locations().config_path(stage))
            env_backup = Path(temp) / "environment"
            provision = [sys.executable, "-I", "-B", str(stage / "install_venv.py"),
                         str(destination), "--backup", str(env_backup)]
            replacing_programs = existing_install(destination)
            if replacing_programs:
                shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                powershell = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
                if desktop:
                    subprocess.run([*powershell, str(stage / tray_script), "-Operation", "prepare",
                                    "-Root", str(destination)], check=True)
            # Pass intent and language to the pinned provisioner without changing its CLI.
            close_for_venv = desktop or replacing_programs
            subprocess.run(provision, env=dict(os.environ, SAFETY_WALL_CLOSE_REVIEW="1" if close_for_venv else "0",
                                               DOTBRIDGE_LANG=_installer_language()),
                           check=True)
            try:
                if replacing_programs:
                    # Also applies to older target commits and file-only updates. Use the
                    # running installer's ownership matcher before publishing any new code.
                    subprocess.run([*powershell, str(Path(__file__).resolve().parent / tray_script),
                                    "-Operation", "close-review", "-Root", str(destination)], check=True)
                if transaction:
                    (transaction / "files.json").write_text(json.dumps([p.name for p in stage.iterdir()]))
                publish(stage, destination, backup, repo, prefix)
            except BaseException:
                subprocess.run([*provision, "--restore"], check=True)
                raise


def configured_backend(root):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from swall import backends
    try:
        settings = backends.read_settings(_locations().data_dir(root))
    except FileNotFoundError:
        settings = {}
    except (OSError, ValueError):
        return None
    backend = _backend_from(_locations().config_path(root))
    # Pre-0.9.1 installs recorded the confirmed choice only in config.json.
    # A first-install directory can already contain both config.json and data/.
    if ("ai_backend" not in settings and not backends.pending(settings)
            and backend not in (None, "none") and existing_install(root)):
        return backend
    value, warning = backends.selection({"ai_backend": backend}, settings=settings)
    return None if warning else value


def _backend_from(config):
    try:
        if not _plain_entry(config, stat.S_ISREG):
            return None
        data = json.loads(config.read_text("utf-8-sig"), parse_constant=invalid_constant)
    except (OSError, ValueError, RecursionError):
        return None
    backend = data.get("ai_backend") if isinstance(data, dict) else None
    return backend if _valid_backend(backend) else None


def _signed_out(root, backend):
    """Whether the command line chosen for the analysis says it is signed out (backends.cli_usable, the gate of
    choosing it in Dot Bridge). One that cannot be found or asked, or does not say, is taken as it is."""
    if backend not in CLI_BACKENDS:
        return False
    from swall import backends
    try:
        config = json.loads(_locations().config_path(root).read_text("utf-8-sig"))
        prefix = backends.command_prefix(config if isinstance(config, dict) else {}, backend)
    except (OSError, ValueError, RecursionError):
        return False
    return _swall().tools.probe(backend, prefix)[1] is False


def apply_install_backend(root, backend, pending=None, language=None):
    settings = _locations().settings_file(_locations().data_dir(root))
    if os.path.lexists(settings.parent) and not _plain_entry(settings.parent, stat.S_ISDIR):
        raise ValueError(_installer_text("本机设置目录不能是链接", "The local settings folder cannot be a link",
                                         "この端末の設定フォルダーはリンクにできません"))
    if os.path.lexists(settings) and not _plain_entry(settings, stat.S_ISREG):
        raise ValueError(_installer_text("本机设置文件不能是链接", "The local settings file cannot be a link",
                                         "この端末の設定ファイルはリンクにできません"))
    settings.parent.mkdir(exist_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from swall.backends import mode, read_settings, update_settings
    from swall.settings import value
    previous = read_settings(settings.parent) if settings.exists() else {}
    if "tray_enabled" in previous and type(previous["tray_enabled"]) is not bool:
        raise ValueError(_installer_text("settings.json tray_enabled 无效，请备份后修复设置",
                                         "settings.json has an invalid tray_enabled. Back it up, then fix the settings",
                                         "settings.json の tray_enabled が無効です。バックアップしてから設定を修正してください"))
    if pending is False and _signed_out(root, backend):
        # Chosen now while signed out: kept, since signing in often comes after installing, and left to Setup to
        # confirm once signed in. Dot Bridge itself does not let it be chosen so (backends.selectable).
        pending = True
        label = cli_label(backend)
        print(_installer_text(
            f"{label} 还没登录：登录并在安装引导里确认之前，不做 AI 分析。",
            f"{label} is not signed in. Nothing is analysed until you sign in and confirm it in Setup.",
            f"{label} にログインしていません。ログインしてセットアップで確定するまで、AI 分析はしません。"))
    if pending is None:   # going without AI stays a confirmed choice only if it was one
        pending = backend == "none" and not mode({}, previous).skip_confirmed
    changes = {"ai_backend": backend, "ai_config_backend": backend, "ai_choice_pending": pending}
    # 安装引导选的语言（--language）只给还没存界面语言的安装定下来；已存的（含使用者在应用里改的）不覆盖。
    if language and value(previous, "language") is None:
        changes["language"] = language
    update_settings(settings.parent, changes)


# 本安装存的界面语言（data/settings.json 的 language）；main() 对给了安装目录的操作读一次。
_saved_language = None


def _remember_saved_language(root):
    """记下 root 存的界面语言（zh、en、ja）。只读普通文件，读不了或不认识时不记。"""
    global _saved_language
    try:
        settings = _locations().settings_file(_locations().data_dir(root))
        if _plain_entry(settings.parent, stat.S_ISDIR) and _plain_entry(settings, stat.S_ISREG):
            value = json.loads(settings.read_text("utf-8-sig")).get("language")
            if value in LANGS:
                _saved_language = value
    except (OSError, ValueError, AttributeError, RecursionError):
        pass


def _system_language():
    """系统显示语言：同 Dot Bridge 自己（swall.i18n.system_language：Windows 看 GetUserDefaultUILanguage，Mac 看偏好语言，
    读不出时看 locale），首装时定的语言与应用里看到的一致。"""
    _swall()
    from swall.i18n import system_language
    return system_language()


def _first_language(root):
    """A first install's language when none was given (install_mac.sh --first-install): the system's
    display language as Dot Bridge reads it (swall.i18n.system_language), asked of the installation's own Python,
    which has what macOS needs for it (PyObjC: the installer's Python reads only the locale). Saved at once, as
    Windows' first window saves it (i18n.save_first_language), so what runs before any window speaks it as well."""
    try:
        said = subprocess.run([str(venv_python(root)), "-I", "-c",
                               "import sys; sys.path.insert(0, sys.argv[1]); "
                               "from swall.i18n import system_language; print(system_language())", str(root)],
                              capture_output=True, check=True, timeout=60).stdout.decode("ascii").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        said = ""
    return said if said in LANGS else _language_code(_system_language())


def _language_code(value):
    """zh*、ja*（及 Windows 的 Chinese_*、Japanese_*）归到 zh、ja，其余按英文。"""
    value = (value or "").lower()
    if value.startswith(("ja", "japanese")):
        return "ja"
    return "zh" if value.startswith(("zh", "chinese")) else "en"


# 只在作为命令行运行时（见文件末尾）为 True。应用把本模块当库导入时（加群、关联工作目录时合并 Claude 设置，
# 安装引导取后端的安装命令）照上游约定一律用中文，由应用的出口按界面语言翻；groupadmin 还拿
# merge_settings 的返回值作比较，它不能随安装器或系统的语言变。
_command_line = False
_shown_in = ContextVar("installer_shown_in", default="zh")   # 只有 speaking 改它


@contextmanager
def speaking(lang):
    """应用把这里说的话原样给用户看时（便携版卸载结束时的说明，swall.maintenance.clean_rules）：其间按 lang 说，
    出了这一段照旧是中文。不用在拿返回值作比较的调用上。"""
    token = _shown_in.set(lang)
    try:
        yield
    finally:
        _shown_in.reset(token)


def _installer_language():
    """命令行运行时依次看 DOTBRIDGE_LANG（安装、卸载脚本按各自的顺序定好后交给本进程，一次安装只用一种语言）、
    本安装存的界面语言、系统显示语言；认不出的按英文。被应用当库导入时是中文，speaking 里按它给的语言。"""
    if not _command_line:
        return _shown_in.get()
    return _language_code(os.environ.get("DOTBRIDGE_LANG") or _saved_language or _system_language())


def _installer_text(zh, en, ja):
    return {"zh": zh, "en": en, "ja": ja}[_installer_language()]


def saved_choice(root, key):
    """data/settings.json 里存过的布尔选择；没存过时返回 None。"""
    try:
        settings = json.loads(_locations().settings_file(_locations().data_dir(root)).read_text("utf-8-sig"))
    except FileNotFoundError:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError(_installer_text("settings.json 需要 JSON 对象", "settings.json must be a JSON object",
                                         "settings.json は JSON オブジェクトにしてください"))
    if key in settings and type(settings[key]) is not bool:
        raise ValueError(_installer_text(f"settings.json 的 {key} 必须为布尔值", f"{key} in settings.json must be true or false",
                                         f"settings.json の {key} は true か false にしてください"))
    return settings.get(key)


def shortcut_choice(root, explicit, missing):
    """Windows 桌面快捷方式：显式参数优先；没存过时默认建（交互与否都一样）。
    存过 true 而本安装放在桌面的那个已不在（missing），当作使用者删了，不再建。"""
    if explicit in ("on", "off"):
        return explicit
    saved = saved_choice(root, "desktop_shortcut")
    return "on" if saved is None or (saved and not missing) else "off"


def tray_choice(root, explicit, interactive):
    if explicit in ("on", "off"):
        return explicit
    saved = saved_choice(root, "tray_enabled")
    if saved is not None:
        return "on" if saved else "off"
    if not interactive:
        raise ValueError(_installer_text("非交互安装请让使用者选择登录系统时是否启动 Dot Bridge，再指定 -Tray / -NoTray（macOS：--tray / --no-tray）",
                                         "Choose -Tray or -NoTray (macOS --tray or --no-tray)",
                                         "-Tray か -NoTray を指定してください（macOS は --tray か --no-tray）"))
    while True:
        print(_installer_text("登录系统时自动启动 Dot Bridge 吗？[Y/n] ", "Start Dot Bridge at sign-in? [Y/n] ",
                              "サインイン時に Dot Bridge を起動しますか？ [Y/n] "), end="", file=sys.stderr, flush=True)
        value = input().strip().lower()
        if value in ("", "y", "yes"):
            return "on"
        if value in ("n", "no"):
            return "off"
        print(_installer_text("请输入 Y 或 n", "Enter Y or n", "Y または n を入力してください"), file=sys.stderr)


def app_state(root):
    """升级前 Dot Bridge 在不在运行（还没动安装目录时问）："running"（含意外停止、为这次更新让路的）；"off"，使用者退出了
    或还没打开；"scanning"，装的是关掉托盘也每分钟扫描的旧版，装着它就是在用。"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from swall import running
    if running.look(_locations().data_dir(root)).kind in (running.RUNNING, running.UPDATING, running.CRASHED):
        return "running"
    return "off" if (root / "swall/running.py").is_file() else "scanning"


def build_dotbridge_app(root, output):
    """Build in staging. The icon source's 256px PNG is already shipped inside app.ico."""
    contents = output / "Contents"
    executable = contents / "MacOS/Dot Bridge"
    resources = contents / "Resources"
    executable.parent.mkdir(parents=True)
    resources.mkdir()
    python, lib, venv_cfg = _locations().mac_app_links(root)   # the venv's python, lib and pyvenv.cfg
    executable.write_text("#!/bin/sh\nexec " + shlex.join(
        [str(python), "-I", str(root / "main.py"), "open"]) + "\n", encoding="utf-8")
    executable.chmod(0o755)
    # 审核窗口进程从 bundle 里的 python 启动，macOS 才把菜单栏应用名显示成 Dot Bridge（而不是 python）。
    # 这个 python 是指向 venv 的链接；同目录的 pyvenv.cfg 与 lib 链接让它照常用 venv 的 site-packages。
    # venv 没有 pyvenv.cfg（不是标准 venv）时不建这三项，窗口照旧从 venv 启动，只是菜单栏仍显示 python。
    if venv_cfg.is_file():
        bundle_python, bundle_lib, bundle_cfg = _locations().mac_app_files(output)
        bundle_python.symlink_to(python)
        bundle_cfg.write_bytes(venv_cfg.read_bytes())
        bundle_lib.symlink_to(lib)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleExecutable": "Dot Bridge", "CFBundleIconFile": "Dot Bridge.icns",
        "CFBundleIdentifier": "com.rabbitdobi.groupchatsafetywall.dotbridge",
        "CFBundleName": "Dot Bridge", "CFBundlePackageType": "APPL", "LSUIElement": True,
    }))
    ico = (Path(__file__).parent / "swall/web/app.ico").read_bytes()
    count = struct.unpack_from("<H", ico, 4)[0]
    for i in range(count):
        width, height, _, _, _, _, size, offset = struct.unpack_from("<BBBBHHII", ico, 6 + 16 * i)
        if width == height == 0:
            png = ico[offset:offset + size]
            if len(png) == size and png.startswith(b"\x89PNG\r\n\x1a\n"):
                header = struct.pack(">4sI4sI", b"icns", 16 + size, b"ic08", 8 + size)
                (resources / "Dot Bridge.icns").write_bytes(header + png)
                return
    raise ValueError(_installer_text("app.ico 缺少 256 像素的 PNG", "app.ico has no 256-pixel PNG",
                                     "app.ico に 256 ピクセルの PNG がありません"))


def rollback(root, transaction):
    if (transaction.parent.resolve() != root.resolve() or not transaction.name.startswith(STAGING_PREFIX)
            or not _plain_entry(transaction, stat.S_ISDIR)):
        raise ValueError(_installer_text("更新目录无效", "Invalid update directory", "更新フォルダーが無効です"))
    backup = transaction / "old"
    for name in json.loads((transaction / "files.json").read_text()):
        if name not in (*WINDOWS_FILES, "installed_commit.txt", MARKER, "config.json"):
            raise ValueError(_installer_text("意外的发行文件", "Unexpected release file",
                                             "予期しないリリースファイルです"))
        (root / name).rename(transaction / "new" / name)
        if (backup / name).exists():
            (backup / name).rename(root / name)
    for item in backup.rglob("*"):
        if item.is_file():
            target = root / item.relative_to(backup)
            target.parent.mkdir(parents=True, exist_ok=True)
            item.rename(target)


def _parse(parser, argv=None):
    """解析参数，并记下所给安装目录存的界面语言：之后的提示随它（DOTBRIDGE_LANG 仍优先）。"""
    args = parser.parse_args(argv)
    root = getattr(args, "root", None) or getattr(args, "destination", None)
    if root is not None:
        _remember_saved_language(root)
    return args


def main():
    global _saved_language
    _saved_language = None
    if sys.argv[1:2] == ["--rollback"]:
        _remember_saved_language(Path(sys.argv[2]))
        rollback(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    parser = argparse.ArgumentParser(description=_installer_text(
        __doc__, "Configure Dot Bridge and, on Windows, install it from a reviewed Git commit or an extracted folder.",
        "Dot Bridge を設定し、Windows ではレビュー済みの Git コミットまたは展開したフォルダーからインストールします。"))
    if sys.argv[1:2] == ["--snapshot-head"]:
        parser.add_argument("repo", type=Path)
        parser.add_argument("root", type=Path)
        args = _parse(parser, sys.argv[2:])
        print(revision_sha(args.repo, args.root, "HEAD"))
        return
    if sys.argv[1:2] == ["--stage-mac"]:
        parser.add_argument("root", type=Path)
        parser.add_argument("repo", type=Path)
        parser.add_argument("sha")
        parser.add_argument("source", type=Path)
        parser.add_argument("stage", type=Path)
        parser.add_argument("files", nargs="+")
        args = _parse(parser, sys.argv[2:])
        stage_mac_release(args.repo, args.sha, args.source, args.stage, args.files, args.root)
        return
    if sys.argv[1:2] == ["--configured-backend"]:
        parser.add_argument("root", type=Path)
        args = _parse(parser, sys.argv[2:])
        backend = configured_backend(args.root)
        if backend:
            print(backend)
        return
    if sys.argv[1:2] == ["--tray-choice"]:
        parser.add_argument("root", type=Path)
        parser.add_argument("choice", choices=("ask", "on", "off"))
        parser.add_argument("--non-interactive", action="store_true")
        args = _parse(parser, sys.argv[2:])
        print(tray_choice(args.root, args.choice, sys.stdin.isatty() and not args.non_interactive))
        return
    if sys.argv[1:2] == ["--app-state"]:
        parser.add_argument("root", type=Path)
        args = _parse(parser, sys.argv[2:])
        print(app_state(args.root))
        return
    if sys.argv[1:2] == ["--remove-api-credentials"]:
        parser.add_argument("root", type=Path)
        args = _parse(parser, sys.argv[2:])
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from swall.credstore import remove_install_credentials
        remove_install_credentials(args.root)
        return
    if sys.argv[1:2] == ["--shortcut-choice"]:
        parser.add_argument("root", type=Path)
        parser.add_argument("choice", choices=("auto", "on", "off"))
        parser.add_argument("--missing", action="store_true", help=_installer_text(
            "本安装放在桌面的快捷方式已不在", "The desktop shortcut this installation placed is gone",
            "このインストールがデスクトップに置いたショートカットがなくなっています"))
        args = _parse(parser, sys.argv[2:])
        print(shortcut_choice(args.root, args.choice, args.missing))
        return
    if sys.argv[1:2] in (["--tray-setting"], ["--shortcut-setting"]):
        parser.add_argument("root", type=Path)
        parser.add_argument("choice", choices=("on", "off"))
        args = _parse(parser, sys.argv[2:])
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from swall.backends import update_setting
        key = "tray_enabled" if sys.argv[1] == "--tray-setting" else "desktop_shortcut"
        update_setting(_locations().data_dir(args.root), key, args.choice == "on")
        return
    if sys.argv[1:2] == ["--dotbridge-app"]:
        parser.add_argument("root", type=Path)
        parser.add_argument("output", type=Path)
        args = _parse(parser, sys.argv[2:])
        build_dotbridge_app(args.root, args.output)
        return
    if sys.argv[1:2] in (["--finish"], ["--activate"], ["--launch"]):
        parser.add_argument("root", type=Path)
        parser.add_argument("--wizard", choices=("fresh", "upgrade"))
        parser.add_argument("--pending", action="store_true")
        parser.add_argument("--confirmed", action="store_true")
        parser.add_argument("--check-only", action="store_true")
        # 安装引导所选的语言。安装脚本只在全新安装时传；settings 里还没有合法的 language 时存为应用的界面语言。
        parser.add_argument("--language", type=_language_code)
        # A first install (install_mac.sh): without --language, the system's display language is saved (_first_language).
        parser.add_argument("--first-install", action="store_true")
        args = _parse(parser, sys.argv[2:])
        root = args.root
        sys.path.insert(0, str(root.resolve()))
        data = json.loads(_locations().config_path(root).read_text("utf-8-sig"))
        if sys.argv[1] == "--finish":
            pending = True if args.pending else False if args.confirmed else None
            language = args.language or (_first_language(root) if args.first_install else None)
            apply_install_backend(root, data["ai_backend"], pending, language)
            report_setup(root, data, preview=False, hooks=not args.check_only)
            if args.check_only:
                return
        if sys.argv[1] == "--activate":
            report_setup(root, data, preview=False, check=False)
        print(_installer_text("可随时从 Dot Bridge 设置重新打开安装引导。", "You can reopen Setup from Dot Bridge settings at any time.",
                              "Dot Bridge の設定からいつでもセットアップを開き直せます。"))
        if args.wizard or sys.argv[1] == "--launch":
            from swall import desktop
            try:
                if not desktop.setup_complete(_locations().data_dir(root)):
                    desktop.launch_setup(_locations().data_dir(root))
                elif sys.argv[1] == "--launch":
                    subprocess.Popen([str(_locations().twin(venv_python(root), windowed=True)), "-I",
                                      str(root / "main.py"), "open"], cwd=root)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                command = f'"{venv_python(root)}" -I "{root / "main.py"}" setup'
                message = _installer_text(f"已安装 Dot Bridge。{error}\n{command}", f"Dot Bridge installed. {error}\n{command}",
                                          f"Dot Bridge をインストールしました。{error}\n{command}")
                if sys.stderr is None and os.name == "nt":
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(None, message, "Dot Bridge", 48)
                else:
                    print(message, file=sys.stderr)
                raise SystemExit(2)
        return
    if sys.argv[1:2] == ["--unmerge-settings"]:
        parser.add_argument("root", type=Path)
        # 旧版卸载脚本退出群聊时会传；BRIDGE_ME 现在一律照记录收回（reclaim_identity），它不再起作用。
        parser.add_argument("--drop-identity", action="store_true", help=argparse.SUPPRESS)
        parser.add_argument("--dry-run", action="store_true")
        args = _parse(parser, sys.argv[2:])
        # 安装时用的是传进来的写法，没解析链接；两种都认。只有自动收回不了、要手动处理的才算失败（退出码 1）。
        residue = unmerge_all(args.root.resolve(), args.dry_run, aliases=(args.root.absolute(),))
        if residue:
            print(json.dumps(residue, ensure_ascii=False))
            raise SystemExit(1)
        return
    if sys.argv[1:2] == ["--available-backends"]:
        # One line each, "id label", in ASCII: the install scripts number them.
        parser.add_argument("root", type=Path)
        parser.add_argument("--search-path")
        args = _parse(parser, sys.argv[2:])
        for backend in available_backends(args.root, args.search_path):
            print(backend, cli_label(backend))
        return
    if sys.argv[1:2] == ["--config-only"]:
        parser.add_argument("root", type=Path)
        parser.add_argument("template", type=Path)
        parser.add_argument("backend", type=_backend_arg)
        parser.add_argument("--output", type=Path, help=_installer_text(
            "输出配置路径，省略时只预览", "Path of the configuration to write; preview only when omitted",
            "書き込む構成のパス。省略するとプレビューのみ"))
        parser.add_argument("--search-path")
        args = _parse(parser, sys.argv[2:])
        prepare_config(args.root, args.template, args.backend, args.output, args.search_path)
        return
    parser.add_argument("destination", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backend", type=_backend_arg, default="none")
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--transaction", type=Path)
    args = _parse(parser)
    install(Path(__file__).resolve().parent, args.destination, args.revision, args.dry_run, args.backend,
            desktop=args.desktop, transaction=args.transaction)


def utf8_stdio():
    # See main.utf8_stdio: piped output on a cp932 (or other non-Chinese) Windows would crash.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and stream.encoding.lower().replace("-", "") != "utf8":
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


if __name__ == "__main__":
    utf8_stdio()
    _command_line = True
    # swall.hooks imports this module by name: it is this one, run as a script, not a second copy (whose texts
    # would not follow the installer's language).
    sys.modules.setdefault("install_snapshot", sys.modules[__name__])
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(_installer_text(f"安装命令失败（退出码 {error.returncode}）：{error.cmd[0]}",
                                 f"Install command failed (exit code {error.returncode}) · {error.cmd[0]}",
                                 f"インストールのコマンドが失敗しました（終了コード {error.returncode}） · {error.cmd[0]}"))
    except (OSError, ValueError) as error:
        sys.exit(_installer_text(f"安装提示：{error}", f"Installer stopped · {error}", f"インストーラーを中止しました · {error}"))
