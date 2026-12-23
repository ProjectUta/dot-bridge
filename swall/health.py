"""本体心跳：data/health.json 记下每次扫描的开始、结束和结果；扫描自限并记下卡在哪一行。

只用标准库，swall 的模块只导入同样只用标准库的 swall.locations（安装目录在哪）：别的模块坏了、config.json 坏了，
也一定留下“开始”和“结束”。
不打印（计划任务用 pythonw 运行，sys.stdout 是 None）；临时文件自己在 data/ 里起名，只写 data/ 里的文件。
"""
import contextlib
import errno
import faulthandler
import hashlib
import json
import os
import re
import secrets
import signal
import sys
import time
import traceback
import types
from pathlib import Path

from .locations import ROOT, root_of_data

HEALTH = "health.json"
GUARD = ".health.guard"
HANG_LOG = "scan-hang.log"

# 时长单位为秒。
SCHEMA = 1
T_STALE = 300         # 多久没有新的“开始”算停了（醒着时间）
T_KILL = 840          # 本体自限：满 14 分钟强制退出，记下卡在哪一行
T_HANG = 960          # 进程还活着却超过自限 2 分钟没结束：多半被挂起
T_OFFLINE = 6 * 3600  # 连续离线（醒着时间）
T_OK = 1800           # 仓库多久没成功算红（醒着时间）
CAP = 300             # 托盘定时器最长间隔
G0 = 120              # 托盘重启接续后不开新事件的时长
T_CONFIRM = 60        # 开事件后隔多久复核
T_STALE_WAKE = 720    # 一次性读者在“期间睡过”时的门槛
T_TRAY_STUCK = 900    # 读者判定托盘卡住
BUDGET = 780          # 每次扫描的时间预算
K_RUN = 2             # 连续整次失败 / 连续原因不明的死亡
K_REPO = 3            # 连续拉取被拒
K_BEHIND = 2          # 连续“本机已拉到、安全墙没检查过”
SLEPT_MIN = 30        # 两个时间戳之间睡了超过这么久，算睡过
CLOCK_JUMP = 60       # |Δwall - Δcont| 超过这么多算改了时钟
FREEZE_SLACK = 60     # 托盘两次检查间隔超过 CAP + 这么多算被冻结过
WALL_SLACK = 120      # same_boot：墙钟差和连续时间差最多差这么多
GUARD_WAIT = 2.0      # .health.guard 最多等这么久，拿不到就跳过这次写
GUARD_STEP = 0.02
REPLACE_TRIES = 5     # os.replace 被拒时一共试几次
REPLACE_GAP = 0.02
READ_TRIES = 3        # 读到半截的 JSON 一共读几次
READ_GAP = 0.05
HOLD_TRIES = 3        # hold 一共试几次：读者的 lock_held 会拿一下锁马上放开，正好撞上时再试
HOLD_GAP = 0.05
ORPHAN_AGE = 3600     # 没人认领的临时文件放多久后删除
FETCH_STEP = 200      # 拉取重试一次：等 20 秒 + fetch 的 180 秒
MENTION_STEP = 180    # 重试一条 @ 提醒：两次 gh，各 90 秒
REPO_FIRST_STEP = 300 # 一个仓库的第一步联网：ls-remote 120 秒 + fetch 180 秒
TRAY_WRITE_EVERY = 120   # 托盘至少每这么久写一次 tray.json（读者借托盘的锚点时用）
PAUSE_MAX = 26 * 3600    # 暂停提醒最长的选项 + 1 小时；更晚的结束时间当作已到期（时钟被往回拨了）
STARTS_WINDOW = 3600     # 读者数托盘最近这么久里启动了几次
TRAY_LOCK = "tray.lock"  # 托盘整个生命期持有的系统锁

TEST_MODE = False     # tests/__init__.py 设为 True：真的自限和 SIGTERM 处理一律拒绝


class ForbiddenInTests(BaseException):
    """测试进程调用了真的 faulthandler 自限或 SIGTERM 处理。

    不是 Exception：begin/finish 里保证不抛错的 except Exception 吞不掉它，忘了注入的测试会当场失败。"""


class _Marker:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


UNREADABLE = _Marker("UNREADABLE")   # read() 的结果：文件在，但三次都读不出 JSON 对象
_BUSY = _Marker("BUSY")              # _read() 的结果：文件在，但三次都打不开（被别的程序独占）
ENDED = b"SWALL-END"                 # finish 写不进 health.json 时写进自己的 .tmp，下一次开始据此认出正常结束


# ---- 测试护栏 ----

def _forbid(name):
    if TEST_MODE:
        raise ForbiddenInTests(f"测试里必须注入 {name}，不能用真的")  # i18n: cli


def _arm(seconds, file):
    """自限：seconds 秒后把所有线程的调用栈写进 file 并退出进程。每次运行只设一次。"""
    _forbid("arm")
    faulthandler.dump_traceback_later(seconds, exit=True, file=file)


def _disarm():
    _forbid("disarm")
    faulthandler.cancel_dump_traceback_later()


def _install_sigterm():
    """POSIX：SIGTERM（注销、bootout）抛 SystemExit(143)，好让 finally 记下 terminated。"""
    _forbid("signals")

    def handler(signum, frame):
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, handler)


# ---- 时钟 ----

_K32 = None


def _k32():
    """kernel32 函数表：每个函数都声明 argtypes 和 restype。

    用自己的 WinDLL 实例，不碰进程里共享的那份函数对象。"""
    global _K32
    if _K32 is None:
        import ctypes
        from ctypes import wintypes
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        filetime = ctypes.POINTER(wintypes.FILETIME)
        spec = {
            "QueryUnbiasedInterruptTime": (wintypes.BOOL, (ctypes.POINTER(ctypes.c_uint64),)),
            "GetTickCount64": (ctypes.c_uint64, ()),
            "OpenProcess": (wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)),
            "GetProcessTimes": (wintypes.BOOL, (wintypes.HANDLE, filetime, filetime, filetime, filetime)),
            "WaitForSingleObject": (wintypes.DWORD, (wintypes.HANDLE, wintypes.DWORD)),
            "CloseHandle": (wintypes.BOOL, (wintypes.HANDLE,)),
            "CreateFileW": (wintypes.HANDLE, (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)),
            "SetFileInformationByHandle": (wintypes.BOOL, (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                                           wintypes.DWORD)),
        }
        table = {}
        for name, (restype, argtypes) in spec.items():
            function = getattr(dll, name)
            function.restype = restype
            function.argtypes = argtypes
            table[name] = function
        _K32 = types.SimpleNamespace(**table)
    return _K32


