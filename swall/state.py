"""本地 JSON 状态、审阅队列、跨进程锁。"""
import contextlib
from collections import deque
from contextvars import ContextVar
import errno
import hashlib
import json
import os
import re
import stat
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import locations

try:
    # Windows 上读者按 health.read 的方式（带 FILE_SHARE_DELETE）开着 state.json、settings.json 时 os.replace 会被拒；
    # replace_file 改用 POSIX 语义的改名，其余和 os.replace 一样。
    from .health import replace_file as _replace_file
except Exception:   # health 坏了也照常写（同 scan.py），只是读者开着文件时可能被拒
    _replace_file = os.replace


HANDOFF_REMIND_SECONDS = 24 * 3600
HANDOFF_READ_SECONDS = 600   # a session that took a handoff file has read it by then (just_taken)

# What state.json keeps for each group, listed here and nowhere else: removing a group takes these out
# (groupadmin._remove_plan), and when a group's key changes they move with it (migration). A new table goes in here
# (tests.test_group_state finds one that does not), never into repos[key], which every scan writes anew.
# Tables by group key. group_info (groupinfo.refresh) and own_commits (send.push_own) are the group's information and
# this device's own pushes; muted (parser.refresh_muted), quiet_names (the scan) and mute_prev_cell (bridgeadmin.mute)
# are who has muted the group, in effect here, the letters that came while this device's user had, and their own
# platform cell before muting. repo_groups (discovery.note): the groups there are in the group's repository.
GROUP_STATE_FIELDS = (
    "repos", "managed_clones", "farewells", "join_requests", "pending_invites", "invite_checks", "member_events",
    "group_notices", "roster_retry", "query_dates", "announcement_ids", "announcement_outbox", "admin_groups",
    "joined_members", "departures", "send_previews", "send_receipts", "published", "activity_at",
    "group_info", "muted", "quiet_names", "mute_prev_cell", "own_commits", "repo_groups")
# Tables by Store.key(group key, ...): one entry for each letter, mention or status file.
GROUP_ITEM_FIELDS = (
    "handled", "handed_off_at", "handoff_backends", "handoffs", "plans", "mentions", "mention_retries", "seen",
    "shown", "own_status_commits", "handled_at", "local_unread", "known", "auto_handoffs")
# Tables by repository (owner/name, casefolded), for every group in it: kept while one of them is.
REPO_STATE_FIELDS = ("repo_info",)


def group_item_lists(state):
    """(holder, field) of each list of Store.key(group key, ...) and Store.key("warning", group key, ...) in state."""
    for holder, field in ((state, "tray_letters"), (state, "attention_before_ack"),
                          (state.get("last_ui_launch", {}), "attention")):
        if field in holder:
            yield holder, field


class LockBusy(RuntimeError):
    pass


MUTEX_WAIT = 10.0   # 秒：_mutex 最多等这么久（原先 Windows 的 LK_LOCK 约 10 秒后报错，Mac 的 flock 无限期等）


