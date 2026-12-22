"""swall/health.py：本体心跳（A1）、state 的共享替换（A3.0）、生命期锁（A3）。

进程内的测试一律注入 arm、disarm、ring、clock，signals=False。"""
import ast
import errno
import io
import json
import os
import re
import shutil
import signal
import stat
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from swall import health
from tests.helpers import proc

SOURCE = Path(health.__file__).resolve()
ALLOWED = {"contextlib", "ctypes", "errno", "faulthandler", "fcntl", "hashlib", "json", "msvcrt", "os", "pathlib",
           "re", "secrets", "signal", "socket", "sys", "time", "traceback", "types"}
# H23：工具副本里替换 swall/scan.py 的替身，只有 main.py 用到的四个名字。
SCAN_STUB = '''"""测试替身。"""


def scan(config, store, gh_runner=None, config_path=None):
    {body}


def ack(store, repo, sha):
    pass


def selftest(config, data):
    return [], True


def session_report(config, repo, store, gh_runner=None):
    return ""
'''


def stamp(wall=1_800_000_000.0, awake=5000.0, cont=6000.0):
    return {"wall": wall, "awake": awake, "cont": cont}


def shifted(base, wall=0.0, awake=0.0, cont=0.0):
    """base 往前（负数）或往后挪的时间戳。"""
    return {"wall": base["wall"] + wall, "awake": base["awake"] + awake, "cont": base["cont"] + cont}


