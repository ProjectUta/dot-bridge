"""The docked sidebar's state (swall.dock) on the test clock: when it slides out to its edge and back."""
import unittest
import unittest.mock

from swall.dock import HIDE_DELAY, HOLD_REASONS, PAGE_HOLDS, REVEAL_DWELL, DockState
from tests.fakeclock import FakeClock


class DockStateTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.docked = True
        self.state = DockState(lambda: self.docked)
        self.assertFalse(self.state.opened())      # brought out by a command (start, tray, shortcut)

    def now(self, seconds=0.):
        return self.clock.advance(seconds)["awake"]

    def left(self):
        """The pointer has been on the sidebar and is away now: the time it was first seen away."""
        self.state.pointer(True, False, self.now())
        at = self.now(0.25)
        self.state.pointer(False, False, at)
        return at

    def tucked(self):
        self.assertEqual(self.state.tick(self.left() + HIDE_DELAY), "collapse")
        self.state.settled(False)
        self.assertEqual(self.state.phase, "collapsed")

    def test_it_slides_out_once_the_pointer_has_been_away_for_the_whole_delay(self):
        at = self.left()
        self.state.pointer(False, False, at + 0.25)               # still away: the delay counts from the first look
        self.assertIsNone(self.state.tick(at + HIDE_DELAY - 0.001))
        self.assertEqual(self.state.phase, "shown")
        self.assertEqual(self.state.tick(at + HIDE_DELAY), "collapse")
        self.assertEqual(self.state.phase, "collapsing")
        self.assertIsNone(self.state.tick(at + 5))                # once
        self.state.settled(True)                                  # not what it waits for
        self.assertEqual(self.state.phase, "collapsing")
        self.state.settled(False)
        self.assertEqual(self.state.phase, "collapsed")
        self.assertTrue(self.state.tucked)

    def test_coming_back_in_time_starts_the_delay_again(self):
        at = self.left()
        self.state.pointer(True, False, at + 0.25)
        self.state.pointer(False, False, at + 0.375)
        self.assertIsNone(self.state.tick(at + HIDE_DELAY))
        self.assertEqual(self.state.tick(at + 0.375 + HIDE_DELAY), "collapse")

    def test_each_hold_alone_keeps_it_out(self):
        for reason in sorted(HOLD_REASONS):
            with self.subTest(reason):
                self.setUp()
                if reason in PAGE_HOLDS:
                    self.assertTrue(self.state.page([reason], 1, 1))
                else:
                    self.state.own(reason, True)
                self.assertEqual(self.state.holds, {reason})
                at = self.left()
                self.assertIsNone(self.state.tick(at + 60))
                self.assertEqual(self.state.phase, "shown")
                # Released: the pointer counts as away from the next look on, for the whole delay again.
                if reason in PAGE_HOLDS:
                    self.state.page([], 1, 2)
                else:
                    self.state.own(reason, False)
                self.assertIsNone(self.state.tick(at + 61))
                self.state.pointer(False, False, at + 61)
                self.assertIsNone(self.state.tick(at + 61 + HIDE_DELAY - 0.001))
                self.assertEqual(self.state.tick(at + 61 + HIDE_DELAY), "collapse")

    def test_backend_holds_are_counted_and_unknown_ones_refused(self):
        self.state.own("picker", True)
        self.state.own("picker", True)
        self.state.own("picker", False)
        self.assertEqual(self.state.holds, {"picker"})
        self.state.own("picker", False)
        self.state.own("picker", False)                         # one too many does not go below nothing
        self.assertEqual(self.state.holds, set())
        self.state.own("picker", True)
        self.assertEqual(self.state.holds, {"picker"})
        for bad in ("drag", "chat", ""):
            with self.assertRaises(ValueError):
                self.state.own(bad, True)
            with self.assertRaises(ValueError):
                self.state.page([bad], 5, 1)

    def test_a_replaced_page_is_not_heard_and_its_holds_are_gone(self):
        self.assertTrue(self.state.page(["dialog", "input"], 100, 1))
        self.assertEqual(self.state.holds, {"dialog", "input"})
        self.assertTrue(self.state.page([], 200, 1))              # the page loaded again: nothing open in it
        self.assertEqual(self.state.holds, set())
        self.assertFalse(self.state.page(["menu"], 100, 9))       # the old one, late
        self.assertEqual(self.state.holds, set())
        self.assertTrue(self.state.page(["menu"], 200, 2))
        self.assertEqual(self.state.holds, {"menu"})
        at = self.left()
        self.assertIsNone(self.state.tick(at + 60))
        self.state.page([], 300, 1)
        self.state.pointer(False, False, at + 60)
        self.assertEqual(self.state.tick(at + 60 + HIDE_DELAY), "collapse")

    def test_reports_of_a_page_count_in_their_order_not_in_the_order_they_arrive(self):
        # Each call from the page runs on a thread of its own: compositionstart's report can arrive after
        # compositionend's.
        self.assertTrue(self.state.page(["input"], 100, 2))
        self.assertFalse(self.state.page(["ime", "input"], 100, 1))
        self.assertEqual((self.state.holds, self.state.generation, self.state.sequence), ({"input"}, 100, 2))
        self.assertFalse(self.state.page([], 100, 2))             # the same report twice
        self.assertTrue(self.state.page([], 100, 3))
        self.assertTrue(self.state.page(["menu"], 101, 1))        # a later page starts again from one
        self.assertEqual(self.state.holds, {"menu"})

    def test_a_pressed_button_keeps_it_out_until_it_is_released(self):
        at = self.left()
        self.state.pointer(False, True, at + 0.25)                # a drag or a selection that left the window
        self.assertIsNone(self.state.tick(at + 10))
        self.state.pointer(False, False, at + 10)
        self.assertIsNone(self.state.tick(at + 10 + HIDE_DELAY - 0.001))
        self.assertEqual(self.state.tick(at + 10 + HIDE_DELAY), "collapse")

    def test_a_sidebar_that_is_not_on_the_screen_is_not_left_and_back_it_waits_for_the_pointer(self):
        self.state.pointer(True, False, self.now())
        at = self.now(1)
        for moment in (at, at + 5, at + 10):
            self.state.pointer(None, False, moment)              # minimized, on another space, or not shown yet
        self.assertIsNone(self.state.tick(at + 10))
        # Restored from the taskbar or the Dock, which the backend is not told of: the pointer is still there.
        self.state.pointer(False, False, at + 11)
        self.state.pointer(False, False, at + 20)
        self.assertIsNone(self.state.tick(at + 20))
        self.assertFalse(self.state.entered)
        self.state.pointer(True, False, at + 21)
        self.state.pointer(False, False, at + 22)
        self.assertEqual(self.state.tick(at + 22 + HIDE_DELAY), "collapse")

    def test_nothing_seen_counts_no_time_away(self):
        at = self.left()
        self.state.unseen()                                       # the system did not say where the pointer is
        self.state.pointer(False, False, at + 0.375)
        self.assertIsNone(self.state.tick(at + HIDE_DELAY))
        self.assertTrue(self.state.entered)                       # not as if it had gone off the screen
        self.assertEqual(self.state.tick(at + 0.375 + HIDE_DELAY), "collapse")
        self.state.settled(False)
        self.state.tab(True, at + 2)
        self.state.unseen()
        self.state.tab(True, at + 2.125)
        self.assertIsNone(self.state.tick(at + 2 + REVEAL_DWELL + 0.001))
        self.assertEqual(self.state.tick(at + 2.125 + REVEAL_DWELL + 0.001), "expand")

    def test_opened_by_a_command_it_stays_until_the_pointer_has_been_on_it(self):
        at = self.now()
        self.state.pointer(False, False, at)
        self.state.pointer(False, False, at + 30)
        self.assertIsNone(self.state.tick(at + 30))
        self.assertFalse(self.state.entered)
        self.state.pointer(True, False, at + 31)
        self.state.pointer(False, False, at + 32)
        self.assertEqual(self.state.tick(at + 32 + HIDE_DELAY), "collapse")

    def test_floating_it_never_slides_out(self):
        self.docked = False
        at = self.left()
        self.assertIsNone(self.state.tick(at + 3600))
        self.assertFalse(self.state.tuck())                       # not even when asked
        self.assertEqual(self.state.phase, "shown")
        self.docked = True
        self.assertEqual(self.state.tick(at + 3600), "collapse")  # docked again: the same rules

    def test_resting_on_the_tab_for_the_dwell_brings_it_back(self):
        self.tucked()
        at = self.now(1)
        self.state.tab(True, at)
        self.state.tab(True, at + 0.1)
        self.assertIsNone(self.state.tick(at + REVEAL_DWELL - 0.001))
        self.state.tab(False, at + REVEAL_DWELL - 0.001)          # only brushed past it
        self.assertIsNone(self.state.tick(at + 1))
        self.state.tab(True, at + 2)
        self.assertEqual(self.state.tick(at + 2 + REVEAL_DWELL + 0.001), "expand")
        self.assertEqual(self.state.phase, "expanding")
        self.assertTrue(self.state.entered)                       # the pointer brought it: away again, it goes
        self.state.settled(True)
        self.assertEqual(self.state.phase, "shown")
        self.state.pointer(False, False, at + 3)
        self.assertEqual(self.state.tick(at + 3 + HIDE_DELAY), "collapse")

    def test_the_tab_counts_only_while_it_is_tucked_away(self):
        at = self.now()
        self.state.tab(True, at)
        self.assertIsNone(self.state.tick(at + 10))
        self.assertIsNone(self.state.tab_at)

    def test_a_command_brings_it_out_and_it_stays_until_entered(self):
        self.tucked()
        self.assertTrue(self.state.opened())                      # tray, shortcut, notification or scan
        self.assertEqual(self.state.phase, "expanding")
        self.assertFalse(self.state.entered)
        self.state.settled(True)
        at = self.now(1)
        self.state.pointer(False, False, at)
        self.assertIsNone(self.state.tick(at + 60))

    def test_a_command_tucks_away_a_docked_sidebar_whatever_holds_it(self):
        self.state.page(["input"], 1, 1)
        self.assertTrue(self.state.tuck())
        self.assertEqual(self.state.phase, "collapsing")
        self.assertFalse(self.state.tuck())
        self.state.settled(False)
        self.assertFalse(self.state.tuck())

    def test_closing_forgets_everything_but_the_holds(self):
        self.tucked()
        self.assertTrue(self.state.closed())                       # its tab may be on the screen
        self.assertEqual((self.state.phase, self.state.entered), ("closed", False))
        self.assertFalse(self.state.closed())
        self.assertFalse(self.state.opened())
        self.assertEqual(self.state.phase, "shown")
        at = self.now()
        self.state.pointer(False, False, at)
        self.assertIsNone(self.state.tick(at + 60))               # opened again: not entered yet

    def test_a_tucked_away_sidebar_that_floats_now_comes_out(self):
        self.tucked()
        self.docked = False                                       # its edge is no longer an outer one
        self.assertTrue(self.state.undocked())
        self.assertEqual(self.state.phase, "expanding")
        self.assertFalse(self.state.undocked())
        self.state.settled(True)
        at = self.left()
        self.assertIsNone(self.state.tick(at + 60))

    def test_it_tells_whether_the_pointer_has_tucked_it_away_since_a_moment(self):
        # A toggle given while it was out that arrives after the pointer has tucked it away asked for that: the tray
        # waits for a double click, and a request takes a moment (webui._overtaken).
        at = self.left()
        self.assertFalse(self.state.tucked_since(at))               # out
        self.assertEqual(self.state.tick(at + HIDE_DELAY), "collapse")
        for moment, since in ((at, True), (at + HIDE_DELAY, True), (at + HIDE_DELAY + 0.001, False)):
            self.assertIs(self.state.tucked_since(moment), since, moment)
        self.state.settled(False)
        self.assertTrue(self.state.tucked_since(at))
        # Brought out by a command, then tucked away by one: that is no tuck of the pointer's.
        self.assertTrue(self.state.opened())
        self.assertEqual((self.state.tucked_since(at), self.state.tucked_at), (False, None))
        self.state.settled(True)
        self.assertTrue(self.state.tuck())
        self.assertFalse(self.state.tucked_since(at))
        # Out again by the pointer on the tab, by floating, or closed: none either.
        for out in ("tab", "floats", "closed"):
            with self.subTest(out):
                self.setUp()
                self.tucked()
                self.assertTrue(self.state.tucked_since(0))
                if out == "tab":
                    moment = self.now(1)
                    self.state.tab(True, moment)
                    self.assertEqual(self.state.tick(moment + REVEAL_DWELL + 0.001), "expand")
                elif out == "floats":
                    self.docked = False
                    self.assertTrue(self.state.undocked())
                else:
                    self.state.closed()
                self.assertFalse(self.state.tucked_since(0))
                self.assertIsNone(self.state.tucked_at)

    def test_nothing_happens_while_closed(self):
        self.state.closed()
        at = self.now()
        self.state.pointer(True, False, at)
        self.state.pointer(False, False, at)
        self.assertIsNone(self.state.tick(at + 60))
        self.assertFalse(self.state.tuck())
        self.assertFalse(self.state.undocked())