def _awake():
    """醒着的时间：睡眠、休眠时不走，开机从 0 开始，不受改时钟影响。"""
    if sys.platform == "win32":
        import ctypes
        value = ctypes.c_uint64()
        if not _k32().QueryUnbiasedInterruptTime(ctypes.byref(value)):
            raise OSError(ctypes.get_last_error(), "QueryUnbiasedInterruptTime")
        return value.value / 1e7
    if sys.platform == "darwin":
        return time.monotonic()
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def _cont():
    """连续时间：睡眠时也走，开机从 0 开始，不受改时钟影响。"""
    if sys.platform == "win32":
        return _k32().GetTickCount64() / 1000
    if sys.platform == "darwin":
        return time.clock_gettime(time.CLOCK_MONOTONIC)
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def now():
    """时间戳 {wall, awake, cont}；取不到的钟写 None，读者把 None 当“很旧”。"""
    stamp = {"wall": round(time.time(), 3), "awake": None, "cont": None}
    for key, read_clock in (("awake", _awake), ("cont", _cont)):
        try:
            stamp[key] = round(read_clock(), 3)
        except Exception:
            pass
    return stamp


def same_boot(s, now, *, wall=True):
    """s 和 now 是同一次开机的时间戳（design 四条都成立）；缺字段、None、不是 dict 一律 False。

    wall=False 只看两个单调钟（第 1–3 条）：之间改过时钟也成立。"""
    try:
        d_awake = now["awake"] - s["awake"]
        d_cont = now["cont"] - s["cont"]
        d_wall = now["wall"] - s["wall"]
        return (s["awake"] <= now["awake"] + 1 and s["cont"] <= now["cont"] + 1
                and d_cont >= d_awake - 2 and (not wall or abs(d_wall - d_cont) < WALL_SLACK))
    except Exception:
        return False


def slept(s, now):
    """两个时间戳之间睡了多久（秒）；不是同一次开机时 None。"""
    if not same_boot(s, now):
        return None
    return (now["cont"] - s["cont"]) - (now["awake"] - s["awake"])


# ---- 读写 ----

_SHARE_ALL = 0x1 | 0x2 | 0x4   # FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE


def _create_file(k32, path, access):
    import ctypes
    handle = k32.CreateFileW(os.fspath(path), access, _SHARE_ALL, None, 3, 0x80, None)   # OPEN_EXISTING
    if handle is None or handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _open_shared(path):
    """只读打开。Windows 带 FILE_SHARE_DELETE，读者开着文件时写者照样能替换它。"""
    if os.name == "nt":
        try:
            import msvcrt
            k32 = _k32()
        except Exception:   # ctypes 坏了也要能读，只是退回普通 open
            k32 = None
        if k32 is not None:
            handle = _create_file(k32, path, 0x80000000)   # GENERIC_READ
            try:
                fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
            except BaseException:
                k32.CloseHandle(handle)
                raise
            try:
                return os.fdopen(fd, "rb")
            except BaseException:
                os.close(fd)
                raise
    return open(path, "rb")


def _posix_rename(source, target, *, readonly=True):
    """Windows：按 POSIX 语义改名并覆盖（FileRenameInfoEx：REPLACE_IF_EXISTS | POSIX_SEMANTICS，readonly 时再加
    IGNORE_READONLY_ATTRIBUTE，目标带只读属性也照样替换；旧系统不认这些标志时报错，由调用方退回 os.replace）。"""
    import ctypes
    from ctypes import wintypes
    k32 = _k32()
    name = os.path.abspath(target)
    units = len(name.encode("utf-16-le", "surrogatepass")) // 2

    class RenameInfo(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("RootDirectory", wintypes.HANDLE),
                    ("FileNameLength", wintypes.DWORD), ("FileName", wintypes.WCHAR * (units + 1))]

    info = RenameInfo(0x1 | 0x2 | (0x40 if readonly else 0), None, units * 2, name)
    handle = _create_file(k32, os.path.abspath(source), 0x00010000)   # DELETE
    try:
        if not k32.SetFileInformationByHandle(handle, 22, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        k32.CloseHandle(handle)


def _replace(source, target, *, readonly=True):
    """用 source 原子替换 target。

    Windows 上 os.replace（MoveFileExW）在目标被读者打开时会被拒，哪怕读者带了 FILE_SHARE_DELETE。
    POSIX 语义的改名不会。文件系统不支持时退回 os.replace。"""
    if os.name == "nt":
        try:
            _posix_rename(source, target, readonly=readonly)
            return
        except Exception:
            pass
    os.replace(source, target)


def replace_file(source, target, *, sleep=None):
    """swall.state 的原子写用它替换文件：Windows 上读者按 read() 的方式（带 FILE_SHARE_DELETE）开着 target 时也能替换，
    os.replace 这时会被拒。别的都和 os.replace 一样：目标带只读属性照样被拒，出错照常抛出。

    Windows 上被拒（PermissionError，例如读者用普通 open() 开着）时每 20 ms 再试，共 5 次，仍被拒就抛出最后一次的
    错误。其他系统就是 os.replace。"""
    if os.name != "nt":
        os.replace(source, target)
        return
    for attempt in range(REPLACE_TRIES):
        if attempt:
            (sleep or time.sleep)(REPLACE_GAP)
        try:
            _replace(source, target, readonly=False)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise


def _read(path, sleep):
    """read() 的实现，另外区分“打不开”：最后一次是打开或读取出错（共享冲突、拒绝访问）时返回 _BUSY。"""
    value = UNREADABLE
    for attempt in range(READ_TRIES):
        if attempt:
            sleep(READ_GAP)
        try:
            with _open_shared(path) as f:
                body = f.read()
        except FileNotFoundError:
            return None
        except OSError:
            value = _BUSY
            continue
        except Exception:
            value = UNREADABLE
            continue
        try:
            value = json.loads(body)
        except Exception:
            value = UNREADABLE
            continue
        if isinstance(value, dict):
            return value
        value = UNREADABLE
    return value


def read(path, *, sleep=time.sleep):
    """读 JSON 对象。没有文件 → None；三次（间隔 50 ms）都读不出对象 → UNREADABLE。不抛异常。

    Windows 上的读者都要经过这里（或同样带 FILE_SHARE_DELETE 打开）：普通 open() 开着时写者替换不了文件。"""
    value = _read(path, sleep)
    return UNREADABLE if value is _BUSY else value


def write(path, obj, *, replace=_replace, sleep=time.sleep):
    """原子写 JSON：同目录临时文件 → fsync → replace，成功返回 True。

    replace 被拒（Windows 上有读者没带 FILE_SHARE_DELETE）时每 20 ms 再试，共 5 次；失败删掉临时文件、
    返回 False。不抛异常：心跳写不进去永远不会让扫描失败。"""
    path = Path(path)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        # Git 路径可能含 surrogateescape 字节，写成 JSON 转义（同 state.write_json）。
        body = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8", "backslashreplace")
        with open(temp, "xb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(REPLACE_TRIES):
            if attempt:
                sleep(REPLACE_GAP)
            try:
                replace(temp, path)
                return True
            except PermissionError:
                continue
        return False
    except Exception:
        return False
    finally:
        with contextlib.suppress(Exception):
            temp.unlink(missing_ok=True)


def _lock(f):
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(f):
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_UN)


@contextlib.contextmanager
def guard(data):
    """data/.health.guard 的非阻塞锁，每 20 ms 试一次，最多 2 秒；yield 是否拿到，拿不到时调用方跳过这次写。

    只防手动 scan、“立即扫描”和计划运行重叠；永远不会无限等待。"""
    f = None
    held = False
    try:
        f = open(Path(data) / GUARD, "a+b")
        deadline = time.monotonic() + GUARD_WAIT
        while not (held := _lock(f)) and time.monotonic() < deadline:
            time.sleep(GUARD_STEP)
    except Exception:
        pass
    try:
        yield held
    finally:
        if held:
            with contextlib.suppress(Exception):
                _unlock(f)
        if f is not None:
            with contextlib.suppress(Exception):
                f.close()


# ---- 生命期锁（托盘、审核窗口）----

def hold(path, *, sleep=time.sleep):
    """整个生命期持有 path 上的系统锁（Windows 锁第 0 字节，POSIX 整个文件 flock），返回打开的文件；拿不到时 None。

    关掉返回的文件就放开；进程一死内核也会放开。锁跟着打开的文件走，同一进程里再 hold 一次也拿不到。
    拿不到时隔 50 ms 再试，共 3 次：读者的 lock_held 只拿一瞬间，不能把它当成“已经有一个在跑”。"""
    f = None
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        f = open(path, "a+b")
        for attempt in range(HOLD_TRIES):
            if attempt:
                sleep(HOLD_GAP)
            if _lock(f):
                return f
    except Exception:
        pass
    if f is not None:
        with contextlib.suppress(Exception):
            f.close()
    return None


def lock_held(path):
    """有人（别的进程，或本进程里的 hold）持有 path 上的锁吗：True、False，或 None（查不了）。

    只打开已经在的文件，从不创建：文件不在就是没人持有。试一下非阻塞锁，拿到了马上放开。"""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return False
    except Exception:
        return None
    try:
        f = os.fdopen(fd, "rb")
    except Exception:
        with contextlib.suppress(Exception):
            os.close(fd)
        return None
    with f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            # 被锁住：Windows 是 EACCES，POSIX 是 EWOULDBLOCK（EAGAIN）。别的错误查不了。
            return True if e.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK) else None
        except Exception:
            return None
        with contextlib.suppress(Exception):
            _unlock(f)
        return False


