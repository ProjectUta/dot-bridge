"""Windows side of the docked sidebar (dock.py): where the pointer is, the tab that a tucked-away sidebar leaves at
its edge, and a show that leaves the keyboard where it is.

The pointer and the windows are compared in the same native coordinates (GetCursorPos and GetWindowRect of this
system DPI aware process), never with pywebview's logical ones. The pointer is on a window only where that window can
be seen: WindowFromPoint there gives the window itself, its WebView or a popup it owns, not another application's
window that covers it (the chat card is not on top). The tab is a plain Win32 window without a WebView, on
a thread of its own: always on top, no taskbar button, never activated (WS_EX_TOPMOST | WS_EX_TOOLWINDOW |
WS_EX_NOACTIVATE), painted with its class brush by DefWindowProc; a change of theme gives the class another brush
and paints it again (recolor). It is hidden while a full-screen window of another
application is in front on its display (a video, a presentation, a game): one that is on the screen (visible, not
cloaked) and covers the whole display without a title bar, not merely maximized. A maximized window covers it, too,
where the taskbar hides itself; the shell's own windows (Start, search) are cloaked while they are not shown.
"""
import ctypes
from ctypes import wintypes
from functools import lru_cache
import os
from threading import Event, Lock, Thread

TOLERANCE = 1                    # physical pixels around a window that still count as on it
BUTTONS = (0x01, 0x02, 0x04)     # VK_LBUTTON, VK_RBUTTON, VK_MBUTTON
DESKTOP_CLASSES = ("Progman", "WorkerW")   # the desktop covers a display without being a full-screen window
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
WS_POPUP, WS_CAPTION = 0x80000000, 0x00C00000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
WM_QUIT = 0x12
MONITOR_DEFAULTTONULL, MONITOR_DEFAULTTONEAREST = 0, 2
GCLP_HBRBACKGROUND = -10
GA_ROOTOWNER = 3                 # GetAncestor: up the parents and the owners to the top


@lru_cache(maxsize=None)
def _types():
    """The structures and the window procedure type, made once (ctypes keeps every type it makes)."""
    H, U, TEXT = wintypes.HANDLE, wintypes.UINT, wintypes.LPCWSTR
    proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, H, U, wintypes.WPARAM, wintypes.LPARAM)

    class WindowClass(ctypes.Structure):
        _fields_ = [("style", U), ("proc", proc), ("class_extra", ctypes.c_int), ("window_extra", ctypes.c_int),
                    ("instance", H), ("icon", H), ("cursor", H), ("background", H), ("menu", TEXT), ("name", TEXT)]

    class Message(ctypes.Structure):
        _fields_ = [("hwnd", H), ("message", U), ("wparam", wintypes.WPARAM), ("lparam", wintypes.LPARAM),
                    ("time", wintypes.DWORD), ("point", wintypes.POINT), ("private", wintypes.DWORD)]

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    return proc, WindowClass, Message, MonitorInfo


