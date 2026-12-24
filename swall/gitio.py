"""所有 Git 操作都以参数数组执行，从固定提交的普通 blob 读取信件。"""
import mmap
import os
import re
import stat
import subprocess
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

from .executable import ROOT
from . import bridgeroot, identity, toolrun
from .toolrun import read_prefix as _read_prefix
from .parser import parse_roster

HOOKS = ROOT / "empty-hooks"
DEFAULT_MAX_LETTER_BYTES = 65536


def checked_sha(record):
    """旧记录只有在完整扫完时才能用 last_sha 作为检查位置。"""
    return record.get("checked_sha", None if record.get("scan_incomplete") else record.get("last_sha"))


class GitError(RuntimeError):
    pass


class FetchLocked(GitError):
    """No more retries in this scan."""


LOCK_AGE = 15 * 60


def _git_running():
    # A snapshot cannot reliably associate a Git helper with its working tree.
    # Err on the safe side even for a Git process working in a different clone.
    if os.name != "nt":
        result = toolrun._run_tree(["/bin/ps", "-A", "-o", "comm="], timeout=5, check=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return not result.stdout.strip() or any(re.match(rb"git(?:-|$)", os.path.basename(line.strip()), re.I)
                                                for line in result.stdout.splitlines())

    import ctypes as c
    from ctypes import wintypes as w

    class Entry(c.Structure):  # PROCESSENTRY32W
        _fields_ = [("header", w.DWORD * 3), ("heap", c.c_size_t), ("fields", w.DWORD * 5),
                    ("name", w.WCHAR * 260)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    snapshot = w.HANDLE(kernel.CreateToolhelp32Snapshot(2, 0))  # TH32CS_SNAPPROCESS
    if snapshot.value == w.HANDLE(-1).value:
        return True
    try:
        entry = Entry()
        entry.header[0] = c.sizeof(entry)
        if not kernel.Process32FirstW(snapshot, c.byref(entry)):
            return True
        while True:
            if re.match(r"git(?:\.exe$|-|$)", entry.name, re.I):
                return True
            if not kernel.Process32NextW(snapshot, c.byref(entry)):
                return c.get_last_error() != 18  # ERROR_NO_MORE_FILES
    finally:
        kernel.CloseHandle(snapshot)


def _remove_stale_lock(path):
    try:
        before = path.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or time.time() - before.st_mtime <= LOCK_AGE or path.resolve(strict=True) != path):
            return False
        if os.name == "nt":
            import ctypes as c
            import msvcrt
            from ctypes import wintypes as w
            kernel = c.WinDLL("kernel32", use_last_error=True)
            create = kernel.CreateFileW
            create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
            create.restype = w.HANDLE
            # READ | DELETE, no sharing, OPEN_EXISTING, OPEN_REPARSE_POINT.
            handle = create(str(path), 0x80010000, 0, None, 3, 0x00200000, None)
            if handle == w.HANDLE(-1).value:
                return False
            try:
                fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
            except OSError:
                kernel.CloseHandle(w.HANDLE(handle))
                raise
        else:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_EXLOCK", 0))
        with os.fdopen(fd, "rb") as locked:
            if os.name != "nt":
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if _git_running():
                return False
            current = os.fstat(locked.fileno())
            if (not os.path.samestat(before, current) or current.st_mtime_ns != before.st_mtime_ns
                    or current.st_nlink != 1):
                return False
            if os.name == "nt":
                # FileDispositionInfo deletes this exact file on close, without reopening by name.
                delete = w.BOOL(True)
                return bool(kernel.SetFileInformationByHandle(w.HANDLE(handle), 4, c.byref(delete), c.sizeof(delete)))
            if not os.path.samestat(current, path.lstat()):
                return False
            path.unlink()
            return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


class Git:
    def __init__(self, repo, *, create_hooks=True, tools=None):
        self.repo = Path(repo).resolve()
        self.tools = tools or toolrun.Tools(repos=(self.repo,))
        self.program = self.tools.path("git")
        self._driver_options = None
        self._commit_identity = None
        if create_hooks:
            HOOKS.mkdir(exist_ok=True)
        if HOOKS.is_symlink() or (HOOKS.exists() and any(HOOKS.iterdir())):
            raise GitError("本工具的 empty-hooks 必须是空目录")

    def require_identity(self):
        if self._commit_identity is None:
            row = identity.ensure(self.tools)
            if row["source"] == "missing":
                raise ValueError(identity.PROMPT)
            self._commit_identity = row
        return self._commit_identity

    def _network_url(self, args):
        op = args[0]
        if op not in {"clone", "fetch", "ls-remote", "push"} or "--get-url" in args:
            return ""
        if "origin" in args and op != "clone":
            flags = ("--push",) if op == "push" else ()
            urls = self.run("remote", "get-url", *flags, "--all", "origin").stdout.splitlines()
            if len(urls) != 1:
                raise GitError("origin 地址不唯一")
            return os.fsdecode(urls[0])
        return next((arg for arg in args if isinstance(arg, str) and toolrun.GITHUB.fullmatch(arg)), "")

    def run(self, *args, check=True, input=None, index_file=None, max_output=None, https_only=False, output_file=None):
        env = self.tools.environment()
        if args[0] in ("ls-tree", "cat-file", "show"):
            # Reading a pinned snapshot must not fetch missing objects in a partial clone.
            env["GIT_NO_LAZY_FETCH"] = "1"
        if args[0] == "commit-tree":
            # Keep both identities consistent with the setup summary, even in a
            # linked worktree with repository-specific author overrides.
            row = self.require_identity()
            env.update(GIT_AUTHOR_NAME=row["name"], GIT_AUTHOR_EMAIL=row["email"],
                       GIT_COMMITTER_NAME=row["name"], GIT_COMMITTER_EMAIL=row["email"])
        url = self._network_url(args)
        credentials = self.tools.credentials(url, env=env)
        if https_only or credentials:
            env["GIT_ALLOW_PROTOCOL"] = "https"
        if index_file is not None:
            env["GIT_INDEX_FILE"] = os.fspath(index_file)
        if args[0] in ("diff", "fetch", "ls-remote", "push"):
            # Parse Git's binary-file notice and classify network errors independently of the user's locale.
            env["LC_ALL"] = "C"
        command = ["-C", str(self.repo),
                   "-c", f"core.hooksPath={HOOKS.as_posix()}",
                   "-c", "core.quotepath=false",
                   "-c", f"safe.directory={self.repo.as_posix()}",
                   "-c", "core.fsmonitor=false",
                   "-c", "submodule.recurse=false",
                   "-c", "fetch.recurseSubmodules=false",
                   "-c", "protocol.ext.allow=never",
                   "-c", "commit.gpgSign=false",
                   "-c", "maintenance.auto=false",
                   "-c", "push.followTags=false",
                   "-c", "push.recurseSubmodules=no"]
        # A tracked .gitattributes may name a locally configured executable
        # filter, diff helper or merge driver. Disable these before touching a tree.
        if args[0] in {"status", "merge", "add", "mv", "commit", "rebase", "restore",
                       "diff", "diff-index", "reset", "checkout", "hash-object"}:
            if self._driver_options is None:
                keys = self.run("config", "--null", "--name-only", "--get-regexp",
                                r"^(filter\..*\.(clean|smudge|process|required)|merge\..*\.driver|diff\..*\.(command|textconv))$",
                                check=False)
                if keys.returncode not in (0, 1):
                    raise GitError("无法检查 Git 外部驱动配置")
                self._driver_options = []
                for raw in keys.stdout.split(b"\0"):
                    if raw:
                        key = raw.decode("utf-8")
                        value = "false" if key.endswith((".required", ".driver")) else ""
                        self._driver_options.extend(("-c", f"{key}={value}"))
            command.extend(self._driver_options)
        command.extend(credentials)
        if https_only or credentials:
            command.extend(("-c", "http.followRedirects=false"))
        command.extend(args)
        timeout = 180 if args[0] in ("fetch", "push") else 120
        try:
            if max_output is None:
                result = self.tools.run("git", command, input=input, stdout=output_file or subprocess.PIPE,
                                        env=env, timeout=timeout)
            elif input is None:
                result = _read_prefix([self.program, *command], env, max_output, timeout)
            else:
                # Git can fill stdout before it has consumed all the requests. A seekable
                # request stream lets us drain bounded stdout without blocking on stdin.
                with tempfile.TemporaryFile() as requests:
                    requests.write(input)
                    requests.seek(0)
                    result = _read_prefix([self.program, *command], env, max_output, timeout, stdin=requests)
        except subprocess.TimeoutExpired as error:
            raise GitError(f"Git 操作超时（{args[0]}，{timeout} 秒）") from error
        if env.get("GH_TOKEN"):
            token = env["GH_TOKEN"].encode("ascii")
            if result.stderr:
                result.stderr = result.stderr.replace(token, b"[redacted]")
            if result.stdout:
                result.stdout = result.stdout.replace(token, b"[redacted]")
        if check and result.returncode:
            detail = result.stderr.decode("utf-8", "replace").strip()
            raise GitError(f"Git 操作失败（{args[0]}）：{detail or result.returncode}")
        return result

    def text(self, *args):
        return self.run(*args).stdout.decode("utf-8").strip()

    def fetch(self, branch, *, dry_run=False):
        options = ["--dry-run", "--no-write-fetch-head"] if dry_run else []
        ref = f"refs/remotes/origin/{branch}"
        args = ("fetch", *options, "--refmap=", "origin", f"+refs/heads/{branch}:{ref}")
        for attempt in range(2):
            try:
                self.run(*args)
                return
            except GitError as error:
                if attempt:
                    raise FetchLocked(str(error)) from error
                if dry_run or f"cannot lock ref '{ref}'" not in str(error):
                    raise
                if self.run("check-ref-format", ref, check=False).returncode:
                    raise
                path = Path(self.text("rev-parse", "--path-format=absolute", "--git-path", ref + ".lock"))
                if not path.is_absolute() or f"Unable to create '{path.as_posix()}': File exists" not in str(error):
                    raise
                if not _remove_stale_lock(path):
                    raise FetchLocked(f"拉取被锁定：{path}。请关闭操作此仓库的 Git，确认锁已失效后再删除该文件并重试") from error

    def remote_sha(self, branch):
        ref = f"refs/heads/{branch}"
        for line in self.run("ls-remote", "origin", ref).stdout.splitlines():
            sha, _, name = line.partition(b"\t")
            if name == ref.encode("utf-8"):
                return sha.decode("ascii")
        return None

    def check_delivery_refs(self, branch):
        # push 也会按 origin 的 fetch 映射更新本地引用，包括未检出的本地分支。
        source = f"refs/heads/{branch}"
        destinations = {f"refs/remotes/origin/{branch}"}
        rules = self.run("config", "--null", "--get-all", "remote.origin.fetch", check=False)
        if rules.returncode not in (0, 1):
            raise GitError("无法检查 origin 的跟踪引用")
        for rule in rules.stdout.decode("utf-8", "surrogateescape").split("\0"):
            pattern, _, dest = rule.removeprefix("+").partition(":")
            match = re.fullmatch(re.escape(pattern).replace(r"\*", "(.*)"), source)
            if dest and match:
                destinations.add(dest.replace("*", match[1]) if match.lastindex else dest)
        for dest in destinations:
            sym = self.run("symbolic-ref", "-q", dest, check=False)
            target = sym.stdout.decode("utf-8", "surrogateescape").strip() or dest
            if (sym.returncode not in (0, 1) or not target.startswith("refs/")
                    or target.casefold().startswith("refs/heads/")):
                raise GitError("origin 的跟踪引用可能覆盖本地分支，请检查 Git 配置")

    def pin(self, branch, *, optional=False):
        result = self.run("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}^{{commit}}",
                          check=not optional)
        return result.stdout.decode("ascii").strip() or None

    def blob(self, sha, path):
        # git show also probes the worktree. A signed receipt's revision and
        # path together can exceed the Windows path limit even without checkout.
        return self.run("cat-file", "blob", f"{sha}:{path}").stdout

    @contextmanager
    def mapped_blob(self, oid):
        # Archive moves can involve mail larger than the analysis budget.
        with tempfile.TemporaryFile() as file:
            self.run("cat-file", "blob", oid, output_file=file)
            if file.tell():
                with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
                    yield data
            else:
                yield b""

    def blobs(self, oids, *, max_letter_bytes=DEFAULT_MAX_LETTER_BYTES):
        """Read distinct blob IDs in one bounded cat-file exchange."""
        requests = {}
        for oid in oids:
            if not isinstance(oid, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid):
                raise GitError("无效的 Git 对象 ID")
            requests[oid] = oid.encode("ascii")
        if not requests:
            return {}

        # Each payload also has an ASCII header and a terminating newline.
        framing = len(b" blob \n\n") + len(str(max_letter_bytes))
        limit = sum(len(raw) + framing + max_letter_bytes for raw in requests.values())
        request = b"\n".join(requests.values()) + b"\n"
        output = self.run("cat-file", "--batch", input=request, max_output=limit + 1).stdout
        if len(output) > limit:
            raise GitError("Git cat-file 批量输出超限")

        stream = BytesIO(output)
        blobs = {}
        for oid, raw in requests.items():
            header = stream.readline(len(raw) + framing)
            if header == raw + b" missing\n":
                raise GitError(f"Git 对象不存在：{oid}")
            fields = header.removesuffix(b"\n").split(b" ")
            if (not header.endswith(b"\n") or len(fields) != 3 or fields[:2] != [raw, b"blob"]
                    or not fields[2].isdigit()):
                raise GitError(f"Git cat-file 未返回预期的 blob：{oid}")
            size = int(fields[2])
            if size > max_letter_bytes:
                raise GitError(f"信件超过 {max_letter_bytes} 字节上限")
            blobs[oid] = stream.read(size)
            if stream.read(1) != b"\n":
                raise GitError(f"Git blob 数据不完整：{oid}")
        if stream.read(1):
            raise GitError("Git cat-file 批量输出含多余数据")
        return blobs

    def objects(self, sha, directory, *, recursive=False):
        """Read modes, sizes and IDs at one commit. Recursive listings include directories."""
        prefix = directory.rstrip("/") + "/"
        if recursive:
            return {path.removeprefix(prefix): entry for path, entry in self.listing(sha, directory).items()}
        out = self.run("ls-tree", "-z", "-l", sha, "--", prefix).stdout
        return {path.removeprefix(prefix): entry for path, entry in self._entries(out, (prefix,)).items()
                if "/" not in path.removeprefix(prefix)}

    def listing(self, sha, *directories):
        """Everything in these directories at one commit, by its whole path, with one Git process."""
        prefixes = tuple(directory.rstrip("/") + "/" for directory in directories)
        limit = 16 * 1024 * 1024
        out = self.run("ls-tree", "-r", "-t", "-z", "-l", sha, "--", *prefixes, max_output=limit + 1).stdout
        if len(out) > limit:
            raise GitError("Git 目录清单过大")
        return self._entries(out, prefixes)

    @staticmethod
    def _entries(out, prefixes):
        entries = {}
        for record in out.split(b"\0"):
            if not record:
                continue
            metadata, path = record.split(b"\t", 1)
            mode, _, oid, size = metadata.split()
            path = path.decode("utf-8", "surrogateescape")
            if path.startswith(prefixes):   # -t may also include the parent directory itself
                entries[path] = (mode, int(size) if size != b"-" else 0, oid.decode("ascii"))
        return entries

    def tree(self, sha, directory):
        return {name: size for name, (mode, size, _) in self.objects(sha, directory).items()
                if mode in (b"100644", b"100755")}

    def contracts(self, sha, root=bridgeroot.DEFAULT_ROOT):
        """The roster file of the group whose root is root (bridgeroot.bridge_root)."""
        path = bridgeroot.paths(root).contracts
        if "contracts.md" not in self.tree(sha, root):
            raise ValueError(f"找不到普通文件 {path}")
        return self.blob(sha, path)

    def roster(self, sha, root=bridgeroot.DEFAULT_ROOT):
        return parse_roster(self.contracts(sha, root).decode("utf-8"))

    def is_ancestor(self, commit, tip):
        result = self.run("merge-base", "--is-ancestor", commit, tip, check=False)
        if result.returncode not in (0, 1):
            raise GitError("无法核实远端分支历史")
        return result.returncode == 0

    def diff_modes(self, base, candidate):
        return {path: modes for _, path, modes in self._commit_changes("diff", base, candidate)}

    def changes_since(self, old, pinned, *, root=None):
        """(提交, 路径, 模式, carried, 旧对象 ID, 新对象 ID)。carried 为真：合并提交的这条记录只是带进了区间内别的提交写出的内容；
        由调用方决定写出它的那条提交是否已经覆盖。合并结果等于 old 时内容的记录不交出（扫描已见过）。
        root：只看这个群根（bridgeroot.bridge_root）下的改动，默认群的根下也包括别的群；None 为整个仓库。"""
        paths = (root + "/",) if root else ()
        if not self.is_ancestor(old, pinned):
            # A change between divergent tips need not belong to the pinned commit.
            for _, path, modes, result, old_oid in self._raw_changes("diff", old, pinned, paths=paths):
                yield None, path, modes, False, old_oid, result[1] if result else None
        records = list(self._raw_changes("log", "--format=commit%x00%H", "--no-show-signature", "--no-notes",
                                         "--root", "--diff-merges=separate",
                                         *(("--full-history",) if root else ()), f"{old}..{pinned}", paths=paths))
        parents = self.merge_parents(old, pinned)
        sides = Counter((commit, path) for commit, path, _, _, _ in records if commit in parents)

        def wrote(commit, path):
            # A non-merge commit wrote what it records; a merge wrote a path only where it differs from every parent.
            return commit not in parents or sides[commit, path] == parents[commit]

        written = {(path, result) for commit, path, _, result, _ in records if wrote(commit, path)}
        seen = None
        for commit, path, modes, result, old_oid in records:
            carried = False
            if not wrote(commit, path):
                # The merge took this path from one parent. Against another parent it only shows content the scan
                # saw at `old`, or content another commit in the range wrote (that commit reports it itself, but in
                # its own context, so the caller still judges this record in the merge's context).
                if seen is None:
                    seen = self.entries(old, *paths)
                if result == seen.get(path):
                    continue
                carried = (path, result) in written
            yield commit, path, modes, carried, old_oid, result[1] if result else None

    def written_by(self, commits, path):
        """What each of these commits itself changed under path, as _raw_changes gives it. One that is not in this clone
        is left out."""
        return list(self._raw_changes("log", "--format=commit%x00%H", "--no-show-signature", "--no-notes", "--root",
                                      "--ignore-missing", "--no-walk", *commits, paths=(path,)))

    def versions(self, sha, path, *, count):
        """What the last count commits that changed path did to it, newest first, along the first parents from sha (a
        merge counts as one commit, against its first parent), as _raw_changes gives it."""
        return list(self._raw_changes("log", "--format=commit%x00%H", "--no-show-signature", "--no-notes", "--root",
                                      "--first-parent", "--diff-merges=first-parent", f"--max-count={count}", sha,
                                      paths=(path,)))

    def holding(self, commit, tip):
        """The commits in the history of tip that have commit in theirs, itself included."""
        out = self.run("rev-list", "--ancestry-path", f"{commit}..{tip}", "--").stdout.decode("ascii")
        return {commit, *out.split()}

    def merge_parents(self, old, pinned):
        """区间内每个合并提交的父提交数。"""
        out = self.run("rev-list", "--merges", "--parents", f"{old}..{pinned}", "--").stdout.decode("ascii")
        return {line.split()[0]: len(line.split()) - 1 for line in out.splitlines() if line.strip()}

    def entries(self, sha, *paths):
        """整棵树每个路径的（模式, 对象 ID），不跟随符号链接。"""
        out = self.run("ls-tree", "-r", "-z", "--full-tree", sha, "--", *paths).stdout
        found = {}
        for record in out.split(b"\0"):
            if record:
                metadata, name = record.split(b"\t", 1)
                mode, _, oid = metadata.decode("ascii").split()
                found[name.decode("utf-8", "surrogateescape")] = (mode, oid)
        return found

    def commit_author(self, sha):
        out = self.run("show", "-s", "--no-notes", "--no-show-signature", "--format=%an%x00%ae", sha).stdout
        return out.rstrip(b"\n").decode("utf-8", "surrogateescape").split("\0", 1)

    def _commit_changes(self, command, *revisions):
        for commit, path, modes, _, _ in self._raw_changes(command, *revisions):
            yield commit, path, modes

    def _raw_changes(self, command, *revisions, paths=()):
        """(提交, 路径, (旧模式, 新模式), 新侧（模式, 对象 ID，删除时为 None），旧对象 ID)。"""
        out = self.run(command, "--raw", "--no-abbrev", "--no-renames", "-z", "--no-ext-diff", "--no-textconv",
                       "--ignore-submodules=none", *revisions, "--", *paths).stdout
        records = iter(out.split(b"\0")[:-1])
        commit = revisions[-1]  # The diff endpoint, or the new-side commit from each log header.
        for header, path in zip(records, records):
            if header == b"commit":
                commit = path.decode("ascii")
                continue
            old, new, old_oid, oid = header.lstrip(b"\n:").split()[:4]
            result = None if new == b"000000" else (new.decode("ascii"), oid.decode("ascii"))
            yield commit, path.decode("utf-8", "surrogateescape"), (old, new), result, old_oid.decode("ascii")