# ---- 安装和进程身份 ----

def install_code(root):
    """Prefer the package version. Git installations retain their commit ID."""
    try:
        version = (Path(root) / "swall/VERSION").read_text("ascii").strip()
        if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9a-zA-Z.+-]+)?", version):
            return version
    except (OSError, ValueError):
        pass
    try:
        text = (Path(root) / "installed_commit.txt").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    return text if re.fullmatch(r"[0-9a-fA-F]{7,40}", text) else None


def install_hash(data):
    """安装哈希 h8：门铃和窗口类名用它，两个安装互不串。"""
    text = str(Path(data).resolve()).casefold()
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:8]


EPOCH = 11644473600   # seconds from 1601 (Windows FILETIME, created) to 1970


def created(pid):
    """进程创建时间（Windows FILETIME，100 ns 为单位的整数）；取不到时 None（macOS 在 F 之前也是 None）。"""
    if sys.platform != "win32":
        return None
    try:
        from ctypes import byref
        from ctypes import wintypes
        k32 = _k32()
        handle = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(handle, *(byref(t) for t in times)):
                return None
            return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return None


def _pid_alive(pid):
    """pid 还活着：True、False，或 None（查不了：ctypes 不能用、拒绝访问、POSIX 上没有权限）。

    做法同 state._alive（复制，不导入），只是“查不了”单独报出来，由 alive() 决定。"""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k32 = _k32()
        except Exception:
            return None
        handle = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return None if ctypes.get_last_error() == 5 else False  # 5：拒绝访问，进程在，但不一定是我们的
        try:
            return k32.WaitForSingleObject(handle, 0) == 258
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return None
    return True


def _ctypes_ok():
    try:
        _k32()
    except Exception:
        return False
    return True


def alive(entry):
    """open 条目的进程还活着：True、False，或 None（查不了）。

    条目有 created 时（Windows），还要读到同一个创建时间（容差 1 秒，防 pid 复用，S2）。我们的 scan 以本用户
    运行，总能读到；读不到说明这个 pid 已被别的用户或系统进程复用，算不在了。条目没有 created（macOS 在 F
    之前，或当时 ctypes 坏了）、或现在 ctypes 不能用时只看 pid。"""
    try:
        pid = int(entry["pid"])
        then = entry.get("created")
        if then is not None and type(then) is not int:
            return False
        state = _pid_alive(pid)
        if state is False or then is None or sys.platform != "win32" or not _ctypes_ok():
            return state
        current = created(pid)
        return current is not None and abs(current - then) <= 10 ** 7
    except Exception:
        return False


def started(pid):
    """When this process started, as time.time() counts, or None: gone, not ours to ask, or no such question here."""
    if sys.platform == "win32":
        born = created(pid)
        return None if born is None else born / 10 ** 7 - EPOCH
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        info = (ctypes.c_uint32 * 34)()   # proc_bsdinfo of <sys/proc_info.h>, 136 bytes: pid at 12, start time at 120
        size = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidinfo(
            ctypes.c_int(pid), ctypes.c_int(3), ctypes.c_uint64(0), info, ctypes.c_int(ctypes.sizeof(info)))
        if size != ctypes.sizeof(info) or info[3] != pid:   # 3: PROC_PIDTBSDINFO
            return None
        seconds, micros = (ctypes.c_uint64 * 2).from_buffer(info, 120)
        return seconds + micros / 10 ** 6
    except Exception:
        return None


def still_running(pid, seen, slack=60):
    """Whether the process seen under this number at that time (time.time()) is there now: True; False, it is gone, or
    the number is another process's, which started later (slack: seconds, the clock may have been set meanwhile); None,
    it cannot be told. No program is started to ask."""
    try:
        there = _pid_alive(pid)
        born = started(pid) if there is not False else None
        if there is False or born is not None and born > seen + slack:
            return False
        return True if there and born is not None else None
    except Exception:
        return None


# ---- 卡在哪一行 ----

def _fh_escape(text):
    """faulthandler 把非 ASCII 字符写成 \\xNN、\\uNNNN、\\UNNNNNNNN；路径比较前两边都这样转义。"""
    out = []
    for ch in text:
        code = ord(ch)
        if 32 <= code <= 126:
            out.append(ch)
        elif code <= 0xFF:
            out.append(f"\\x{code:02x}")
        elif code <= 0xFFFF:
            out.append(f"\\u{code:04x}")
        else:
            out.append(f"\\U{code:08x}")
    return "".join(out)


def _fold(name):
    name = name.replace("\\", "/")
    return name.lower() if os.name == "nt" else name   # 转义后是纯 ASCII，lower() 不改长度


