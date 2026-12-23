"""Sidebar and chat card placement in logical pixels (pure geometry, every platform)."""
import unittest

from swall import placement

# A 1280 x 800 primary display with a 48 px taskbar at the bottom, and a 1920 x 1080 display to
# its left whose taskbar is on its right-hand side.
PRIMARY = ((0, 0, 1280, 800), (0, 0, 1280, 752))
LEFT = ((-1920, -100, 0, 980), (-1920, -100, -60, 980))
DISPLAYS = [PRIMARY, LEFT]
MINIMUM = (480, 520)


class PlacementTests(unittest.TestCase):
    def test_docked_sidebar_fills_its_edge_of_the_work_area_without_a_gap(self):
        self.assertEqual(placement.docked(PRIMARY[1]), [960, 0, 320, 752])
        self.assertEqual(placement.docked(PRIMARY[1], "left"), [0, 0, 320, 752])
        self.assertEqual(placement.docked(LEFT[1]), [-380, -100, 320, 1080])          # against its taskbar
        self.assertEqual(placement.docked(LEFT[1], "left"), [-1920, -100, 320, 1080])
        self.assertEqual(placement.docked((0, 0, 200, 20)), [0, 0, 200, 20])
        self.assertEqual(placement.docked(PRIMARY[1], "up"), [960, 0, 320, 752])      # anything else is the right

    def test_hide_requires_a_right_snap_and_the_pointer_at_the_display_edge(self):
        right = placement.snap([960, 0, 320, 752], DISPLAYS)
        self.assertTrue(placement.hide_on_drop(right, 1278))
        self.assertTrue(placement.hide_on_drop(right, 1279))
        self.assertFalse(placement.hide_on_drop(right, 1277))
        self.assertFalse(placement.hide_on_drop(right, None))
        native = {PRIMARY[0]: 1920}   # at 150% use two screen pixels, not three
        self.assertFalse(placement.hide_on_drop(right, 1917, native))
        self.assertTrue(placement.hide_on_drop(right, 1918, native))
        self.assertFalse(placement.hide_on_drop(right, 1919, {}))
        left = placement.snap([-1920, 0, 320, 752], DISPLAYS)
        self.assertFalse(placement.hide_on_drop(left, -1920))
        self.assertFalse(placement.hide_on_drop(left, -1))
        self.assertFalse(placement.hide_on_drop(placement.snap([500, 0, 320, 752], DISPLAYS), 1279))

    def test_hide_uses_display_bounds_even_with_a_right_taskbar(self):
        rect = [-380, 0, 320, 752]
        right = placement.snap(rect, [LEFT])
        self.assertFalse(placement.hide_on_drop(right, -60))
        self.assertTrue(placement.hide_on_drop(right, -2))
        self.assertFalse(placement.hide_on_drop(placement.snap(rect, DISPLAYS), -1))   # inner edge

    def test_window_belongs_to_the_display_showing_most_of_it_else_the_nearest(self):
        self.assertIs(placement.monitor_of([1100, 40, 320, 700], DISPLAYS), PRIMARY)   # partly off the right
        self.assertIs(placement.monitor_of([-200, 0, 320, 700], DISPLAYS), LEFT)
        self.assertIs(placement.monitor_of([-5000, 0, 100, 100], DISPLAYS), LEFT)
        self.assertIs(placement.monitor_of([3000, 3000, 100, 100], DISPLAYS), PRIMARY)

    def test_release_within_eight_pixels_of_either_edge_docks_there(self):
        self.assertIsNone(placement.snap([752 + 200 - 320, 300, 320, 400], DISPLAYS))   # 328 px from the right
        self.assertIsNone(placement.snap([1280 - 320 - 9, 300, 320, 400], DISPLAYS))
        self.assertEqual(placement.snap([1280 - 320 - 8, 300, 320, 400], DISPLAYS), (PRIMARY, "right"))
        self.assertEqual(placement.snap([960, 0, 320, 752], DISPLAYS), (PRIMARY, "right"))     # put back
        self.assertEqual(placement.snap([959, 100, 320, 752], DISPLAYS), (PRIMARY, "right"))   # dragged along it
        self.assertEqual(placement.snap([1100, 300, 320, 400], DISPLAYS), (PRIMARY, "right"))  # past the edge
        # The left display's left edge is an outer one, mirrored.
        self.assertIsNone(placement.snap([-1920 + 9, 300, 320, 400], DISPLAYS))
        self.assertEqual(placement.snap([-1920 + 8, 300, 320, 400], DISPLAYS), (LEFT, "left"))
        self.assertEqual(placement.snap([-2000, 300, 320, 400], DISPLAYS), (LEFT, "left"))    # past the edge
        alone = [PRIMARY]
        self.assertEqual(placement.snap([3, 100, 320, 500], alone), (PRIMARY, "left"))
        self.assertEqual(placement.snap([0, 0, 320, 752], alone), (PRIMARY, "left"))
        self.assertIsNone(placement.snap([9, 100, 320, 500], alone))
        # Near both edges of a narrow work area: the nearer one.
        narrow = [((0, 0, 330, 500), (0, 0, 330, 500))]
        self.assertEqual(placement.snap([2, 0, 320, 500], narrow)[1], "left")
        self.assertEqual(placement.snap([9, 0, 320, 500], narrow)[1], "right")

    def test_inner_edges_never_dock(self):
        # The left display's work area ends at its taskbar, 60 px before the display edge, but the primary
        # display continues to its right; the primary display's left edge has the left display beside it.
        self.assertIsNone(placement.snap([-60 - 320, 300, 320, 400], DISPLAYS))
        self.assertIsNone(placement.snap([0, 300, 320, 400], DISPLAYS))
        self.assertIsNone(placement.snap([-8, 300, 320, 400], DISPLAYS))
        self.assertEqual(placement.outer_sides(PRIMARY, DISPLAYS), {"right"})
        self.assertEqual(placement.outer_sides(LEFT, DISPLAYS), {"left"})

    def test_an_edge_is_inner_where_a_display_continues_beside_its_work_area(self):
        beside = ((1280, 400, 2560, 1200), (1280, 400, 2560, 1152))     # beside the lower part of the work area
        self.assertEqual(placement.outer_sides(PRIMARY, [PRIMARY, beside]), {"left"})
        self.assertIsNone(placement.snap([960, 20, 320, 300], [PRIMARY, beside]))   # it would fill the edge
        below = ((1280, 752, 2560, 1552), (1280, 752, 2560, 1504))      # only beside the taskbar
        self.assertEqual(placement.snap([960, 20, 320, 300], [PRIMARY, below]), (PRIMARY, "right"))
        # Stacked above or below: both sides stay outer.
        above = ((0, -1080, 1920, 0), (0, -1080, 1920, -40))
        self.assertEqual(placement.outer_sides(PRIMARY, [PRIMARY, above]), {"left", "right"})
        self.assertEqual(placement.outer_sides(above, [PRIMARY, above]), {"left", "right"})
        self.assertEqual(placement.snap([2, 20, 320, 300], [PRIMARY, above]), (PRIMARY, "left"))

    def test_docked_place_follows_the_display_or_floats_where_its_side_is_no_longer_outer(self):
        self.assertEqual(placement.docked_on([0, 0, 1280, 800], "right", DISPLAYS),
                         ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        self.assertEqual(placement.docked_on([-1920, -100, 0, 980], "left", DISPLAYS),
                         ([-1920, -100, 320, 1080], [-1920, -100, 0, 980], "left"))
        # Unplugged: the primary display, at the same side if that is outer, else floating where it would dock.
        self.assertEqual(placement.docked_on([1280, 0, 2560, 1024], "right", DISPLAYS),
                         ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        self.assertEqual(placement.docked_on([1280, 0, 2560, 1024], "left", DISPLAYS),
                         ([0, 0, 320, 752], None, "left"))
        # A display added beside it.
        self.assertEqual(placement.docked_on([-1920, -100, 0, 980], "right", DISPLAYS),
                         ([-380, -100, 320, 1080], None, "right"))
        self.assertEqual(placement.docked_on(None, None, DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))

    def test_docked_display_is_found_again_or_falls_back_to_the_primary(self):
        self.assertIs(placement.find([-1920, -100, 0, 980], DISPLAYS), LEFT)
        self.assertIs(placement.find([-2560, -100, 0, 1340], DISPLAYS), LEFT)     # resolution changed
        self.assertIs(placement.find([1280, 0, 2560, 1024], DISPLAYS), PRIMARY)   # unplugged
        for broken in (None, "x", [1, 2, 3], [0, 0, True, 4]):
            self.assertIs(placement.find(broken, DISPLAYS), PRIMARY)

    def test_restored_window_needs_its_top_bar_on_a_work_area(self):
        self.assertEqual(placement.restore([-900, 200, 320, 700], DISPLAYS), [-900, 200, 320, 700])
        self.assertEqual(placement.restore([1160, 700, 640, 720], DISPLAYS), [1160, 700, 640, 720])  # 120 x 40 left
        self.assertIsNone(placement.restore([1161, 700, 640, 720], DISPLAYS))
        self.assertIsNone(placement.restore([100, 713, 640, 720], DISPLAYS))     # under the taskbar
        self.assertIsNone(placement.restore([100, -1, 640, 720], DISPLAYS))
        self.assertIsNone(placement.restore([3000, 100, 640, 720], DISPLAYS))
        for broken in (None, [1, 2, 3], [0, 0, 0, 10], [0, 0, 10, -1], [0.5, 0, 10, 10], [False, 0, 10, 10]):
            self.assertIsNone(placement.restore(broken, DISPLAYS))

    def test_window_larger_than_its_work_area_shrinks_into_it(self):
        self.assertEqual(placement.restore([200, 100, 1400, 900], DISPLAYS), [0, 0, 1280, 752])
        self.assertEqual(placement.restore([600, 300, 900, 600], DISPLAYS), [600, 300, 900, 600])
        self.assertEqual(placement.restore([100, 100, 1400, 600], DISPLAYS, minimum=(1300, 520)),
                         [0, 100, 1300, 600])

    def test_floating_sidebar_is_cut_to_the_height_of_its_work_area(self):
        self.assertEqual(placement.floating([500, 300, 320, 1052], DISPLAYS), [500, 300, 320, 752])
        self.assertEqual(placement.floating([500, 300, 320, 600], DISPLAYS), [500, 300, 320, 600])

    def test_floating_sidebar_keeps_its_top_bar_within_reach(self):
        self.assertEqual(placement.floating([600, 740, 320, 600], DISPLAYS), [600, 712, 320, 600])   # under the taskbar
        self.assertEqual(placement.floating([-40, -30, 320, 600], DISPLAYS), [-40, 0, 320, 600])    # above both
        self.assertEqual(placement.floating([1200, 100, 320, 600], DISPLAYS), [1160, 100, 320, 600])  # 80 px left
        self.assertEqual(placement.floating([-1990, 100, 320, 600], DISPLAYS), [-1990, 100, 320, 600])  # 250 px left

    def test_sidebar_opens_where_it_was_left(self):
        self.assertEqual(placement.sidebar({}, DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        docked = {"drawer_docked": {"monitor": [-1920, -100, 0, 980], "side": "left"}, "drawer_bounds": [5, 5, 320, 700]}
        self.assertEqual(placement.sidebar(docked, DISPLAYS),
                         ([-1920, -100, 320, 1080], [-1920, -100, 0, 980], "left"))
        right = {"drawer_docked": {"monitor": [0, 0, 1280, 800], "side": "right"}}
        self.assertEqual(placement.sidebar(right, DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        # Saved before there were sides: the right one. On the left display that is an inner edge: it floats.
        older = {"drawer_docked": {"monitor": [0, 0, 1280, 800]}}
        self.assertEqual(placement.sidebar(older, DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        inner = {"drawer_docked": {"monitor": [-1920, -100, 0, 980]}, "drawer_bounds": [5, 5, 320, 700]}
        self.assertEqual(placement.sidebar(inner, DISPLAYS), ([-380, -100, 320, 1080], None, "right"))
        gone = {"drawer_docked": {"monitor": [1280, 0, 2560, 1024]}}
        self.assertEqual(placement.sidebar(gone, DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        floating = {"drawer_docked": False, "drawer_bounds": [-900, 200, 320, 700]}
        self.assertEqual(placement.sidebar(floating, DISPLAYS), ([-900, 200, 320, 700], None, "right"))
        lost = {"drawer_docked": False, "drawer_bounds": [5000, 200, 320, 700]}
        self.assertEqual(placement.sidebar(lost, DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        # Floating, it keeps the side it was docked to last (drawer_side) for a later dock on the primary display;
        # its place lost, it docks there now. Where that side of the primary display is inner (the left here) it
        # goes where it went before there were sides: the right, docked, or floating there if that is inner, too.
        self.assertEqual(placement.sidebar(dict(floating, drawer_side="left"), DISPLAYS),
                         ([-900, 200, 320, 700], None, "left"))
        self.assertEqual(placement.sidebar(dict(lost, drawer_side="left"), [PRIMARY]),
                         ([0, 0, 320, 752], [0, 0, 1280, 800], "left"))
        self.assertEqual(placement.sidebar(dict(lost, drawer_side="left"), DISPLAYS),
                         ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))
        between = DISPLAYS + [((1280, 0, 2560, 1024), (1280, 0, 2560, 984))]
        for side in ("left", "right"):
            self.assertEqual(placement.sidebar(dict(lost, drawer_side=side), between),
                             ([960, 0, 320, 752], None, "right"))
        for side in ("up", None, 3):
            self.assertEqual(placement.sidebar(dict(floating, drawer_side=side), DISPLAYS)[2], "right")
        docked_left = dict(docked, drawer_side="right")   # docked, drawer_docked says the side
        self.assertEqual(placement.sidebar(docked_left, DISPLAYS)[2], "left")
        for value in (True, None, "right", {"monitor": "x"}, {"monitor": [0, 0, 1280, 800], "side": "up"}):
            self.assertEqual(placement.sidebar({"drawer_docked": value, "drawer_bounds": [-900, 200, 320, 700]},
                                               DISPLAYS), ([960, 0, 320, 752], [0, 0, 1280, 800], "right"))

    def test_chat_card_opens_where_it_was_left(self):
        docked = [946, 14, 320, 724]
        kept = {"chat_bounds": [-1500, 300, 900, 600], "chat_size": [810, 654]}
        self.assertEqual(placement.chat(kept, DISPLAYS, docked, MINIMUM), [-1500, 300, 900, 600])
        large = {"chat_bounds": [100, 40, 1600, 900]}                     # its display became smaller
        self.assertEqual(placement.chat(large, DISPLAYS, docked, MINIMUM), [0, 0, 1280, 752])
        lost = {"chat_bounds": [3000, 300, 900, 600], "chat_size": [810, 654]}   # that display is gone
        self.assertEqual(placement.chat(lost, DISPLAYS, docked, MINIMUM), [16, 76, 900, 600])  # its size kept
        for bad in ([1, 2, 3], [0, 0, 0, 600], "[0, 0, 640, 720]", [0.5, 0, 640, 720]):
            self.assertEqual(placement.chat({"chat_bounds": bad}, DISPLAYS, docked, MINIMUM), [146, 16, 640, 720])

    def test_chat_card_first_opens_beside_the_sidebar_on_its_display(self):
        self.assertEqual(placement.chat({}, DISPLAYS, [946, 14, 320, 724], MINIMUM), [146, 16, 640, 720])
        self.assertEqual(placement.chat({}, DISPLAYS, [14, 14, 320, 724], MINIMUM), [494, 16, 640, 720])
        self.assertEqual(placement.chat({}, DISPLAYS, [-900, 200, 320, 700], MINIMUM), [-1737, 80, 640, 720])
        # The size kept before positions were: cut to the free span beside the sidebar.
        self.assertEqual(placement.chat({"chat_size": [810, 654]}, DISPLAYS, [946, 14, 320, 724], MINIMUM),
                         [61, 49, 810, 654])
        self.assertEqual(placement.chat({"chat_size": [810, 654]}, DISPLAYS, [700, 14, 320, 724], MINIMUM),
                         [0, 49, 686, 654])
        for bad in ([810], [True, 654], [810, 0], "810x654", None):
            self.assertEqual(placement.chat({"chat_size": bad}, DISPLAYS, [946, 14, 320, 724], MINIMUM),
                             [146, 16, 640, 720])
        # No room for the minimum on either side: the minimum width against the edge of the wider side,
        # so the close button (22 to 52 px from the card's right end) stays clear of the sidebar.
        self.assertEqual(placement.chat({}, DISPLAYS, [480, 100, 320, 600], MINIMUM), [0, 16, 480, 720])
        for work, sidebar, card in (((0, 0, 800, 500), [466, 14, 320, 472], [0, 0, 480, 520]),
                                    ((0, 0, 819, 566), [485, 14, 320, 538], [0, 0, 480, 566]),
                                    ((0, 0, 800, 500), [14, 14, 320, 472], [320, 0, 480, 520])):
            self.assertEqual(placement.chat({}, [(work, work)], sidebar, MINIMUM), card)
            close = card[0] + card[2] - 52, card[0] + card[2] - 22
            self.assertTrue(close[1] <= sidebar[0] or close[0] >= sidebar[0] + sidebar[2], (card, sidebar))


if __name__ == "__main__":
    unittest.main()
