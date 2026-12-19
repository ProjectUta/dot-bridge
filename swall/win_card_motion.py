"""Animate the WinForms HWND, including its windowed WebView2 child."""
import ctypes
from ctypes import wintypes
import time

NEIGHBOUR_TRAVEL = 48       # logical pixels the docked sidebar slides when another display sits beyond its edge
FLOAT_TRAVEL = 24           # a floating sidebar fades in place with this short slide


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def _ease(t, opened):
    # CSS cubic-bezier uses time on the x axis. Invert x before evaluating y.
    if t <= 0 or t >= 1:
        return t
    x1, y1, x2, y2 = (.2, .8, .2, 1.) if opened else (.4, 0., .8, .4)

    def cubic(u, a, b):
        v = 1 - u
        return 3 * v * u * (v * a + u * b) + u ** 3

    lo, hi = 0., 1.
    for _ in range(18):
        mid = (lo + hi) / 2
        if cubic(mid, x1, x2) < t:
            lo = mid
        else:
            hi = mid
    return cubic((lo + hi) / 2, y1, y2)


class WindowMotion:
    def __init__(self, hwnd, name):
        self.hwnd = wintypes.HWND(hwnd)
        self.name = name
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        for function, args, result in (
                ("MonitorFromRect", (ctypes.POINTER(wintypes.RECT), wintypes.DWORD), wintypes.HMONITOR),
                ("MonitorFromPoint", (wintypes.POINT, wintypes.DWORD), wintypes.HMONITOR),
                ("GetMonitorInfoW", (wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)), wintypes.BOOL)):
            getattr(self.user, function).argtypes = args
            getattr(self.user, function).restype = result
        self.flush = ctypes.WinDLL("dwmapi").DwmFlush
        self.docked = None          # the sidebar: callable, its side ("left" or "right"), or False while it floats
        self.origin = None
        self.progress = 0.
        self.added_layer = False

    def _alpha(self, alpha):
        if not self.user.SetLayeredWindowAttributes(self.hwnd, 0, alpha, 2):  # LWA_ALPHA
            raise ctypes.WinError(ctypes.get_last_error())

    def _enable_layer(self):
        # Enable uniform alpha once the controller has loaded. Form.Opacity
        # can recreate the handle to which WebView2 attached at startup.
        style = self.user.GetWindowLongW(self.hwnd, -20)
        if not style & 0x80000:  # WS_EX_LAYERED
            ctypes.set_last_error(0)
            if not self.user.SetWindowLongW(self.hwnd, -20, style | 0x80000) and ctypes.get_last_error():
                raise ctypes.WinError(ctypes.get_last_error())
            self.added_layer = True

    def conceal(self):
        self._enable_layer()
        self._alpha(0)
        self.progress = 0.

    def _move(self, x, y):
        flags = 0x0015  # NOSIZE | NOZORDER | NOACTIVATE
        if not self.user.SetWindowPos(self.hwnd, None, x, y, 0, 0, flags):
            raise ctypes.WinError(ctypes.get_last_error())

    def _place(self, progress):
        x, y = self.origin
        dx, dy = self.travel
        self._move(round(x + dx * (1 - progress)), round(y + dy * (1 - progress)))
        self._alpha(round(255 * progress))
        self.progress = progress

    def cancel(self):
        """Recover an opaque, stationary form if the native tween fails."""
        try:
            if self.origin is not None:
                self._move(*self.origin)
        finally:
            self.origin = None
            self.progress = 1.
            if self.added_layer:
                style = self.user.GetWindowLongW(self.hwnd, -20)
                self.user.SetWindowLongW(self.hwnd, -20, style & ~0x80000)
                self.added_layer = False
            elif self.user.GetWindowLongW(self.hwnd, -20) & 0x80000:
                self._alpha(255)

    def settle(self):
        # After close the HWND is already hidden. Restore its resting bounds
        # so the next show picks up work-area changes and manual chat moves.
        if self.origin is not None:
            if self.progress != 1.:
                self._place(1.)
            self.origin = None
        else:
            self._alpha(255)
            self.progress = 1.

    def _drawer_travel(self, rect, dpi):
        side = self.docked() if self.docked is not None else "right"
        if not side:
            return round(FLOAT_TRAVEL * dpi / 96), 0
        # Docked: slide past the edge of the sidebar's own display that it is docked to (a taskbar on that
        # side included), in physical coordinates, but not across a display that continues there.
        info = _MonitorInfo()
        info.cbSize = ctypes.sizeof(_MonitorInfo)
        monitor = self.user.MonitorFromRect(ctypes.byref(rect), 2)  # MONITOR_DEFAULTTONEAREST
        if not monitor or not self.user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        left = side == "left"
        edge = info.rcMonitor.left if left else info.rcMonitor.right
        travel = edge - rect.right if left else edge - rect.left
        beyond = edge - 1 if left else edge          # the first pixel past that edge
        for y in (rect.top, (rect.top + rect.bottom) // 2, rect.bottom - 1):
            if self.user.MonitorFromPoint(wintypes.POINT(beyond, y), 0):  # MONITOR_DEFAULTTONULL
                short = round(NEIGHBOUR_TRAVEL * dpi / 96)
                travel = max(travel, -short) if left else min(travel, short)
                break
        return travel, 0

    def frames(self, opened):
        if self.origin is None:
            self._enable_layer()
            rect = wintypes.RECT()
            if not self.user.GetWindowRect(self.hwnd, ctypes.byref(rect)):
                raise ctypes.WinError(ctypes.get_last_error())
            dpi = self.user.GetDpiForWindow(self.hwnd) or 96
            self.origin = rect.left, rect.top
            self.travel = self._drawer_travel(rect, dpi) if self.name == "drawer" else (0, round(24 * dpi / 96))

        animations = wintypes.BOOL(True)
        self.user.SystemParametersInfoW(0x1042, 0, ctypes.byref(animations), 0)  # SPI_GETCLIENTAREAANIMATION
        start, end = self.progress, float(opened)
        duration = (.5 if opened else .3) * abs(end - start) if animations.value else 0
        began = time.perf_counter()
        first = time.time_ns() / 1_000_000
        count, last, worst = 0, began, 0.
        while True:
            now = time.perf_counter()
            t = min(1., (now - began) / duration) if duration else 1.
            self._place(start + (end - start) * _ease(t, opened))
            count += 1
            worst = max(worst, now - last)
            last = now
            if t == 1:
                break
            if self.flush() != 0:
                time.sleep(1 / 60)
            yield
        return dict(first=first, frames=count, mean=round(1000 * (last - began) / max(1, count - 1), 1),
                    worst=round(1000 * worst, 1))
