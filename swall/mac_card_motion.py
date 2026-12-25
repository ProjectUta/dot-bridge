"""Animate Dot Bridge's Cocoa NSWindows on macOS: the whole window moves and fades, so the
behind-window vibrancy and the native shadow travel with the content.

Same contract as win_card_motion.WindowMotion (conceal / frames / cancel / settle). Card
drives it from its worker thread. Every AppKit call is posted to the main thread with
PyObjCTools.AppHelper.callAfter, the queue pywebview's Cocoa backend uses for show, hide
and move, so steps stay in order with them. The worker waits for each step with a timeout;
a step that times out is invalidated so it cannot apply a stale pose later.
"""
import threading
import time

from .win_card_motion import _ease

STEP_TIMEOUT = 0.5          # seconds the worker waits for one main-thread step
FRAME = 1 / 60
CHAT_RISE = 24              # points the chat card rises while it fades in
NEIGHBOUR_TRAVEL = 48       # drawer travel when another display sits to the right
FLOAT_TRAVEL = 24           # a floating drawer fades in place with this short slide
NSWindowAnimationBehaviorNone = 2
NORMAL_LEVEL = 0
PINNED_LEVEL = 25           # NSStatusWindowLevel, the level of pywebview's on_top windows
SPACE_SWITCH = 0.5          # seconds before a raised window may go back to its own level


