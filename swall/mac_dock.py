"""Main-thread AppKit queries for sidebar placement on macOS."""
from threading import Event

STEP_TIMEOUT = 0.5      # seconds a look waits for the main thread; a late one counts as nothing seen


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


def pointer_x():
    """Horizontal pointer position in global AppKit points at release, or None if unavailable."""
    def read():
        from AppKit import NSEvent
        return NSEvent.mouseLocation().x
    try:
        return on_main(read)
    except (ImportError, AttributeError, OSError):
        return None
