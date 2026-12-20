"""Accessory application with a template status item in the macOS menu bar."""
from contextlib import suppress

import AppKit as A
import Foundation as F
import objc

from .core import ASSETS, BLINK_SECONDS, CHECK_SECONDS
from .scheduler import FOCUS


def template(name):
    image = A.NSImage.alloc().initWithSize_((16, 16))
    for suffix in ("", "@2x"):
        path = ASSETS / f"mac-{name}{suffix}.png"
        data = F.NSData.dataWithContentsOfFile_(str(path))
        rep = A.NSBitmapImageRep.imageRepWithData_(data) if data else None
        if rep is None:
            raise OSError(f"Cannot load {path.name}")
        rep.setSize_((16, 16))
        image.addRepresentation_(rep)
    image.setTemplate_(True)
    return image


class DotBridgeTrayController(F.NSObject):
    @objc.python_method
    def timer(self, seconds, selector):
        timer = F.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            seconds, self, selector, None, True)
        F.NSRunLoop.mainRunLoop().addTimer_forMode_(timer, F.NSRunLoopCommonModes)
        return timer

    @objc.python_method
    def draw(self):
        icon = self.tray.visible_icon
        button = self.item.button()
        # The square NSStatusItem keeps its width and click target during the off phase.
        button.setImage_(None if icon == "blank" else self.images[icon])
        button.setContentTintColor_(A.NSColor.systemRedColor() if icon == "red" else None)
        button.setToolTip_(self.tray.tooltip)
        if self.tray.blinking and self.flash is None:
            self.flash = self.timer(BLINK_SECONDS, "blink:")
        elif not self.tray.blinking and self.flash is not None:
            self.flash.invalidate()
            self.flash = None

    @objc.python_method
    def stop(self):
        app = A.NSApplication.sharedApplication()
        app.stop_(self)
        # stop: takes effect after the next event. The doorbell and a timer are none.
        app.postEvent_atStart_(
            A.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                A.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0), True)

    @objc.IBAction
    def ending_(self, notification):
        # The user logs out or the Mac shuts down: the process ends without returning from app.run().
        with suppress(OSError):
            self.tray.leave("session")

    @objc.IBAction
    def refresh_(self, sender):
        self.tray.refresh()
        if self.tray.exit_for_update or self.tray.exit_asked:
            self.stop()
            return
        notice = self.tray.group_notice()
        if notice:
            notification = F.NSUserNotification.alloc().init()
            notification.setTitle_(notice[0])
            notification.setInformativeText_(notice[1])
            F.NSUserNotificationCenter.defaultUserNotificationCenter().deliverNotification_(notification)
        self.draw()

    @objc.IBAction
    def focus_(self, sender):
        # Focus mode scans every FOCUS seconds, as on Windows (the line under the reminder modes says so).
        with suppress(OSError, ValueError, RuntimeError):
            self.tray.focus_scan()

    @objc.IBAction
    def blink_(self, sender):
        self.tray.blink()
        self.draw()

    @objc.python_method
    def build_menu(self, rows):
        menu = A.NSMenu.alloc().initWithTitle_("Dot Bridge")
        for action, label in rows:
            item = menu.addItemWithTitle_action_keyEquivalent_(label, "choose:", "")
            item.setTarget_(self)
            item.setRepresentedObject_(action)
        return menu

    @objc.IBAction
    def clicked_(self, sender):
        event = A.NSApplication.sharedApplication().currentEvent()
        if event.type() == A.NSEventTypeRightMouseUp or event.modifierFlags() & A.NSEventModifierFlagControl:
            self.item.popUpStatusItemMenu_(self.build_menu(self.tray.menu()))
        else:
            self.tray.act("click")
            self.draw()

    @objc.IBAction
    def choose_(self, sender):
        action = sender.representedObject()
        if action == "quit":
            self.tray.act(action)
            self.stop()
        else:
            self.tray.act(action)
            self.draw()


def run(tray, bell):
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)
    controller = DotBridgeTrayController.alloc().init()
    controller.tray = tray
    controller.flash = None
    controller.images = {name: template(name) for name in ("normal", "red")}
    bar = A.NSStatusBar.systemStatusBar()
    item = bar.statusItemWithLength_(A.NSSquareStatusItemLength)
    if item is None or item.button() is None:
        raise RuntimeError("Cannot create Dot Bridge status item")
    controller.item = item
    center = A.NSWorkspace.sharedWorkspace().notificationCenter()
    ending = F.NSNotificationCenter.defaultCenter()
    timer = controller.timer(CHECK_SECONDS, "refresh:")
    focus = controller.timer(FOCUS, "focus:")
    try:
        button = item.button()
        button.setTarget_(controller)
        button.setAction_("clicked:")
        button.sendActionOn_(A.NSEventMaskLeftMouseUp | A.NSEventMaskRightMouseUp)
        controller.draw()
        tray.set_icon_ok(True)
        center.addObserver_selector_name_object_(controller, "refresh:", A.NSWorkspaceDidWakeNotification, None)
        ending.addObserver_selector_name_object_(controller, "ending:",
                                                 A.NSApplicationWillTerminateNotification, None)
        with suppress(OSError):   # then the schedule's next scan is the first
            tray.act("scan")      # letters may have come while Dot Bridge was closed

        def wake():
            with objc.autorelease_pool():
                controller.performSelectorOnMainThread_withObject_waitUntilDone_("refresh:", None, False)

        bell.start(wake)
        app.run()
    finally:
        center.removeObserver_(controller)
        ending.removeObserver_(controller)
        timer.invalidate()
        focus.invalidate()
        if controller.flash is not None:
            controller.flash.invalidate()
        bar.removeStatusItem_(item)