class FakeUser32:
    """The user32 calls of swall.win_dock, answered from plain values (any platform)."""
    def __init__(self):
        self.cursor, self.buttons, self.dpi = (0, 0), set(), 96
        self.rects = {}                  # hwnd: (left, top, right, bottom)
        self.hidden, self.iconic = set(), set()
        self.front, self.front_class, self.front_pid = None, "Chrome_WidgetWin_1", 4242
        self.monitors, self.monitor_rect = {}, (0, 0, 1920, 1080)
        self.topmost, self.zoomed, self.styles = set(), set(), {}
        self.front_first = None          # hwnds from the front; None: those of rects, in their order
        self.roots = {}                  # hwnd: its top parent or owner (GetAncestor GA_ROOTOWNER), else itself
        self.brush, self.refuse_brush = 500, False   # the tab's class brush; SetClassLongPtrW not taking one
        self.calls = []

    def GetCursorPos(self, point):
        point._obj.x, point._obj.y = self.cursor
        return True

    def GetAsyncKeyState(self, key):
        return -32768 if key in self.buttons else 0

    def WindowFromPoint(self, point):
        for hwnd in self.rects if self.front_first is None else self.front_first:
            left, top, right, bottom = self.rects[hwnd]
            if hwnd not in self.hidden and left <= point.x < right and top <= point.y < bottom:
                return hwnd
        return None

    def GetAncestor(self, hwnd, flags):
        assert flags == 3                # GA_ROOTOWNER
        return self.roots.get(hwnd, hwnd)

    def GetWindowRect(self, hwnd, rect):
        if hwnd not in self.rects:
            return False
        rect._obj.left, rect._obj.top, rect._obj.right, rect._obj.bottom = self.rects[hwnd]
        return True

    def IsWindowVisible(self, hwnd):
        return hwnd not in self.hidden

    def IsIconic(self, hwnd):
        return hwnd in self.iconic

    def GetForegroundWindow(self):
        return self.front

    def GetWindowThreadProcessId(self, hwnd, pid):
        pid._obj.value = self.front_pid
        return 1

    def GetClassNameW(self, hwnd, buffer, size):
        buffer.value = self.front_class
        return len(self.front_class)

    def MonitorFromWindow(self, hwnd, flags):
        return self.monitors.get(hwnd, 7)

    def GetMonitorInfoW(self, monitor, info):
        whole = info._obj.rcMonitor
        whole.left, whole.top, whole.right, whole.bottom = self.monitor_rect
        return True

    def GetDpiForSystem(self):
        return self.dpi

    def GetWindowLongW(self, hwnd, index):
        if index == -16:
            return self.styles.get(hwnd, 0x14000000)          # WS_VISIBLE | WS_CLIPSIBLINGS: no title bar
        return 0x8 if hwnd in self.topmost else 0

    def IsZoomed(self, hwnd):
        return hwnd in self.zoomed

    def ShowWindow(self, hwnd, command):
        self.calls.append(("show", hwnd, command))
        return True

    def SetWindowPos(self, hwnd, after, x, y, width, height, flags):
        self.calls.append(("pos", hwnd, after, x, y, width, height, flags))
        return True

    def SetClassLongPtrW(self, hwnd, index, value):
        self.calls.append(("class", hwnd, index, value))
        if self.refuse_brush:
            return 0
        old, self.brush = self.brush, value
        return old                                   # the brush it had

    def GetClassLongPtrW(self, hwnd, index):
        return self.brush

    def InvalidateRect(self, hwnd, rect, erase):
        self.calls.append(("paint", hwnd, rect, erase))
        return True


