import ctypes
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from swall import webui, win_resize


class WindowResizeTests(unittest.TestCase):
    def test_chat_overlay_starts_native_resize_only_during_left_drag(self):
        html = (Path(webui.__file__).parent / "web/v2/chat.html").read_text("utf8")
        window, user = Mock(), Mock()
        window.native.Handle.ToInt64.return_value = 123
        window.native.BeginInvoke.side_effect = lambda action: action()
        edges = {}

        def element(selector):
            self.assertIn('id="' + selector[1:] + '"', html)
            return edges.setdefault(selector, Mock())

        window.dom.get_element.side_effect = element
        modules = {"System": SimpleNamespace(Action=lambda fn: fn),
                   "webview.dom": SimpleNamespace(DOMEventHandler=lambda fn, **kw: fn)}
        with patch.dict(sys.modules, modules), patch.object(ctypes, "WinDLL", return_value=user, create=True):
            win_resize.register_edges(window)
        user.IsZoomed.return_value = False
        for hit, edge in enumerate(("w", "e", "n", "nw", "ne", "s", "sw", "se"), 10):
            name, down = edges["#resize-" + edge].on.call_args.args
            self.assertEqual(name, "mousedown")
            user.GetAsyncKeyState.return_value = 0
            down({"button": 0})
            user.GetAsyncKeyState.return_value = 0x8000
            down({"button": 2})
            user.SendMessageW.assert_not_called()
            down({"button": 0})
            self.assertEqual(user.SendMessageW.call_args.args[1:3], (0xA1, hit))
            user.SendMessageW.reset_mock()
