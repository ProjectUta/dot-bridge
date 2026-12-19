"""Resolve the shared design scale for tests which assert concrete CSS values."""
from functools import lru_cache
from pathlib import Path
import re

WEB = Path(__file__).resolve().parents[1] / "swall/web/v2"
DARK = 'html[data-theme="dark"]'
DEFINITION = re.compile(r"(--[\w-]+)\s*:\s*([^;}]+)")
REFERENCE = re.compile(r"var\(\s*(--[\w-]+)\s*\)")


def rules(source):
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", source):
        yield selector.strip(), body


@lru_cache
def theme(dark=False):
    values = {}
    for selector, body in rules((WEB / "dotbridge.css").read_text("utf-8")):
        if selector == ":root" or (dark and selector == DARK):
            values.update((key, value.strip()) for key, value in DEFINITION.findall(body))
    return values


def resolve_scale(source, dark=False):
    """Keep semantic hooks like var(--ink) intact for assertions on theme usage."""
    values = theme(dark)

    def expand(match, stack=()):
        key = match[1]
        if not key.startswith("--df-") or key == "--df-mono":
            return match[0]
        if key in stack:
            raise ValueError("Cyclic token " + key)
        return REFERENCE.sub(lambda ref: expand(ref, stack + (key,)), values[key])

    return REFERENCE.sub(expand, source)


def sheet(name):
    return resolve_scale((WEB / name).read_text("utf-8"))
