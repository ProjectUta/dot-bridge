"""macOS side of the docked sidebar (dock.py): where the pointer is and the tab that a tucked-away sidebar leaves at
its edge. The quiet show is MacWindowMotion.order_front.

Every AppKit call runs on the main thread, posted with PyObjCTools.AppHelper.callAfter as MacWindowMotion does
(whether NSEvent.mouseLocation may be read on another thread is not documented). The pointer and the windows are
compared in AppKit's own global coordinates only, and the pointer is on a window only where that window is in front
(NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_), not under another application's window. A window on
another space is not on the screen. The tab is a borderless, non-activating NSPanel at the level of the
pinned sidebar. It does not join full-screen spaces (no NSWindowCollectionBehaviorFullScreenAuxiliary), and the
pointer counts as on it only while it is on the active space: a full-screen application shows no tab and is not
interrupted by one.
"""
from threading import Event

from .mac_card_motion import PINNED_LEVEL

STEP_TIMEOUT = 0.5      # seconds a look waits for the main thread; a late one counts as nothing seen
TOLERANCE = 1.          # points around a window that still count as on it


def on_main(step, call_after=None):
    """step() on the main thread, posted with call_after (PyObjCTools.AppHelper.callAfter by default); its value,
    or None when it failed or did not answer within STEP_TIMEOUT."""
    if call_after is None:
        from PyObjCTools import AppHelper
        call_after = AppHelper.callAfter
    done, box = Event(), {}

    def run():
        try:
            box["value"] = step()
        except Exception as error:  # noqa: BLE001 - nothing seen, as with a timeout
            box["error"] = error
        finally:
            done.set()
    call_after(run)
    if not done.wait(STEP_TIMEOUT) or "error" in box:
        return None
    return box.get("value")


def _within(frame, point):
    x, y, width, height = frame.origin.x, frame.origin.y, frame.size.width, frame.size.height
    return (x - TOLERANCE <= point.x < x + width + TOLERANCE) and (y - TOLERANCE <= point.y < y + height + TOLERANCE)


def _on_screen(native):
    return bool(native.isVisible()) and not native.isMiniaturized() and bool(native.isOnActiveSpace())


def _seen_on(AppKit, natives, point):
    """Whether the pointer is on one of natives (within TOLERANCE) where it is the frontmost window."""
    ours = {native.windowNumber() for native in natives}
    for native in natives:
        frame = native.frame()
        if not _within(frame, point):
            continue
        x, y, width, height = frame.origin.x, frame.origin.y, frame.size.width, frame.size.height
        nearest = (min(max(point.x, x), x + width - 1), min(max(point.y, y), y + height - 1))
        if AppKit.NSWindow.windowNumberAtPoint_belowWindowWithWindowNumber_(nearest, 0) in ours:
            return True
    return False


class MacDock:
    def __init__(self, windows, color=(0.145, 0.388, 0.922), call_after=None):
        """windows(): the pywebview windows of the sidebar and of the chat card (None for one not made yet).
        color: the tab's sRGB colour, the accent of the light theme by default."""
        self.windows = windows
        self.color = color
        self._call_after = call_after
        self._panel = None
        self._shown = None      # where it was put in front last; None while hidden
        self._broken = False    # the panel could not be made

    def _dispatch(self, step):
        """step() on the main thread; None when it failed or did not answer in time."""
        return on_main(step, self._call_after)

    def sample(self):
        """(inside, pressed, on_tab), as WinDock.sample; None when the main thread did not answer in time."""
        def read():
            import AppKit
            point = AppKit.NSEvent.mouseLocation()
            pressed = bool(AppKit.NSEvent.pressedMouseButtons())
            sidebar, *others = [None if window is None else window.native for window in self.windows()] or [None]
            inside = None
            if sidebar is not None and _on_screen(sidebar):
                inside = _seen_on(AppKit, [native for native in (sidebar, *others)
                                           if native is not None and _on_screen(native)], point)
            panel = self._panel
            on_tab = bool(panel is not None and panel.isVisible() and panel.isOnActiveSpace()
                          and _within(panel.frame(), point))
            return inside, pressed, on_tab
        return self._dispatch(read)

    def tab(self, rect):
        """Show the tab at rect (pywebview's [x, y, width, height] from the primary display's top-left corner), or
        hide it (None). A tab already there is left alone (the displays are looked at every two seconds)."""
        if rect is not None and list(rect) == self._shown:
            return True

        def apply():
            import AppKit
            panel = self._panel
            self._shown = None
            if rect is None:
                if panel is not None:
                    panel.orderOut_(None)
                return
            if panel is None:
                try:
                    panel = self._panel = self._make(AppKit)
                except Exception:  # noqa: BLE001 - told to the caller below
                    self._broken = True
                    raise
            x, y, width, height = rect
            top = AppKit.NSScreen.screens()[0].frame().size.height
            panel.setFrame_display_(((x, top - y - height), (width, height)), True)
            panel.orderFrontRegardless()
            self._shown = list(rect)
        self._dispatch(apply)
        return rect is None or not self._broken

    def recolor(self, color):
        """The theme changed: the tab takes color (sRGB components) at once, shown or not; one not made yet is made
        with it."""
        if tuple(color) == tuple(self.color):
            return
        self.color = color

        def apply():
            import AppKit
            if self._panel is not None:
                self._panel.setBackgroundColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*color, 1.))
        self._dispatch(apply)

    def _make(self, AppKit):
        style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (1, 1)), style, AppKit.NSBackingStoreBuffered, False)
        panel.setLevel_(PINNED_LEVEL)
        panel.setHidesOnDeactivate_(False)      # an NSPanel hides when its application is not active otherwise
        panel.setBecomesKeyOnlyIfNeeded_(True)
        panel.setReleasedWhenClosed_(False)
        panel.setHasShadow_(False)
        panel.setOpaque_(True)
        panel.setBackgroundColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*self.color, 1.))
        return panel

    def close(self):
        """The windows are gone: the tab, too."""
        def apply():
            if self._panel is not None:
                self._panel.orderOut_(None)
                self._panel.close()
                self._panel = None
        self._dispatch(apply)
