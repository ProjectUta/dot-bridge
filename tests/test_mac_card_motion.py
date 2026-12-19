"""MacWindowMotion with a stand-in NSWindow, main queue and clock (runs on every platform)."""
import sys
import types
import unittest
from unittest.mock import patch

from swall import mac_card_motion
from swall.mac_card_motion import MacWindowMotion


class Rect:
    def __init__(self, x, y, w, h):
        self.origin = types.SimpleNamespace(x=x, y=y)
        self.size = types.SimpleNamespace(width=w, height=h)


class Screen:
    def __init__(self, x, y, w, h):
        self._frame = Rect(x, y, w, h)

    def frame(self):
        return self._frame


class Native:
    def __init__(self, x, y, w, h, screen):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.alpha = 1.
        self._screen = screen
        self.behavior = None
        self._level = 0
        self.log = []
        self.miniaturized = False

    def level(self):
        return self._level

    def setLevel_(self, level):
        self._level = level
        self.log.append(("level", level))

    def frame(self):
        return Rect(self.x, self.y, self.w, self.h)

    def screen(self):
        return self._screen

    def setFrameOrigin_(self, point):
        self.x, self.y = point
        self.log.append(("origin", point))

    def setAlphaValue_(self, alpha):
        self.alpha = alpha
        self.log.append(("alpha", alpha))

    def setAnimationBehavior_(self, value):
        self.behavior = value

    def setFrame_display_(self, frame, display):
        (self.x, self.y), (self.w, self.h) = frame
        self.log.append(("frame", frame))

    def isMiniaturized(self):
        return self.miniaturized

    def deminiaturize_(self, sender):
        self.miniaturized = False
        self.log.append(("deminiaturize", sender))

    def miniaturize_(self, sender):
        self.miniaturized = True
        self.log.append(("miniaturize", sender))


class Clock:
    def __init__(self):
        self.now = 0.

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def appkit(screens, reduce=False):
    workspace = types.SimpleNamespace(accessibilityDisplayShouldReduceMotion=lambda: reduce)
    return types.SimpleNamespace(
        NSScreen=types.SimpleNamespace(screens=lambda: screens, mainScreen=lambda: screens[0]),
        NSWorkspace=types.SimpleNamespace(sharedWorkspace=lambda: workspace))


