"""Serialize native card presentation without blocking a bridge or window thread."""
import json
from queue import SimpleQueue
from threading import Event, Thread
import time


class Card:
    def __init__(self, window, name, store, show, cloak=None, paint=None):
        self.window = window
        self.name = name
        self.store = store
        self.show = show
        self.cloak = cloak
        self.paint = paint
        self.motion = None  # Windows (HWND) and macOS (NSWindow) attach their animator before first show.
        self.park = None
        self.paint_error = None
        self.paint_failed = False
        self.staged = False
        self.closing = False
        self.reveal_ms = None
        self.refreshable = Event()
        self.ready = self.visible = self.opened = self.failed = False
        self.target = None
        self.revision = 0
        self.started_ms = 0
        self.queue = SimpleQueue()
        Thread(target=self._run, name="Dot Bridge " + name, daemon=True).start()

    def _run(self):
        while task := self.queue.get():
            method, args = task
            try:
                method(*args)
            except Exception as error:
                self._log("error", error=type(error).__name__)

    def _log(self, action, **fields):
        try:
            self.store.log_event("窗口动效", card=self.name, action=action, **fields)  # i18n: log
        except OSError:
            pass

    def close(self):
        self.queue.put(None)

    def loaded(self):
        # evaluate_js resolves promises on the WebView message thread. Only
        # enqueue there: invoking another WebView operation there can deadlock.
        self.window.evaluate_js("window.DotBridgeV2.ready", lambda _: self.queue.put((self._ready, (False,))))

    def navigation_failed(self):
        self.queue.put((self._ready, (True,)))

    def _ready(self, failed):
        self.failed = failed
        if not failed:
            # A reload of a visible card can take the refresh-only path.
            # There would be no opening animation to resume a paused stage.
            if not self.motion and not self.visible:
                self.window.run_js("window.DotBridgeData.stageCard()")
            if self.park:
                self.paint(lambda _: self.queue.put((self._parked, ())))
                return
        self._parked()

    def _parked(self):
        if self.park:
            self.park()
            self.park = None
        self.ready = True
        self._present()

    def request(self, opened, target=None, started_ms=None, *, instant_hide_then=None):
        self.refreshable.clear()
        started_ms = started_ms or time.time_ns() // 1_000_000
        self.queue.put((self._request, (opened, target, started_ms, instant_hide_then)))

    def _request(self, opened, target, started_ms, instant_hide_then=None):
        self.revision += 1
        self.opened, self.target, self.started_ms = opened, target, started_ms
        if not opened and instant_hide_then is not None:
            # Hide at the release point. Finish parking before even an immediate reopen can measure the window.
            self.window.hide()
            self.visible = self.closing = False
            if self.motion and (self.staged or self.motion.origin is not None):
                self.motion.cancel()
            self.staged = False
            instant_hide_then()
        elif self.ready:
            self._present()

    def reappear(self, started_ms=None):
        """Open a card again that is open in another macOS space: put it away at once, unseen, and show it as if it
        had been closed. Only raising it leaves a full-screen space in front if the card is pinned (see conceal)."""
        self.refreshable.clear()
        self.queue.put((self._reappear, (started_ms or time.time_ns() // 1_000_000,)))

    def _reappear(self, started_ms):
        if self.ready and self.visible and not (self.failed or self.paint_failed or self.closing
                                                or self.motion and self.motion.origin is not None):
            self.window.hide()
            self.visible = False
        self._request(True, None, started_ms)

    def _async(self, js, next_step):
        revision = self.revision
        self.window.evaluate_js(js, lambda value: self.queue.put((next_step, (revision, value))))

    def _present(self):
        if self.paint_failed:
            self.window.hide()
            self.paint_error(False)
            self.visible = self.paint_failed = False
        if self.failed:
            if self.motion and (self.staged or self.motion.origin is not None):
                self.motion.cancel()
                self.staged = False
            if self.opened:
                if self.cloak:
                    self.cloak(False)
                self.show()
            else:
                self.window.hide()
            self.visible = self.opened
        elif self.opened and self.target:
            self._async("window.DotBridgeV2.prepare(" + json.dumps(self.target) + ")", self._prepared)
        elif self.opened:
            self._prepared(self.revision, True)
        elif self.staged:
            self.window.hide()
            if self.motion:
                self.motion.settle()
            self.staged = False
        elif self.visible:
            self.closing = True
            self._animate(False)

    def _prepared(self, revision, result):
        if revision != self.revision:
            return
        if result is not True:
            if self.staged:
                self.window.hide()
                self.staged = False
            if self.motion and self.visible:
                self.motion.settle()
                self.closing = False
                self.refreshable.set()
            return
        if self.target:
            self.window.set_title("Dot Bridge · " + (self.target.get("label") or self.target["group"]))
        if self.visible and not self.closing and not (self.motion and self.motion.origin is not None):
            self.show()
            self.refreshable.set()
            self.window.run_js("window.DotBridgeV2.refresh(true)")
            return
        if not self.visible and self.motion:
            try:
                self.motion.conceal()
            except OSError as error:
                self.motion.cancel()
                self._log("motion_error", winerror=getattr(error, "winerror", None))
        if not self.visible and self.cloak and (self.cloak(True) or self.motion):
            # A hidden WebView can defer rasterization. Let it produce a frame
            # with the HWND visible to WebView2 but still excluded from DWM.
            self.staged = True
            self.show()
            self.paint(lambda ok: self.queue.put((self._painted, (revision, ok))))
            return
        self._reveal()

    def _painted(self, revision, ok):
        if revision != self.revision:
            return
        if not ok:
            # Older runtimes can reject the capture command. Wait for a paint
            # opportunity before releasing their already populated document.
            self._async("""new Promise(resolve => {
                const timeout = setTimeout(() => resolve(false), 500);
                requestAnimationFrame(() => requestAnimationFrame(() => {
                    clearTimeout(timeout);
                    resolve(true);
                }));
            })""", self._after_raf)
            return
        self.cloak(False)
        self.staged = False
        self._reveal()

    def _after_raf(self, revision, painted):
        if revision != self.revision:
            return
        if painted is True:
            self._painted(revision, True)
        elif self.paint_error:
            self.paint_error(True)
            if self.motion:
                self.motion.settle()
            self.paint_failed = self.visible = True
            self.staged = False
            self.cloak(False)
            self.show()
            self._log("paint_timeout")

    def _reveal(self):
        self.show()
        self.visible = True
        self.closing = False
        self.reveal_ms = time.time_ns() // 1_000_000 - self.started_ms
        self._animate(True)

    def _animate(self, opened):
        if self.motion:
            self._native_frame(self.revision, self.motion.frames(opened))
        else:
            self._async("window.DotBridgeData.animateCard(" + json.dumps(opened) + ")", self._finished)

    def _native_frame(self, revision, frames):
        if revision != self.revision:
            return
        try:
            next(frames)
        except StopIteration as done:
            self._finished(revision, done.value)
        except OSError as error:
            self._log("motion_error", winerror=getattr(error, "winerror", None))
            if not self.opened:
                self.window.hide()
                self.visible = False
            self.motion.cancel()
            if self.opened:
                self.refreshable.set()
                self.window.run_js("window.DotBridgeV2.refresh(true)")
        else:
            # Run on the card worker. Process toggles between DWM presents,
            # reversing from the last submitted geometry and alpha.
            self.queue.put((self._native_frame, (revision, frames)))

    def _finished(self, revision, timing):
        if revision != self.revision:
            return
        if not self.opened:
            self.window.hide()
            self.visible = False
        if self.motion:
            self.motion.settle()
        if self.opened:
            self.refreshable.set()
            self.window.run_js("window.DotBridgeV2.refresh(true)")
        if isinstance(timing, dict):
            first = timing.get("first")
            latency = round(first - self.started_ms, 1) if isinstance(first, (int, float)) else None
            frame_time = {"first_frame_ms": latency} if self.motion else {"first_raf_ms": latency}
            self._log("show" if self.opened else "hide",
                      reveal_ms=self.reveal_ms if self.opened else None,
                      **frame_time,
                      frames=timing.get("frames"), mean_gap_ms=timing.get("mean"), worst_gap_ms=timing.get("worst"))