class WinDockTests(unittest.TestCase):
    def setUp(self):
        import ctypes
        from swall import win_dock
        kind = unittest.mock.patch.object(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True)
        kind.start()
        self.addCleanup(kind.stop)
        win_dock._types.cache_clear()
        self.addCleanup(win_dock._types.cache_clear)
        self.module = win_dock
        self.user = FakeUser32()
        self.handles = [11, 22]
        self.cloaked = set()

        def cloak(hwnd, attribute, value, size):
            value._obj.value = int(attribute == 14 and hwnd in self.cloaked)
            return 0
        self.dock = win_dock.WinDock(lambda: self.handles, user=self.user,
                                     dwm=unittest.mock.Mock(DwmGetWindowAttribute=cloak))
        self.user.rects = {11: (1600, 0, 1920, 1040), 22: (800, 200, 1500, 900)}

    def made(self):
        def make():
            self.dock._tab = 99
        return unittest.mock.patch.object(self.dock, "_make", side_effect=make)

    def test_the_pointer_is_on_the_sidebar_or_the_chat_card_within_a_pixel(self):
        user = self.user
        for cursor, inside in (((1700, 500), True), ((1599, 500), True), ((1598, 500), False),
                               ((1000, 500), True), ((1550, 500), False), ((1920, 1040), True), ((1921, 500), False)):
            user.cursor = cursor
            self.assertEqual(self.dock.sample(), (inside, False, False), cursor)
        user.hidden.add(22)                                       # the chat card is closed
        user.cursor = (1000, 500)
        self.assertEqual(self.dock.sample()[0], False)
        user.buttons = {0x02}
        self.assertEqual(self.dock.sample(), (False, True, False))
        user.iconic.add(11)                                       # minimized: not on the screen, not left
        self.assertEqual(self.dock.sample()[0], None)
        user.iconic.clear()
        user.hidden.clear()
        user.buttons = set()
        self.handles = [None, 22]                                 # the sidebar not made yet, the chat card is
        self.assertEqual(self.dock.sample(), (None, False, False))
        user.GetCursorPos = lambda point: False                   # a secure desktop: nothing seen at all
        self.assertIsNone(self.dock.sample())

    def test_a_window_of_another_application_in_front_of_them_is_not_inside(self):
        user = self.user
        user.rects[55] = (0, 0, 1920, 1040)                       # a maximized editor over the chat card
        user.front_first = [11, 55, 22]                           # the sidebar is on top, the chat card is not
        for cursor, inside in (((1000, 500), False), ((799, 500), False), ((1700, 500), True), ((1599, 500), True)):
            user.cursor = cursor
            self.assertEqual(self.dock.sample()[0], inside, cursor)
        user.front_first = [55, 11, 22]                           # the sidebar unpinned and covered too
        user.cursor = (1700, 500)
        self.assertIs(self.dock.sample()[0], False)
        # In front again: the chat card, its WebView's window (a child) or a list it opened (owned) is inside.
        user.front_first = [23, 24, 11, 22, 55]
        user.rects[23], user.rects[24] = (800, 260, 1500, 900), (900, 400, 1100, 700)
        user.roots = {23: 22, 24: 22}
        for cursor in ((1000, 500), (850, 300), (799, 500), (1000, 230)):
            user.cursor = cursor
            self.assertIs(self.dock.sample()[0], True, cursor)
        user.roots = {}                                           # a window of another application, though
        user.cursor = (1000, 500)
        self.assertIs(self.dock.sample()[0], False)

    def test_the_tab_is_shown_on_top_without_activation_in_physical_pixels(self):
        user = self.user
        user.dpi = 144
        with self.made():
            self.dock.tab([1276, 0, 4, 752])
            self.dock.tab([1276, 0, 4, 752])                      # where it is already: nothing to do
        self.assertEqual(user.calls, [("pos", 99, -1, 1914, 0, 6, 1128, 0x50)])
        user.rects[99] = (1914, 0, 1920, 1128)
        user.cursor = (1919, 600)
        self.assertEqual(self.dock.sample()[2], True)
        user.cursor = (1912, 600)
        self.assertEqual(self.dock.sample()[2], False)
        self.dock.tab(None)
        self.assertEqual(user.calls[-1], ("show", 99, 0))
        user.cursor = (1919, 600)
        self.assertEqual(self.dock.sample()[2], False)            # hidden: not on it
        self.dock.tab(None)
        self.assertEqual(len(user.calls), 2)

    def test_a_full_screen_window_in_front_hides_the_tab_meanwhile(self):
        user = self.user
        with self.made():
            self.dock.tab([1916, 0, 4, 1040])
        user.rects[99] = (1916, 0, 1920, 1040)
        user.cursor = (1918, 500)
        user.front, user.rects[55] = 55, (0, 0, 1920, 1080)       # a video in full screen on its display
        self.assertEqual(self.dock.sample()[2], False)
        self.assertEqual(user.calls[-1], ("show", 99, 0))
        for front_class, pid, rect, zoomed, style in (
                ("WorkerW", 4242, (0, 0, 1920, 1080), False, 0x14000000),                # the desktop
                ("Chrome_WidgetWin_1", self.module.os.getpid(), (0, 0, 1920, 1080), False, 0x14000000),   # ours
                ("Chrome_WidgetWin_1", 4242, (0, 0, 1920, 1040), False, 0x14000000),     # not all of it
                ("Chrome_WidgetWin_1", 4242, (-8, -8, 1928, 1088), True, 0x15CF0000),    # maximized, auto-hide taskbar
                ("Chrome_WidgetWin_1", 4242, (0, 0, 1920, 1080), True, 0x95000000),      # maximized, drawing its own bar
                ("Chrome_WidgetWin_1", 4242, (-8, -8, 1928, 1088), False, 0x14CF0000)):  # as large, with a title bar
            user.front_class, user.front_pid, user.rects[55], user.styles[55] = front_class, pid, rect, style
            if zoomed:
                user.zoomed.add(55)
            user.calls.clear()
            self.assertEqual(self.dock.sample()[2], True, (front_class, rect))
            self.assertEqual(user.calls, [("pos", 99, -1, 1916, 0, 4, 1040, 0x50)])
            user.rects[55], user.styles[55] = (0, 0, 1920, 1080), 0x14000000
            user.front_class, user.front_pid = "Chrome_WidgetWin_1", 4242
            user.zoomed.clear()
            self.assertEqual(self.dock.sample()[2], False)        # covered again
        for hide in (self.cloaked.add, user.hidden.add):        # out of sight (Start or search closed): no
            hide(55)
            self.assertEqual(self.dock.sample()[2], True)
            self.cloaked.clear()
            user.hidden.clear()
            self.assertEqual(self.dock.sample()[2], False)
        user.monitors[55] = 8                                    # full screen on another display
        self.assertEqual(self.dock.sample()[2], True)
        self.assertTrue(self.dock._full_screen(any_display=True))  # still suppress a new-mail popup

    def test_a_tab_that_cannot_be_made_is_said(self):
        with unittest.mock.patch.object(self.dock, "_make"):          # its thread could not make the window
            self.assertIs(self.dock.tab([1916, 0, 4, 1040]), False)
        self.assertIs(self.dock.tab(None), True)
        with self.made():
            self.assertIs(self.dock.tab([1916, 0, 4, 1040]), True)

    def test_a_new_theme_gives_the_tab_its_colour_at_once(self):
        user, gdi = self.user, unittest.mock.Mock()
        gdi.CreateSolidBrush.side_effect = [701, 702]
        self.dock._gdi = gdi
        self.dock.recolor(0x00FAA560)                             # not made yet: made in that colour
        self.assertEqual((self.dock.color, user.calls, gdi.mock_calls), (0x00FAA560, [], []))
        with self.made():
            self.dock.tab([1916, 0, 4, 1040])
        user.calls.clear()
        self.dock.recolor(0x00FAA560)                             # the same: nothing to do
        self.dock.recolor(0x00EB6325)
        self.assertEqual(user.calls, [("class", 99, -10, 701), ("paint", 99, None, True)])
        gdi.CreateSolidBrush.assert_called_once_with(0x00EB6325)
        gdi.DeleteObject.assert_called_once_with(500)             # the brush it had goes
        self.assertEqual(self.dock.color, 0x00EB6325)
        # A brush that cannot be made, or is not taken, changes nothing: the same theme again tries again.
        user.calls.clear()
        gdi.reset_mock()
        gdi.CreateSolidBrush.side_effect = [0, 703, 704]
        self.dock.recolor(0x00FAA560)
        self.assertEqual((self.dock.color, user.calls), (0x00EB6325, []))
        user.refuse_brush = True
        self.dock.recolor(0x00FAA560)
        self.assertEqual((self.dock.color, user.calls), (0x00EB6325, [("class", 99, -10, 703)]))
        gdi.DeleteObject.assert_called_once_with(703)             # not taken: not left behind
        user.refuse_brush = False
        self.dock.recolor(0x00FAA560)
        self.assertEqual((self.dock.color, user.calls[-1]), (0x00FAA560, ("paint", 99, None, True)))
        gdi.DeleteObject.assert_called_with(701)                  # the brush it had then

    def test_a_quiet_show_does_not_activate(self):
        user = self.user
        self.module.show_quietly(77, user)
        user.topmost.add(78)
        self.module.show_quietly(78, user)
        self.assertEqual(user.calls, [("show", 77, 4), ("pos", 77, -1, 0, 0, 0, 0, 0x13),
                                      ("pos", 77, -2, 0, 0, 0, 0, 0x13),
                                      ("show", 78, 4), ("pos", 78, -1, 0, 0, 0, 0, 0x13)])


