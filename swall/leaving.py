"""The end of a window process whose windows have been closed.

Closing puts the windows away at once, whatever is running. If something is still being done (a write, a download,
a device operation, the setup wizard's final check), the process stays, hidden and with its lock file as it was,
until that is done, and then ends. Asking for the windows before that (the tray, the shortcut, the Start menu or
desktop entry, main.py open or setup, a scan with something to show) brings them back as they were and calls the
end off. Nothing is interrupted or undone either way."""
from contextlib import contextmanager
from threading import RLock, Thread
import time

STEP = 0.1
SETTLED = 0.5     # seconds without work before a hidden process ends: an answer can lead its page to a next request
UNANSWERED = 10   # seconds a request for the windows can wait until it counts as one that nobody will answer


class Leaving:
    def __init__(self):
        # Also guards which windows are open (ClientApi): closing them and bringing them back each change both in
        # one step. Whoever holds it must not wait for a window's thread, which takes it when a window is closed.
        self.lock = RLock()
        self._work = {}
        self._closed = 0
        self.hidden = False   # closed, with something to finish
        self.over = False     # ending: no way back, and nothing new may start
        self.bind(last=lambda force: True, hide=lambda: None, end=lambda: None, log=lambda action, **fields: None)

    def bind(self, *, last, hide, end, log):
        """What belongs to this process's windows. last(force) marks the lock file as closing and returns True, or
        returns False because somebody has asked for the windows or it cannot tell at once (never with force).
        hide() puts the windows away without waiting for their thread, end() closes them for good."""
        self._last, self._hide, self._end, self._log = last, hide, end, log

    def begin(self, name):
        """The process does not end before finish() is called with the result. None: it is ending, do not start."""
        with self.lock:
            if self.over:
                return None
            key = object()
            self._work[key] = name
            return key

    def finish(self, key, **outcome):
        if self.hidden or self.over:   # nobody sees the page's answer
            self._log("finished", work=self._work[key], **outcome)
        with self.lock:
            del self._work[key]

    @contextmanager
    def work(self, name):
        """The body runs to its end before the process ends. Gives False if it must not start any more."""
        key = self.begin(name)
        try:
            yield key is not None
        finally:
            if key is not None:
                self.finish(key)

    def close(self):
        """The windows have been closed. True: nothing is left to do, they can go and the process ends. False:
        they are hidden until it is done."""
        with self.lock:
            if self.over or self.hidden:
                return self.over
            if not self._work and self._last(False):
                self.over = True
                return True
            self.hidden = True
            self._closed += 1
            try:
                self._hide()
            finally:
                Thread(target=self._finish, args=(self._closed, list(self._work.values())),
                       name="dotbridge-leaving", daemon=True).start()
            return False

    def reopen(self):
        """The windows are wanted. True if they were hidden until the work is done: the process stays after all."""
        with self.lock:
            back = self.hidden and not self.over
            if back:
                self.hidden = False
            return back

    def drain(self):
        """The windows are gone, however that came about. Nothing new starts; returns once nothing is running."""
        with self.lock:
            if not self.over:
                self.over = True
                self._last(True)
        while self._work:
            time.sleep(STEP)

    def _finish(self, closed, work):
        self._log("finishing", work=work)
        quiet = None
        while True:
            time.sleep(STEP)
            with self.lock:
                if self.over:
                    return
                if not self.hidden or closed != self._closed:
                    break    # opened again
                if self._work:
                    quiet = None
                    continue
                now = time.monotonic()
                quiet = now if quiet is None else quiet
                if now - quiet < SETTLED or not self._last(now - quiet > UNANSWERED):
                    continue
                self.over = True
            self._end()
            return
        self._log("reopened")
