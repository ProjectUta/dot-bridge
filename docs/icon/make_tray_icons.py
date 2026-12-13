"""Run python docs/icon/make_tray_icons.py to rebuild the bundled tray assets."""
import json
from pathlib import Path

from make_icon import bmp, colour, ico, pixels, png

SIZES = (16, 20, 24, 32, 40, 48)
STATES = ("normal", "red")


def artwork(design, state, size, *, dark=False, mac=False):
    palette = dict(design["palette"])
    if dark:
        palette.update(design["palette_dark"])
    palette = {k: colour(v) for k, v in palette.items()}
    for key, (r, g, b, alpha) in palette.items():
        if not alpha:
            continue
        shade = (r + 2 * g + b) // 4
        if mac:
            palette[key] = (0, 0, 0, 0 if key == "w" else 255)
        elif state == "red":
            palette[key] = (130 + shade // 2, shade // 2, shade // 2, 255)
    base = pixels(design["rows24" if size in (24, 48) else "rows16"], palette)
    return [[base[y * len(base) // size][x * len(base) // size] for x in range(size)] for y in range(size)]


def assets(design):
    yield "blank.ico", ico([(size, bmp([[(0, 0, 0, 0)] * size] * size)) for size in SIZES])
    for state in STATES:
        for dark in (False, True):
            frames = [(size, bmp(artwork(design, state, size, dark=dark))) for size in SIZES]
            yield state + ("-dark" if dark else "") + ".ico", ico(frames)
        for size, suffix in ((16, ""), (32, "@2x")):
            yield f"mac-{state}{suffix}.png", png(artwork(design, state, size, mac=True))


if __name__ == "__main__":
    source = Path(__file__).resolve().parent
    target = source.parents[1] / "swall" / "web" / "tray"
    target.mkdir(parents=True, exist_ok=True)
    for name, content in assets(json.loads((source / "dotbridge-vase.json").read_text("utf-8"))):
        (target / name).write_bytes(content)