class _Point:
    def __init__(self, x, y):
        self.x, self.y = x, y


class _Frame:
    def __init__(self, x, y, width, height):
        self.origin, self.size = _Point(x, y), unittest.mock.Mock(width=width, height=height)


class _Native:
    def __init__(self, frame, visible=True, number=0):
        self._frame, self.visible, self.mini, self.number, self.space = frame, visible, False, number, True

    def frame(self):
        return self._frame

    def windowNumber(self):
        return self.number

    def isOnActiveSpace(self):
        return self.space

    def isVisible(self):
        return self.visible

    def isMiniaturized(self):
        return self.mini


class _Panel(_Native):
    def __init__(self):
        super().__init__(_Frame(0, 0, 1, 1), visible=False)
        self.calls, self.on_space = [], True

    def __getattr__(self, name):
        if name.endswith("_"):
            return lambda *args: self.calls.append((name, *args))
        raise AttributeError(name)

    def setFrame_display_(self, frame, display):
        (x, y), (width, height) = frame
        self._frame = _Frame(x, y, width, height)
        self.calls.append(("setFrame_display_", frame, display))

    def orderFrontRegardless(self):
        self.visible = True
        self.calls.append(("orderFrontRegardless",))

    def orderOut_(self, sender):
        self.visible = False
        self.calls.append(("orderOut_", sender))

    def isOnActiveSpace(self):
        return self.on_space