def _rel(name, roots=()):
    """工具目录下的文件（转义后的名字）→ 'swall/x.py'；不在其下时 None。Windows 不分大小写。

    工具目录是 ROOT，再加上 roots（已转义，例如自限调用栈里 main.py 所在的目录）。"""
    folded = _fold(name)
    own = (_fh_escape(r) for r in (str(ROOT), os.path.abspath(Path(__file__).parent.parent)))
    for root in (*own, *roots):
        prefix = _fold(root).rstrip("/") + "/"
        if folded.startswith(prefix):
            return name.replace("\\", "/")[len(prefix):]
    return None


def _where(frames, roots=()):
    """frames 从最内层往外排，元素是（转义后的文件名, 行号）。取工具目录下最内层、不是 health.py、
    不在 venv 里的一帧，写成 'swall/backends.py:258'；没有时 None。"""
    for name, line in frames:
        rel = _rel(name, roots)
        if rel is None:
            continue
        folded = _fold(rel)
        if folded == "swall/health.py" or folded.startswith("venv/"):
            continue
        return f"{rel}:{line}"
    return None


_FRAME = re.compile(r'\s+File "(.*)", line (\d+) in ')


def _dump_frames(text):
    """把 faulthandler 的输出拆成线程块；每块是从最内层往外的（文件名, 行号）列表。"""
    blocks = []
    for raw in text.splitlines():
        if raw.startswith(("Thread ", "Current thread ", "Stack ")):
            blocks.append([])
            continue
        match = _FRAME.match(raw)
        if match:
            if not blocks:
                blocks.append([])
            blocks[-1].append((match.group(1), int(match.group(2))))
    return blocks


def _hang_where(text):
    """自限的调用栈里卡在哪一行。

    主线程最外层的一帧是脚本 main.py：取这个线程块，并把 main.py 所在的目录也当作工具目录（那一帧是命令行的
    写法，经过 junction、subst 或大小写不同时和解析后的 ROOT 对不上）。没有这样的块时（例如测试的子进程）从
    最后一块往前找第一个能定位的：faulthandler 先列最新的线程，主线程在最后。"""
    blocks = _dump_frames(text)
    for block in blocks:
        if block and _fold(block[-1][0]).rsplit("/", 1)[-1] == "main.py":
            return _where(block, (block[-1][0].replace("\\", "/").rsplit("/", 1)[0],))
    for block in reversed(blocks):
        where = _where(block)
        if where:
            return where
    return None


def _exc_where(exc):
    """异常发生在 ROOT 下哪一行（SyntaxError 先看它自己指出的文件和行）。"""
    try:
        frames = [(f.filename, f.lineno) for f in traceback.extract_tb(exc.__traceback__)][::-1]
        if isinstance(exc, SyntaxError) and exc.filename:
            frames.insert(0, (exc.filename, exc.lineno))
        names = []
        for name, line in frames:
            if not name or name.startswith("<"):   # <frozen importlib._bootstrap> 之类
                continue
            names.append((_fh_escape(os.path.abspath(name)), line))
        return _where(names)
    except Exception:
        return None


# ---- 一次运行 ----

class Run:
    """一次 scan 运行：开始、结束，以及扫描里的钩子记下的仓库、摘要和时间预算。"""

    def __init__(self, data):
        self.id = secrets.token_hex(4)
        try:
            self.data = Path(data)
        except TypeError:
            self.data = None
        self.pid = os.getpid()
        self.created = created(self.pid)
        self.started = None
        self.clock = None          # begin 注入的时钟；None 表示 now
        self.failure = None        # ("config" | "run", 原文, where)
        self.scan_errors = None
        self.begin_end = None
        self.publish_attempted = False
        self.published = False
        self.ui = None
        self.locked = None         # 拿到了 scan.lock
        self.busy = False          # scan() 因为 LockBusy 返回
        self.repos = {}            # 仓库名 → {"state": started|skipped|error, "at", "error", "behind", "cut"}
        self.started_repos = []    # 按开始的顺序
        self.active = None         # 正在扫的仓库
        self.legacy_names = {}     # 可唯一归属的旧健康记录
        self.configured = None     # config 里的仓库名；None 表示扫描没走到仓库循环
        self.devices_synced = False
        self.loop_done = False     # 仓库循环走完了（repos_done）；没走完时最后开始的仓库不算做完
        self.previous = None       # begin 读到的 health.json 的 repos（order_repos 用）
        self.network_used = False  # 本次第一步联网已经放行过
        self.summary = None
        self.budget_cut = False
        self.hook_errors = []      # 出过错的钩子：这次记下的事实不完整
        self.hang_file = None      # 自限调用栈写到这里（打开的文件）
        self.disarm = None
        self.sigterm = False       # begin 装了 SIGTERM 处理（POSIX）
        self.quit = None           # 返回 Dot Bridge 是不是已经退出（main.entry）；None 表示有人在命令行里运行的，不问
        self.t0 = time.monotonic()

    def hang_path(self):
        return self.data / "logs" / f"scan-hang.{self.id}.tmp"


_current = None


def current():
    """正在进行的 scan 运行；不是 scan 时 None。"""
    return _current


def note_failure(phase, exc):
    """main() 的处理分支记下失败的阶段（config 或 run）、原文和位置；没有当前运行时什么都不做。"""
    run = _current
    if run is None or phase not in ("config", "run"):
        return
    try:
        run.failure = (phase, str(exc)[:300], _exc_where(exc))
    except Exception:
        pass


def note_scan_errors(errors):
    """scan() 返回的仓库错误；没有当前运行时什么都不做。"""
    run = _current
    if run is None:
        return
    try:
        run.scan_errors = [str(e) for e in errors]
    except Exception:
        pass


def ring(data):
    """Best-effort local wakeup after publishing a scan result."""
    try:
        tray = read(Path(data) / "tray.json")
        port = tray.get("port") if isinstance(tray, dict) else None
        if type(port) is int and 0 < port <= 65535:
            import socket
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as bell:
                bell.settimeout(0.2)
                bell.sendto(b"\0", ("127.0.0.1", port))
    except Exception:
        pass


def _local_logs(data):
    """logs 的实际位置必须在安装的 data 内（包括 Windows junction）。"""
    try:
        root = data.parent.resolve() / data.name
        return (data / "logs").resolve().is_relative_to(root)
    except (OSError, RuntimeError):
        return False


def _drop_hang(run):
    """关掉并删除这次运行的 scan-hang.<run>.tmp。"""
    f, run.hang_file = run.hang_file, None
    if f is not None:
        with contextlib.suppress(Exception):
            f.close()
    if run.data is not None and _local_logs(run.data):
        with contextlib.suppress(Exception):
            run.hang_path().unlink(missing_ok=True)


def _mark_ended(run):
    """finish 没写进 health.json：在自己的 .tmp 里写 ENDED 再关掉，下一次开始就不把这次当成死掉。"""
    f, run.hang_file = run.hang_file, None
    if f is None:
        return
    with contextlib.suppress(Exception):
        f.write(ENDED + b"\n")
    with contextlib.suppress(Exception):
        f.close()


