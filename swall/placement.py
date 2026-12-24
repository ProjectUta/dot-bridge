"""Where the sidebar and the chat card go: pure geometry in logical pixels.

A rectangle is [x, y, width, height]. A display is (bounds, work), two (left, top, right, bottom)
tuples in the coordinates pywebview uses: logical pixels of the Windows virtual screen, or macOS
points from the top-left corner of the primary display with y growing downwards. The first display
of a list is the primary one.
"""

DOCK_WIDTH = 320
SIDES = ("left", "right")  # the edges of a work area a sidebar docks to; "right" when nothing says which
SNAP_DISTANCE = 8        # release the sidebar this close to a docked place (or further out) to dock it there
PEEK = 4                 # width of the tab a tucked-away sidebar leaves at its edge
GRIP = (120, 40)         # this much of a window's top bar must stay on a work area
CHAT_SIZE = (640, 720)
CHAT_GAP = 14            # space between a chat card in its default place and the sidebar


def valid(rect):
    return (isinstance(rect, list) and len(rect) == 4 and all(type(n) is int for n in rect)
            and rect[2] > 0 and rect[3] > 0)


def _edges(rect):
    x, y, width, height = rect
    return x, y, x + width, y + height


def _overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _side(side):
    return side if side in SIDES else "right"


def docked(work, side="right"):
    """The docked sidebar on a work area: against its left or right edge, as high as the work area, no gap."""
    left, top, right, bottom = work
    width = min(DOCK_WIDTH, max(1, right - left))
    return [left if _side(side) == "left" else right - width, top, width, max(1, bottom - top)]


def tab_rect(work, side="right"):
    """The tab a docked sidebar tucked away at side leaves: PEEK wide, as high as the work area, on its edge."""
    left, top, right, bottom = work
    width = min(PEEK, max(1, right - left))
    return [left if _side(side) == "left" else right - width, top, width, max(1, bottom - top)]


def outer_sides(monitor, monitors):
    """The sides of a display the desktop ends at: no other display continues there (within a pixel) beside its
    work area, which a docked sidebar fills from top to bottom. Displays stacked above or below leave both."""
    (left, _, right, _), (_, top, _, bottom) = monitor
    sides = set(SIDES)
    for other in monitors:
        o_left, o_top, o_right, o_bottom = other[0]
        if tuple(other[0]) == tuple(monitor[0]) or not (o_top < bottom and top < o_bottom):
            continue
        if abs(o_left - right) <= 1:
            sides.discard("right")
        if abs(o_right - left) <= 1:
            sides.discard("left")
    return sides


def monitor_of(rect, monitors):
    """The display showing most of rect, else the nearest one (like MonitorFromRect)."""
    box = _edges(rect)

    def distance(monitor):
        left, top, right, bottom = monitor[0]
        dx = max(left - box[2], 0, box[0] - right)
        dy = max(top - box[3], 0, box[1] - bottom)
        return dx * dx + dy * dy
    return max(monitors, key=lambda monitor: (_overlap(box, monitor[0]), -distance(monitor)))


def find(bounds, monitors):
    """The display a sidebar was docked to: the same bounds, else the one now covering most of them
    (a changed resolution), else the primary display (that display is gone)."""
    if isinstance(bounds, list) and len(bounds) == 4 and all(type(n) is int for n in bounds):
        bounds = tuple(bounds)
        for monitor in monitors:
            if tuple(monitor[0]) == bounds:
                return monitor
        best = max(monitors, key=lambda monitor: _overlap(bounds, monitor[0]))
        if _overlap(bounds, best[0]):
            return best
    return monitors[0]


def snap(rect, monitors):
    """Where a sidebar released at rect docks: (display, side), or None to leave it floating there. Its right
    edge within SNAP_DISTANCE of the right edge of its own display's work area, or further right, docks it on
    the right; its left edge as near the left edge, or further left, on the left (the nearer edge if both are
    that near). A docked sidebar put back or dragged along its edge docks again. Only an outer side counts
    (outer_sides)."""
    monitor = monitor_of(rect, monitors)
    x, _, right, _ = _edges(rect)
    left_edge, _, right_edge, _ = monitor[1]
    near = {"left": x - left_edge, "right": right_edge - right}
    side = min((s for s in SIDES if near[s] <= SNAP_DISTANCE), key=lambda s: near[s], default=None)
    if side is None or side not in outer_sides(monitor, monitors):
        return None
    return monitor, side


def docked_on(bounds, side, monitors):
    """Where a sidebar docked at side of the display with bounds goes now: (rect, bounds of that display, side).
    A display that is gone is the primary one (find). If that side of it is not an outer one (any more), it floats
    where it would have docked: (rect, None, side)."""
    side = _side(side)
    monitor = find(bounds, monitors)
    rect = docked(monitor[1], side)
    return (rect, list(monitor[0]), side) if side in outer_sides(monitor, monitors) else (rect, None, side)


