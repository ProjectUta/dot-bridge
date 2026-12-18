"""Where the sidebar and the chat card go: pure geometry in logical pixels.

A rectangle is [x, y, width, height]. A display is (bounds, work), two (left, top, right, bottom)
tuples in the coordinates pywebview uses: logical pixels of the Windows virtual screen, or macOS
points from the top-left corner of the primary display with y growing downwards. The first display
of a list is the primary one.
"""

DOCK_WIDTH = 320
DOCK_MARGIN = 14         # docked sidebar: gap to the top, right and bottom of the work area
SNAP_DISTANCE = 8        # release the sidebar this close to its docked place (or further right) to dock it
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


def docked(work):
    """The docked sidebar on a work area: right, top and bottom margins of DOCK_MARGIN."""
    left, top, right, bottom = work
    width = min(DOCK_WIDTH, max(1, right - left - 2 * DOCK_MARGIN))
    return [right - width - DOCK_MARGIN, top + DOCK_MARGIN, width, max(1, bottom - top - 2 * DOCK_MARGIN)]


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
    """The display a sidebar released at rect docks to, or None to leave it floating there.
    Its right edge must be within SNAP_DISTANCE of the docked sidebar's, DOCK_MARGIN inside the right
    edge of its own display's work area, or further right: a docked sidebar put back or dragged along
    that edge docks again. Only an outer edge of the desktop counts: no other display continues to
    the right beside the sidebar."""
    monitor = monitor_of(rect, monitors)
    x, y, right, bottom = _edges(rect)
    if right < monitor[1][2] - DOCK_MARGIN - SNAP_DISTANCE:
        return None
    edge = monitor[0][2]
    for other in monitors:
        left, top, _, low = other[0]
        if other is not monitor and abs(left - edge) <= 1 and top < bottom and y < low:
            return None
    return monitor


def visible(rect, monitors):
    """Whether the top bar can still be grabbed: GRIP of it (or all of a smaller window) on one work area."""
    x, y, width, height = rect
    grip_width, grip_height = min(GRIP[0], width), min(GRIP[1], height)
    for _, (left, top, right, bottom) in monitors:
        if top <= y and y + grip_height <= bottom and min(x + width, right) - max(x, left) >= grip_width:
            return True
    return False


def restore(rect, monitors, minimum=(1, 1)):
    """A saved window checked against the current displays, or None for the default place.
    A window larger than the work area it is on shrinks (not below minimum) and moves inside it."""
    if not valid(rect):
        return None
    x, y, width, height = rect
    left, top, right, bottom = monitor_of(rect, monitors)[1]
    if width > right - left or height > bottom - top:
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
    """Where the sidebar opens: (rect, bounds of the display it is docked to, or None when floating)."""
    dock = settings.get("drawer_docked")
    if dock is False:
        rect = restore(settings.get("drawer_bounds"), monitors)
        if rect:
            return rect, None
    monitor = find(dock.get("monitor") if isinstance(dock, dict) else None, monitors)
    return docked(monitor[1]), list(monitor[0])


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
    left, top, right, bottom = monitor_of(beside, monitors)[1]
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
