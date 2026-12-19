"""One worker per Windows resident. Only the worker touches its scan job."""
import secrets
from threading import Event, Thread
import time

from .. import desktop, health
from ..state import FileLock

NORMAL, FOCUS, QUIT_GRACE = 60, 10, 5


class Scheduler:
    def __init__(self, data, session, launch=None):
        if launch is None:
            from .scan_job import ScanJob as launch
        self.data, self.session, self.launch = data, session, launch
        self.child = self.last = self.beat = None
        self.stop, self.wake = Event(), Event()
        self.thread = Thread(target=self.run, daemon=True, name="Dot Bridge scans")

    def finish(self, reason=None):
        self.child.close()
        self.child = None
        if reason:
            health.ended_by_parent(self.data, self.run_id, self.started, reason)

    def tick(self, now, force=False):
        if self.child:
            if self.child.done():
                self.finish()
            elif now - self.last >= health.T_HANG:
                self.finish("hang")
                self.beat = now
                return
        settings = health.read(self.data / "settings.json")
        interval = FOCUS if isinstance(settings, dict) and settings.get("reminder_mode") == "focus" else NORMAL
        if self.beat is not None and not force and now - self.beat < interval:
            return
        if not desktop.setup_complete(self.data):
            return
        self.beat = now
        if self.child or FileLock(self.data / "scan.lock", None).observed_active() or self.stop.is_set():
            return
        self.run_id = secrets.token_hex(4)
        self.started = health.now()
        self.last = now
        try:
            self.child = self.launch(self.data.parent, self.session, self.run_id)
        except (OSError, ValueError, RuntimeError):
            health.ended_by_parent(self.data, self.run_id, self.started, "launch")

    def run(self):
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

    def request_stop(self, system=False):
        if system or not self.stop.is_set():
            self.deadline = time.monotonic() + (0 if system else QUIT_GRACE)
        self.stop.set()
        self.wake.set()

    def close(self):
        self.request_stop()
        self.thread.join()