@lru_cache(maxsize=None)
def _dwmapi():
    dwm = ctypes.WinDLL("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    dwm.DwmGetWindowAttribute.restype = ctypes.c_long
    return dwm


@lru_cache(maxsize=None)
def _gdi32():
    gdi = ctypes.WinDLL("gdi32")
    gdi.CreateSolidBrush.restype, gdi.CreateSolidBrush.argtypes = wintypes.HBRUSH, (wintypes.DWORD,)
    gdi.DeleteObject.restype, gdi.DeleteObject.argtypes = wintypes.BOOL, (wintypes.HGDIOBJ,)
    return gdi


@lru_cache(maxsize=None)
def _user32():
    """user32 with full prototypes, private to this module (pywebview shares ctypes.windll.user32)."""
    H, U, TEXT = wintypes.HANDLE, wintypes.UINT, wintypes.LPCWSTR
    proc, WindowClass, Message, MonitorInfo = _types()
    user = ctypes.WinDLL("user32", use_last_error=True)
    for name, args, result in (
            ("GetCursorPos", (ctypes.POINTER(wintypes.POINT),), wintypes.BOOL),
            ("WindowFromPoint", (wintypes.POINT,), H),
            ("GetAncestor", (H, U), H),
            ("GetAsyncKeyState", (ctypes.c_int,), ctypes.c_short),
            ("GetWindowRect", (H, ctypes.POINTER(wintypes.RECT)), wintypes.BOOL),
            ("IsWindowVisible", (H,), wintypes.BOOL),
            ("IsIconic", (H,), wintypes.BOOL),
            ("GetForegroundWindow", (), H),
            ("GetWindowThreadProcessId", (H, ctypes.POINTER(wintypes.DWORD)), wintypes.DWORD),
            ("GetClassNameW", (H, wintypes.LPWSTR, ctypes.c_int), ctypes.c_int),
            ("MonitorFromWindow", (H, wintypes.DWORD), H),
            ("GetMonitorInfoW", (H, ctypes.POINTER(MonitorInfo)), wintypes.BOOL),
            ("GetWindowLongW", (H, ctypes.c_int), wintypes.LONG),
            ("IsZoomed", (H,), wintypes.BOOL),
            ("GetDpiForSystem", (), U),
            ("ShowWindow", (H, ctypes.c_int), wintypes.BOOL),
            ("SetWindowPos", (H, H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, U), wintypes.BOOL),
            ("SetClassLongPtrW", (H, ctypes.c_int, ctypes.c_ssize_t), ctypes.c_size_t),
            ("GetClassLongPtrW", (H, ctypes.c_int), ctypes.c_size_t),
            ("InvalidateRect", (H, ctypes.c_void_p, wintypes.BOOL), wintypes.BOOL),
            ("LoadCursorW", (H, wintypes.LPVOID), H),
            ("RegisterClassW", (ctypes.POINTER(WindowClass),), wintypes.ATOM),
            ("UnregisterClassW", (TEXT, H), wintypes.BOOL),
            ("CreateWindowExW", (wintypes.DWORD, TEXT, TEXT, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, H, H, H, wintypes.LPVOID), H),
            ("DestroyWindow", (H,), wintypes.BOOL),
            ("GetMessageW", (ctypes.POINTER(Message), H, U, U), ctypes.c_int),
            ("TranslateMessage", (ctypes.POINTER(Message),), wintypes.BOOL),
            ("DispatchMessageW", (ctypes.POINTER(Message),), ctypes.c_ssize_t),
            ("PostThreadMessageW", (wintypes.DWORD, U, wintypes.WPARAM, wintypes.LPARAM), wintypes.BOOL)):
        function = getattr(user, name)
        function.argtypes, function.restype = args, result
    return user


def _rect(user, hwnd):
    rect = wintypes.RECT()
    if not user.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def _within(box, point):
    if box is None:
        return False
    left, top, right, bottom = box
    return (left - TOLERANCE <= point.x < right + TOLERANCE) and (top - TOLERANCE <= point.y < bottom + TOLERANCE)


def show_quietly(hwnd, user=None):
    """Show a hidden window in front of the others at its level without activating it: the pointer has brought a
    tucked-away sidebar out, and the application in use keeps the keyboard until the sidebar is clicked. Call it on
    the window's thread (WinForms learns from WM_SHOWWINDOW that its form is visible)."""
    user = user or _user32()
    user.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    raise_quietly(hwnd, user)


def raise_quietly(hwnd, user=None):
    """Raise in place, preserving the window's topmost setting and the user's keyboard focus."""
    user = user or _user32()
    if user.GetForegroundWindow() == hwnd:
        return
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
    topmost = user.GetWindowLongW(hwnd, -20) & WS_EX_TOPMOST   # GWL_EXSTYLE
    # HWND_TOP leaves a background process behind the active window. Cross the topmost level and back.
    user.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
    if not topmost:
        user.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)


def full_screen():
    """The foreground app covers a display, whether or not the sidebar has a tab there."""
    return WinDock(lambda: ())._full_screen(any_display=True)


