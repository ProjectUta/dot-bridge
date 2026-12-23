"""The docked sidebar's own state: out, sliding, or tucked away at its edge with only a tab left (pure Python).

It calls no system interface. The windows module looks at the pointer about ten times a second while it matters,
tells this what it saw (pointer, tab) with the time, and carries out what tick() answers: "collapse" (slide out to
the edge) or "expand" (slide back). The animations report back through settled(). Every method is safe to call
from any thread.

Tucked away is a third state of an open sidebar, not a closed one: it keeps getting its refreshes, the chat card
stays, and the tray, the shortcut and a scan bring it out again.
"""
from threading import RLock

HIDE_DELAY = 0.5        # seconds the pointer stays away from an entered, docked sidebar before it slides out
REVEAL_DWELL = 0.15     # seconds the pointer rests on the tab before the sidebar slides back
# What keeps it out while the pointer is away. The page reports the first six (client_drawer_hold); the folder
# picker is the backend's own. A pressed mouse button does too (a drag, a selection), without a hold.
PAGE_HOLDS = frozenset({"input", "ime", "select", "menu", "dialog", "toast"})
HOLD_REASONS = PAGE_HOLDS | {"picker"}
PHASES = ("closed", "shown", "collapsing", "collapsed", "expanding")


class DockState:
    def __init__(self, docked=lambda: False):
        self.docked = docked        # whether it may be tucked away now: docked, auto-hide on (the windows module knows)
        self.phase = "closed"       # shown: on the screen, docked or floating; collapsed: only its tab is
        self.entered = False        # the pointer has been on it since it was last brought out by a command
        self.left_at = None         # when the pointer was first seen away from it, while it is out
        self.tab_at = None          # when the pointer was first seen on the tab, while it is tucked away
        self.tucked_at = None       # when the pointer tucked it away, while it is tucked away (not a command's tuck)
        self.generation = 0         # the page that reported its holds last (a later load has a larger one)
        self.sequence = 0           # and the number of its report (each one has a larger one)
        self._page = frozenset()
        self._own = {}
        self._lock = RLock()

    @property
    def holds(self):
        with self._lock:
            return self._page | {reason for reason, count in self._own.items() if count}

    @property
    def tucked(self):
        """Out of sight at its edge, or on the way there."""
        return self.phase in ("collapsing", "collapsed")

    def tucked_since(self, moment):
        """Whether the pointer has tucked it away at moment or later and it is still tucked away. A command given at
        moment, while it was out, asked for that (the tray waits for a double click, and a request takes a moment
        to arrive, while the pointer is away on the tray icon): it is done."""
        with self._lock:
            return self.tucked and self.tucked_at is not None and self.tucked_at >= moment

    def opened(self):
        """A command (start, tray, shortcut, notification, scan) shows the sidebar. Until the pointer has been on
        it, it stays out. True when it was tucked away: the caller brings it out (expand)."""
        with self._lock:
            tucked = self.tucked
            self.entered, self.left_at, self.tab_at, self.tucked_at = False, None, None, None
            if tucked:
                self.phase = "expanding"
            elif self.phase == "closed":
                self.phase = "shown"
            return tucked

    def closed(self):
        """The sidebar has been closed (tray, quit) or put out of reach. True when its tab may be on the screen."""
        with self._lock:
            tab = self.phase in ("collapsing", "collapsed", "expanding")
            self.phase, self.entered, self.left_at, self.tab_at, self.tucked_at = "closed", False, None, None, None
            return tab

    def tuck(self):
        """A command tucks away a docked sidebar that is out (holds do not count: it was asked for). True if it
        does: the caller slides it out. Not with auto-hide off: the command closes it then, as when it floats."""
        with self._lock:
            if self.phase in ("shown", "expanding") and self.docked():
                self.phase, self.left_at, self.tucked_at = "collapsing", None, None
                return True
            return False

    def undocked(self):
        """It floats now (dragged off its edge, or that edge is gone), or auto-hide has been turned off. True when
        it was tucked away: the caller brings it out; like this, it is never tucked away."""
        with self._lock:
            if self.tucked:
                self.phase, self.tab_at, self.tucked_at = "expanding", None, None
                return True
            return False

    def pointer(self, inside, pressed, now):
        """What the pointer did while the sidebar is out. inside: on the sidebar or the chat card where they can be
        seen; None when the sidebar is not on the screen (minimized, on another space, not shown yet), which does
        not count as leaving: it is as good as closed, and back on the screen (from the tray, the taskbar or the
        Dock) it stays out until the pointer has been on it again. pressed: a mouse button is down."""
        with self._lock:
            if self.phase != "shown":
                return
            if inside:
                self.entered = True
            elif inside is None:
                self.entered = False
            if inside is not False or pressed:
                self.left_at = None
            elif self.left_at is None:
                self.left_at = now

    def unseen(self):
        """Nothing could be seen this time (the system did not tell where the pointer is): no time away counts."""
        with self._lock:
            self.left_at = self.tab_at = None

    def tab(self, on, now):
        """Whether the pointer is on the tab of a tucked-away sidebar."""
        with self._lock:
            if self.phase != "collapsed" or not on:
                self.tab_at = None
            elif self.tab_at is None:
                self.tab_at = now

    def page(self, reasons, generation, sequence):
        """All the holds of the page that loaded at generation, in its report number sequence. A page loaded before
        the last one that reported is gone, and a report older than one already heard from the same page came late
        (each arrives on a thread of its own): neither is heard. False when it is not."""
        reasons = frozenset(reasons)
        if not reasons <= PAGE_HOLDS:
            raise ValueError("unknown hold")
        with self._lock:
            if (generation, sequence) <= (self.generation, self.sequence):
                return False
            if reasons != self._page:
                self.left_at = None       # released: the pointer counts as away from now on
            self.generation, self.sequence, self._page = generation, sequence, reasons
            return True

    def own(self, reason, on):
        """A hold of the backend's own (picker), counted: each on is followed by an off."""
        if reason not in HOLD_REASONS:
            raise ValueError("unknown hold")
        with self._lock:
            count = max(0, self._own.get(reason, 0) + (1 if on else -1))
            self._own[reason] = count
            if not count:
                self.left_at = None

    def tick(self, now):
        """What to do now: "collapse" (and it is collapsing), "expand" (and it is expanding), or None."""
        with self._lock:
            if (self.phase == "shown" and self.entered and self.left_at is not None
                    and now - self.left_at >= HIDE_DELAY and not self.holds and self.docked()):
                self.phase, self.left_at, self.tucked_at = "collapsing", None, now
                return "collapse"
            if self.phase == "collapsed" and self.tab_at is not None and now - self.tab_at >= REVEAL_DWELL:
                # Brought out by the pointer, which is on its edge: away again, it slides back.
                self.phase, self.tab_at, self.entered, self.tucked_at = "expanding", None, True, None
                return "expand"
            return None

    def settled(self, shown):
        """An animation is over: the sidebar is on the screen (shown) or hidden."""
        with self._lock:
            if self.phase == "collapsing" and not shown:
                self.phase = "collapsed"
            elif self.phase == "expanding" and shown:
                self.phase, self.left_at = "shown", None