def import_violations(source):
    """source 里不在允许清单、不是标准库或是相对导入的 import。"""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [(alias.name, 0) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [(node.module or "", node.level)]
        else:
            continue
        for name, level in names:
            top = name.split(".")[0]
            if level or top not in ALLOWED or top not in sys.stdlib_module_names:
                found.append(("." * level) + name)
    return found


class GuardTests(unittest.TestCase):
    def tearDown(self):
        health._current = None

    def test_h1_real_self_limit_and_sigterm_are_forbidden_in_tests(self):
        self.assertTrue(health.TEST_MODE)
        self.assertFalse(issubclass(health.ForbiddenInTests, Exception))
        before = signal.getsignal(signal.SIGTERM)
        for call in (lambda: health._arm(1, None), health._disarm, health._install_sigterm):
            with self.subTest(call=call), self.assertRaises(health.ForbiddenInTests):
                call()
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_h1_begin_without_injection_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            caught = None
            try:
                health.begin(data, clock=stamp, signals=False)
            except Exception:
                self.fail("ForbiddenInTests 被 except Exception 吞掉了")
            except health.ForbiddenInTests as e:
                caught = e
            self.assertIsNotNone(caught)
            self.assertIsNone(health.current())
            # 自限文件已经关掉并删除，临时目录才删得掉。
            self.assertEqual(list((data / "logs").iterdir()), [])
            self.assertFalse((data / "health.json").exists())

    def test_h2_health_imports_only_stdlib(self):
        # Of Dot Bridge's own modules, only swall.locations (where the installation is), which imports only the
        # standard library when it is imported (read_config imports swall.portable when it is called).
        self.assertEqual(import_violations(SOURCE.read_text(encoding="utf-8")), [".locations"])
        top = ast.parse(SOURCE.with_name("locations.py").read_text(encoding="utf-8")).body
        imports = "\n".join(ast.unparse(node) for node in top if isinstance(node, (ast.Import, ast.ImportFrom)))
        self.assertEqual(import_violations(imports), [])
        self.assertIn("import json", imports)
        # 正对照：相对导入、swall、第三方、不在清单里的标准库都要被发现。
        sample = "import json\nfrom . import state\nimport swall.state\nfrom swall import gitio\nimport requests\nimport tempfile\n"
        self.assertEqual(import_violations(sample), [".", "swall.state", "swall", "requests", "tempfile"])


class ClockTests(unittest.TestCase):
    BASE = stamp(wall=1_800_000_000.0, awake=1000.0, cont=1100.0)
    NOW = stamp(wall=1_800_000_500.0, awake=1400.0, cont=1600.0)

    def test_h3_same_boot_table(self):
        now = self.NOW
        self.assertTrue(health.same_boot(self.BASE, now))
        self.assertEqual(health.slept(self.BASE, now), 100.0)
        cases = {
            # 每条单独不成立
            "1 awake 比现在还新": (dict(self.BASE, awake=now["awake"] + 1.5), False),
            "1 边界": (dict(self.BASE, awake=now["awake"] + 1), True),
            "2 cont 比现在还新": (shifted(now, wall=1.5, awake=1, cont=1.5), False),
            "2 边界": (shifted(now, wall=1, awake=1, cont=1), True),
            "3 睡眠是负的": (dict(self.BASE, cont=1300.0, wall=now["wall"] - 300), False),
            "3 边界": (dict(self.BASE, cont=1202.0, wall=now["wall"] - 398), True),
            "4 墙钟差太多": (dict(self.BASE, wall=now["wall"] - 620), False),
            "4 边界内": (dict(self.BASE, wall=now["wall"] - 619.9), True),
        }
        for name, (s, expected) in cases.items():
            with self.subTest(name):
                self.assertIs(health.same_boot(s, now), expected)
                self.assertEqual(health.slept(s, now) is not None, expected)
        broken = [None, [], "x", 5, {}, dict(self.BASE, awake=None), dict(self.BASE, cont=None),
                  dict(self.BASE, wall=None), {"awake": 1, "cont": 1}, dict(self.BASE, awake="1")]
        for s in broken:
            with self.subTest(s=s):
                self.assertFalse(health.same_boot(s, now))
                self.assertFalse(health.same_boot(now, s))
                self.assertIsNone(health.slept(s, now))

    def test_h4_failing_clock_loader_gives_none(self):
        if sys.platform == "win32":
            broken = patch.object(health, "_k32", side_effect=OSError("拦截"))
        else:
            broken = patch.multiple(health, _awake=Mock(side_effect=OSError), _cont=Mock(side_effect=OSError))
        with broken:
            value = health.now()
        self.assertIsNone(value["awake"])
        self.assertIsNone(value["cont"])
        self.assertIsInstance(value["wall"], float)
        real = health.now()
        self.assertFalse(health.same_boot(value, real))
        self.assertFalse(health.same_boot(real, value))
        self.assertTrue(health.same_boot(real, health.now()))   # 正对照

    @unittest.skipUnless(sys.platform in ("win32", "darwin"), "只在 Windows 和 macOS 上量真的时钟")
    def test_h5_real_clocks(self):
        if sys.platform == "win32":
            import ctypes
            kernel = ctypes.WinDLL("kernel32")
            tick = kernel.GetTickCount64
            tick.argtypes, tick.restype = (), ctypes.c_uint64

            def independent():
                return tick() / 1000
        else:
            def independent():
                return time.clock_gettime(time.CLOCK_MONOTONIC)
        first = health.now()
        reference = independent()
        self.assertIsNotNone(first["awake"])
        self.assertIsNotNone(first["cont"])
        self.assertLess(abs(first["cont"] - reference), 1.0)
        self.assertGreater(first["awake"], 0)
        if sys.platform == "win32":
            # Windows 两个钟都从开机算起，连续时间含睡眠，不会比醒着时间少。macOS 的
            # CLOCK_MONOTONIC 跟着开机后的对时调整，读数可比 time.monotonic() 小几秒。
            # 在 macOS 上只比较两个钟各自的变化量。
            self.assertGreaterEqual(first["cont"], first["awake"] - 0.05)
        time.sleep(0.2)
        second = health.now()
        for key in ("awake", "cont"):
            with self.subTest(key=key):
                self.assertTrue(0.1 <= second[key] - first[key] <= 1.0, (first, second))
        # 醒着时两个钟走得一样快：same_boot 的 Δcont ≥ Δawake - 2 在每个平台上都靠这一点。
        self.assertLess(abs((second["cont"] - first["cont"]) - (second["awake"] - first["awake"])), 0.05,
                        (first, second))
        self.assertTrue(health.same_boot(first, second))

    @unittest.skipUnless(sys.platform == "win32", "kernel32 只在 Windows 上有")
    def test_h6_every_kernel32_entry_declares_types(self):
        import ctypes
        from ctypes import wintypes
        table = vars(health._k32())
        expected = {
            "QueryUnbiasedInterruptTime": wintypes.BOOL, "GetTickCount64": ctypes.c_uint64,
            "OpenProcess": wintypes.HANDLE, "GetProcessTimes": wintypes.BOOL,
            "WaitForSingleObject": wintypes.DWORD, "CloseHandle": wintypes.BOOL, "CreateFileW": wintypes.HANDLE,
            "SetFileInformationByHandle": wintypes.BOOL,
        }
        self.assertEqual(set(table), set(expected))
        for name, function in table.items():
            with self.subTest(name=name):
                self.assertIsNotNone(function.argtypes)
                self.assertIs(function.restype, expected[name])
        # health.py 只调用表里声明过的 kernel32 函数，从不用进程共享的 ctypes 函数对象。
        source = SOURCE.read_text(encoding="utf-8")
        used = set(re.findall(r"(?:\bk32|_k32\(\))\.([A-Za-z]\w*)", source))
        self.assertTrue(used)
        self.assertLessEqual(used, set(table))
        self.assertNotIn("windll", source)
        self.assertEqual(source.count("WinDLL("), 1)   # 只有 _k32() 里那一个实例


class FileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.path = self.dir / "health.json"

    def names(self):
        return sorted(p.name for p in self.dir.iterdir())

    @staticmethod
    def flaky_replace(failures):
        calls = []

        def replace(source, target):
            calls.append(source)
            if len(calls) <= failures:
                raise PermissionError(13, "被占用")
            os.replace(source, target)
        return replace, calls

    def test_h7_write_retries_replace_then_gives_up(self):
        replace, calls = self.flaky_replace(4)
        sleep = Mock()
        self.assertTrue(health.write(self.path, {"a": 1}, replace=replace, sleep=sleep))
        self.assertEqual(len(calls), 5)
        self.assertEqual([c.args for c in sleep.call_args_list], [(0.02,)] * 4)
        self.assertEqual(json.loads(self.path.read_text("utf-8")), {"a": 1})
        self.assertEqual(self.names(), ["health.json"])
        for failures in (5, 6):
            with self.subTest(failures=failures):
                replace, calls = self.flaky_replace(failures)
                self.assertFalse(health.write(self.path, {"a": 2}, replace=replace, sleep=Mock()))
                self.assertEqual(len(calls), 5)
                self.assertEqual(json.loads(self.path.read_text("utf-8")), {"a": 1})
                self.assertEqual(self.names(), ["health.json"])   # 临时文件已删
        other = Mock(side_effect=OSError(5, "其他错误"))
        self.assertFalse(health.write(self.path, {"a": 3}, replace=other, sleep=Mock()))
        self.assertEqual(other.call_count, 1)   # 只有 PermissionError 才重试
        self.assertEqual(self.names(), ["health.json"])

    def test_h7_unwritable_directory_returns_false(self):
        blocker = self.dir / "file"
        blocker.write_text("x", encoding="utf-8")
        self.assertFalse(health.write(blocker / "health.json", {"a": 1}))
        self.assertFalse(health.write(self.dir / "missing" / "health.json", {"a": 1}))
        self.assertFalse(health.write(self.path, {"bad": object()}))
        self.assertEqual(self.names(), ["file"])
        if os.name != "nt" and os.geteuid() != 0:
            locked = self.dir / "locked"
            locked.mkdir(mode=0o500)
            self.addCleanup(locked.chmod, 0o700)
            self.assertFalse(health.write(locked / "health.json", {"a": 1}))

    def test_h7_lone_surrogate_round_trips(self):
        value = {"path": "a\udc80b\\\ud800", "群聊": "安全墙"}
        self.assertTrue(health.write(self.path, value))
        text = self.path.read_bytes().decode("utf-8")   # 严格 UTF-8，代理字符写成 JSON 转义
        self.assertIn("安全墙", text)
        self.assertEqual(health.read(self.path), value)

    def test_h8_read_retries_half_written_json(self):
        self.assertIsNone(health.read(self.dir / "missing.json"))
        whole = '{"schema": 1, "x": "群"}'.encode("utf-8")
        half = whole[:9]
        opens = Mock(side_effect=[io.BytesIO(half), io.BytesIO(half), io.BytesIO(whole)])
        sleep = Mock()
        with patch.object(health, "_open_shared", opens):
            self.assertEqual(health.read(self.path, sleep=sleep), {"schema": 1, "x": "群"})
        self.assertEqual([c.args for c in sleep.call_args_list], [(0.05,)] * 2)
        opens = Mock(side_effect=lambda path: io.BytesIO(half))
        with patch.object(health, "_open_shared", opens):
            self.assertIs(health.read(self.path, sleep=Mock()), health.UNREADABLE)
            self.assertIs(health._read(self.path, Mock()), health.UNREADABLE)   # 读得到、解析不了：可以重来
        self.assertEqual(opens.call_count, 6)
        # 打不开（共享冲突、拒绝访问）对外也是 UNREADABLE；_read 另外报 _BUSY，改写的人据此跳过，不从头重来。
        busy = Mock(side_effect=PermissionError(13, "占用"))
        with patch.object(health, "_open_shared", busy):
            self.assertIs(health.read(self.path, sleep=Mock()), health.UNREADABLE)
            self.assertIs(health._read(self.path, Mock()), health._BUSY)
        self.assertEqual(busy.call_count, 6)
        opens = Mock(side_effect=[PermissionError(13, "占用"), io.BytesIO(whole)])
        with patch.object(health, "_open_shared", opens):
            self.assertEqual(health.read(self.path, sleep=Mock()), {"schema": 1, "x": "群"})
        for body in (b"[]", b"null", b"1", b"", b"\xff\xfe{"):
            with self.subTest(body=body):
                self.path.write_bytes(body)
                self.assertIs(health.read(self.path, sleep=Mock()), health.UNREADABLE)
        self.path.write_bytes(b'{"a": 1}')
        self.assertEqual(health.read(self.path), {"a": 1})

    @unittest.skipUnless(sys.platform == "win32", "FILE_SHARE_DELETE 只在 Windows 上有意义")
    def test_h9_shared_reader_does_not_block_replace(self):
        self.assertTrue(health.write(self.path, {"n": 1}))
        with health._open_shared(self.path) as reader:
            self.assertTrue(health.write(self.path, {"n": 2}, sleep=Mock()))
            self.assertEqual(json.loads(reader.read()), {"n": 1})   # 读者手里还是旧文件
        self.assertEqual(health.read(self.path), {"n": 2})
        with self.assertRaises(FileNotFoundError):
            health._open_shared(self.dir / "missing.json")
        # 负对照：普通 open() 不带 FILE_SHARE_DELETE，replace 被拒，重试后放弃，不抛异常。
        sleep = Mock()
        with open(self.path, "rb"):
            self.assertFalse(health.write(self.path, {"n": 3}, sleep=sleep))
        self.assertEqual(sleep.call_count, 4)
        self.assertEqual(health.read(self.path), {"n": 2})
        self.assertEqual(self.names(), ["health.json"])
        # 文件系统不支持 POSIX 语义改名时退回 os.replace。
        with patch.object(health, "_posix_rename", side_effect=OSError(87, "不支持")) as posix:
            self.assertTrue(health.write(self.path, {"n": 4}))
        posix.assert_called_once()
        self.assertEqual(health.read(self.path), {"n": 4})
        self.assertEqual(self.names(), ["health.json"])

    @unittest.skipUnless(sys.platform == "win32", "只读属性只在 Windows 上挡替换")
    def test_h9_read_only_target_is_replaced(self):
        self.assertTrue(health.write(self.path, {"n": 1}))
        self.addCleanup(lambda: self.path.exists() and os.chmod(self.path, stat.S_IWRITE))
        os.chmod(self.path, stat.S_IREAD)
        # 负对照：os.replace 替换不了只读的目标，重试后放弃。
        with patch.object(health, "_posix_rename", side_effect=OSError(87, "不支持")):
            self.assertFalse(health.write(self.path, {"n": 2}, sleep=Mock()))
        self.assertEqual(health.read(self.path), {"n": 1})
        self.assertTrue(health.write(self.path, {"n": 3}, sleep=Mock()))   # IGNORE_READONLY_ATTRIBUTE
        self.assertEqual(health.read(self.path), {"n": 3})
        self.assertTrue(os.access(self.path, os.W_OK))
        self.assertEqual(self.names(), ["health.json"])

    @unittest.skipUnless(sys.platform == "win32", "_open_shared 只在 Windows 上自己开句柄")
    def test_h9_open_shared_closes_fd_when_fdopen_fails(self):
        self.path.write_bytes(b"{}")
        with patch.object(health.os, "fdopen", side_effect=ValueError("坏了")), \
                patch.object(health.os, "close", wraps=os.close) as close:
            with self.assertRaises(ValueError):
                health._open_shared(self.path)
        close.assert_called_once()
        self.path.unlink()


class SharedWriterTests(unittest.TestCase):
    """A3.0（W35）：swall.state 的原子写（state.json、settings.json、交接单）经 health.replace_file 替换，
    读者按 health.read 的方式开着文件时也写得进；别的都和以前的 os.replace 一样。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"

    def names(self, directory=None):
        return sorted(p.name for p in (directory or self.data).iterdir())

    def test_h27_state_replaces_through_health(self):
        from swall import state
        self.assertIs(state._replace_file, health.replace_file)

    @unittest.skipUnless(sys.platform == "win32", "FILE_SHARE_DELETE 只在 Windows 上有意义")
    def test_h27_store_settings_and_handoff_writes_survive_shared_readers(self):
        from swall import backends
        from swall.state import Store, write_text_atomic
        store = Store(self.data)
        with store.edit() as value:
            value["mark"] = 1
        with health._open_shared(store.path) as reader:
            with store.edit() as value:
                value["mark"] = 2
            self.assertEqual(json.loads(reader.read())["mark"], 1)   # 读者手里还是旧文件
        self.assertEqual(store.read()["mark"], 2)
        backends.update_setting(self.data, "ai_backend", "codex")
        with health._open_shared(self.data / "settings.json"):
            backends.update_setting(self.data, "ai_backend", "agy")
        self.assertEqual(backends.read_settings(self.data), {"ai_backend": "agy"})
        handoff = self.data / "handoff" / "a.md"
        write_text_atomic(handoff, "一\n")
        with health._open_shared(handoff):
            write_text_atomic(handoff, "二\n")
        self.assertEqual(handoff.read_text(encoding="utf-8"), "二\n")
        # 负对照：同样开着时 os.replace（MoveFileExW）被拒，这就是要修的问题。
        spare = self.data / "spare.tmp"
        spare.write_text("{}", encoding="utf-8")
        with health._open_shared(store.path):
            with self.assertRaises(PermissionError):
                os.replace(spare, store.path)
        spare.unlink()
        self.assertEqual(store.read()["mark"], 2)
        self.assertEqual(self.names(), [".settings.guard", ".state.guard", "handoff", "settings.json", "state.json"])
        self.assertEqual(self.names(handoff.parent), ["a.md"])   # 没有留下临时文件

    @unittest.skipUnless(sys.platform == "win32", "只有 Windows 上普通 open() 会挡住替换")
    def test_h27_plain_reader_makes_the_write_retry_then_fail_as_before(self):
        from swall.state import read_json, write_json
        path = self.data / "state.json"
        write_json(path, {"n": 1})
        with patch.object(health, "_replace", wraps=health._replace) as replace:
            with open(path, "rb"):   # 不带 FILE_SHARE_DELETE 的读者
                with self.assertRaises(PermissionError):
                    write_json(path, {"n": 2})
        self.assertEqual(replace.call_count, health.REPLACE_TRIES)
        self.assertEqual(read_json(path), {"n": 1})
        self.assertEqual(self.names(), ["state.json"])   # 失败时临时文件照样删掉
        # 读者在重试期间放开：第 3 次替换成功。
        real, calls = health._replace, []

        def released(source, target, **kwargs):
            calls.append(source)
            if len(calls) <= 2:
                raise PermissionError(errno.EACCES, "被占用")
            real(source, target, **kwargs)

        with patch.object(health, "_replace", released):
            write_json(path, {"n": 3})
        self.assertEqual(len(calls), 3)
        self.assertEqual(read_json(path), {"n": 3})
        # 别的错误不重试，照常抛出。
        other = Mock(side_effect=OSError(errno.EIO, "其他错误"))
        with patch.object(health, "_replace", other):
            with self.assertRaises(OSError) as caught:
                write_json(path, {"n": 4})
        self.assertNotIsInstance(caught.exception, PermissionError)
        self.assertEqual(other.call_count, 1)
        self.assertEqual(read_json(path), {"n": 3})
        self.assertEqual(self.names(), ["state.json"])

    @unittest.skipUnless(sys.platform == "win32", "只读属性只在 Windows 上挡替换")
    def test_h27_read_only_target_is_still_refused_like_os_replace(self):
        from swall.state import read_json, write_json
        path = self.data / "state.json"
        write_json(path, {"n": 1})
        self.addCleanup(lambda: path.exists() and os.chmod(path, stat.S_IWRITE))
        os.chmod(path, stat.S_IREAD)
        with self.assertRaises(PermissionError):
            write_json(path, {"n": 2})
        self.assertEqual(read_json(path), {"n": 1})
        self.assertFalse(os.access(path, os.W_OK))
        self.assertEqual(self.names(), ["state.json"])
        # 正对照：health.json 的写法（IGNORE_READONLY_ATTRIBUTE）替换得了同一个只读文件。
        self.assertTrue(health.write(path, {"n": 3}, sleep=Mock()))
        self.assertEqual(read_json(path), {"n": 3})

    def test_h27_other_systems_replace_once_without_retrying(self):
        # 别的系统：就是一次 os.replace，被拒也不重试，照常抛出（health.os 换成替身，不动真的 os 模块）。
        def fake_os(name, replace):
            return types.SimpleNamespace(name=name, replace=replace)

        sleep, replace = Mock(), Mock()
        with patch.object(health, "os", fake_os("posix", replace)), \
                patch.object(health, "_replace", side_effect=AssertionError("别的系统不该用 POSIX 改名")):
            health.replace_file("a.tmp", "b.json", sleep=sleep)
        replace.assert_called_once_with("a.tmp", "b.json")
        refused = Mock(side_effect=PermissionError(errno.EACCES, "拒绝"))
        with patch.object(health, "os", fake_os("posix", refused)):
            with self.assertRaises(PermissionError):
                health.replace_file("a.tmp", "b.json", sleep=sleep)
        self.assertEqual(refused.call_count, 1)
        sleep.assert_not_called()
        # 正对照：同样被拒，Windows 上再试，共 REPLACE_TRIES 次
        windows = Mock(side_effect=PermissionError(errno.EACCES, "拒绝"))
        with patch.object(health, "os", fake_os("nt", Mock())), patch.object(health, "_replace", windows):
            with self.assertRaises(PermissionError):
                health.replace_file("a.tmp", "b.json", sleep=sleep)
        self.assertEqual((windows.call_count, sleep.call_count), (health.REPLACE_TRIES, health.REPLACE_TRIES - 1))

    def test_h27_state_still_writes_when_health_is_broken(self):
        copy = self.root / "tool"
        shutil.copytree(health.ROOT / "swall", copy / "swall", ignore=shutil.ignore_patterns("__pycache__"))
        script = proc.HELPERS / "state_write.py"
        # 正对照：完好的副本用 health.replace_file。
        target = self.root / "good.json"
        self.assertEqual(proc.run_bounded([*proc.PYTHON, script, copy, target], 60, self.root / "good.out"), 0)
        self.assertIn("replace=swall.health.replace_file", (self.root / "good.out").read_text("utf-8", "replace"))
        (copy / "swall" / "health.py").write_text("def broken(:\n", encoding="utf-8")
        target = self.root / "broken.json"
        code = proc.run_bounded([*proc.PYTHON, script, copy, target], 60, self.root / "broken.out")
        output = (self.root / "broken.out").read_text("utf-8", "replace")
        self.assertEqual(code, 0, output)
        self.assertIn("replace=os.replace", output)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"written": True})


class LockTests(unittest.TestCase):
    """A3：生命期锁 hold 和非阻塞试探 lock_held（托盘、审核窗口用；读者从不创建锁文件）。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "data" / "tray.lock"

    def test_h24_hold_and_lock_held(self):
        self.assertIs(health.lock_held(self.path), False)
        self.assertFalse(self.path.parent.exists())   # lock_held 从不创建文件（也不建目录）
        held = health.hold(self.path)
        self.assertIsNotNone(held)
        try:
            self.assertTrue(self.path.exists())
            self.assertIs(health.lock_held(self.path), True)
            self.assertIsNone(health.hold(self.path))   # 同一进程里再拿一次也拿不到
        finally:
            held.close()
        self.assertIs(health.lock_held(self.path), False)
        again = health.hold(self.path)
        self.assertIsNotNone(again)   # 放开后又拿得到
        again.close()
        # 查不了时 None：打不开（Windows 上目录打不开）、包装失败、加锁出了别的错。
        if os.name == "nt":
            self.assertIsNone(health.lock_held(self.root))
        with patch.object(health.os, "fdopen", side_effect=ValueError("坏了")):
            self.assertIsNone(health.lock_held(self.path))
        if os.name == "nt":
            import msvcrt
            other = patch.object(msvcrt, "locking", side_effect=OSError(errno.EBADF, "坏了"))
        else:
            import fcntl
            other = patch.object(fcntl, "flock", side_effect=OSError(errno.EBADF, "坏了"))
        with other:
            self.assertIsNone(health.lock_held(self.path))
        self.assertIs(health.lock_held(self.path), False)
        # hold 拿不到时返回 None，不抛异常。
        blocker = self.root / "file"
        blocker.write_text("x", encoding="utf-8")
        self.assertIsNone(health.hold(blocker / "tray.lock"))
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["tray.lock"])

    def test_h24_hold_retries_while_a_reader_probes(self):
        # 读者的 lock_held 正好拿着锁的那一瞬间：hold 隔 HOLD_GAP 再试，拿到了（不当成“已经有一个在跑”）
        sleep = Mock()
        with patch.object(health, "_lock", side_effect=[False, True]) as lock:
            held = health.hold(self.path, sleep=sleep)
        self.assertIsNotNone(held)
        held.close()
        self.assertEqual(lock.call_count, 2)
        sleep.assert_called_once_with(health.HOLD_GAP)
        # 真有人持有：试满 HOLD_TRIES 次，返回 None
        sleep.reset_mock()
        with patch.object(health, "_lock", return_value=False) as lock:
            self.assertIsNone(health.hold(self.path, sleep=sleep))
        self.assertEqual((lock.call_count, sleep.call_count), (health.HOLD_TRIES, health.HOLD_TRIES - 1))
        # 真的锁：持有者一直不放，hold 最后还是 None（正对照：放开后拿得到）
        held = health.hold(self.path)
        try:
            self.assertIsNone(health.hold(self.path, sleep=sleep))
        finally:
            held.close()
        again = health.hold(self.path, sleep=sleep)
        self.assertIsNotNone(again)
        again.close()