@contextlib.contextmanager
def _mutex(path, wait=None):
    """内核在进程退出时释放锁；锁定的文件本身不删除或替换。

    最多等 wait 秒（默认 MUTEX_WAIT），拿不到就抛 TimeoutError（OSError 的子类，调用方原有的 except OSError 照样
    接得住）。两个平台一样：别的进程一直占着、或同一进程嵌套拿同一把锁时报错，而不是无限期卡住（Mac 的 flock
    按打开的文件算锁，同一进程把同一个文件打开两次也会互相挡住）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    limit = MUTEX_WAIT if wait is None else wait
    deadline = time.monotonic() + limit
    with path.open("a+b") as f:
        if os.name == "nt":
            import msvcrt

            def take():
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)

            def give():
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

            busy = {errno.EACCES, getattr(errno, "EDEADLOCK", errno.EDEADLK)}
        else:
            import fcntl

            def take():
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)

            def give():
                fcntl.flock(f, fcntl.LOCK_UN)

            busy = {errno.EAGAIN, errno.EWOULDBLOCK}
        while True:
            try:
                take()
                break
            except OSError as e:
                if e.errno not in busy:
                    raise
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(0.05, remaining))
                if time.monotonic() >= deadline:
                    raise TimeoutError(errno.ETIMEDOUT, f"等了 {limit:g} 秒仍拿不到锁：{path.name}") from None
        try:
            yield
        finally:
            give()


def _alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() == 5  # Access denied, process exists
        try:
            return kernel.WaitForSingleObject(wintypes.HANDLE(handle), 0) == 258
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


class StateDamaged(ValueError):
    def __init__(self):
        super().__init__("本机扫描记录 state.json 为空或已损坏，扫描已停止。请退出 Dot Bridge，保留原文件并从备份恢复。"
                         "没有备份时，把它改名后重新打开：各群要重新确认一次，还没发出的信和转交记录会丢失")


def read_json(path, default=None):
    try:
        with path.open(encoding="utf-8") as f:
            from .portable import paths
            try:
                value = json.load(f)
            except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
                if path.name == "state.json":
                    raise StateDamaged() from error
                raise
            if path.name == "state.json":
                if not isinstance(value, dict) or not isinstance(value.get("repos", {}), dict):
                    raise StateDamaged()
                if any(not isinstance(record, dict) for record in value.get("repos", {}).values()):
                    raise StateDamaged()
            return paths(path, value, loading=True)
    except FileNotFoundError:
        return default


def write_text_atomic(path, text, *, errors="strict"):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False,
                                       mode="w", encoding="utf-8", errors=errors, newline="\n")
    try:
        with temp:
            temp.write(text)
            temp.flush()
            os.fsync(temp.fileno())
        _replace_file(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def write_json(path, value):
    # Git paths can contain surrogateescaped bytes. Store them as JSON escapes.
    from .portable import paths
    value = paths(path, value, loading=False)
    write_text_atomic(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n", errors="backslashreplace")


def _plain_directory(path):
    """Release markers must be real directories, including on Windows with junctions."""
    try:
        info = path.lstat()
    except OSError:
        return False
    reparse = os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return stat.S_ISDIR(info.st_mode) and not reparse


class FileLock:
    def __init__(self, path, stale_after=600, *, wait=0):
        self.path = Path(path)
        self.stale_after = stale_after
        self.wait = wait
        self.token = uuid.uuid4().hex
        self.guard = self.path.parent / ".locks.guard"
        self.releases = self.path.parent / ".pending-releases" / self.path.name

    def _release_if_owned(self, token):
        value = read_json(self.path)
        if isinstance(value, dict) and value.get("token") == token:
            self.path.unlink()

    def _release_dirs(self):
        return _plain_directory(self.releases.parent) and _plain_directory(self.releases)

    def _drain_releases(self):
        # guard 串行处理释放标记。旧持有者可能在锁过期换主后才登记。
        if not self._release_dirs():
            return
        for marker in self.releases.glob("*"):
            if not re.fullmatch("[0-9a-f]{32}", marker.name) or not _plain_directory(marker):
                continue
            with contextlib.suppress(ValueError):  # 损坏的 JSON 沿用下方的过期判断
                self._release_if_owned(marker.name)
            # Only remove empty markers. Never descend into unexpected contents.
            try:
                marker.rmdir()
            except OSError:
                # Reusing the same FileLock must not let this leftover marker release the next owner.
                if marker.name == self.token:
                    self.token = uuid.uuid4().hex

    def observed_active(self, *, read=read_json):
        """Read-only observation. Lock acquisition checks again under the guard."""
        if not self.path.exists():
            return False
        if self.stale_after is not None and time.time() - self.path.stat().st_mtime >= self.stale_after:
            return False
        try:
            value = read(self.path)
            token = value.get("token") if isinstance(value, dict) else None
            if (isinstance(token, str) and re.fullmatch("[0-9a-f]{32}", token)
                    and self._release_dirs() and _plain_directory(self.releases / token)):
                return False
            return _alive(int(value["pid"]))
        except (ValueError, KeyError, TypeError, OverflowError):
            return self.stale_after is not None

    def active(self):
        with _mutex(self.guard):
            self._drain_releases()
            return self.observed_active()

    def __enter__(self):
        deadline = time.monotonic() + self.wait
        while True:
            with _mutex(self.guard):
                self._drain_releases()
                if not self.observed_active():
                    write_json(self.path, {"pid": os.getpid(), "token": self.token})
                    return self
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LockBusy("已有操作正在运行")
            time.sleep(min(0.2, remaining))

    def refresh(self):
        with _mutex(self.guard):
            if (read_json(self.path) or {}).get("token") != self.token:
                raise LockBusy("锁已过期，请重新运行")
            self.path.touch()

    def while_owned(self, action):
        """执行短操作时防止其他进程接走过期锁。"""
        with _mutex(self.guard):
            if (read_json(self.path) or {}).get("token") == self.token:
                return action()
            return False

    def __exit__(self, *exc):
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(_mutex(self.guard))
            except TimeoutError:
                # mkdir 原子发布 token，其他进程取得 guard 后即可清理。
                for directory in (self.releases.parent, self.releases, self.releases / self.token):
                    try:
                        directory.mkdir()
                    except FileExistsError:
                        if not _plain_directory(directory):
                            raise
                return
            self._release_if_owned(self.token)


def device_keys(state):
    """The device messages and requests waiting that the tray blinks for: without those the user knows of."""
    return device_waiting(state) - quiet_keys(state)


def device_waiting(state):
    """The device messages and requests waiting for the user, all of them counted as to review (scan._summary)."""
    devices = state.get("devices", {})
    if devices.get("status") != "active":
        return set()
    from .device_protocol import timestamp
    keys = {Store.key("devices", row["request_hash"]) for row in devices.get("requests", [])
            if 0 <= time.time() - timestamp(row["at"]) < 86400}
    me = devices.get("repo", {}).get("me")
    keys.update(Store.key("devices", item["id"]) for item in devices.get("messages", {}).values()
                if item["to"] == me and not item["read"])
    if devices.get("remote"):
        from .remote_groups import news
        keys.update(Store.key("devices", key) for key in news(state))
    return keys


def withdraw_waiting(store, state, *keys):
    """Letters no longer waiting (read, replied to, ignored, changed by their sender, muted): what still waits for a
    running session with them is taken back in the same state write (handoff.withdraw), so that no session takes it in
    after that. All of them at once: the others of one handoff file are left waiting anew, and none of these is to be
    among them. Returns whether a record changed."""
    records = state.get("handoffs")
    rows = [records.get(key) for key in keys] if isinstance(records, dict) else []
    if any(isinstance(r, dict) and r.get("outcome") == "queued_for_session"
           for row in rows if isinstance(row, list) for r in row):
        from .handoff import withdraw
        return withdraw(store, state, set(keys))
    return False


def just_taken(state, key, note):
    """After withdraw_waiting: a running session has this moment taken this letter's handoff file (note, as its record
    names it) and is about to read it. Its record still waits (the session's claim came before the withdrawal), or
    the window has already noted the claim (handoff.settle_sessions), less than HANDOFF_READ_SECONDS ago."""
    records = state.get("handoffs")
    rows = records.get(key) if isinstance(records, dict) else None
    return any(isinstance(r, dict) and r.get("note") == note
               and (r.get("outcome") == "queued_for_session" or r.get("outcome") == "claimed"
                    and time.time() - (r.get("claimed_at") or 0) < HANDOFF_READ_SECONDS)
               for r in (rows if isinstance(rows, list) else ()))


def handed(record):
    """A handoffs[key] record of a handoff that reached its target (one that failed does not count, nor one that
    waited for a running session that never took it). One waiting for a session counts."""
    return isinstance(record, dict) and record.get("outcome") not in (None, "failed", "unclaimed")


def by_user(record):
    """Whether the user made this handoff (origin "clicked", or none: before there was another), not swall.autohandoff:
    of a letter that went on its own the user knows nothing yet."""
    return isinstance(record, dict) and record.get("origin") != "auto"


def handed_keys(state, *, auto=False):
    """Letters the user handed off to where they went (handed). They stay waiting and counted until they are marked as
    read, but make neither the tray blink nor the window come up again, not after a day either: one notice a day after
    says they are still not marked as read (handoff.remind). Another version of the letter is another key. auto: those
    that went on their own (by_user) as well; without it they are letters waiting like any other."""
    records = state.get("handoffs", {})
    return {key for key, rows in (records.items() if isinstance(records, dict) else ())
            if isinstance(rows, list) and any(handed(r) and (auto or by_user(r)) for r in rows)}


def queued_reads(state):
    """Letters and device messages marked as read whose receipt has not gone out yet (about to, or no network):
    they are read for the user, and the windows list them so. One whose receipt was refused waits again."""
    return {read_key(task) for task in state.get("outbox", {}).values()
            if isinstance(task, dict) and task.get("status") == "pending"} - {None}


def read_key(task):
    """The letter or device message that a task in the outbox is the read receipt of (None: it is no receipt, or is
    damaged). A letter marked as read while a scan had already queued the next commit's copy of it (another reader's
    tick) has no queue_key: it is the same letter all the same."""
    if task.get("queue_key"):
        return task["queue_key"]
    if task.get("kind") == "read":
        parts = [task.get(field) for field in ("group", "filename", "fingerprint")]
        return Store.key(*parts) if all(parts) else None
    envelope = task.get("envelope")
    if task.get("kind") == "device" and isinstance(envelope, dict) and "message" in envelope:
        return Store.key("devices", envelope["message"])
    return None


def put_back(state, key):
    """The user has taken back what was done with this letter or device message (its read receipt, ignoring it), or
    its handoff to a running session went back with another letter of the same handoff file and could not be left there
    again (handoff.withdraw), or with the working folder the user unlinked, changed or turned the hooks off in
    (handoff.withdraw_folder), and it waits again: nothing new, so it is quiet (known_keys) until something else is
    done with it (Store.save) or it is gone (Store.snapshot)."""
    state.setdefault("known", {})[key] = time.time()


def known_keys(state):
    """What waits because the user put it back: marked as unread on this device (local_unread), or put_back."""
    keys = set()
    for field in ("local_unread", "known"):
        rows = state.get(field)
        keys.update(rows if isinstance(rows, dict) else ())
    return keys


def quiet_keys(state):
    """What the user knows of already, and so neither makes the tray blink nor brings the window up, waiting and
    counted or not: marked as read with the receipt still to go out (queued_reads), handed off (handed_keys), or put
    back by the user (known_keys; also one whose handoff went back with another letter's and could not be left for a
    session again, handoff.withdraw, or with the working folder the user unlinked, handoff.withdraw_folder). What comes
    back without the user doing it to this letter is news, and blinks: another version of it (another key), unread
    again on the remote, its receipt refused, no session took the handoff (or it was taken back as the uninstaller or a
    sync found its folder no longer linked; one unread here stays quiet then)."""
    remote = state.get("remote", {})   # what a session asks, seen in its remote group: it waits for an answer
    return queued_reads(state) | handed_keys(state) | known_keys(state) | {
        Store.key("devices", key) for key in remote.get("read", ()) if key in remote.get("asks", {})}


def pending_keys(state, now=None):
    """The same letter and warning identities for scan reminders and tray blinking: the letters waiting, without those
    the user knows of (quiet_keys), and the warnings. now is not used any more (kept for callers)."""
    letters = state.get("tray_letters")
    if letters is None:
        # Before the first upgraded scan, use known letter identities from step 6.
        letters = []
        for key in state.get("last_ui_launch", {}).get("attention", []):
            try:
                parts = json.loads(key)
            except (TypeError, ValueError):
                continue
            if isinstance(parts, list) and len(parts) == 3:
                letters.append(key)
    if not isinstance(letters, list) or not all(isinstance(key, str) for key in letters):
        raise ValueError("Invalid tray letter index")
    keys = set(letters).difference(state.get("handled", {}), quiet_keys(state))
    records = state.get("repos", {})
    for group in state.get("tray_repos", records):
        record = records.get(group, {})
        for path in record.get("pending_warnings", []):
            keys.add(Store.key("warning", group, path, record["last_sha"]))
    return keys


def review_count(state, items, groups):
    """How many wait for the user to review: (letters and device messages, warnings). items: the queue (Store.items),
    without what is done with (handled) or marked as read with the receipt still to go out (queued_reads), as the
    windows leave them out (the windows also leave out a letter they cannot match to a configured group's reviewed
    commit; it counts here, as it always did in health.json); the device messages and requests waiting, without those
    marked as read; the warnings of groups (group keys). Handed off or put back, they still wait. A scan counts so
    when it ends (scan._summary, for health.json), the tray each time the state changes (its tooltip, Store.save)."""
    read = queued_reads(state)
    done = state.get("handled", {}).keys() | read
    letters = sum(1 for item in items if Store.key(item["repo"], item["filename"], item["fingerprint"]) not in done)
    records = state.get("repos", {})
    warnings = sum(len(records.get(group, {}).get("pending_warnings") or ()) for group in groups)
    return letters + len(device_waiting(state) - read), warnings


def _tray_view(state):
    """What the tray makes of a state: what it blinks for, and what it leaves out, by reason (quiet_keys); and which
    of the letters the last scan listed are done with since, which its tooltip counts (review_count) whether they
    blinked or not. None when it cannot be read (the tray then keeps what it had)."""
    try:
        handled = state.get("handled", {})
        done = frozenset(key for key in state.get("tray_letters") or () if key in handled)
        return (pending_keys(state) | device_keys(state), queued_reads(state), handed_keys(state), known_keys(state),
                done)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


class _Loaded(dict):
    """state.json as read to be changed, with what the tray made of it then (Store.save)."""


def safe_child(root, *parts):
    """Canonicalize only the trusted root, then check each original component."""
    root = Path(root).resolve()
    relative = Path(*parts)
    if relative.anchor or not relative.parts or ".." in relative.parts:
        raise ValueError("群组数据路径越界或包含链接")
    path = root
    for component in relative.parts:
        path = path / component
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("群组数据路径越界或包含链接")
    return path


class Store:
    def __init__(self, data):
        self.data = Path(data).resolve()
        self.queue = self.data / "queue"
        self.guard = self.data / ".state.guard"
        self.path = self.data / "state.json"
        self._broadcasting = ContextVar("broadcast_local_write", default=False)
        self._local_stamps = deque(maxlen=256)

    @contextlib.contextmanager
    def broadcasting(self):
        token = self._broadcasting.set(True)
        try:
            yield
        finally:
            self._broadcasting.reset(token)

    def _ui_stamp(self):
        return tuple(path.stat().st_mtime_ns if path.exists() else None for path in (self.path, self.queue))

    @contextlib.contextmanager
    def _observe_write(self):
        if not self._broadcasting.get():
            yield
            return
        before = self._ui_stamp()
        yield
        after = self._ui_stamp()
        if before != after:
            self._local_stamps.append((before, after))

    def already_broadcast(self, before, after):
        # An intervening external writer breaks the chain and forces a full refresh.
        for start, end in self._local_stamps.copy():
            if start == before:
                before = end
                if before == after:
                    return True
        return False

    @staticmethod
    def key(*parts):
        return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))

    def item_key(self, item):
        return self.key(item["repo"], item["filename"], item["fingerprint"])

    def drop_handoff(self, *items, state=None):
        """删交接单，连同 macOS 上为它生成的终端启动脚本（交给 CLI 时才有）。等着会话来领的投递先撤回，再删文件：会话不会领到
        一个已经不在的文件。会话抢先领走、正要读的那份不删（just_taken），留给 handoff.sweep：它核对时会得“不符”。
        几封一起删就一起给。已经持锁的调用方传自己手里的 state（由它写回），不传就自己拿锁。返回转交记录有没有变。"""
        if state is None:
            with _mutex(self.guard):
                state = self._load()
                changed = self.drop_handoff(*items, state=state)
                if changed:
                    self.save(state)
                return changed
        changed = withdraw_waiting(self, state, *map(self.item_key, items))
        for item in items:
            path = self.handoff_path(item)
            if just_taken(state, self.item_key(item), f"{path.parent.name}/{path.name}"):   # handoff.note_name
                continue
            path.unlink(missing_ok=True)
            path.with_suffix(".command").unlink(missing_ok=True)
        return changed

    def handoff_dir(self, group):
        """Each group's handoff files are in a folder of their own: opening one shows no other group's."""
        digest = hashlib.sha256(self.key(group).encode("utf-8", "surrogatepass")).hexdigest()[:16]
        return locations.handoff_dir(self.data.absolute()) / ("g-" + digest)

    def handoff_path(self, item):
        digest = hashlib.sha256(self.item_key(item).encode("utf-8", "surrogatepass")).hexdigest()[:24]
        return self.handoff_dir(item["repo"]) / (digest + ".md")

    def _read_state(self):
        state = read_json(self.path, {})
        if "member_events" in state:
            from .notices import migrate
            migrate(state)
        state.setdefault("notices", [])
        for key in ("repos", "seen", "shown", "handled", "handed_off_at", "plans", "mentions", "mention_retries",
                    "outbox", "published"):
            state.setdefault(key, {})
        return state

    def _load(self):
        """state.json to be changed and saved, under the guard."""
        state = _Loaded(self._read_state())
        state.view = _tray_view(state)
        return state

    def save(self, state):
        """Write state.json, under the guard. Every change of it is written here (all but the old group names'
        one-time change, migration._publish, and putting back what was there when that or groupadmin._publish fails),
        so what the user does with a letter, a warning or a device message shows
        on the tray at once, whichever window or command did it: when what it blinks for, or leaves out, is not what
        it was (_tray_view), its doorbell rings (health.ring: nothing happens when no tray runs)."""
        view = state.view if isinstance(state, _Loaded) else _tray_view(self._read_state())
        known = state.get("known")
        if known:   # something else has been done with these since they were put back
            for key in known.keys() & (queued_reads(state) | handed_keys(state) | state.get("handled", {}).keys()):
                del known[key]
        write_json(self.path, state)
        now = _tray_view(state)
        if isinstance(state, _Loaded):
            state.view = now
        if now != view:
            with contextlib.suppress(Exception):   # as without health.replace_file: the state is written all the same
                from .health import ring
                ring(self.data)

    def read(self):
        if not self.guard.exists():
            return self._read_state()
        with _mutex(self.guard):
            return self._read_state()

    @contextlib.contextmanager
    def edit(self):
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            yield state
            self.save(state)

    def is_seen(self, repo, filename, blob_id, *, state=None):
        if state is None:
            state = self.read()
        return self.key(repo, filename, blob_id) in state["seen"]

    def mark_seen(self, repo, filename, blob_id, *, checked=None, cached_head=None):
        key = self.key(repo, filename, blob_id)
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            if checked is not None or cached_head is not None:
                from .history import checked_commit
                record = state["repos"].get(repo, {})
                sha = checked_commit(record)
                if not sha or checked is not None and sha != checked:
                    return None
                if cached_head is not None:
                    cached_sha, cached_oids = cached_head
                    oids = record.get("inbox_oids", cached_oids if sha == cached_sha else None)
                    if oids is None:
                        return NotImplemented  # First lookup after upgrading an old scan.
                    if oids.get(filename) != blob_id:
                        return None
            if key not in state["seen"]:
                state["seen"][key] = time.time()
                self.save(state)
                return True
            return False

    def mark_shown(self, item):
        """The review window displayed this version's full text (same key as handled). Only such letters can be
        analysis background (analyze.reviewed_letters); a state written before this field shows none."""
        key = self.item_key(item)
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            if key not in state["shown"]:
                state["shown"][key] = time.time()
                self.save(state)

    def _queue_path(self, repo, filename):
        name = f"{repo}__{filename}.json"
        digest = hashlib.sha256(self.key(repo, filename).encode("utf-8", "surrogatepass")).hexdigest()
        fallback = self.queue / ("~" + digest + ".json")
        if (re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
                or re.match(r"(?i)^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])\.", name)
                or len(name.encode("utf-8", "surrogatepass")) > 220 or fallback.exists()):
            return fallback, read_json(fallback)
        path = self.queue / name
        existing = read_json(path)
        if existing and (existing["repo"], existing["filename"]) != (repo, filename):
            # Windows / macOS can fold case or normalize distinct Git filenames.
            return fallback, read_json(fallback)
        return path, existing

    def items(self, read=read_json):
        """The queue's items as they are now, one removed meanwhile left out. The tray reads them without the guard,
        with health.read (a writer can replace a file it has open; one it cannot read is left out), to count what
        waits (review_count); a write meanwhile rings it again (save)."""
        return [item for item in map(read, self.queue.glob("*.json")) if isinstance(item, dict)]

    def snapshot(self, *, tray_repos=None, previous_letters=None):
        guarded = tray_repos is not None or self.guard.exists()
        with _mutex(self.guard) if guarded else contextlib.nullcontext():
            state = self._read_state() if tray_repos is None else self._load()
            items = self.items()
            # 首次写入先创建永久状态锁。若读到一半才出现写者，持锁重取两个来源。
            if not guarded and self.guard.exists():
                return self.snapshot()
            pending = sorted((i for i in items if self.item_key(i) not in state["handled"]),
                             key=lambda i: (i["filename"], i["repo"]))
            if tray_repos is not None:
                if previous_letters is not None:
                    # Capture before publishing, including letters suppressed by mute or do not disturb.
                    previous_letters.update(state.get("tray_letters") or ())
                letters = [self.item_key(i) for i in pending]
                known = state.get("known") or {}
                gone = known.keys() - set(letters)   # put back, and another version came or it was read elsewhere
                if gone and state.get("devices", {}).get("status") == "active":
                    gone -= device_waiting(state)
                else:   # what waits there is not known now
                    gone = {key for key in gone if not key.startswith('["devices",')}
                if gone or letters != state.get("tray_letters") or tray_repos != state.get("tray_repos"):
                    for key in gone:
                        del known[key]
                    state.update(tray_letters=letters, tray_repos=tray_repos)
                    self.save(state)
            return state, pending

    def pending(self):
        return self.snapshot()[1]

    def due_handoffs(self, repo, now):
        """返回本仓库到期的交接及其到期时间；旧记录从首次扫描时起计时。"""
        with _mutex(self.guard):
            state = self._load()
            starts = state["handed_off_at"]
            due = {}
            migrated = False
            for key, status in state["handled"].items():
                if status != "handed_off" or json.loads(key)[0] != repo:
                    continue
                if key not in starts:
                    starts[key] = now
                    migrated = True
                deadline = starts[key] + HANDOFF_REMIND_SECONDS
                if deadline <= now:
                    due[key] = deadline
            if migrated:
                self.save(state)
            return due

    def put(self, item):
        """写入待审项；仅在重新入队已到期的交接时返回 True。"""
        with _mutex(self.guard):
            key = self.item_key(item)
            state = self._load()
            status = state["handled"].get(key)
            if status == "handed_off":
                started = state["handed_off_at"].get(key)
                if started is None or time.time() < started + HANDOFF_REMIND_SECONDS:
                    return False
                del state["handled"][key]
                del state["handed_off_at"][key]
                backend = state.get("handoff_backends", {}).pop(key, None)   # none kept: where it went is unknown
                attention = state.get("last_ui_launch", {}).get("attention", [])
                if key in attention:
                    attention.remove(key)
                item = dict(item, handed_off=True, handoff_backend=backend, handed_off_at=started)
            elif status == "read_elsewhere":
                # 远端恢复了同一封未读信；上次的发送计划属于此前的回执。
                del state["handled"][key]
                state.get("handled_at", {}).pop(key, None)
                plan = state["plans"].pop(key, None)
                if plan and plan.get("mention"):
                    reminder = self.key(item["repo"], plan["filename"], plan["candidate"])
                    if state["mentions"].get(reminder) not in ("sent", "skipped"):
                        state["mention_retries"][reminder] = plan["to"]
                self.save(state)
            elif key in state["handled"]:
                return False
            path, current = self._queue_path(item["repo"], item["filename"])
            withdrawn = False
            if current and current["fingerprint"] != item["fingerprint"]:
                withdrawn = self.drop_handoff(current, state=state)
            elif current and current.get("handed_off"):
                item = dict(item, handed_off=True, handoff_backend=current.get("handoff_backend"),
                            handed_off_at=current.get("handed_off_at"))
            write_json(path, item)
            if withdrawn or status == "handed_off":
                # Publish the reminder only after its provenance is back in the queue.
                self.save(state)
            return status == "handed_off"

    def _discard(self, item):
        path, current = self._queue_path(item["repo"], item["filename"])
        if current and current["fingerprint"] == item["fingerprint"]:
            path.unlink()

    def remove_stale(self, item):
        with _mutex(self.guard):
            self._discard(item)
            state = self._load()
            if self.drop_handoff(item, state=state):
                self.save(state)

    def quiet_items(self, state, group):
        """The group's queue items that muting it here takes out (the mute card counts them, bridgeadmin.mute): letters
        waiting to be reviewed, but a malformed one (a warning, design §4.5), one ignored (its item kept, to be
        unignored) and one marked as unread on this device (local_unread: it waits as asked, archived too), as the
        scan leaves them. state: state.json as read."""
        handled, local = state.get("handled", {}), state.get("local_unread", {})
        return [item for item in self.items() if item.get("repo") == group and not item.get("format_error")
                and self.item_key(item) not in handled and self.item_key(item) not in local]

    def drop_quiet(self, state, group, names=None):
        """Under the guard (state: as Store.edit loaded it): take quiet_items out of the queue as remove_stale does,
        only those of names when given. Returns the file names taken out."""
        items = [item for item in self.quiet_items(state, group) if names is None or item["filename"] in names]
        for item in items:
            self._discard(item)
        self.drop_handoff(*items, state=state)
        return {item["filename"] for item in items}

    def record_delivery(self, state, task, candidate):
        group = task["group"]
        state["outbox"].pop(task["id"])
        published = {k: task[k] for k in ("id", "group", "kind", "filename", "identity", "blob", "draft", "to") if k in task}
        state["published"].setdefault(group, {})[task["filename"]] = dict(published, candidate=candidate)
        if task["kind"] == "compose":
            # Scans retire the chat overlay. Keep only the ID and SHA for send-status.
            state.setdefault("send_receipts", {}).setdefault(group, {})[task["id"]] = candidate
        if task["kind"] == "compose" and task["draft"]["mention"]:
            key = self.key(group, task["filename"], candidate)
            state["mention_retries"][key] = task["to"]

    def finish(self, item, status, *, require_pending=False, delivery=None):
        with self.finishing(item, status, require_pending=require_pending, delivery=delivery):
            pass

    def kept_items(self, group):
        """The queue items of a group kept for an ignored letter (ignore keeps them so that it can be undone)."""
        with _mutex(self.guard):
            handled = self._read_state()["handled"]
            items = [read_json(p) for p in self.queue.glob("*.json")]
        return [i for i in items if i and i["repo"] == group and handled.get(self.item_key(i)) == "ignored"]

    def refresh_kept(self, item, pin, oid, raw):
        """Another recipient ticked the same letter. Keep the analysis and the live ignore decision."""
        with _mutex(self.guard):
            path, current = self._queue_path(item["repo"], item["filename"])
            if current and self.item_key(current) == self.item_key(item):
                write_json(path, dict(current, pinned=pin, blob_id=oid, raw=raw))

    def unignore(self, item):
        """Undo ignore: the letter waits to be reviewed again (its queue item was kept, or is item now). Returns
        False when it was not ignored."""
        key = self.item_key(item)
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            if state["handled"].get(key) != "ignored":
                return False
            del state["handled"][key]
            state.get("handled_at", {}).pop(key, None)
            put_back(state, key)
            path, current = self._queue_path(item["repo"], item["filename"])
            if not current:   # ignored by an older version, which did not keep it (another version: that one waits)
                write_json(path, item)
            self.save(state)
        self.log("unignored", item["repo"], item["filename"])
        return True

    def mark_unread_here(self, item):
        """Unread on this device only, for a letter read on the remote (its receipt pushed, or read elsewhere): the
        remote stays read. Its queue item (rebuilt from the reviewed copy) waits again; local_unread[key] keeps what
        handled said, for mark_read_here. Scans keep it (scan.scan) until then."""
        key = self.item_key(item)
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            if key in state.get("local_unread", {}):
                return False
            status = state["handled"].pop(key, None)
            state.get("handled_at", {}).pop(key, None)
            state.setdefault("local_unread", {})[key] = dict(at=time.time(), status=status)
            path, current = self._queue_path(item["repo"], item["filename"])
            if current and current["fingerprint"] != item["fingerprint"]:
                self.drop_handoff(current, state=state)
            write_json(path, item)
            self.save(state)
        self.log("unread_here", item["repo"], item["filename"])
        return True

    def mark_read_here(self, key):
        """Read again after mark_unread_here: only this device changes, nothing is pushed (the remote is read). The
        letter leaves the queue; handled says what it said before (read elsewhere when it said nothing)."""
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            entry = state.get("local_unread", {}).pop(key, None)
            if entry is None:
                return False
            group, filename, _ = json.loads(key)
            path, current = self._queue_path(group, filename)
            # Ignored meanwhile, it stays ignored, its queue item kept for unignore; only unread here no more.
            ignored = state["handled"].get(key) == "ignored"
            if not ignored:
                status = entry.get("status") if isinstance(entry, dict) else None
                state["handled"][key] = (status if status in ("replied", "marked_read", "read_elsewhere")
                                         else "read_elsewhere")
                state.setdefault("handled_at", {})[key] = time.time()
                withdraw_waiting(self, state, key)
            self.save(state)
            if current and self.item_key(current) == key and not ignored:
                path.unlink()
        self.log("read_here", group, filename)
        return True

    @contextlib.contextmanager
    def finishing(self, item, status, *, require_pending=False, delivery=None):
        """Allow a receipt to be queued against the pending item in the same state write. A handoff is not one of
        these: it only adds to handoffs[key] (handoff.add_records). "handed_off" is still read in an older state
        until the migration has moved it (migration.migrate_handoffs)."""
        if status not in ("replied", "marked_read", "ignored", "read_elsewhere"):
            raise ValueError("未知的处理状态")
        with _mutex(self.guard), self._observe_write():
            state = self._load()
            key = self.item_key(item)
            if require_pending:
                _, current = self._queue_path(item["repo"], item["filename"])
                if key in state["handled"] or not current or self.item_key(current) != key:
                    raise ValueError("此信已移出队列或内容已更新")
            yield state
            different_blob = False
            if delivery:
                _, current = self._queue_path(item["repo"], item["filename"])
                if current and self.item_key(current) == key:
                    different_blob = bool(current.get("blob_id") and current["blob_id"] != item["blob_id"])
                    # A delayed receipt can land after the reminder moved the handoff back to the queue.
                    if (not different_blob and delivery[0].get("handoff") and current.get("handed_off")
                            and current.get("handed_off_at") is not None and key not in state["handled"]):
                        state["handled"][key] = "handed_off"
                        state["handed_off_at"][key] = current["handed_off_at"]
                        state.setdefault("handoff_backends", {})[key] = current["handoff_backend"]
            # A receipt (or a concurrent scan observing it) doesn't supersede a handoff.
            keep_handoff = (state["handled"].get(key) == "handed_off"
                            and (delivery is not None or status == "read_elsewhere"))
            if not different_blob and not keep_handoff and (status != "read_elsewhere" or key not in state["handled"]):
                state["handled"][key] = status
                state.setdefault("handled_at", {})[key] = time.time()
                withdraw_waiting(self, state, key)
                if status != "ignored":   # handled here now: no longer unread here only
                    # Ignored, it stays unread here underneath: unignore brings it back as it was, and a scan meanwhile
                    # does not take it as read elsewhere (its receipt is ticked on the remote).
                    state.get("local_unread", {}).pop(key, None)
            if not different_blob and not keep_handoff:
                state["handed_off_at"].pop(key, None)
                state.get("handoff_backends", {}).pop(key, None)
            if status == "read_elsewhere" and not keep_handoff and key not in handed_keys(state, auto=True):
                self.drop_handoff(item, state=state)   # one an AI may be working from stays (handoff.sweep)
            if delivery:
                self.record_delivery(state, *delivery)
            self.save(state)  # A crash here cannot make a handled item actionable.
            # An ignored letter keeps its queue item: unignore puts it back as it was (kept_items).
            if not different_blob and not (status == "ignored" and state["handled"].get(key) == "ignored"):
                self._discard(item)
        self.log(status, item["repo"], item["filename"])

    def log(self, event, repo="", filename=""):
        self.log_event(event, repo=repo, filename=filename)

    def log_event(self, event, **fields):
        now = datetime.now().astimezone()
        directory = self.data / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        record = dict(time=now.isoformat(timespec="seconds"), event=event, **fields)
        with _mutex(self.guard):
            with (directory / f"{now.date()}.log").open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