def _load(path):
    """读 health.json 准备改写；schema 不是 1 或读不出时从 {"schema": 1} 重新开始。

    文件在却打不开（被别的程序独占）时 None，调用方跳过这次写：不能因此清掉别的运行的 open 条目和 streak。"""
    health = _read(path, time.sleep)
    if health is _BUSY:
        return None
    if not isinstance(health, dict) or type(health.get("schema")) is not int or health["schema"] != SCHEMA:
        health = {"schema": SCHEMA}
    return health


def _streak(health):
    streak = health.get("streak")
    if not isinstance(streak, dict):
        streak = {}
    for key in ("failed", "interrupted"):
        if type(streak.get(key)) is not int:
            streak[key] = 0
    health["streak"] = streak
    return streak


def _open_entries(health):
    opened = health.get("open")
    if not isinstance(opened, dict):
        opened = {}
    health["open"] = opened
    return opened


def _classify_dead(entry, now):
    """进程已经不在的 open 条目：boot（不是这次开机）、sleep（之后睡过）或 unexplained。"""
    started = entry.get("at") if isinstance(entry, dict) else None
    if not same_boot(started, now):
        return "boot"
    if slept(started, now) > SLEPT_MIN:
        return "sleep"
    return "unexplained"


def earlier_boot(at, now):
    """at 一定是上一次开机写的：醒着时间或连续时间比现在还大（两个钟开机都从 0 开始）。

    不用 same_boot 的墙钟条件：改了时钟不等于重启过。"""
    for key in ("awake", "cont"):
        try:
            if at[key] > now[key] + 1:
                return True
        except Exception:
            pass
    return False


def run_age(at, now):
    """进程的真实运行时长。单调钟连续时按醒着时间算，包括运行期间改了墙钟的情况。"""
    try:
        if all(stamp.get(key) is not None for stamp in (at, now) for key in ("awake", "cont")):
            awake = now["awake"] - at["awake"]
            cont = now["cont"] - at["cont"]
            if awake >= -1 and cont >= -1 and cont >= awake - 2:
                return max(0, awake)
        return now["wall"] - at["wall"]
    except Exception:
        return None


def process_state(entry, now, alive_fn):
    if not isinstance(entry, dict) or earlier_boot(entry.get("at"), now):
        return False
    try:
        return alive_fn(entry)
    except Exception:
        return None


def _gone(entry, now, alive_fn):
    """open 条目的进程已经不在了吗。

    上一次开机的条目不问 pid（pid 可能已被别的进程复用）。查不了时（alive_fn 返回 None 或出错），还没到 T_HANG
    就当还在跑；到了就当不在：活着的 scan 早该被自限结束了。"""
    state = process_state(entry, now, alive_fn)
    if state is None:
        age = run_age(entry.get("at"), now)
        return age is None or age >= T_HANG
    return not state


def _read_hang(logs, rid):
    """只读结束标记或调用栈，返回 (正常结束过, where, 写成功后要处理的文件)。"""
    if not _local_logs(logs.parent) or not isinstance(rid, str) or not re.fullmatch(r"[0-9a-f]{8}", rid):
        return False, None, None
    path = logs / f"scan-hang.{rid}.tmp"
    try:
        if path.is_symlink():
            return False, None, None
        body = path.read_bytes()
    except OSError:
        return False, None, None
    ended = body.startswith(ENDED)
    text = "" if ended else body.decode("utf-8", "replace")
    where = _hang_where(text) if text.strip() else None
    return ended, where, (path, bool(text.strip()))


def _sweep(data, keep):
    """删掉没有 open 条目认领、超过 ORPHAN_AGE 的 scan-hang.*.tmp 和写 health.json 留下的临时文件。"""
    cutoff = time.time() - ORPHAN_AGE
    for directory, pattern in ((data / "logs", "scan-hang.*.tmp"), (data, f".{HEALTH}.*.tmp")):
        if directory != data and not _local_logs(data):
            continue
        for path in directory.glob(pattern):
            if path.name.split(".")[1] in keep:
                continue
            with contextlib.suppress(OSError):
                if path.stat().st_mtime < cutoff:
                    path.unlink()


def _begin_locked(run, stamp, alive_fn):
    path = run.data / HEALTH
    health = _load(path)
    if health is None:
        return False
    run.previous = health.get("repos")
    # A killed process never reaches _facts. Keep scheduling separate from the
    # last completed verdict until the next scan publishes its results.
    attempts = health.get("attempts")
    if isinstance(attempts, dict):
        previous = dict(run.previous) if isinstance(run.previous, dict) else {}
        for key, at in attempts.items():
            previous[key] = {"last_try": at}
        run.previous = previous
    run.begin_end = health.get("last_end")
    code = install_code(root_of_data(run.data))
    if health.get("code") != code:   # 更新后第一次运行：两个 streak 清零
        health["streak"] = {}
    health["code"] = code
    streak = _streak(health)
    opened = _open_entries(health)
    reported = None
    retire = []
    for rid in list(opened):
        entry = opened[rid]
        if not _gone(entry, stamp, alive_fn):
            continue
        del opened[rid]
        ended, where, cleanup = _read_hang(run.data / "logs", rid)
        if cleanup:
            retire.append(cleanup)
        if ended:   # 正常结束了，只是 finish 没写进来：不算死亡，和结束一样清零 interrupted
            streak["interrupted"] = 0
            continue
        why = _classify_dead(entry, stamp)
        if why == "unexplained":
            streak["interrupted"] += 1
        dead = {"run": rid, "started": entry.get("at") if isinstance(entry, dict) else None, "why": why,
                "where": where}
        # 一次发现几条时优先记 unexplained，last_interrupted 才和 streak 对得上。
        if reported is None or (why == "unexplained") >= (reported["why"] == "unexplained"):
            reported = dead
    if reported is not None:
        health["last_interrupted"] = reported
    health["last_start"] = {"run": run.id, "pid": run.pid, "created": run.created, "at": stamp}
    opened[run.id] = {"pid": run.pid, "created": run.created, "at": stamp}
    if not write(path, health):
        return False
    for tmp, archive in retire:
        if _local_logs(run.data):
            with contextlib.suppress(OSError):
                if archive:
                    _replace(tmp, tmp.parent / HANG_LOG)
                else:
                    tmp.unlink()
    _sweep(run.data, set(opened))
    return True