class MacWindowMotionTests(unittest.TestCase):
    def setUp(self):
        self.screen = Screen(0, 0, 1440, 900)
        self.native = Native(1100, 40, 320, 800, self.screen)
        self.clock = Clock()
        self.queue = []
        self.motion = self.make("drawer", self.native)
        self.use_appkit([self.screen])

    def make(self, name, native):
        window = types.SimpleNamespace(native=native)
        self.later = []
        return MacWindowMotion(window, name, call_after=lambda fn: fn(), clock=self.clock, sleep=self.clock.sleep,
                               call_later=lambda delay, fn: self.later.append((delay, fn)))

    def use_appkit(self, screens, reduce=False):
        patcher = patch.dict(sys.modules, {"AppKit": appkit(screens, reduce)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_frames(self, motion, opened, stop_after=None):
        frames = motion.frames(opened)
        count = 0
        try:
            while True:
                next(frames)
                count += 1
                if stop_after is not None and count >= stop_after:
                    return None
        except StopIteration as done:
            return done.value

    def test_drawer_opens_from_past_the_right_edge_and_closes_back(self):
        self.motion.conceal()
        self.assertEqual((self.native.alpha, self.native.behavior), (0., mac_card_motion.NSWindowAnimationBehaviorNone))
        timing = self.run_frames(self.motion, True)
        first_origin = next(v for k, v in self.native.log if k == "origin")
        self.assertEqual(first_origin, (1440, 40))           # entry: just past the display edge
        self.assertEqual((self.native.x, self.native.y, self.native.alpha), (1100, 40, 1.))
        self.assertEqual(timing["frames"], 31)                # 500 ms at 60 Hz, both ends included
        self.assertEqual(timing["mean"], 16.7)
        self.motion.settle()
        self.assertIsNone(self.motion.origin)
        timing = self.run_frames(self.motion, False)
        self.assertEqual((self.native.x, self.native.alpha), (1440, 0.))
        self.assertEqual(timing["frames"], 19)                # 300 ms
        self.motion.settle()                                  # Card orders out first, then settles
        self.assertEqual((self.native.x, self.native.y, self.native.alpha), (1100, 40, 1.))

    def test_reversal_continues_from_the_last_applied_pose(self):
        self.motion.conceal()
        self.run_frames(self.motion, True, stop_after=10)
        halfway = self.motion.progress
        self.assertTrue(0 < halfway < 1)
        x = self.native.x
        self.native.log.clear()
        self.run_frames(self.motion, False)
        first = next(v for k, v in self.native.log if k == "origin")
        self.assertEqual(first[0], x)                         # no jump back to an end pose
        self.assertEqual((self.native.x, self.native.alpha), (1440, 0.))
        self.motion.settle()
        self.assertEqual((self.native.x, self.native.alpha), (1100, 1.))

    def test_reduce_motion_fades_in_place(self):
        self.use_appkit([self.screen], reduce=True)
        self.motion.conceal()
        timing = self.run_frames(self.motion, True)
        self.assertTrue(all(v == (1100, 40) for k, v in self.native.log if k == "origin"))
        self.assertEqual(timing["frames"], 13)                # 200 ms fade
        self.assertEqual(self.native.alpha, 1.)

    def test_display_to_the_right_limits_the_drawer_travel(self):
        self.use_appkit([self.screen, Screen(1440, 0, 1920, 1080)])
        self.motion.conceal()
        self.run_frames(self.motion, True)
        first = next(v for k, v in self.native.log if k == "origin")
        self.assertEqual(first, (1100 + mac_card_motion.NEIGHBOUR_TRAVEL, 40))

    def test_floating_drawer_fades_in_place_with_a_short_slide(self):
        self.motion.docked = lambda: False
        self.motion.conceal()
        self.run_frames(self.motion, True)
        first = next(v for k, v in self.native.log if k == "origin")
        self.assertEqual(first, (1100 + mac_card_motion.FLOAT_TRAVEL, 40))
        self.motion.settle()
        self.motion.docked = lambda: True                     # docked again: past the display edge
        self.native.log.clear()
        self.motion.conceal()
        self.run_frames(self.motion, True)
        self.assertEqual(next(v for k, v in self.native.log if k == "origin"), (1440, 40))

    def test_a_drawer_docked_on_the_left_slides_past_the_left_edge(self):
        self.native.x = 0
        self.motion.docked = lambda: "left"
        self.motion.conceal()
        self.run_frames(self.motion, True)
        self.assertEqual(next(v for k, v in self.native.log if k == "origin"), (-320, 40))   # just past the edge
        self.assertEqual((self.native.x, self.native.alpha), (0, 1.))
        self.motion.settle()
        self.run_frames(self.motion, False)
        self.assertEqual((self.native.x, self.native.alpha), (-320, 0.))
        self.motion.settle()
        self.use_appkit([self.screen, Screen(-1920, 0, 1920, 1080)])   # a display to the left
        self.native.log.clear()
        self.motion.conceal()
        self.run_frames(self.motion, True)
        first = next(v for k, v in self.native.log if k == "origin")
        self.assertEqual(first, (-mac_card_motion.NEIGHBOUR_TRAVEL, 40))
        self.use_appkit([self.screen, Screen(1440, 0, 1920, 1080)])    # one to the right does not matter here
        self.motion.settle()
        self.native.log.clear()
        self.motion.conceal()
        self.run_frames(self.motion, True)
        self.assertEqual(next(v for k, v in self.native.log if k == "origin"), (-320, 40))

    def test_order_front_shows_without_activating_on_the_main_thread(self):
        self.native.orderFrontRegardless = lambda: self.native.log.append(("front", None))
        self.motion.order_front()
        self.assertEqual(self.native.log, [("front", None)])

    def test_pin_changes_the_level_at_once_when_no_open_is_in_flight(self):
        self.motion.pin(True)
        self.assertEqual(self.native.level(), mac_card_motion.PINNED_LEVEL)
        self.motion.pin(False)
        self.assertEqual(self.native.level(), 0)

    def test_pinning_during_an_open_waits_for_the_space_switch(self):
        self.motion.conceal()                                 # unpinned: it opens at its own, normal level
        self.run_frames(self.motion, True, stop_after=3)
        self.motion.pin(True)
        self.assertEqual(self.native.level(), 0)              # not raised in the middle of the open
        self.run_frames(self.motion, True)
        self.motion.settle()
        for delay, rise in self.later:
            rise()
        self.assertEqual(self.native.level(), mac_card_motion.PINNED_LEVEL)

    def test_resting_frame_uses_top_left_coordinates_of_the_primary_display(self):
        self.assertEqual(self.motion.bounds(), [1100, 60, 320, 800])       # 900 - 40 - 800
        self.motion.place([200, 50, 320, 700])
        self.assertEqual((self.native.x, self.native.y, self.native.w, self.native.h), (200, 150, 320, 700))

    def test_minimized_window_comes_back_from_the_dock_before_it_is_shown(self):
        self.motion.deminiaturize()
        self.assertEqual(self.native.log, [])                 # not minimized: nothing to do
        self.native.miniaturized = True
        self.motion.deminiaturize()
        self.assertEqual((self.native.miniaturized, self.native.log), (False, [("deminiaturize", None)]))

    def test_minimize_button_sends_the_window_to_the_dock_on_the_main_thread(self):
        ran = []
        motion = MacWindowMotion(types.SimpleNamespace(native=self.native), "drawer",
                                 call_after=lambda fn: (ran.append(fn), fn()), clock=self.clock, sleep=self.clock.sleep)
        self.assertIs(motion.miniaturized(), False)
        motion.miniaturize()
        self.assertEqual((self.native.miniaturized, self.native.log), (True, [("miniaturize", None)]))
        motion.miniaturize()                                  # already in the Dock: nothing more
        self.assertEqual(self.native.log, [("miniaturize", None)])
        self.assertIs(motion.miniaturized(), True)
        self.assertEqual(len(ran), 4)                         # each step went through the main queue
        stalled = MacWindowMotion(types.SimpleNamespace(native=self.native), "drawer", call_after=lambda fn: None,
                                  clock=self.clock, sleep=self.clock.sleep)
        with patch.object(mac_card_motion, "STEP_TIMEOUT", 0.01):
            self.assertIsNone(stalled.miniaturized())         # unknown, not "in the Dock"

    def test_chat_card_rises_from_below_where_it_was_left(self):
        native = Native(300, 200, 640, 720, self.screen)
        motion = self.make("chat", native)
        motion.conceal()
        self.run_frames(motion, True)
        first = next(v for k, v in native.log if k == "origin")
        self.assertEqual(first, (300, 200 - mac_card_motion.CHAT_RISE))
        self.assertEqual((native.x, native.y, native.alpha), (300, 200, 1.))

    def test_timed_out_step_raises_and_never_applies_late(self):
        pending = []
        motion = MacWindowMotion(types.SimpleNamespace(native=self.native), "drawer",
                                 call_after=pending.append, clock=self.clock, sleep=self.clock.sleep)
        with patch.object(mac_card_motion, "STEP_TIMEOUT", 0.01):
            with self.assertRaises(OSError):
                motion.conceal()
        pending[0]()                                         # the main thread finally runs it
        self.assertEqual(self.native.alpha, 1.)              # invalidated: no late change

    def test_failed_step_is_an_oserror_and_cancel_recovers(self):
        self.motion.conceal()
        self.run_frames(self.motion, True, stop_after=5)
        broken = self.native.setFrameOrigin_
        self.native.setFrameOrigin_ = lambda point: (_ for _ in ()).throw(ValueError("gone"))
        with self.assertRaises(OSError):
            self.run_frames(self.motion, True)
        self.native.setFrameOrigin_ = broken
        self.motion.cancel()
        self.assertEqual((self.native.x, self.native.y, self.native.alpha), (1100, 40, 1.))
        self.assertIsNone(self.motion.origin)


class FullScreenSpaceTests(MacWindowMotionTests.__bases__[0]):
    """A pinned window opens at the normal level so macOS leaves another app's full-screen space."""

    def setUp(self):
        MacWindowMotionTests.setUp(self)
        self.native._level = 25                               # NSStatusWindowLevel: pywebview on_top

    make = MacWindowMotionTests.make
    use_appkit = MacWindowMotionTests.use_appkit
    run_frames = MacWindowMotionTests.run_frames

    def test_pinned_drawer_opens_at_normal_level_and_rises_after_the_open(self):
        self.motion.conceal()
        self.assertEqual(self.native.level(), 0)
        self.run_frames(self.motion, True)                    # 500 ms: past SPACE_SWITCH
        self.assertEqual(self.native.level(), 0)
        self.motion.settle()
        self.assertEqual((self.native.level(), self.later), (25, []))
        self.run_frames(self.motion, False)                   # closing keeps the level
        self.motion.settle()
        self.assertEqual(self.native.level(), 25)

    def test_an_early_settle_defers_the_rise_until_the_space_switch_is_over(self):
        self.motion.conceal()
        self.clock.now += 0.1
        self.motion.cancel()
        self.assertEqual(self.native.level(), 0)
        (delay, rise), = self.later
        self.assertAlmostEqual(delay, mac_card_motion.SPACE_SWITCH - 0.1)
        rise()
        self.assertEqual((self.native.level(), self.native.alpha), (25, 1.))

    def test_unpinning_during_an_open_keeps_the_normal_level(self):
        self.motion.conceal()                                 # lowered for the space switch
        self.motion.pin(False)
        self.run_frames(self.motion, True)
        self.motion.settle()
        self.assertEqual((self.native.level(), self.later), (0, []))

    def test_pin_change_reaches_a_rise_that_waits_for_the_space_switch(self):
        self.motion.conceal()
        self.clock.now += 0.1
        self.motion.cancel()                                  # an early settle defers the rise
        self.motion.pin(False)
        (delay, rise), = self.later
        rise()
        self.assertEqual(self.native.level(), 0)              # not the level from before the open
        self.motion.pin(True)                                 # nothing in flight now: at once
        self.assertEqual(self.native.level(), mac_card_motion.PINNED_LEVEL)

    def test_pin_and_a_waiting_rise_decide_on_the_main_thread(self):
        self.motion.conceal()
        self.clock.now += 0.1
        self.motion.cancel()                                  # the rise waits for the space switch
        (delay, rise), = self.later
        # The main thread reaches the waiting rise first, then the pin change: the new level wins and
        # nothing is left waiting.
        self.motion._call_after = lambda step: (rise(), step())
        self.motion.pin(False)
        self.assertEqual((self.native.level(), self.motion._rise), (0, None))

    def test_stalled_queue_still_recovers_pose_opacity_and_level(self):
        # GPT review: conceal ran, then the main queue stalled through a frame and the restore.
        pending = []
        motion = MacWindowMotion(types.SimpleNamespace(native=self.native), "drawer",
                                 call_after=lambda fn: fn(), clock=self.clock, sleep=self.clock.sleep,
                                 call_later=lambda delay, fn: pending.append(fn))
        motion.conceal()
        self.clock.now += 1
        motion._call_after = pending.append
        with patch.object(mac_card_motion, "STEP_TIMEOUT", 0.01):
            with self.assertRaises(OSError):
                self.run_frames(motion, True)
            motion.cancel()                                   # restore times out too, but is not lost
        for run in pending:                                   # the queue moves again
            run()
        self.assertEqual((self.native.x, self.native.y, self.native.alpha, self.native.level()), (1100, 40, 1., 25))


if __name__ == "__main__":
    unittest.main()
