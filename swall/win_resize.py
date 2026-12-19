"""Native sizing for a frameless WinForms host with a docked WebView2 child."""
import ctypes as c
from ctypes import wintypes as wt


HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = range(10, 18)


def register_edges(window):
    """WebView2 gets the mouse first when docked over the entire client area."""
    from System import Action
    from webview.dom import DOMEventHandler

    form = window.native
    user = c.WinDLL("user32", use_last_error=True)
    WM_NCLBUTTONDOWN, VK_LBUTTON = 0xA1, 1

    def begin(hit):
        # Run the native sizing loop on the form thread. A quick click may
        # already have ended by the time the DOM event crosses the bridge.
        hwnd = wt.HWND(form.Handle.ToInt64())
        point = wt.POINT()
        if (user.GetAsyncKeyState(VK_LBUTTON) & 0x8000 and not user.IsZoomed(hwnd)
                and user.GetCursorPos(c.byref(point))):
            position = (point.x & 0xffff) | ((point.y & 0xffff) << 16)
            user.ReleaseCapture()
            user.SendMessageW(hwnd, WM_NCLBUTTONDOWN, hit, wt.LPARAM(position))

    def handler(hit):
        def down(event):
            if event.get("button") == 0:
                form.BeginInvoke(Action(lambda: begin(hit)))
        return DOMEventHandler(down, prevent_default=True, stop_propagation=True)

    for edge, hit in (("w", HTLEFT), ("e", HTRIGHT), ("n", HTTOP), ("s", HTBOTTOM),
                      ("nw", HTTOPLEFT), ("ne", HTTOPRIGHT), ("sw", HTBOTTOMLEFT), ("se", HTBOTTOMRIGHT)):
        window.dom.get_element("#resize-" + edge).on("mousedown", handler(hit))