def begin(data, *, kill_after=T_KILL, arm=None, disarm=None, signals=True, clock=None, alive_fn=None, run_id=None):
    """记“开始”，设自限，返回 Run。参数 None 表示调用时的模块默认值。

    不抛 Exception：data 写不进去、锁拿不到也返回 Run。"""
    global _current
    run = Run(data)
    if run_id:
        run.id = run_id
    run.disarm = disarm
    run.clock = clock
    if run.data is not None:
        try:
            if not _local_logs(run.data):
                raise OSError("日志目录不在本安装内")
            run.hang_path().parent.mkdir(parents=True, exist_ok=True)
            run.hang_file = open(run.hang_path(), "xb")
        except Exception:
            with contextlib.suppress(Exception):
                run.hang_file = open(os.devnull, "wb")
    try:
        try:
            (arm or _arm)(kill_after, run.hang_file)
        except Exception:
            pass
        if signals and os.name != "nt":
            try:
                _install_sigterm()
                run.sigterm = True
            except Exception:
                pass
    except BaseException:   # ForbiddenInTests：先关文件，测试的临时目录才删得掉
        _drop_hang(run)
        raise
    try:
        stamp = (clock or now)()
        run.started = stamp
        if run.data is not None:
            with guard(run.data) as held:
                if held:
                    _begin_locked(run, stamp, alive_fn or alive)
    except Exception:
        pass
    _current = run
    return run


def _error(text, where=None, kind=None):
    return {"type": kind, "text": str(text)[:300], "where": where}


def ended_by_parent(data, run_id, started, reason):
    """The venv launcher PID can differ from the interpreter. Match this job by its scan ID."""
    with guard(data) as held:
        if not held:
            return
        report = _load(data / HEALTH)
        if report is None:
            return
        _open_entries(report).pop(run_id, None)
        last = report.get("last_end")
        _streak(report)
        if "last_start" not in report or reason == "launch" and not report["open"]:
            report["last_start"] = dict(run=run_id, pid=0, created=None, at=started)
        if (not isinstance(last, dict) or last.get("run") == run_id or not isinstance(last.get("at"), dict)
                or not isinstance(last["at"].get("wall"), (int, float)) or last["at"]["wall"] <= started["wall"]):
            report["last_end"] = dict(run=run_id, started=started, at=now(), result="terminated",
                                      reason=reason, error=None)
        write(data / HEALTH, report)
    ring(data)


def _result(run, code, exc):
    """(result, error)。先看异常、退出码和 main() 记下的失败，再看锁、错误数和仓库。"""
    if sys.platform == "win32" and getattr(run, "quit", None) and run.quit():
        return "terminated", None
    if isinstance(exc, SystemExit):
        code = exc.code
        if code == 143:
            return "terminated", None
        if code in (0, None):
            return "failed", _error("扫描提前退出")
    elif isinstance(exc, KeyboardInterrupt):
        return "terminated", None
    elif exc is not None:
        # SystemExit 已按退出码分类；其余未处理的异常算 crash。
        return "crash", _error(exc, _exc_where(exc), type(exc).__name__)
    if code not in (0, 1, None):
        return "failed", _error(f"退出码 {code}" if isinstance(code, int) else code)
    if run.failure:
        phase, text, where = run.failure
        return ("config" if phase == "config" else "failed"), _error(text, where)
    if run.busy:
        return ("lock_lost" if run.locked else "busy"), None
    errors = list(run.scan_errors or ())
    failed_repos = sum(1 for entry in run.repos.values() if entry.get("state") == "error")
    text = _error("\n".join(errors)) if errors else None
    if len(errors) > failed_repos:   # 仓库循环之外也出了错（交接单清理、读 state.json 等）
        return "failed", text
    if failed_repos:
        return "repo_errors", text
    if code == 1:   # main() 报了错却没留下任何记录：不能算 ok
        return "failed", _error("退出码 1")
    return "ok", None


def _facts(run, health, stamp):
    """这次运行的 (repos, attention, notes)，合并进上次的。

    仓库只在完整做完时才是 ok 并更新 last_ok：被时间预算或次数上限留了活的是 partial（ok 和 partial 都更新
    last_seen：拉到了，新信都进了审核队列；读者的仓库判定看它），没轮到的是 skipped，
    仓库循环没走完时（看 repos_done 有没有调到，不按结果猜）最后开始的那个是 unfinished，没走到的是 not_run；
    钩子出过错时一个都不算 ok（unknown）。每条都记下写它的运行（run）；开始扫过的记下开始的时间（last_try）。"""
    old = health.get("repos")
    old = old if isinstance(old, dict) else {}
    repos = old
    if run.configured is not None:
        repos = {}
        last = run.started_repos[-1] if run.started_repos else None
        for group in run.configured:
            record = old.get(group, old.get(run.legacy_names.get(group)))
            record = dict(record) if isinstance(record, dict) else {}
            record.pop("cut", None)
            for key in ("fail_streak", "behind_streak"):
                if type(record.get(key)) is not int:
                    record[key] = 0
            entry = run.repos.get(group) or {}
            state = entry.get("state")
            if state in ("started", "error"):
                record["last_try"] = entry.get("at") or stamp
            elif isinstance(health.get("attempts"), dict) and group in health["attempts"]:
                record["last_try"] = health["attempts"][group]
            if state is None:
                status = "not_run"
            elif state in ("skipped", "error"):
                status = state
                if state == "error":
                    if not record.get("last_seen") and not record.get("last_ok"):
                        record.setdefault("first_failure", entry.get("at") or stamp)
                    record["error"] = entry.get("error")
                    record["fail_streak"] += 1
                    record["behind_streak"] = record["behind_streak"] + 1 if entry.get("behind") else 0
            elif group == last and not run.loop_done:
                status = "unfinished"
            elif run.hook_errors:
                status = "unknown"
            else:
                status = "partial" if entry.get("cut") else "ok"
                record.pop("first_failure", None)
                record["last_seen"] = stamp   # 拉到了、信都进了审核队列（partial 也算；last_ok 只记 ok）
                if status == "partial":
                    record["cut"] = list(entry["cut"])
                else:
                    record["last_ok"] = stamp
                record.pop("error", None)   # 这次做完了：上次的失败已经过去
                record["fail_streak"] = record["behind_streak"] = 0
            record["status"] = status
            record["run"] = run.id
            repos[group] = record
    summary = run.summary if isinstance(run.summary, dict) else None
    attention = summary.get("attention") if summary else health.get("attention")
    if summary and isinstance(attention, dict):
        attention = dict(attention, run=run.id)   # 算出这份摘要的运行；和 last_end.run 不同时数字是旧的
    notes = summary.get("notes") if summary else health.get("notes")
    notes = dict(notes) if isinstance(notes, dict) else {}
    if run.configured is not None:   # 和 repos 一样，只由走到仓库循环的运行改写
        notes["budget_cut"] = run.budget_cut
        notes["hook_errors"] = list(run.hook_errors)
    return repos, attention, notes