class RunCase(unittest.TestCase):
    """临时 data 目录；begin/finish 注入假的自限、门铃和时钟。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"
        self.arm, self.disarm, self.ring = Mock(), Mock(), Mock()
        self.clock = stamp()
        self.addCleanup(setattr, health, "_current", None)

    def begin(self, **kwargs):
        options = dict(arm=self.arm, disarm=self.disarm, signals=False, clock=lambda: dict(self.clock))
        run = health.begin(self.data, **(options | kwargs))
        # 断言在 begin 和 finish 之间失败时也关掉自限文件：先于删临时目录（Windows 上开着的文件删不掉）。
        self.addCleanup(health._drop_hang, run)
        return run

    def finish(self, run, **kwargs):
        health.finish(run, **(dict(ring_fn=self.ring, clock=lambda: dict(self.clock)) | kwargs))

    def round(self, code=0, **kwargs):
        run = self.begin()
        self.finish(run, code=code, **kwargs)
        return self.health()

    def health(self):
        return json.loads((self.data / "health.json").read_text("utf-8"))

    def output(self, *names):
        return "\n".join((self.root / n).read_text("utf-8", "replace") for n in names if (self.root / n).exists())

    def wait_for(self, path, child, seconds=30):
        deadline = time.monotonic() + seconds
        while not path.exists():
            if child.poll() is not None or time.monotonic() > deadline:
                self.fail(f"子进程没准备好（退出码 {child.poll()}）")
            time.sleep(0.02)

    def start_child(self, name):
        """一个活着的子进程（hold_lock.py 拿一个不相干的锁）；返回 (Popen, 就绪文件)。"""
        ready = self.root / f"{name}.ready"
        child = proc.spawn([*proc.PYTHON, proc.HELPERS / "hold_lock.py", self.root / f"{name}.lock", ready, 60],
                           self.root / f"{name}.out")
        self.addCleanup(proc.kill_tree, child)
        self.wait_for(ready, child)
        return child, ready

    def stop_child(self, child, ready):
        ready.with_name(ready.name + ".stop").touch()
        self.assertEqual(proc.wait_bounded(child, 30), 0)


class RunCaseCleanupTests(unittest.TestCase):
    def test_failure_between_begin_and_finish_leaves_no_temp_dir(self):
        seen = {}

        class Inner(RunCase):
            def test_fails_midway(self):
                seen["run"], seen["root"] = self.begin(), self.root
                self.fail("故意失败")

        result = unittest.TestResult()
        Inner("test_fails_midway").run(result)
        # 修复失效时也别把临时目录留在 TEMP 里。
        self.addCleanup(shutil.rmtree, seen["root"], ignore_errors=True)
        self.addCleanup(health._drop_hang, seen["run"])
        self.assertEqual(len(result.failures), 1)
        self.assertEqual(result.errors, [])   # 删临时目录没出错（Windows 上文件开着时是 WinError 32）
        self.assertFalse(seen["root"].exists())
        self.assertIsNone(health.current())


class ProcessTests(RunCase):
    def test_h10_guard_held_by_another_process_skips_writes(self):
        self.data.mkdir()
        ready = self.root / "ready"
        child = proc.spawn([*proc.PYTHON, proc.HELPERS / "hold_lock.py", self.data / health.GUARD, ready, 60],
                           self.root / "hold.out")
        self.addCleanup(proc.kill_tree, child)
        self.wait_for(ready, child)
        self.assertTrue(health.write(self.data / "health.json", {"schema": 1, "mark": "before"}))
        before = (self.data / "health.json").read_bytes()
        started = time.monotonic()
        run = self.begin()
        took = time.monotonic() - started
        self.assertIsInstance(run, health.Run)
        self.assertTrue(1.9 <= took < 5, took)   # 下限证明等过锁；上限只防无限等待（机器忙时会慢）
        self.assertEqual((self.data / "health.json").read_bytes(), before)
        started = time.monotonic()
        self.finish(run, code=0)
        took = time.monotonic() - started
        self.assertTrue(1.9 <= took < 5, took)
        self.assertEqual((self.data / "health.json").read_bytes(), before)
        self.ring.assert_called_once_with(self.data)
        self.assertTrue(run.hang_path().read_bytes().startswith(health.ENDED))   # 没写进去：留下正常结束的记号
        # 正对照：锁放开后照常写。
        ready.with_name("ready.stop").touch()
        self.assertEqual(proc.wait_bounded(child, 30), 0, self.output("hold.out"))
        self.assertEqual(self.round()["last_end"]["result"], "ok")

    def test_h11_two_processes_begin_and_finish_concurrently(self):
        self.data.mkdir()
        self.assertTrue(health.write(self.data / "health.json", {"schema": 1}))
        ready = [self.root / f"beat{i}.ready" for i in range(2)]
        children = [proc.spawn([*proc.PYTHON, proc.HELPERS / "beat.py", self.data, 50, ready[i]], self.root / f"beat{i}.out")
                    for i in range(2)]
        for child in children:
            self.addCleanup(proc.kill_tree, child)
        for path, child in zip(ready, children):
            self.wait_for(path, child)
        ids = [path.read_text("ascii") for path in ready]
        self.assertEqual(set(health.read(self.data / health.HEALTH)["open"]), set(ids))
        self.assertNotEqual(ids[0], ids[1])
        ready[0].with_suffix(".go").touch()
        self.wait_for(ready[0].with_suffix(".done"), children[0])
        self.assertEqual(set(health.read(self.data / health.HEALTH)["open"]), {ids[1]})
        for path in ready:
            path.with_suffix(".go").touch()
            path.with_suffix(".continue").touch()
        deadline = time.monotonic() + 90
        while any(child.poll() is None for child in children):
            value = health.read(self.data / "health.json")
            self.assertIsInstance(value, dict)
            self.assertLess(time.monotonic(), deadline, "beat.py 没在时限内结束")
        codes = [proc.wait_bounded(child, 30) for child in children]
        self.assertEqual(codes, [0, 0], self.output("beat0.out", "beat1.out"))
        final = health.read(self.data / "health.json")
        self.assertEqual(final["open"], {})
        self.assertEqual(final["last_end"]["result"], "ok")
        self.assertEqual(final["streak"], {"failed": 0, "interrupted": 0})
        self.assertNotIn("last_interrupted", final)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), [".health.guard", "health.json", "logs"])
        self.assertEqual(list((self.data / "logs").iterdir()), [])

    def test_h12_install_code_and_hash(self):
        self.assertIsNone(health.install_code(self.root))
        marker = self.root / "installed_commit.txt"
        for text, expected in (("abcdef1", "abcdef1"), ("a" * 40 + "\n", "a" * 40), ("ABCDEF1\r\n", "ABCDEF1"),
                               ("abcdef", None), ("a" * 41, None), ("abcdefg", None), ("not a sha", None),
                               ("", None)):
            with self.subTest(text=text):
                marker.write_text(text, encoding="utf-8")
                self.assertEqual(health.install_code(self.root), expected)
        marker.write_bytes(b"\xff\xfe\x00")
        self.assertIsNone(health.install_code(self.root))
        self.data.mkdir()
        (self.root / "swall").mkdir(exist_ok=True)
        (self.root / "swall/VERSION").write_text("0.9.1")
        self.assertEqual(health.install_code(self.root), "0.9.1")
        value = health.install_hash(self.data)
        self.assertRegex(value, r"^[0-9a-f]{8}$")
        self.assertEqual(health.install_hash(str(self.data)), value)
        self.assertNotEqual(health.install_hash(self.root), value)
        if os.name == "nt":
            self.assertEqual(health.install_hash(str(self.data).upper()), value)

    def test_h13_created_and_alive(self):
        own = health.created(os.getpid())
        self.assertEqual(health.created(os.getpid()), own)
        child, ready = self.start_child("child")
        theirs = health.created(child.pid)
        if sys.platform == "win32":
            self.assertIsInstance(own, int)
            self.assertIsInstance(theirs, int)
            self.assertNotEqual(theirs, own)
        entry = {"pid": child.pid, "created": theirs}
        self.assertTrue(health.alive(entry))
        self.stop_child(child, ready)
        self.assertFalse(health.alive(entry))
        self.assertFalse(health.alive(dict(entry, created=None)))
        me = {"pid": os.getpid(), "created": own}
        self.assertTrue(health.alive(me))
        self.assertTrue(health.alive(dict(me, created=None)))
        if own is not None:
            self.assertFalse(health.alive(dict(me, created=own + 2 * 10 ** 7)))   # pid 被别的进程复用
            self.assertTrue(health.alive(dict(me, created=own + 10 ** 7 // 2)))   # 容差 1 秒内
        # 查不了 pid（拒绝访问、没有权限）而条目没有 created：None，由调用方按年龄决定。
        with patch.object(health, "_pid_alive", return_value=None):
            self.assertIsNone(health.alive(dict(me, created=None)))
        if sys.platform == "win32":
            # 条目有 created、现在读不到：pid 已被别的用户或系统进程复用，不是我们的 scan（W-F1）。
            with patch.object(health, "created", return_value=None):
                self.assertFalse(health.alive(dict(me, created=own)))
            with patch.object(health, "_pid_alive", return_value=None), \
                    patch.object(health, "created", return_value=None):
                self.assertFalse(health.alive(dict(me, created=own)))
            with patch.object(health, "_pid_alive", return_value=None):
                self.assertTrue(health.alive(me))   # 拒绝 SYNCHRONIZE，但创建时间对得上：还是它
            with patch.object(health, "_k32", side_effect=OSError("拦截")):
                self.assertIsNone(health.alive(me))   # ctypes 不能用：查不了，不当成死掉
            if health._pid_alive(4) is None:   # System 进程：非管理员打不开
                self.assertFalse(health.alive({"pid": 4, "created": own}))
                self.assertIsNone(health.alive({"pid": 4, "created": None}))
        else:
            self.assertTrue(health.alive(dict(me, created=123)))   # macOS 在 F 之前读不到 created：只看 pid
        for broken in ({}, {"pid": 0}, {"pid": -1}, {"pid": "x"}, None, [], {"pid": os.getpid(), "created": "x"}):
            with self.subTest(broken=broken):
                self.assertFalse(health.alive(broken))

    def test_h25_a_killed_holder_releases_the_lock(self):
        lock = self.root / "tray.lock"
        ready = self.root / "tray.ready"
        # hold_lock.py 用和 health.hold 一样的锁法（Windows 第 0 字节 LK_NBLCK，POSIX flock）。
        child = proc.spawn([*proc.PYTHON, proc.HELPERS / "hold_lock.py", lock, ready, 60], self.root / "hold.out")
        self.addCleanup(proc.kill_tree, child)
        self.wait_for(ready, child)
        self.assertIs(health.lock_held(lock), True)
        self.assertIsNone(health.hold(lock))
        # This lock holder has no descendants. Terminate it directly so the test
        # also exercises abrupt kernel cleanup when taskkill /T is unavailable.
        child.kill()
        child.wait(timeout=10)
        self.assertIsNotNone(child.poll())
        deadline = time.monotonic() + 5
        while health.lock_held(lock) is not False and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIs(health.lock_held(lock), False)
        # 反过来：本进程 hold 着时，别的进程拿不到（hold_lock.py 以非零退出，不写就绪文件）。
        held = health.hold(lock)
        self.assertIsNotNone(held)
        self.addCleanup(held.close)
        second = self.root / "second.ready"
        code = proc.run_bounded([*proc.PYTHON, proc.HELPERS / "hold_lock.py", lock, second, 5], 30,
                                self.root / "second.out")
        self.assertNotEqual(code, 0, self.output("second.out"))
        self.assertFalse(second.exists())
        held.close()
        self.assertIs(health.lock_held(lock), False)


class RunTests(RunCase):
    def outcome(self, code=None, exc=None, failure=None, errors=None, repos=(), locked=False, busy=False):
        """一次运行；repos 是经 repo_error 记下的失败仓库（scan.py 的钩子 7）。"""
        run = self.begin()
        if failure:
            health.note_failure(*failure)
        if errors is not None:
            health.note_scan_errors(errors)
        if locked:
            health.note_locked()
        if busy:
            health.note_busy()
        for group in repos:
            health.repo_error(group, RuntimeError("拉取失败"))
        self.finish(run, code=code, exc=exc)
        return self.health()["last_end"]

    def seed(self, opened, **extra):
        (self.data / "logs").mkdir(parents=True, exist_ok=True)
        body = {"schema": 1, "code": None, "streak": {"failed": 0, "interrupted": 0}, "open": opened} | extra
        self.assertTrue(health.write(self.data / "health.json", body))

    def test_h14_normal_round(self):
        run = self.begin()
        self.assertIs(health.current(), run)
        hang = self.data / "logs" / f"scan-hang.{run.id}.tmp"
        self.assertTrue(hang.exists())
        self.arm.assert_called_once()
        self.assertEqual(self.arm.call_args.args[0], 840)
        self.assertEqual(Path(self.arm.call_args.args[1].name), hang)
        own = health.created(os.getpid())
        started = dict(self.clock)
        record = self.health()
        self.assertEqual(record["schema"], 1)
        self.assertEqual(record["last_start"], {"run": run.id, "pid": os.getpid(), "created": own, "at": started})
        self.assertEqual(record["open"], {run.id: {"pid": os.getpid(), "created": own, "at": started}})
        self.clock = shifted(self.clock, 30, 30, 30)
        self.finish(run, code=0)
        self.assertIsNone(health.current())
        self.disarm.assert_called_once_with()
        self.ring.assert_called_once_with(self.data)
        record = self.health()
        self.assertEqual(record["open"], {})
        self.assertEqual(record["last_end"], {"run": run.id, "started": started, "at": self.clock,
                                              "result": "ok", "error": None})
        self.assertEqual(record["streak"], {"failed": 0, "interrupted": 0})
        self.assertFalse(hang.exists())
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), [".health.guard", "health.json", "logs"])

    def test_h15_classification(self):
        end = self.outcome(code=1, failure=("config", ValueError("config.json 至少需要一个仓库")))
        self.assertEqual((end["result"], end["error"]["text"]), ("config", "config.json 至少需要一个仓库"))
        end = self.outcome(code=1, failure=("run", OSError("磁盘满")))
        self.assertEqual((end["result"], end["error"]["text"]), ("failed", "磁盘满"))
        try:
            line = sys._getframe().f_lineno + 1
            raise KeyError("缺字段")
        except KeyError as e:
            error = e
        end = self.outcome(exc=error)
        self.assertEqual(end["result"], "crash")
        self.assertEqual(end["error"], {"type": "KeyError", "text": "'缺字段'", "where": f"tests/test_health.py:{line}"})
        cases = [
            (dict(exc=SystemExit(0)), "failed"), (dict(exc=SystemExit(None)), "failed"), (dict(exc=SystemExit(1)), "failed"),
            (dict(exc=SystemExit(1), failure=("run", OSError("x"))), "failed"),
            (dict(exc=SystemExit(2)), "failed"), (dict(exc=SystemExit("需要 Python 3.10")), "failed"),
            (dict(exc=SystemExit(143)), "terminated"), (dict(exc=KeyboardInterrupt()), "terminated"),
            (dict(code=0), "ok"), (dict(code=None), "ok"), (dict(code=3), "failed"),
            # A2 规则：scan 报的错比 repo_error 记下的仓库错误多 → failed（COV-5）；一样多 → repo_errors；
            # 退出码 1 却什么都没记下 → failed（不能算 ok）。
            (dict(code=1), "failed"), (dict(code=1, errors=["[群聊] 拉取失败"]), "failed"),
            (dict(code=1, errors=["[群聊] 拉取失败"], repos=["群聊"]), "repo_errors"),
            (dict(code=1, errors=["清理交接单失败", "[群聊] 拉取失败"], repos=["群聊"]), "failed"),
            (dict(code=1, repos=["群聊"]), "repo_errors"),
            (dict(code=0, errors=[]), "ok"),
            (dict(code=0, busy=True), "busy"), (dict(code=0, busy=True, locked=True), "lock_lost"),
            (dict(code=0, locked=True), "ok"),
        ]
        for kwargs, expected in cases:
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.outcome(**kwargs)["result"], expected)
        self.assertEqual(self.outcome(exc=SystemExit(2))["error"]["text"], "退出码 2")
        self.assertEqual(self.outcome(exc=SystemExit("需要 Python 3.10"))["error"]["text"], "需要 Python 3.10")
        self.assertIsNone(self.outcome(exc=SystemExit(143))["error"])
        self.assertEqual(self.outcome(code=1, errors=["[a] 一", "[b] 二"])["error"]["text"], "[a] 一\n[b] 二")
        self.assertEqual(len(self.outcome(exc=RuntimeError("长" * 500))["error"]["text"]), 300)
        # SyntaxError 先看它自己指出的文件和行（模块坏了，F11、F68）。
        broken = SyntaxError("invalid syntax", (str(health.ROOT / "swall" / "scan.py"), 3, 1, "def (", 3, 2))
        self.assertEqual(health._exc_where(broken), "swall/scan.py:3")

    def test_h16_streaks(self):
        for _ in range(2):
            self.outcome(code=1, failure=("run", OSError("x")))
        self.assertEqual(self.health()["streak"]["failed"], 2)
        self.outcome(exc=KeyError("k"))
        self.outcome(code=1, failure=("config", ValueError("c")))
        self.assertEqual(self.health()["streak"]["failed"], 4)
        self.outcome(exc=SystemExit(143))   # terminated 不改 failed
        self.assertEqual(self.health()["streak"]["failed"], 4)
        self.outcome(code=0)
        self.assertEqual(self.health()["streak"]["failed"], 0)
        self.outcome(code=1, failure=("run", OSError("x")))
        for _ in range(20):   # 仓库失败不算整次失败
            self.outcome(code=1, errors=["[群聊] 断网"], repos=["群聊"])
        self.assertEqual(self.health()["streak"], {"failed": 0, "interrupted": 0})

    def test_h16_code_change_resets_and_every_finish_clears_interrupted(self):
        (self.root / "installed_commit.txt").write_text("abcdef1\n", encoding="utf-8")
        for previous, expected in (("abcdef1", {"failed": 3, "interrupted": 2}),
                                   ("1234567", {"failed": 0, "interrupted": 0})):
            with self.subTest(previous=previous):
                self.seed({}, code=previous, streak={"failed": 3, "interrupted": 2})
                run = self.begin()
                record = self.health()
                self.assertEqual(record["code"], "abcdef1")
                self.assertEqual(record["streak"], expected)
                self.finish(run, exc=SystemExit(143))
                self.assertEqual(self.health()["streak"], dict(expected, interrupted=0))

    def test_h17_dead_entries_are_classified(self):
        now = self.clock
        cases = {
            "boot": shifted(now, wall=-100, awake=4000, cont=4000),    # 比现在还新：不是这次开机
            "boot/none": dict(now, awake=None),
            "sleep": shifted(now, wall=-200, awake=-100, cont=-200),   # 之后睡了 100 秒
            "sleep/31": shifted(now, wall=-131, awake=-100, cont=-131),
            "unexplained/30": shifted(now, wall=-130, awake=-100, cont=-130),   # 睡了正好 30 秒：不算
            "unexplained/29": shifted(now, wall=-129, awake=-100, cont=-129),
            "unexplained": shifted(now, wall=-100, awake=-100, cont=-100),
        }
        for name, at in cases.items():
            with self.subTest(name):
                self.seed({"aaaaaaa1": {"pid": 1, "created": 1, "at": at}})
                run = self.begin(alive_fn=lambda entry: False)
                record = self.health()
                why = name.split("/")[0]
                self.assertEqual(record["last_interrupted"],
                                 {"run": "aaaaaaa1", "started": at, "why": why, "where": None})
                self.assertEqual(record["streak"]["interrupted"], int(why == "unexplained"))
                self.assertEqual(list(record["open"]), [run.id])
                self.finish(run, code=0)

    def test_h17_real_alive_check(self):
        child, ready = self.start_child("gone")
        gone = {"pid": child.pid, "created": health.created(child.pid)}
        self.stop_child(child, ready)
        own = health.created(os.getpid())
        at = shifted(self.clock, -60, -60, -60)
        opened = {"bbbbbbb1": dict(gone, at=at), "bbbbbbb2": {"pid": os.getpid(), "created": own, "at": at}}
        if own is not None:
            opened["bbbbbbb3"] = {"pid": os.getpid(), "created": own + 5 * 10 ** 7, "at": at}
        self.seed(opened)
        run = self.begin()
        record = self.health()
        self.assertEqual(set(record["open"]), {"bbbbbbb2", run.id})
        self.assertEqual(record["open"]["bbbbbbb2"], opened["bbbbbbb2"])
        self.assertEqual(record["streak"]["interrupted"], len(opened) - 1)
        self.assertEqual(record["last_interrupted"]["why"], "unexplained")
        self.finish(run, code=0)

    def test_h17_hang_dump_orphans_and_alive_entry(self):
        root = str(health.ROOT)
        frame = '  File "{}", line {} in f\n'.format
        dump = ("Timeout (0:14:00)!\n"
                "Thread 0x00000001 [Thread-1 (worker)] (most recent call first):\n"
                + frame(os.path.join(root, "swall", "gitio.py"), 99) + "\n"
                "Thread 0x00000002 (most recent call first):\n"
                + frame(os.path.join(os.path.dirname(os.__file__), "threading.py"), 1)
                + frame(os.path.join(root, "venv", "Lib", "site-packages", "webview", "x.py"), 5)
                + frame(os.path.join(root, "swall", "health.py"), 7)
                + frame(os.path.join(root, "swall", "backends.py"), 258)
                + frame(os.path.join(root, "swall", "scan.py"), 300)
                + frame(os.path.join(root, "main.py"), 140))
        at = shifted(self.clock, -60, -60, -60)
        self.seed({"ccccccc2": {"pid": 2, "at": at}, "ccccccc1": {"pid": 1, "at": at},
                   "ccccccc3": {"pid": 3, "at": at}})
        logs = self.data / "logs"
        (logs / "scan-hang.ccccccc1.tmp").write_text(dump, encoding="utf-8")
        (logs / "scan-hang.ccccccc2.tmp").write_bytes(b"")
        old = time.time() - health.ORPHAN_AGE - 100
        for path in (logs / "scan-hang.dddddddd.tmp", logs / "scan-hang.ccccccc3.tmp",
                     self.data / ".health.json.1.ab.tmp", logs / "scan-hang.eeeeeeee.tmp"):
            path.write_text("x", encoding="utf-8")
            if "eeeeeeee" not in path.name:
                os.utime(path, (old, old))
        os.utime(logs / "scan-hang.ccccccc1.tmp", (old, old))
        with patch.object(health, "write", return_value=False):
            missed = self.begin(alive_fn=lambda entry: entry["pid"] == 3)
        self.assertEqual((logs / "scan-hang.ccccccc1.tmp").read_text(encoding="utf-8"), dump)
        self.assertFalse((logs / "scan-hang.log").exists())
        health._drop_hang(missed)
        run = self.begin(alive_fn=lambda entry: entry["pid"] == 3)
        record = self.health()
        self.assertEqual(record["last_interrupted"],
                         {"run": "ccccccc1", "started": at, "why": "unexplained", "where": "swall/backends.py:258"})
        self.assertEqual(record["streak"]["interrupted"], 2)
        self.assertEqual(set(record["open"]), {"ccccccc3", run.id})
        self.assertEqual((logs / "scan-hang.log").read_text(encoding="utf-8"), dump)
        self.assertEqual(sorted(p.name for p in logs.iterdir()),
                         sorted(["scan-hang.log", "scan-hang.ccccccc3.tmp", "scan-hang.eeeeeeee.tmp",
                                 f"scan-hang.{run.id}.tmp"]))
        self.assertFalse((self.data / ".health.json.1.ab.tmp").exists())
        self.finish(run, code=0)

    def test_linked_logs_are_ignored_for_creation_recovery_and_sweep(self):
        rid = "aabbccdd"
        self.seed({rid: {"pid": 1, "at": self.clock}})
        logs = self.data / "logs"
        logs.rmdir()
        outside = self.root / "outside"
        outside.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(logs))
        else:
            logs.symlink_to(outside, target_is_directory=True)
        dump = outside / f"scan-hang.{rid}.tmp"
        orphan = outside / "scan-hang.88888888.tmp"
        for path in (dump, orphan):
            path.write_bytes(b"outside")
            os.utime(path, (1, 1))
        run = self.begin(alive_fn=lambda _: False)
        self.assertEqual(set(outside.iterdir()), {dump, orphan})
        own = outside / run.hang_path().name
        own.write_bytes(b"must survive finish")
        self.finish(run, code=0)
        self.assertEqual(set(outside.iterdir()), {dump, orphan, own})
        self.assertEqual(own.read_bytes(), b"must survive finish")

    def test_h17_where_in_dumps(self):
        root = str(health.ROOT)
        frame = '  File "{}", line {} in f\n'.format
        worker_only = ("Thread 0x1 (most recent call first):\n" + frame("/elsewhere/lib.py", 3)
                       + frame(os.path.join(root, "tests", "helpers", "hang_scan.py"), 22))
        self.assertEqual(health._hang_where(worker_only), "tests/helpers/hang_scan.py:22")
        self.assertIsNone(health._hang_where("Thread 0x1 (most recent call first):\n" + frame("/elsewhere/a.py", 1)))
        self.assertIsNone(health._hang_where(""))
        if os.name == "nt":
            upper = "Thread 0x1 (most recent call first):\n" + frame(os.path.join(root.upper(), "swall", "SCAN.py"), 5)
            self.assertEqual(health._hang_where(upper), "swall/SCAN.py:5")
        # faulthandler 把非 ASCII 字符写成 \uNNNN：安装目录带中文时也能定位。
        fake = Path(tempfile.gettempdir()) / "群聊安全墙"
        with patch.object(health, "ROOT", fake):
            escaped = health._fh_escape(os.path.join(str(fake), "swall", "scan.py"))
            self.assertIn("\\u7fa4", escaped)
            text = "Stack (most recent call first):\n" + frame(escaped, 12)
            self.assertEqual(health._hang_where(text), "swall/scan.py:12")
        # main.py 那一帧是命令行的写法（junction、subst）：和 ROOT 对不上也认得出主线程，它的目录也算工具目录。
        # Synthetic path outside ROOT even when the test temp directory is inside it.
        link = os.path.join(os.path.dirname(root), "link-to-install")
        dump = ("Thread 0x2 (most recent call first):\n" + frame(os.path.join(root, "swall", "gitio.py"), 99)
                + frame(os.path.join(os.path.dirname(os.__file__), "threading.py"), 1)
                + "\nThread 0x1 (most recent call first):\n" + frame(os.path.join(root, "swall", "backends.py"), 258)
                + frame(os.path.join(link, "main.py"), 140))
        self.assertEqual(health._hang_where(dump), "swall/backends.py:258")
        self.assertEqual(health._hang_where("Thread 0x1 (most recent call first):\n"
                                            + frame(os.path.join(link, "main.py"), 7)), "main.py:7")
        # 没有 main.py 的线程：从最后一块找起（faulthandler 先列最新的线程，主线程在最后）。
        no_main = ("Thread 0x2 (most recent call first):\n" + frame(os.path.join(root, "swall", "gitio.py"), 99)
                   + "\nThread 0x1 (most recent call first):\n"
                   + frame(os.path.join(root, "tests", "helpers", "hang_scan.py"), 18))
        self.assertEqual(health._hang_where(no_main), "tests/helpers/hang_scan.py:18")

    def test_h17_unknown_liveness_and_earlier_boot(self):
        now = self.clock
        no_clocks = dict(now, awake=None, cont=None)
        self.seed({
            "aaaaaaa1": {"pid": 1, "at": shifted(now, -959, -959, -959)},   # 查不了、还没到 T_HANG：可能还在跑
            "aaaaaaa2": {"pid": 2, "at": shifted(now, -960, -960, -960)},   # 到了：自限早该结束它，当作不在
            "aaaaaaa3": {"pid": 3, "at": dict(no_clocks, wall=now["wall"] - 100)},    # 没有钟时看墙钟
            "aaaaaaa4": {"pid": 4, "at": dict(no_clocks, wall=now["wall"] - 1000)},
            "aaaaaaa5": {"pid": 5, "at": shifted(now, wall=-100, awake=4000, cont=4000)},   # 上一次开机：不问 pid
        })
        asked = []

        def unknown(entry):
            asked.append(entry["pid"])
            return True if entry["pid"] == 5 else None   # pid 5 已被别的进程复用

        run = self.begin(alive_fn=unknown)
        record = self.health()
        self.assertEqual(sorted(asked), [1, 2, 3, 4])
        self.assertEqual(set(record["open"]), {"aaaaaaa1", "aaaaaaa3", run.id})
        self.assertEqual(record["streak"]["interrupted"], 1)
        self.assertEqual((record["last_interrupted"]["run"], record["last_interrupted"]["why"]),
                         ("aaaaaaa2", "unexplained"))
        self.finish(run, code=0)

    def test_h17_unexplained_wins_last_interrupted(self):
        now = self.clock
        self.seed({"aaaaaaa1": {"pid": 1, "at": shifted(now, -100, -100, -100)},    # unexplained
                   "aaaaaaa2": {"pid": 2, "at": shifted(now, -50, -50, -150)}})    # 之后睡了 100 秒：sleep
        run = self.begin(alive_fn=lambda entry: False)
        record = self.health()
        self.assertEqual((record["last_interrupted"]["run"], record["last_interrupted"]["why"]),
                         ("aaaaaaa1", "unexplained"))
        self.assertEqual(record["streak"]["interrupted"], 1)
        self.finish(run, code=0)

    def test_h17_end_that_was_not_written_is_not_a_death(self):
        run = self.begin()
        with patch.object(health, "write", return_value=False):
            self.finish(run, code=0)
        hang = run.hang_path()
        self.assertTrue(hang.read_bytes().startswith(health.ENDED))
        record = self.health()
        self.assertIn(run.id, record["open"])   # 结束没写进去
        self.seed(record["open"], streak={"failed": 0, "interrupted": 1})
        before = self.health()
        old = time.time() - health.ORPHAN_AGE - 100
        os.utime(hang, (old, old))
        with patch.object(health, "write", return_value=False):
            missed = self.begin(alive_fn=lambda entry: False)
        self.assertEqual(self.health(), before)
        self.assertTrue(hang.read_bytes().startswith(health.ENDED))
        health._drop_hang(missed)
        later = self.begin(alive_fn=lambda entry: False)
        record = self.health()
        self.assertEqual(set(record["open"]), {later.id})
        self.assertNotIn("last_interrupted", record)
        self.assertEqual(record["streak"]["interrupted"], 0)   # 和一次结束一样清零
        self.assertFalse(hang.exists())
        self.finish(later, code=0)
        # 正对照：没跑到 finish 的运行（.tmp 是空的）照样算 unexplained。
        dead = self.begin()
        dead.hang_file.close()
        latest = self.begin(alive_fn=lambda entry: False)
        record = self.health()
        self.assertEqual((record["last_interrupted"]["run"], record["last_interrupted"]["why"]),
                         (dead.id, "unexplained"))
        self.assertEqual(record["streak"]["interrupted"], 1)
        self.assertFalse(dead.hang_path().exists())
        self.finish(latest, code=0)

    def test_h26_finish_ignores_sigterm_only_when_begin_installed_it(self):
        for installed in (True, False):
            with self.subTest(installed=installed):
                run = self.begin()
                run.sigterm = installed   # 像 POSIX 上 begin 装了处理那样
                with patch.object(health.signal, "signal") as set_signal:
                    self.finish(run, code=0)
                if installed:
                    set_signal.assert_called_once_with(signal.SIGTERM, signal.SIG_IGN)
                else:
                    set_signal.assert_not_called()
                self.assertEqual(self.health()["last_end"]["result"], "ok")

    def test_h4_begin_and_finish_with_missing_clocks(self):
        # TST-4：now() 的 awake、cont 是 None（ctypes 坏了，m11）时照常记开始和结束；下一次把它当别的开机。
        self.clock = {"wall": self.clock["wall"], "awake": None, "cont": None}
        run = self.begin()
        self.assertEqual(self.health()["last_start"]["at"], self.clock)
        self.finish(run, code=0)
        record = self.health()
        self.assertEqual((record["last_end"]["result"], record["last_end"]["started"]), ("ok", self.clock))
        self.assertEqual(record["open"], {})
        self.seed({"aaaaaaa1": {"pid": 1, "at": dict(self.clock)}})
        self.clock = stamp()
        run = self.begin(alive_fn=lambda entry: False)
        record = self.health()
        self.assertEqual(record["last_interrupted"]["why"], "boot")
        self.assertEqual(record["streak"]["interrupted"], 0)
        self.finish(run, code=0)

    def test_h18_ring_failure_does_not_change_result(self):
        self.ring.side_effect = RuntimeError("门铃坏了")
        record = self.round()
        self.assertEqual(record["last_end"]["result"], "ok")
        self.ring.assert_called_once_with(self.data)

    def test_h19_notes_without_run_and_unwritable_data(self):
        self.assertIsNone(health.current())
        health.note_failure("run", OSError("x"))
        health.note_scan_errors(["x"])
        blocker = self.root / "blocker"
        blocker.write_text("x", encoding="utf-8")
        self.data = blocker   # data 是普通文件：什么都写不进去
        run = self.begin()
        self.assertIsInstance(run, health.Run)
        self.assertIs(health.current(), run)
        self.arm.assert_called_once()   # 自限照设（写到 devnull）
        health.note_failure("run", OSError("y"))
        self.finish(run, code=1)
        self.ring.assert_called_once_with(blocker)
        self.assertIsNone(health.current())
        self.assertEqual(blocker.read_text(encoding="utf-8"), "x")
        self.assertEqual(os.listdir(self.root), ["blocker"])

    def test_h20_unknown_schema_or_unreadable_file_restarts(self):
        self.data.mkdir()
        for body in ('{"schema": 2, "extra": 1, "streak": {"failed": 9, "interrupted": 9}}', "{", "[]",
                     '{"schema": true, "extra": 1}', '{"schema": 1.0, "extra": 1}'):
            with self.subTest(body=body):
                (self.data / "health.json").write_text(body, encoding="utf-8")
                run = self.begin()
                record = self.health()
                self.assertIs(type(record["schema"]), int)
                self.assertEqual(record["schema"], 1)
                self.assertNotIn("extra", record)
                self.assertEqual(record["streak"], {"failed": 0, "interrupted": 0})
                self.assertEqual(set(record["open"]), {run.id})
                self.finish(run, code=0)
                self.assertEqual(self.health()["last_end"]["result"], "ok")

    def test_h20_file_that_cannot_be_opened_is_not_reset(self):
        own = {"pid": os.getpid(), "created": health.created(os.getpid()), "at": dict(self.clock)}
        self.seed({"aaaaaaa1": own}, streak={"failed": 3, "interrupted": 1})
        before = (self.data / "health.json").read_bytes()
        with patch.object(health, "_open_shared", side_effect=PermissionError(13, "被别的程序独占")):
            run = self.begin()
            self.finish(run, code=0)
        self.assertEqual((self.data / "health.json").read_bytes(), before)   # 跳过，不从 {"schema": 1} 重来
        # 正对照：打得开时照常改写。
        run = self.begin()
        self.assertEqual(set(self.health()["open"]), {"aaaaaaa1", run.id})
        self.finish(run, code=0)
        self.assertEqual(self.health()["streak"], {"failed": 0, "interrupted": 0})


class EntryTests(RunCase):
    def test_h21_analysis_timeout_is_capped_at_600(self):
        from main import validate_config
        from swall import i18n
        config = json.loads((health.ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        validate_config(dict(config, analysis_timeout_sec=600))
        message = "config.json 数值无效：analysis_timeout_sec（最大 600；更长的分析放不进 14 分钟的上限）"
        with self.assertRaises(ValueError) as caught:
            validate_config(dict(config, analysis_timeout_sec=601))
        self.assertEqual(str(caught.exception), message)
        self.assertEqual(i18n.diagnostic(message, "zh"), message)
        for lang in ("en", "ja"):
            with self.subTest(lang=lang):
                translated = i18n.diagnostic(message, lang)
                self.assertEqual(translated, i18n.CATALOGS[lang][message])
                self.assertNotEqual(translated, message)
                self.assertIn("analysis_timeout_sec", translated)
                self.assertIn("600", translated)

    def test_h22_self_limit_records_where_the_scan_hung(self):
        script = proc.HELPERS / "hang_scan.py"
        line = next(n for n, text in enumerate(script.read_text(encoding="utf-8").splitlines(), 1)
                    if "# 卡在这里" in text)
        started = time.monotonic()
        code = proc.run_bounded([*proc.PYTHON, script, self.data, 2], 10, self.root / "hang.out")
        self.assertNotEqual(code, 0, self.output("hang.out"))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(len(self.health()["open"]), 1)   # 自限直接退出，finally 没机会跑
        run = self.begin(clock=None)   # 真的时钟，和子进程一样
        record = self.health()
        self.assertEqual(record["last_interrupted"]["why"], "unexplained")
        self.assertEqual(record["last_interrupted"]["where"], f"tests/helpers/hang_scan.py:{line}")
        self.assertEqual(record["streak"]["interrupted"], 1)
        self.assertIn("hang_scan.py", (self.data / "logs" / "scan-hang.log").read_text(encoding="utf-8"))
        self.finish(run, code=0, clock=None)
        self.assertEqual(sorted(p.name for p in (self.data / "logs").iterdir()), ["scan-hang.log"])

    def copy_tool(self):
        """main.py 和 swall/ 的副本（不带 config.json、data/、tests/）。"""
        copy = self.root / "tool"
        shutil.copytree(health.ROOT / "swall", copy / "swall", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(health.ROOT / "main.py", copy / "main.py")
        (copy / "data").mkdir()
        (copy / "data/setup.json").write_text('{"completed_at":"2026-01-01T00:00:00"}', encoding="utf-8")
        return copy

    def scan_copy(self, copy, name, *extra):
        from swall.tray import core
        data = copy / "data"
        with health.hold(data / health.TRAY_LOCK):
            tray = core.Tray(data, 12345)
            code = proc.run_bounded([*proc.PYTHON, copy / "main.py", "scan", *extra], 60, self.root / f"{name}.out",
                                    cwd=self.root, env=dict(os.environ, DOTBRIDGE_RUN=tray.session))
        return code, json.loads((copy / "data" / "health.json").read_text(encoding="utf-8"))

    def test_h23_main_wiring_records_phase_and_scan_errors(self):
        copy = self.copy_tool()
        config = json.loads((health.ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        (copy / "config.json").write_text(json.dumps(config), encoding="utf-8")
        # argparse 的 SystemExit(2) 经过 entry() 的 except BaseException：failed，“退出码 2”。
        code, record = self.scan_copy(copy, "bogus", "--bogus")
        self.assertEqual(code, 2, self.output("bogus.out"))
        self.assertEqual(record["last_end"]["result"], "failed", record)
        self.assertEqual(record["last_end"]["error"]["text"], "退出码 2")
        # scan() 抛 RuntimeError：main() 的处理分支在 run 阶段（不是 config 阶段）记下原文和位置。
        stub = copy / "swall" / "scan.py"
        line = SCAN_STUB.splitlines().index("    {body}") + 1
        stub.write_text(SCAN_STUB.format(body='raise RuntimeError("扫描坏了")'), encoding="utf-8")
        code, record = self.scan_copy(copy, "run")
        self.assertEqual(code, 1, self.output("run.out"))
        self.assertEqual(record["last_end"]["result"], "failed", record)
        self.assertEqual(record["last_end"]["error"], {"type": None, "text": "扫描坏了", "where": f"swall/scan.py:{line}"})
        self.assertEqual(record["streak"]["failed"], 2)
        # scan() 返回仓库错误，并像 swall/scan.py 那样经钩子记在仓库上：repo_errors，带原文；不算整次失败。
        body = ('from swall import health; health.note_repos([{"name": "g"}]); health.repo_begin("g"); '
                'health.repo_error("g", RuntimeError("拉取失败")); health.repos_done(); '
                'from swall.state import FileLock\n    with FileLock(store.data / "scan.lock") as lock:\n'
                '        health.publish_end(lock.while_owned, ["[g] 拉取失败"])\n    return ["[g] 拉取失败"]')
        stub.write_text(SCAN_STUB.format(body=body), encoding="utf-8")
        code, record = self.scan_copy(copy, "repo")
        self.assertEqual(code, 1, self.output("repo.out"))
        self.assertEqual(record["last_end"]["result"], "repo_errors", record)
        self.assertEqual(record["last_end"]["error"], {"type": None, "text": "[g] 拉取失败", "where": None})
        self.assertEqual(record["streak"], {"failed": 0, "interrupted": 0})
        self.assertEqual((record["repos"]["g"]["status"], record["repos"]["g"]["error"]["class"]), ("error", "other"))
        self.assertEqual(record["open"], {})
        self.assertEqual(sorted(p.name for p in (copy / "data" / "logs").iterdir()), [])

    def test_scan_help_does_not_begin_a_run(self):
        import main as tool
        with patch.object(health, "begin") as begin, patch("sys.stdout", new_callable=io.StringIO):
            for option in ("-h", "--help"):
                self.assertEqual(tool.entry(["scan", option], data=self.data), 0)
        begin.assert_not_called()
        self.assertFalse((self.data / health.HEALTH).exists())

    def test_h23_scan_runs_even_if_begin_fails(self):
        import main as tool
        self.data.mkdir()
        (self.data / "setup.json").write_text('{"completed_at":"2026-01-01T00:00:00"}', encoding="utf-8")
        with patch.object(health, "begin", side_effect=RuntimeError("心跳坏了")), \
                patch.object(health, "finish") as finish, patch.object(tool, "main", return_value=0) as body:
            self.assertEqual(tool.entry(["scan", "--manual"], data=self.data), 0)
        body.assert_called_once()
        finish.assert_not_called()
        # 正对照：begin 正常时同一条路径会记开始和结束。
        with patch.object(health, "begin", return_value="run") as begin, \
                patch.object(health, "finish") as finish, patch.object(tool, "main", return_value=0):
            self.assertEqual(tool.entry(["scan", "--manual"], data=self.data), 0)
        begin.assert_called_once_with(self.data)
        finish.assert_called_once_with("run", code=0, exc=None, fallback=True)

    def test_h23_a_scan_that_dot_bridge_starts_runs_even_if_begin_fails(self):
        # Its scheduler (Windows) starts a scan each minute: health that cannot record it must not stop the checks.
        import main as tool
        from swall import running
        self.data.mkdir()
        (self.data / "setup.json").write_text('{"completed_at":"2026-01-01T00:00:00"}', encoding="utf-8")
        env = {"DOTBRIDGE_RUN": "session", "DOTBRIDGE_SCAN_ID": "0123abcd"}
        with patch.object(sys, "platform", "win32"), patch.object(running, "authorized", return_value=True), \
                patch.dict(os.environ, env), patch.object(health, "finish") as finish, \
                patch.object(tool, "main", return_value=0) as body:
            with patch.object(health, "begin", side_effect=RuntimeError("心跳坏了")):
                self.assertEqual(tool.entry(["scan"], data=self.data), 0)
            body.assert_called_once()
            finish.assert_not_called()
            logs = [json.loads(line) for path in (self.data / "logs").glob("*.log")
                    for line in path.read_text("utf-8").splitlines()]
            self.assertEqual([(r["event"], r["run"], r["error"]) for r in logs],
                             [("扫描未能记下开始", "0123abcd", "RuntimeError")])
            # 正对照：begin 正常时同一条路径照常记开始和结束。
            with patch.object(health, "begin", return_value=Mock()) as begin:
                self.assertEqual(tool.entry(["scan"], data=self.data), 0)
            begin.assert_called_once_with(self.data, run_id=None)
            finish.assert_called_once()

    def test_h23_broken_config_and_broken_module(self):
        copy = self.copy_tool()
        (copy / "config.json").write_text("{", encoding="utf-8")
        code, record = self.scan_copy(copy, "config")
        self.assertEqual(code, 1, self.output("config.out"))
        self.assertEqual(record["last_end"]["result"], "config")
        self.assertTrue(record["last_end"]["error"]["text"])
        self.assertEqual(record["open"], {})
        self.assertEqual(record["last_start"]["run"], record["last_end"]["run"])
        # config 有效，但 swall/scan.py 有语法错误：导入它时 crash，位置指向 swall/scan.py。
        config = json.loads((health.ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
        (copy / "config.json").write_text(json.dumps(config), encoding="utf-8")
        (copy / "swall" / "scan.py").write_text("def broken(:\n", encoding="utf-8")
        code, record = self.scan_copy(copy, "crash")
        self.assertNotEqual(code, 0, self.output("crash.out"))
        end = record["last_end"]
        self.assertEqual((end["result"], end["error"]["type"]), ("crash", "SyntaxError"), end)
        self.assertEqual(end["error"]["where"], "swall/scan.py:1")
        self.assertEqual(record["streak"], {"failed": 2, "interrupted": 0})
        self.assertEqual(record["open"], {})

    @unittest.skipIf(os.name == "nt", "SIGTERM 处理只在 POSIX 上装；Windows 结束进程不经过它")
    def test_h26_sigterm_is_recorded_as_terminated(self):
        ready = self.root / "term.ready"
        child = proc.spawn([*proc.PYTHON, proc.HELPERS / "hang_scan.py", self.data, 60, "--term", ready],
                           self.root / "term.out")
        self.addCleanup(proc.kill_tree, child)
        self.wait_for(ready, child)   # 子进程已经进了 try：SIGTERM 不会落在 begin 里
        self.assertTrue(self.health()["open"])
        child.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait_bounded(child, 30), 143, self.output("term.out"))
        record = self.health()
        self.assertEqual(record["last_end"]["result"], "terminated")
        self.assertEqual(record["open"], {})


if __name__ == "__main__":
    unittest.main()