def visible(rect, monitors):
    """Whether the top bar can still be grabbed: GRIP of it (or all of a smaller window) on one work area."""
    x, y, width, height = rect
    grip_width, grip_height = min(GRIP[0], width), min(GRIP[1], height)
    for _, (left, top, right, bottom) in monitors:
        if top <= y and y + grip_height <= bottom and min(x + width, right) - max(x, left) >= grip_width:
            return True
    return False


def least(minimum, work):
    """The smallest a window may be made on this work area: minimum, or all there is of a smaller one."""
    left, top, right, bottom = work
    return min(minimum[0], right - left), min(minimum[1], bottom - top)


def within(rect, monitors):
    """rect moved, and cut where it is larger, to lie inside the work area of its display."""
    x, y, width, height = rect
    left, top, right, bottom = monitor_of(rect, monitors)[1]
    width, height = min(width, right - left), min(height, bottom - top)
    return [max(left, min(x, right - width)), max(top, min(y, bottom - height)), width, height]


def restore(rect, monitors, minimum=(1, 1)):
    """A saved window checked against the current displays, or None for the default place.
    A window larger than the work area it is on shrinks (not below minimum, where there is room for that) and moves
    inside it."""
    if not valid(rect):
        return None
    x, y, width, height = rect
    work = left, top, right, bottom = monitor_of(rect, monitors)[1]
    if width > right - left or height > bottom - top:
        minimum = least(minimum, work)
        width = max(minimum[0], min(width, right - left))
        height = max(minimum[1], min(height, bottom - top))
        x, y = max(left, min(x, right - width)), max(top, min(y, bottom - height))
    rect = [x, y, width, height]
    return rect if visible(rect, monitors) else None


def floating(rect, monitors):
    """A sidebar left where it was released. Taller than its work area, it is cut to that height;
    with its top bar past the edge of every work area, it moves back until GRIP of it is on its own."""
    left, top, right, bottom = monitor_of(rect, monitors)[1]
    x, y, width, height = rect
    rect = [x, y, width, max(1, min(height, bottom - top))]
    if visible(rect, monitors):
        return rect
    grip_width, grip_height = min(GRIP[0], width), min(GRIP[1], rect[3])
    return [max(left - width + grip_width, min(x, right - grip_width)),
            max(top, min(y, bottom - grip_height)), width, rect[3]]


def sidebar(settings, monitors):
    """Where the sidebar opens: (rect, bounds of the display it is docked to or None when floating, side).
    drawer_docked is {"monitor": bounds, "side": "left" | "right"}; one saved before there were sides docks on the
    right. Floating (drawer_docked false), side is the one it was docked to last (drawer_side, the right one when
    none was saved), for a later dock on the primary display; one whose place is lost docks there now if that side
    is an outer edge of the primary display, else where it went before there were sides (the right). Without a
    docked place, or with one that is no longer there, see docked_on."""
    dock = settings.get("drawer_docked")
    if dock is False:
        side = _side(settings.get("drawer_side"))
        rect = restore(settings.get("drawer_bounds"), monitors)
        if rect:
            return rect, None, side
        return docked_on(None, side if side in outer_sides(monitors[0], monitors) else "right", monitors)
    dock = dock if isinstance(dock, dict) else {}
    return docked_on(dock.get("monitor"), dock.get("side"), monitors)


def chat(settings, monitors, beside, minimum):
    """Where the chat card opens: where it was left, else on the display of the sidebar at beside,
    centred in the wider free span next to it (cut to that span, not below minimum). Without room for
    the minimum width there, it takes that width against the work area's edge on the wider side, which
    keeps the close button at the right end of its head clear of the sidebar as far as the room allows.
    The size is the kept one when only the kept place no longer fits, else the old size-only setting's."""
    kept = settings.get("chat_bounds")
    rect = restore(kept, monitors, minimum)
    if rect is not None:
        return rect
    size = kept[2:] if valid(kept) else settings.get("chat_size")
    width, height = size if isinstance(size, list) and valid([0, 0, *size]) else CHAT_SIZE
    work = left, top, right, bottom = monitor_of(beside, monitors)[1]
    minimum = least(minimum, work)
    width = max(minimum[0], min(width, right - left))
    height = max(minimum[1], min(height, bottom - top))
    x, _, right_of, _ = _edges(beside)
    spans = [(left, min(right, x - CHAT_GAP)), (max(left, right_of + CHAT_GAP), right)]
    start, end = max(spans, key=lambda span: span[1] - span[0])
    if end - start >= minimum[0]:
        width = min(width, end - start)
        x = start + (end - start - width) // 2
    else:
        width = minimum[0]
        x = left if (start, end) == spans[0] else max(left, right - width)
    return [x, top + max(0, bottom - top - height) // 2, width, height]