class WinDock:
    def __init__(self, windows, color=0x00EB6325, user=None, dwm=None, gdi=None):
        """windows(): the native handles of the sidebar and of the chat card (int, or None for one not made yet).
        color: the tab's COLORREF (0x00BBGGRR), the accent of the light theme by default."""
        self.windows = windows
        self.color = color
        self._user, self._dwm, self._gdi = user, dwm, gdi
        self._lock = Lock()
        self._tab = None            # the tab window, made when it is first wanted
        self._thread = None         # the id of its thread
        self._wanted = None         # where it should be: logical [x, y, width, height], None while it is not
        self._shown = None          # where it is: physical [x, y, width, height], None while hidden
        self._covered = False       # a full-screen window is in front on its display: hidden meanwhile

    @property
    def user(self):
        if self._user is None:
            self._user = _user32()
        return self._user

    @property
    def gdi(self):
        if self._gdi is None:
            self._gdi = _gdi32()
        return self._gdi

    def _cloaked(self, hwnd):
        dwm = self._dwm = self._dwm or _dwmapi()
        value = wintypes.DWORD()
        return not dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(value), ctypes.sizeof(value)) and bool(value.value)

    def _on_screen(self, hwnd):
        return bool(self.user.IsWindowVisible(hwnd)) and not self.user.IsIconic(hwnd)

    def sample(self):
        """(inside, pressed, on_tab), or None when the system does not tell where the pointer is (a secure desktop,
        for one). inside: the pointer is on the sidebar or the chat card where it can be seen (None while the
        sidebar is not on the screen); pressed: a mouse button is down; on_tab: it is on the tab that is shown."""
        user = self.user
        point = wintypes.POINT()
        if not user.GetCursorPos(ctypes.byref(point)):
            return None
        pressed = any(user.GetAsyncKeyState(key) & 0x8000 for key in BUTTONS)
        sidebar, *others = list(self.windows()) or [None]
        inside = None
        if sidebar and self._on_screen(sidebar):
            inside = self._seen_on([hwnd for hwnd in (sidebar, *others) if hwnd and self._on_screen(hwnd)], point)
        on_tab = False
        with self._lock:
            if self._wanted is not None and self._tab:
                covered = self._full_screen()
                if covered != self._covered:
                    self._covered = covered
                    self._place()
                on_tab = self._shown is not None and _within(_rect(user, self._tab), point)
        return inside, pressed, on_tab

    def _seen_on(self, windows, point):
        """Whether the pointer is on one of windows (within TOLERANCE) where nothing of another application covers
        it: the window at the nearest point of it is one of them, a child of one (its WebView) or a popup one owns."""
        user = self.user
        ours = None
        for hwnd in windows:
            box = _rect(user, hwnd)
            if not _within(box, point):
                continue
            left, top, right, bottom = box
            hit = user.WindowFromPoint(wintypes.POINT(min(max(point.x, left), right - 1),
                                                      min(max(point.y, top), bottom - 1)))
            if not hit:
                continue
            if ours is None:
                ours = {root for root in (user.GetAncestor(window, GA_ROOTOWNER) for window in windows) if root}
            if user.GetAncestor(hit, GA_ROOTOWNER) in ours:
                return True
        return False

    def _full_screen(self, *, any_display=False):
        """Whether another application's window in front covers the whole display the tab is on."""
        user = self.user
        front = user.GetForegroundWindow()
        if not front:
            return False
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(front, ctypes.byref(owner))
        name = ctypes.create_unicode_buffer(64)
        user.GetClassNameW(front, name, 64)
        if (owner.value == os.getpid() or name.value in DESKTOP_CLASSES or not user.IsWindowVisible(front)
                or user.IsZoomed(front) or user.GetWindowLongW(front, -16) & WS_CAPTION == WS_CAPTION   # GWL_STYLE
                or self._cloaked(front)):
            return False
        monitor = user.MonitorFromWindow(front, MONITOR_DEFAULTTONULL)
        if not monitor or (not any_display and monitor != user.MonitorFromWindow(self._tab, MONITOR_DEFAULTTONEAREST)):
            return False
        info = _types()[3]()
        info.cbSize = ctypes.sizeof(info)
        box = _rect(user, front)
        if box is None or not user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False
        whole = info.rcMonitor
        return box[0] <= whole.left and box[1] <= whole.top and box[2] >= whole.right and box[3] >= whole.bottom

    def tab(self, rect):
        """Show the tab at rect (logical [x, y, width, height]), or hide it (None). False when there is no tab window
        to show (it could not be made)."""
        with self._lock:
            self._wanted = None if rect is None else list(rect)
            if self._wanted is not None and not self._tab:
                self._make()
            self._place()
            return rect is None or bool(self._tab)

    def recolor(self, color):
        """The theme changed: the tab takes color (a COLORREF) at once, shown or not. Its class gets a brush of that
        colour (the old one is deleted) and the tab is painted again; one not made yet is made with it. self.color
        is the colour the tab has: a brush that cannot be made or is not taken changes nothing, and the next change
        tries again."""
        with self._lock:
            if color == self.color:
                return
            if not self._tab:
                self.color = color
                return
            gdi = self.gdi
            brush = gdi.CreateSolidBrush(color)
            if not brush:
                return
            old = self.user.SetClassLongPtrW(self._tab, GCLP_HBRBACKGROUND, brush)
            if self.user.GetClassLongPtrW(self._tab, GCLP_HBRBACKGROUND) != brush:
                gdi.DeleteObject(brush)
                return
            if old:
                gdi.DeleteObject(old)
            self.color = color
            self.user.InvalidateRect(self._tab, None, True)

    def _place(self):
        user = self.user
        if not self._tab:
            return
        if self._wanted is None or self._covered:
            if self._shown is not None:
                user.ShowWindow(self._tab, SW_HIDE)
                self._shown = None
            return
        scale = (user.GetDpiForSystem() or 96) / 96
        x, y, width, height = self._wanted
        left, top = round(x * scale), round(y * scale)
        box = [left, top, round((x + width) * scale) - left, round((y + height) * scale) - top]
        if box != self._shown:
            user.SetWindowPos(self._tab, HWND_TOPMOST, *box, SWP_NOACTIVATE | SWP_SHOWWINDOW)
            self._shown = box

    def _make(self):
        made = Event()
        Thread(target=self._run, args=(made,), name="Dot Bridge tab", daemon=True).start()
        made.wait(2)

    def _run(self, made):
        proc, WindowClass, Message, _ = _types()
        user = self.user
        kernel, gdi = ctypes.WinDLL("kernel32"), self.gdi
        kernel.GetModuleHandleW.restype, kernel.GetModuleHandleW.argtypes = wintypes.HMODULE, (wintypes.LPCWSTR,)
        name = "DotBridgeTab_%d" % os.getpid()
        instance = kernel.GetModuleHandleW(None)
        hwnd = None
        try:
            # DefWindowProc itself is the window procedure: the tab answers nothing of its own.
            window_class = WindowClass(proc=proc(("DefWindowProcW", user)), instance=instance, name=name,
                                       cursor=user.LoadCursorW(None, 32512),   # IDC_ARROW
                                       background=gdi.CreateSolidBrush(self.color))
            if user.RegisterClassW(ctypes.byref(window_class)):
                hwnd = user.CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, name, "Dot Bridge",
                                            WS_POPUP, 0, 0, 1, 1, None, None, instance, None)
            self._tab = hwnd
            self._thread = kernel.GetCurrentThreadId()
        finally:
            made.set()
        if not hwnd:
            return
        message = Message()
        try:
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user.TranslateMessage(ctypes.byref(message))
                user.DispatchMessageW(ctypes.byref(message))
        finally:
            self._tab = None
            user.DestroyWindow(hwnd)
            user.UnregisterClassW(name, instance)

    def close(self):
        """The windows are gone: the tab, too."""
        with self._lock:
            self._wanted = None
            self._place()
            if self._thread:
                self.user.PostThreadMessageW(self._thread, WM_QUIT, 0, 0)