class MacWindowMotion:
    def __init__(self, window, name, call_after=None, clock=time.perf_counter, sleep=time.sleep, call_later=None):
        self.window = window            # pywebview Window; .native is the NSWindow once created
        self.name = name
        self._call_after = call_after
        self._call_later = call_later
        self._level = None              # level to restore after an open that started at the normal level
        self._rise = None               # level a deferred rise (after the space switch) will set
        self._shown_at = None
        self._clock = clock
        self._sleep = sleep
        self._token = 0
        self.docked = None              # the drawer: callable, its side ("left" or "right"), False while it floats
        self.origin = None              # resting origin while a transition is in flight
        self.travel = (0., 0.)
        self.progress = 1.

    # -- main-thread plumbing -------------------------------------------------
    def _dispatch(self, step, *, recovery=False):
        """Run step(native) on the main thread. An animation step that times out is invalidated, so a
        stalled queue cannot apply a stale pose later. A recovery step (resting pose, opacity, level) is
        never invalidated: if it times out it still runs once the queue moves, in order before any
        later show or hide, and the worker carries on instead of failing."""
        if self._call_after is None:
            from PyObjCTools import AppHelper
            self._call_after = AppHelper.callAfter
        token = self._token
        done, box = threading.Event(), {}

        def run():
            try:
                if recovery or token == self._token:
                    box["value"] = step(self.window.native)
            except Exception as error:  # noqa: BLE001 - reported to the worker below
                box["error"] = error
            finally:
                done.set()

        self._call_after(run)
        if not done.wait(STEP_TIMEOUT):
            if recovery:
                return None
            self._token += 1            # a late run must not move the window any more
            raise OSError("macOS window step timed out")
        if "error" in box:
            raise OSError(f"macOS window step failed: {type(box['error']).__name__}")
        return box.get("value")

    # -- geometry ---------------------------------------------------------------
    def _measure(self, native):
        import AppKit
        native.setAnimationBehavior_(NSWindowAnimationBehaviorNone)
        frame = native.frame()
        x, y = frame.origin.x, frame.origin.y
        side = self.docked() if self.docked is not None else "right"
        if self.name == "drawer" and not side:
            travel = (float(FLOAT_TRAVEL), 0.)
        elif self.name == "drawer":
            screen = native.screen() or AppKit.NSScreen.mainScreen()
            bounds = screen.frame()
            left = side == "left"
            edge = bounds.origin.x if left else bounds.origin.x + bounds.size.width
            # slide fully past this display's edge on the docked side
            dx = edge - (x + frame.size.width) if left else edge - x
            for other in AppKit.NSScreen.screens() or ():
                f = other.frame()
                beside = f.origin.x + f.size.width <= edge + 1 if left else f.origin.x >= edge - 1
                overlap = f.origin.y < y + frame.size.height and y < f.origin.y + f.size.height
                if beside and overlap:
                    # do not sweep across the next display
                    dx = max(dx, -NEIGHBOUR_TRAVEL) if left else min(dx, NEIGHBOUR_TRAVEL)
            travel = (dx, 0.)
        else:
            travel = (0., -CHAT_RISE)   # AppKit y grows upwards: enter from below
        return (x, y), travel

    # -- resting frame in pywebview's coordinates ------------------------------
    # x and y from the primary display's top-left corner, y downwards, as pywebview's move() takes them.
    def bounds(self):
        """The window's frame as [x, y, width, height]; None if the main thread did not answer."""
        def read(native):
            import AppKit
            height = AppKit.NSScreen.screens()[0].frame().size.height
            f = native.frame()
            return [round(f.origin.x), round(height - f.origin.y - f.size.height),
                    round(f.size.width), round(f.size.height)]
        return self._dispatch(read, recovery=True)

    def place(self, rect):
        x, y, width, height = rect

        def apply(native):
            import AppKit
            top = AppKit.NSScreen.screens()[0].frame().size.height
            native.setFrame_display_(((x, top - y - height), (width, height)), True)
        self._dispatch(apply, recovery=True)

    def deminiaturize(self):
        """Bring the window back from the Dock if it was minimized (a recovery step, before Card shows it)."""
        def apply(native):
            if native.isMiniaturized():
                native.deminiaturize_(None)
        self._dispatch(apply, recovery=True)

    def miniaturize(self):
        """Minimize the window into the Dock (the minimize button of the sidebar or the chat card; a
        recovery step)."""
        def apply(native):
            if not native.isMiniaturized():
                native.miniaturize_(None)
        self._dispatch(apply, recovery=True)

    def order_front(self):
        """Show the window in front at its level without activating Dot Bridge: the pointer has brought a tucked-
        away sidebar out, and the application in use keeps the keyboard until the sidebar is clicked (a recovery
        step, as Card's show step)."""
        self._dispatch(lambda native: native.orderFrontRegardless(), recovery=True)

    def miniaturized(self):
        """Whether the window is in the Dock; None if the main thread did not answer."""
        return self._dispatch(lambda native: bool(native.isMiniaturized()), recovery=True)

    def visible(self):
        """Whether the window is on screen; None if the main thread did not answer."""
        return self._dispatch(lambda native: bool(native.isVisible()), recovery=True)

    def on_active_space(self):
        """Whether the window is in the space that is in front; None if the main thread did not answer."""
        return self._dispatch(lambda native: bool(native.isOnActiveSpace()), recovery=True)

    @staticmethod
    def _reduce_motion():
        try:
            import AppKit
            return bool(AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
        except Exception:  # noqa: BLE001 - treat as normal motion
            return False

    def _pose(self, progress, travel):
        (x, y), (dx, dy) = self.origin, travel

        def apply(native):
            native.setFrameOrigin_((x + dx * (1 - progress), y + dy * (1 - progress)))
            native.setAlphaValue_(progress)
        return apply

    # -- WindowMotion contract ------------------------------------------------
    def conceal(self):
        """Hide the (not yet ordered-in) window's content before Card shows it.

        A window above the normal level (the pinned drawer) does not make macOS leave another app's
        full-screen space: it would open on the desktop space while the user stays in full screen and
        sees nothing. It is therefore shown at the normal level, so macOS switches to the desktop, and
        goes back to its own level when the open settles (no sooner than SPACE_SWITCH)."""
        def apply(native):
            native.setAnimationBehavior_(NSWindowAnimationBehaviorNone)
            native.setAlphaValue_(0.)
            level = native.level()
            if level > NORMAL_LEVEL:
                native.setLevel_(NORMAL_LEVEL)
                return level
            return None
        level = self._dispatch(apply)
        if level is not None and self._level is None:
            self._level = level
        self._shown_at = self._clock()
        self.progress = 0.

    def frames(self, opened):
        if self.origin is None:
            # Measured after Card's show/move in the same main queue: the resting place
            # includes a changed work area or where the user left the chat card.
            self.origin, self.travel = self._dispatch(self._measure)
        travel = (0., 0.) if self._reduce_motion() else self.travel
        start, end = self.progress, float(opened)
        full = (.5 if opened else .3) if travel != (0., 0.) else .2   # Reduce Motion: a short fade
        duration = full * abs(end - start)
        began = self._clock()
        first = time.time_ns() / 1_000_000
        count, last, worst = 0, began, 0.
        while True:
            now = self._clock()
            t = min(1., (now - began) / duration) if duration else 1.
            progress = start + (end - start) * _ease(t, opened)
            self._dispatch(self._pose(progress, travel))
            self.progress = progress
            count += 1
            worst = max(worst, now - last)
            last = now
            if t == 1:
                break
            wait = began + count * FRAME - self._clock()
            if wait > 0:
                self._sleep(wait)
            yield
        return dict(first=first, frames=count, mean=round(1000 * (last - began) / max(1, count - 1), 1),
                    worst=round(1000 * worst, 1))

    def settle(self):
        """Resting place, full opacity and the window's own level. After a close Card has already
        ordered the window out. Recovery steps: they never fail the worker (see _dispatch)."""
        if self.origin is not None:
            self._dispatch(self._pose(1., self.travel), recovery=True)
            self.origin = None
        else:
            self._dispatch(lambda native: native.setAlphaValue_(1.), recovery=True)
        self.progress = 1.
        self._restore_level()

    def _restore_level(self):
        level, self._level = self._level, None
        if level is None:
            return
        wait = SPACE_SWITCH - (self._clock() - self._shown_at) if self._shown_at is not None else 0
        if wait > 0:
            # Let macOS finish leaving the full-screen space before the window rises again.
            if self._call_later is None:
                from PyObjCTools import AppHelper
                self._call_later = AppHelper.callLater
            self._rise = level
            self._call_later(wait, self._rise_now)
        else:
            self._dispatch(lambda native: native.setLevel_(level), recovery=True)

    def _rise_now(self):
        """Main thread, after the space switch: the level wanted now, if the pin changed meanwhile."""
        level, self._rise = self._rise, None
        if level is not None:
            self.window.native.setLevel_(level)

    def pin(self, on_top):
        """The drawer's pin changed (card worker). While an open has the window at the normal level for
        the space switch, or any open or close is in flight, settle puts back the new level instead of
        the old one (a rise no sooner than SPACE_SWITCH after the open began); otherwise now. A rise
        already waiting for the space switch is changed on the main thread, where it runs."""
        level = PINNED_LEVEL if on_top else NORMAL_LEVEL
        if self._level is not None or (self.origin is not None and level > NORMAL_LEVEL):
            self._level = level if level > NORMAL_LEVEL else None
            return

        def apply(native):
            if self._rise is not None:
                self._rise = level
            else:
                native.setLevel_(level)
        self._dispatch(apply, recovery=True)

    def cancel(self):
        """Recover an opaque, stationary window at its own level if a step failed."""
        self._token += 1
        try:
            self.settle()
        except OSError:
            pass
        finally:
            self.origin = None
            self.progress = 1.