def _finish_locked(run, stamp, result, error, *, fallback=False, owns_scan=False):
    path = run.data / HEALTH
    health = _load(path)
    if health is None:
        return False
    if not owns_scan and health.get("last_end") != run.begin_end:
        opened = _open_entries(health)
        if run.id not in opened:
            return True
        del opened[run.id]
        return write(path, health)
    if fallback and result in ("ok", "repo_errors"):
        # 完整结果只能在 scan.lock 内写入。错过后标明记录失败，保留仓库事实。
        result, error = "failed", _error("扫描未能在持锁期间记下结束结果")
    try:
        facts = None if fallback else _facts(run, health, stamp)
    except Exception:   # 合并本身出错：仓库和摘要保持上次的
        _hook_failed(run, "finish")
        facts = None
    if run.hook_errors and result in ("ok", "repo_errors"):
        result, error = "failed", _error(f"安全墙状态记录出错（{'、'.join(run.hook_errors)}），这次的结果不可信")  # i18n: wire
    if facts is not None:
        if run.ui is not None:
            health["ui"] = run.ui
        health["repos"], attention, health["notes"] = facts
        if run.configured is not None:
            health.pop("attempts", None)
        if attention is not None:
            health["attention"] = attention
    health.setdefault("code", install_code(root_of_data(run.data)))
    streak = _streak(health)
    if result in ("failed", "config", "crash"):
        streak["failed"] += 1
    elif result in ("ok", "repo_errors"):
        streak["failed"] = 0
    streak["interrupted"] = 0
    _open_entries(health).pop(run.id, None)
    health["last_end"] = {"run": run.id, "started": run.started, "at": stamp, "result": result, "error": error}
    if result == "terminated" and sys.platform == "win32" and run.quit and run.quit():
        health["last_end"]["reason"] = "quit"
    if result == "ok" and run.devices_synced:
        health["last_end"]["devices_synced"] = True
    return write(path, health)


def publish_end(while_owned, failures, *, code=None, exc=None):
    """在扫描锁内结算，仅在仍持有自己的锁时发布仓库事实。"""
    run = _current
    if run is None:
        return
    run.publish_attempted = True
    note_scan_errors(failures)

    def publish():
        result, error = _result(run, int(bool(failures)) if code is None else code, exc)
        with guard(run.data) as held:
            if held:
                run.published = _finish_locked(run, (run.clock or now)(), result, error, owns_scan=True)
        return True

    if not while_owned(publish):
        run.busy = True


def finish(run, *, code=None, exc=None, ring_fn=None, clock=None, fallback=False):
    """记“结束”：取消自限，写结果和 streak，把本次从 open 删掉，最后按门铃。不抛 Exception。

    code 是 main() 的返回值；exc 是从 main() 漏出来的异常（BaseException）。写不进 health.json 时
    在自己的 .tmp 里留下 ENDED，下一次开始不把这次算成原因不明的死亡。"""
    global _current
    if run is None:
        return
    if _current is run:
        _current = None
    if run.sigterm:   # POSIX：结束步骤不再被 SIGTERM 打断，免得 last_end 记不下（进程马上就退出）
        with contextlib.suppress(Exception):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
    try:
        (run.disarm or _disarm)()
    except Exception:
        pass
    except BaseException:   # ForbiddenInTests：先关文件，测试的临时目录才删得掉
        _drop_hang(run)
        raise
    wrote = run.published
    try:
        if run.data is not None and not wrote:
            result, error = _result(run, code, exc)
            stamp = (clock or run.clock or now)()
            with guard(run.data) as held:
                if held:
                    wrote = _finish_locked(run, stamp, result, error, fallback=fallback or run.publish_attempted)
    except Exception:
        pass
    if wrote:
        _drop_hang(run)
    else:
        _mark_ended(run)
    try:
        (ring_fn or ring)(run.data)
    except Exception:
        pass


# ---- 扫描里的事实----
# scan.py 经 scan._hook 调用下面的钩子。没有当前运行（测试、别的命令）时每个钩子都什么也不做：allows 放行，
# slots 原样给数，order_repos 原样返回，repo_begin 返回 True。钩子出错时记下名字、同样返回这些值：绝不往
# 扫描里抛错，也不改变扫描交付的信件、告警、@ 提醒和审核窗口；这次的结果因此不算 ok（_finish_locked）。

STEPS = {"repo": REPO_FIRST_STEP, "fetch": FETCH_STEP, "mention": MENTION_STEP}
# 只认明确的字样，不分大小写。fetch 和 ls-remote 带 LC_ALL=C，git 的原文不随语言变（gitio）。
NETWORK = ("Could not resolve host", "Could not resolve hostname", "Failed to connect",
           "Couldn't connect to server", "Connection timed out", "Operation timed out", "Network is unreachable",
           "Connection refused", "Connection reset", "Connection was reset", "SSL_", "TLS handshake",
           "certificate verify failed", "schannel:")
AUTH = ("Authentication failed", "could not read Username", "Permission denied (publickey)",
        "could not read Password", "missing credentials", "no credentials", "credentials not found",
        "not logged in", "gh auth login", "invalid username or token", "bad credentials", "credentials missing",
        "authentication required", "terminal prompts disabled",
        "请先登录 GitHub", "未登录 GitHub", "凭据缺失", "无法解密凭据", "系统凭据无效",  # i18n: wire
        "Repository not found", "returned error: 401", "returned error: 403")
TIMEOUTS = ("Git 操作超时（fetch", "Git 操作超时（ls-remote")   # swall/gitio.py 的超时原文  # i18n: wire
ROSTER = "配置中的本机用户不在成员名单"                          # swall/scan.py 的原文  # i18n: wire


CLASS_TEXT = {"network": "网络问题", "auth": "登录被拒", "roster": "名单不符", "disk": "磁盘写不进", "other": "其他错误"}  # i18n: cli


def classify(exc):
    """仓库失败的类别：disk、network、auth、roster 或 other（GitHub 5xx、RPC failed、early EOF 都是 other）。"""
    if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EACCES, errno.EROFS):
        return "disk"
    text = str(exc)
    folded = re.sub(r"https?://\S+", "", text).casefold()   # a repository may be called ssl
    if (isinstance(exc, ConnectionResetError) or text.startswith(TIMEOUTS)
            or re.search(r"\b(?:open)?ssl\b", folded) or any(s.casefold() in folded for s in NETWORK)):
        return "network"
    if any(s.casefold() in folded for s in AUTH):
        return "auth"
    if ROSTER in text:
        return "roster"
    return "other"


def _hook_failed(run, name):
    if name not in run.hook_errors:
        run.hook_errors.append(name)


def hook_failed(name):
    """scan.py 那一侧调钩子出了错（例如没有这个钩子）：记下名字。没有当前运行时什么都不做。"""
    run = _current
    if run is not None:
        with contextlib.suppress(Exception):
            _hook_failed(run, str(name))


def _nothing(*args, **kwargs):
    return None


def _scan_hook(neutral):
    """把 function(run, …) 包成扫描里的钩子 function(…)：没有当前运行时，或 function 出错时（记下钩子名），
    返回 neutral(…)。"""
    def wrap(function):
        def hook(*args, **kwargs):
            run = _current
            if run is not None:
                try:
                    return function(run, *args, **kwargs)
                except Exception:
                    _hook_failed(run, function.__name__)
            return neutral(*args, **kwargs)
        hook.__name__, hook.__qualname__, hook.__doc__ = function.__name__, function.__qualname__, function.__doc__
        return hook
    return wrap


