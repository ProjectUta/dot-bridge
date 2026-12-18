"""Dot Bridge is running, for tests that are about something else: its tray lock is held, as by a tray process."""
from swall import health


def running(case, data):
    """Until the test ends, or the returned lock is closed. Also for processes that the test starts."""
    lock = health.hold(data / health.TRAY_LOCK)
    case.assertIsNotNone(lock)
    case.addCleanup(lock.close)
    return lock
