"""One worker per Windows resident. Only the worker touches its scan job."""
import secrets
from threading import Event, Lock, Thread
import time

from .. import desktop, health, locations, verdict
from ..state import FileLock, _mutex, read_json

NORMAL, FOCUS, QUIT_GRACE = 60, 10, 5
EPOCH = 11644473600   # seconds from 1601 (Windows FILETIME, health.created) to 1970
SLACK = 3             # seconds: coarse file times, and the clocks of the two readings


def lock_held(data):
    """Whether scan.lock holds the next scan back, as the scan itself sees it: a lock not refreshed for 10 minutes is
    over. A lock whose pid now names a process that started after the lock was last written is over as well: the scan
    that wrote it has gone (ended with its job, or with the computer) and Windows has given its pid to another process.
    That lock is taken away, so that the scan started next takes scan.lock, too."""
    path = data / "scan.lock"
    lock = FileLock(path)
    if not lock.observed_active():
        return False
    try:
        held, written = read_json(path), path.stat().st_mtime
        born = health.created(int(held["pid"]))
        if born is None or born / 10 ** 7 - EPOCH <= written + SLACK:
            return True
        with _mutex(lock.guard):
            if read_json(path) != held or path.stat().st_mtime != written:
                return True   # taken or refreshed meanwhile: whoever holds it now is looked at on the next tick
            path.unlink()
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return True
    return False


def focus_wanted(data):
    """Whether any group is in focus mode (backends.focus_wanted), read as the windows read settings.json and config.json:
    then a scan every FOCUS seconds. Windows (this scheduler) and macOS (core.Tray.focus_scan) alike."""
    from ..backends import focus_wanted as wanted
    return wanted(health.read(locations.settings_file(data)),
                  health.read(locations.config_path(locations.root_of_data(data))))


def _overtaken(data, run):
    """Whether this scan scanned nothing because another one took scan.lock just before it (or took it over), and that
    one still holds it: what was asked for is scanned after it. A free lock says that one has run since the request,
    or that something else was busy: then not again, lest scans start one after another."""
    report = health.read(data / health.HEALTH)
    last = report.get("last_end") if isinstance(report, dict) else None
    return (isinstance(last, dict) and last.get("run") == run and last.get("result") in verdict.SKIPPED
            and FileLock(data / "scan.lock").observed_active())


class Scheduler:
    def __init__(self, data, session, launch=None):
        if launch is None:
            from .scan_job import ScanJob as launch
        self.data, self.session, self.launch = data, session, launch
        self.child = self.last = self.beat = None
        self.stop, self.wake = Event(), Event()
        # A scan that somebody has asked for (ask): since when (wall time) while it has not started, and the run that
        # answers it while that runs. What the windows show (desktop.scan_asked) follows these two.
        self.asked = self.answer = self.since = None
        self.noted = None   # when (wall time) the windows were last shown it: it is written again every NOTE_BEAT
        self.guard = Lock()
        self.thread = Thread(target=self.run, daemon=True, name="Dot Bridge scans")

    def ask(self):
        """A scan is asked for. It starts at the next tick, or as soon as the scan under way has ended and scan.lock is
        free: the request waits until then, however often it is asked for. Any thread."""
        with self.guard:
            if self.asked is None:
                self.asked = health.now()["wall"]
                self.since = self.since or self.asked
                self._show()
        self.wake.set()

    def _show(self):
        """Under self.guard."""
        if self.asked is None and self.answer is None:
            self.since = self.noted = None
            desktop.scan_answered(self.data, self.session)
        else:
            self.noted = health.now()["wall"]
            desktop.note_scan(self.data, self.session, self.since, run=self.answer, again=self.asked is not None)

    def _keep_shown(self):
        """What the windows are shown holds only while it is written again (desktop.NOTE_HOLD): each tick does that
        every NOTE_BEAT while a scan asked for waits or runs, however long. A scheduler that no longer ticks leaves
        the windows to the last result and the verdict."""
        if self.noted is None:
            return
        with self.guard:
            if self.noted is not None and not 0 <= health.now()["wall"] - self.noted < desktop.NOTE_BEAT:
                self._show()

    def _answered(self, run):
        with self.guard:
            if self.answer is not None and self.answer == run:
                self.answer = None
                if self.asked is None and _overtaken(self.data, run):
                    # Another scan (one run by hand) took scan.lock first: what was asked for waits for it and is
                    # scanned after it, as a click during a scan is.
                    self.asked = health.now()["wall"]
                self._show()

    def finish(self, reason=None):
        self.child.close()
        self.child = None
        try:
            if reason:
                health.ended_by_parent(self.data, self.run_id, self.started, reason)
        finally:
            self._answered(self.run_id)

    def tick(self, now, force=False):
        self._keep_shown()
        if self.child:
            if self.child.done():
                self.finish()
            elif now - self.last >= health.T_HANG:
                self.finish("hang")
                self.beat = now
                return
        interval = FOCUS if focus_wanted(self.data) else NORMAL
        asked = self.asked is not None
        if self.beat is not None and not force and not asked and now - self.beat < interval:
            return
        if not desktop.setup_complete(self.data):
            if asked:
                with self.guard:
                    self.asked = None
                    self._show()
            return
        self.beat = now
        if self.child or lock_held(self.data) or self.stop.is_set():
            return   # what was asked for waits for the next tick
        self.run_id = secrets.token_hex(4)
        self.started = health.now()
        self.last = now
        if asked:
            with self.guard:
                self.asked, self.answer = None, self.run_id
                self._show()
        try:
            self.child = self.launch(locations.root_of_data(self.data), self.session, self.run_id)
        except (OSError, ValueError, RuntimeError):
            try:
                health.ended_by_parent(self.data, self.run_id, self.started, "launch")
            finally:
                self._answered(self.run_id)   # nothing runs: the windows show the last result again

    def run(self):
        if not self.stop.is_set():
            self.ask()   # the first scan, as Dot Bridge starts, is the one opening it asks for: it says "scanning"
        try:
            while not self.stop.is_set():
                force = self.wake.is_set()
                self.wake.clear()
                try:
                    self.tick(time.monotonic(), force)
                except (OSError, ValueError, RuntimeError):
                    pass  # Retry on the next tick. Staleness is visible in the verdict.
                self.wake.wait(1)
        finally:
            if self.child:
                remaining = max(0, self.deadline - time.monotonic()) if self.stop.is_set() else 0
                self.finish(None if self.child.done(remaining) else "quit")
            with self.guard:
                self.asked = self.answer = None
                self._show()

    def request_stop(self, system=False):
        if system or not self.stop.is_set():
            self.deadline = time.monotonic() + (0 if system else QUIT_GRACE)
        self.stop.set()
        self.wake.set()

    def close(self):
        self.request_stop()
        self.thread.join()