def _elapsed(run):
    """这次运行已经用了多少醒着的秒数；醒着时间取不到时用 monotonic。"""
    stamp = (run.clock or now)()
    try:
        spent = stamp["awake"] - run.started["awake"]
        if spent >= 0:
            return spent
    except Exception:
        pass
    return time.monotonic() - run.t0


def _mark_cut(run, step):
    """记在正在扫的仓库上：它这次留了 step 的活给下一次，因此不是干净的 ok。"""
    if run.active is not None:
        cut = run.repos.setdefault(run.active, {"state": "started"}).setdefault("cut", [])
        if step not in cut:
            cut.append(step)


def _cut(run, step):
    """时间预算没放行 step：记 budget_cut，也记在正在扫的仓库上。"""
    run.budget_cut = True
    _mark_cut(run, step)


@_scan_hook(lambda: False)
def quitting(run):
    """Dot Bridge 在这次扫描途中退出了：在做的这一步做完，剩下的留给下次打开。"""
    return run.quit is not None and bool(run.quit())


@_scan_hook(lambda *args, **kwargs: True)
def allows(run, step, seconds=None, *, network=False):
    """时间预算放不放行下一步：已用的醒着时间 + 这一步的时限 ≤ BUDGET。

    step 是这一步的名字；seconds 省略时用 STEPS[step]。本次运行的第一步联网总是放行。不放行时记 budget_cut，
    这一步留给下一次扫描。Dot Bridge 已经退出时一步都不放行，不算在预算头上。"""
    if quitting():
        _mark_cut(run, step)
        return False
    if network and not run.network_used:
        run.network_used = True
        return True
    limit = STEPS[step] if seconds is None else seconds
    if _elapsed(run) + limit <= BUDGET:
        return True
    _cut(run, step)
    return False


@_scan_hook(lambda step, count, seconds=None: count)
def slots(run, step, count, seconds=None):
    """count 个各要 seconds 秒的 step，时间预算放得下几个；不够 count 个时记 budget_cut。"""
    limit = STEPS[step] if seconds is None else seconds
    if count > 0 and quitting():
        _mark_cut(run, step)
        return 0
    if count <= 0 or limit <= 0:
        return count
    fit = max(0, min(count, int((BUDGET - _elapsed(run)) // limit)))
    if fit < count:
        _cut(run, step)
    return fit


@_scan_hook(_nothing)
def note_cut(run, step):
    """正在扫的仓库有活因为每次扫描的次数上限（不是时间预算）留给了下一次，例如 max_analyses_per_scan 用完了：
    这个仓库因此是 partial。不记 budget_cut。"""
    _mark_cut(run, step)


def _order_key(run, previous, index, repo):
    key = repo.get("key") or repo["name"]
    record = previous.get(key, previous.get(run.legacy_names.get(key)))
    last = None
    if isinstance(record, dict):
        last = record.get("last_try")
        if not isinstance(last, dict):
            last = record.get("last_ok")
    if not isinstance(last, dict):
        return 0, 0, index               # 从没扫过：最先
    if not same_boot(last, run.started):
        return 1, 0, index               # 别的开机：比这次开机的都旧，彼此不比较
    return 2, last["awake"], index


@_scan_hook(lambda repos: repos)
def order_repos(run, repos):
    """仓库的扫描顺序：最近一次开始扫它的时间（repos[g].last_try，没有时用 last_ok）从旧到新，一样旧时保持
    config 的顺序。按开始扫的时间而不是成功的时间排：一直慢慢失败的仓库不会总排在最前、用掉别的仓库的预算；
    这次被跳过的仓库下一次最先扫。"""
    previous = run.previous if isinstance(run.previous, dict) else {}
    ranked = sorted(enumerate(repos), key=lambda item: _order_key(run, previous, *item))
    return [repo for _, repo in ranked]


@_scan_hook(_nothing)
def note_repos(run, repos):
    """config 里的仓库。结束时只留这些仓库的记录（从 config 删掉的仓库随之消失）。"""
    run.configured = [repo.get("key") or repo["name"] for repo in repos]
    names = [repo.get("name") for repo in repos]
    run.legacy_names = {key: name for key, name in zip(run.configured, names)
                        if name and name not in run.configured and names.count(name) == 1}


@_scan_hook(lambda group: True)
def repo_begin(run, group):
    """开始扫一个仓库。预算放不下它的第一步联网时记 skipped、返回 False：不算失败，也不更新 last_ok、last_try。"""
    run.active = None
    if not allows("repo", network=True):
        run.repos[group] = {"state": "skipped"}
        return False
    run.repos[group] = {"state": "started", "at": (run.clock or now)()}
    run.started_repos.append(group)
    run.active = group
    if run.data is not None:
        with guard(run.data) as held:
            path = run.data / HEALTH
            report = _load(path) if held else None
            if report is not None and run.id in _open_entries(report):
                report.setdefault("attempts", {})[group] = run.repos[group]["at"]
                write(path, report)
    return True


@_scan_hook(_nothing)
def devices_synced(run):
    """Only the scheduled/manual scanner can attest a completed device scan."""
    run.devices_synced = True


@_scan_hook(_nothing)
def repos_done(run):
    """仓库循环走完了：开始扫的仓库都做完了或记下了失败。没调到它（异常从循环里漏出去）时，
    最后开始的那个仓库记 unfinished，不管这次的结果是什么。"""
    run.active = None
    run.loop_done = True


@_scan_hook(_nothing)
def repo_error(run, group, exc, *, behind=False, reason=None):
    """这个仓库这次失败了：类别、原文前 300 字、时间。behind 是“本机已拉到、安全墙没检查过”，
    可以是函数（只在有当前运行时调用）。"""
    error = {"class": classify(exc), "text": (reason or str(exc))[:300], "at": (run.clock or now)()}
    entry = run.repos.setdefault(group, {"state": "started"})
    entry.update(state="error", error=error, behind=False)
    entry["behind"] = bool(behind() if callable(behind) else behind)


@_scan_hook(_nothing)
def note_ui(run, result, error=None):
    run.ui = {"result": result, "error": error}


@_scan_hook(_nothing)
def note_locked(run):
    """拿到了 scan.lock：之后的 LockBusy 是中途丢了锁（lock_lost），不是一开始就被占（busy）。"""
    run.locked = True


@_scan_hook(_nothing)
def note_busy(run):
    """scan() 因为 LockBusy 返回。"""
    run.busy = True


@_scan_hook(_nothing)
def note_summary(run, summary):
    """结束前的待审数和提示。summary 可以是函数（只在有当前运行时调用）；拿不到时 None，保留上次的。

    摘要只是提示：它出错不算钩子出错，不影响这次的结果和仓库记录。"""
    try:
        run.summary = summary() if callable(summary) else summary
    except Exception:
        run.summary = None