class MacDockTests(unittest.TestCase):
    def setUp(self):
        import sys
        from types import SimpleNamespace as NS
        from swall import mac_dock
        self.panel = _Panel()
        self.pointer, self.buttons = _Point(0, 0), 0
        self.made = []

        def panel_init(*args):
            self.made.append(args)
            return self.panel
        def front(point, below):
            self.assertEqual(below, 0)
            for native in self.front_first:
                f = native.frame()
                if f.origin.x <= point[0] < f.origin.x + f.size.width and f.origin.y <= point[1] < f.origin.y + f.size.height:
                    return native.windowNumber()
            return 0
        self.appkit = NS(
            NSEvent=NS(mouseLocation=lambda: self.pointer, pressedMouseButtons=lambda: self.buttons),
            NSWindow=NS(windowNumberAtPoint_belowWindowWithWindowNumber_=front),
            NSScreen=NS(screens=lambda: [NS(frame=lambda: _Frame(0, 0, 1440, 900))]),
            NSPanel=NS(alloc=lambda: NS(initWithContentRect_styleMask_backing_defer_=panel_init)),
            NSColor=NS(colorWithSRGBRed_green_blue_alpha_=lambda *rgba: ("color", rgba)),
            NSWindowStyleMaskBorderless=0, NSWindowStyleMaskNonactivatingPanel=1 << 7, NSBackingStoreBuffered=2)
        patcher = unittest.mock.patch.dict(sys.modules, {"AppKit": self.appkit})
        patcher.start()
        self.addCleanup(patcher.stop)
        # AppKit frames: origin at the primary display's bottom-left. The sidebar on the right, the chat card left.
        self.drawer = NS(native=_Native(_Frame(1120, 25, 320, 850), number=41))
        self.chat = NS(native=_Native(_Frame(300, 100, 640, 700), number=42))
        self.front_first = [self.drawer.native, self.chat.native]
        self.dock = mac_dock.MacDock(lambda: (self.drawer, self.chat), call_after=lambda fn: fn())

    def test_the_pointer_is_compared_in_appkit_coordinates(self):
        for (x, y), inside in (((1200, 400), True), ((1119, 400), True), ((1118, 400), False),
                               ((500, 500), True), ((1000, 50), False)):
            self.pointer = _Point(x, y)
            self.assertEqual(self.dock.sample(), (inside, False, False), (x, y))
        self.chat.native.visible = False
        self.pointer = _Point(500, 500)
        self.assertEqual(self.dock.sample()[0], False)
        self.buttons = 1
        self.assertEqual(self.dock.sample()[1], True)
        self.drawer.native.mini = True
        self.assertIsNone(self.dock.sample()[0])
        self.drawer.native.mini = False
        self.drawer.native.space = False                          # on another space: not on the screen either
        self.assertIsNone(self.dock.sample()[0])
        self.drawer.native.space = True
        self.chat.native.visible = True
        native, self.drawer.native = self.drawer.native, None     # not made yet; the chat card is
        self.assertIsNone(self.dock.sample()[0])
        self.drawer.native = native
        # Another application's window in front of the chat card: the pointer on it is away.
        self.front_first = [_Native(_Frame(0, 0, 1440, 875), number=7), native, self.chat.native]
        self.assertIs(self.dock.sample()[0], False)
        self.pointer = _Point(1200, 400)
        self.assertIs(self.dock.sample()[0], False)
        self.front_first = [native, self.front_first[0], self.chat.native]   # the sidebar on top of it
        self.assertIs(self.dock.sample()[0], True)
        self.pointer = _Point(1119, 400)                          # within a point of it
        self.assertIs(self.dock.sample()[0], True)
        self.chat = None
        self.drawer.native = None
        self.assertIsNone(self.dock.sample()[0])

    def test_the_tab_is_a_non_activating_panel_that_stays_out_of_full_screen_spaces(self):
        self.dock.tab([1436, 25, 4, 875])                         # pywebview's coordinates, from the top-left
        (rect, style, backing, defer), = self.made
        self.assertTrue(style & (1 << 7))
        names = [call[0] for call in self.panel.calls]
        self.assertIn(("setLevel_", 25), self.panel.calls)
        self.assertIn(("setHidesOnDeactivate_", False), self.panel.calls)
        self.assertNotIn("setCollectionBehavior_", names)        # no NSWindowCollectionBehaviorFullScreenAuxiliary
        self.assertIn(("setFrame_display_", ((1436, 0), (4, 875)), True), self.panel.calls)
        self.assertEqual(names[-1], "orderFrontRegardless")
        self.dock.tab([1436, 25, 4, 875])                         # the same place two seconds later
        self.assertEqual([call[0] for call in self.panel.calls], names)
        self.pointer = _Point(1438, 400)
        self.assertEqual(self.dock.sample()[2], True)
        self.panel.on_space = False                               # another application's full-screen space
        self.assertEqual(self.dock.sample()[2], False)
        self.panel.on_space = True
        self.dock.tab(None)
        self.assertEqual(self.panel.calls[-1], ("orderOut_", None))
        self.assertEqual(self.dock.sample()[2], False)
        self.assertEqual(len(self.made), 1)

    def test_a_new_theme_gives_the_tab_its_colour_at_once(self):
        self.dock.recolor((0.376, 0.647, 0.98))                   # not made yet: made in that colour
        self.dock.tab([1436, 25, 4, 875])
        self.assertIn(("setBackgroundColor_", ("color", (0.376, 0.647, 0.98, 1.))), self.panel.calls)
        self.panel.calls.clear()
        self.dock.recolor((0.376, 0.647, 0.98))                   # the same: nothing to do
        self.assertEqual(self.panel.calls, [])
        self.dock.recolor((0.145, 0.388, 0.922))
        self.assertEqual(self.panel.calls, [("setBackgroundColor_", ("color", (0.145, 0.388, 0.922, 1.)))])

    def test_a_panel_that_cannot_be_made_is_said(self):
        def broken(*args):
            raise ValueError("no panel")
        self.appkit.NSPanel.alloc = broken
        self.assertIs(self.dock.tab([1436, 25, 4, 875]), False)
        self.assertIs(self.dock.tab(None), True)

    def test_a_main_thread_that_does_not_answer_counts_as_nothing_seen(self):
        from swall import mac_dock
        dock = mac_dock.MacDock(lambda: (self.drawer, self.chat), call_after=lambda fn: None)
        with unittest.mock.patch.object(mac_dock, "STEP_TIMEOUT", 0.01):
            self.assertIsNone(dock.sample())



if __name__ == "__main__":
    unittest.main()
