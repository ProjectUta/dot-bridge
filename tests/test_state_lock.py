"""state._mutex 的等待上限：拿不到锁时在上限内抛 TimeoutError（OSError），两个平台一样，不无限期卡住。

起因：Mac 上 flock 原来不带 LOCK_NB，按打开的文件算锁、没有超时；Windows 的 LK_LOCK 约 10 秒后报错。"""
import errno
import multiprocessing
import os
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from swall import state

SPAWN = multiprocessing.get_context("spawn")
LONG = 60   # seconds for a new process: five were not enough to start one on a busy computer


@contextmanager
def worker(target, *args, **kwargs):
    child = SPAWN.Process(target=target, args=args, kwargs=kwargs)
    child.start()
    try:
        yield
        child.join(timeout=LONG)
        if child.is_alive():
            raise AssertionError(f"{target.__name__} 超过 {LONG} 秒仍未结束")
        if child.exitcode != 0:
            raise AssertionError(f"{target.__name__} 子进程退出码 {child.exitcode}")
    finally:
        if child.is_alive():
            child.kill()
        child.join()
        child.close()


def run_bounded(target, *args, **kwargs):
    with worker(target, *args, **kwargs):
        pass


def assert_times_out(path, **kwargs):
    check = unittest.TestCase()
    with check.assertRaises(TimeoutError) as caught:
        with state._mutex(path, **kwargs):
            raise AssertionError("不该拿到锁")
    check.assertNotIn(str(path.parent), str(caught.exception))


def check_nested_timeout(path, use_default):
    with state._mutex(path):
        if use_default:
            with patch.object(state, "MUTEX_WAIT", 0.3):
                assert_times_out(path)
        else:
            assert_times_out(path, wait=0.3)
    acquire(path)


def acquire(path):
    with state._mutex(path, wait=2):
        pass


def acquire_after_contention(path, waiting):
    sleep = state.time.sleep

    def signal_retry(seconds):
        # _mutex sleeps only after an actual nonblocking acquisition failed.
        waiting.set()
        sleep(seconds)

    with patch.object(state.time, "sleep", side_effect=signal_retry):
        acquire(path)


def hold_guard(path, ready, release):
    with state._mutex(path):
        ready.set()
        release.wait()


def finish_delivery(path, ready, retried):
    with ExitStack() as operation:
        lock = operation.enter_context(state.FileLock(path, stale_after=None))
        with state._mutex(lock.guard), patch.object(state, "MUTEX_WAIT", 0.01):
            operation.close()
    ready.set()
    retried.wait()  # 重试期间保持原持有者 PID 存活


class MutexLimitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / ".state.guard"

    def test_nested_in_one_process_times_out_instead_of_hanging(self):
        run_bounded(check_nested_timeout, self.path, False)

    def test_the_default_wait_is_bounded(self):
        self.assertEqual(state.MUTEX_WAIT, 10.0)
        run_bounded(check_nested_timeout, self.path, True)

    def test_retry_cannot_acquire_at_or_after_deadline(self):
        clock = 0.0

        def sleep(seconds):
            nonlocal clock
            self.assertAlmostEqual(seconds, 0.01)
            clock += seconds

        if os.name == "nt":
            operation, busy = "msvcrt.locking", errno.EACCES
        else:
            operation, busy = "fcntl.flock", errno.EAGAIN
        with (patch(operation, side_effect=[OSError(busy, "busy"), None, None]) as take,
              patch.object(state.time, "monotonic", side_effect=lambda: clock),
              patch.object(state.time, "sleep", side_effect=sleep) as sleeper):
            assert_times_out(self.path, wait=0.01)
        sleeper.assert_called_once()
        take.assert_called_once()

    def test_release_timeout_allows_retry_from_another_live_process(self):
        path = self.path.with_name("delivery-test.lock")
        ready, retried = SPAWN.Event(), SPAWN.Event()
        with worker(finish_delivery, path, ready, retried):
            self.assertTrue(ready.wait(timeout=LONG))
            with state.FileLock(path, stale_after=None) as lock:
                lock.refresh()
            retried.set()
        self.assertFalse(path.exists())

    def test_deferred_release_preserves_replacement_token(self):
        path = self.path.with_name("delivery-test.lock")
        with ExitStack() as original:
            original.enter_context(state.FileLock(path))
            with state.FileLock(path, stale_after=0) as replacement:
                with patch.object(state, "_mutex", side_effect=TimeoutError):
                    original.close()
                self.assertTrue(state.FileLock(path, stale_after=None).active())
                replacement.refresh()

    def test_nonempty_release_marker_does_not_block_reacquisition(self):
        lock = state.FileLock(self.path.with_name("delivery-test.lock"), stale_after=None)
        with ExitStack() as owner:
            owner.enter_context(lock)
            with patch.object(state, "_mutex", side_effect=TimeoutError):
                owner.close()
        marker = lock.releases / lock.token
        (marker / "unexpected").write_bytes(b"extra")
        (lock.releases / ("a" * 32)).write_bytes(b"not a directory")
        for contender in (lock, state.FileLock(lock.path, stale_after=None)):
            with contender as replacement:
                self.assertTrue(replacement.active())
                replacement.refresh()

    def test_release_symlinks_cannot_release_a_live_lock_or_remove_outside_entries(self):
        outside = self.path.parent / "outside"
        outside.mkdir()
        with state.FileLock(self.path.with_name("ui.lock"), stale_after=None) as lock:
            lock.releases.mkdir(parents=True)
            link = lock.releases / lock.token
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"Cannot create directory symlinks: {error}")
            self.assertTrue(lock.observed_active())
            self.assertTrue(lock.active())
            link.unlink()
            lock.releases.rmdir()
            (outside / lock.token).mkdir()
            lock.releases.symlink_to(outside, target_is_directory=True)
            self.assertTrue(lock.active())
            self.assertTrue((outside / lock.token).is_dir())

    def test_read_only_observer_sees_release_without_consuming_it(self):
        lock = state.FileLock(self.path.with_name("ui.lock"), stale_after=None)
        with ExitStack() as owner:
            owner.enter_context(lock)
            with patch.object(state, "_mutex", side_effect=TimeoutError):
                owner.close()
                self.assertFalse(lock.observed_active())
        self.assertTrue(lock.path.exists())
        self.assertFalse(lock.active())
        self.assertFalse(lock.path.exists())

    def test_scan_reports_guard_timeout_and_can_retry(self):
        from swall import scan
        store = state.Store(self.path.parent)
        config = dict(repos=[], max_analyses_per_scan=0)
        with patch.object(state, "_mutex", side_effect=TimeoutError("guard busy")):
            self.assertEqual(scan.scan(config, store), ["guard busy"])
        with patch.object(scan, "migrate", side_effect=TimeoutError("state busy")):
            self.assertEqual(scan.scan(config, store), ["state busy"])
        self.assertFalse((store.data / "scan.lock").exists())

    def test_another_process_holding_it_times_out_then_releases_on_exit(self):
        ready, release = SPAWN.Event(), SPAWN.Event()
        with worker(hold_guard, self.path, ready, release):
            self.assertTrue(ready.wait(timeout=LONG))
            run_bounded(assert_times_out, self.path, wait=0.3)
            release.set()
        run_bounded(acquire, self.path)

    def test_a_short_wait_still_gets_a_lock_released_meanwhile(self):
        waiting = SPAWN.Event()
        with ExitStack() as owner:
            owner.enter_context(state._mutex(self.path))
            with worker(acquire_after_contention, self.path, waiting):
                self.assertTrue(waiting.wait(timeout=LONG))
                owner.close()


if __name__ == "__main__":
    unittest.main()
