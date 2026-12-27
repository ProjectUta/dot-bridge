"""This device's settings (data/settings.json): every key, its default and what is valid there, here and nowhere else.

SCHEMA has each key once. value(settings, key) is what a reader takes: the saved value when it is valid, else the
default. read, load, write, write_one, remove, setdefault and update_group are how Dot Bridge itself reads and
writes the file (backends keeps its old names for them); the writers hold its lock (.settings.guard) and change only
the keys they are given. A few read or write it in their own way, each for a reason: health.read (a snapshot that
loads nothing else), the installer, the migrations, leaving a group and a portable copy's first start; the readings
meant to differ are listed in tests.test_settings_static.
PER_GROUP are the keys kept per group (group key → value): removing a group (groupadmin) and moving group keys
(migration) take them along.

A file that is there but cannot be read is never written over: the writers raise. What a reader does then:
- load gives an empty Unreadable: every key at its default, and the language is Chinese (i18n.effective; with nothing
  saved yet it is the system's language);
- backends.mode pauses the analysis; notices mute (notices._settings); the installer keeps what it has
  (install_snapshot.configured_backend).
Only ai_backend is checked when it is written: a value this version does not know (saved by a newer one) pauses the
analysis (backends.mode) and never stops the other keys from being written, the backend included.

Standard library at import: the tray reads defaults here before anything else is loaded.
"""
import copy
import json
from typing import Any, Callable, NamedTuple

from . import locations
from .executable import ROOT

GUARD = ".settings.guard"
THEMES = ("system", "light", "dark")
CLOSE_ACTIONS = ("tray", "quit")   # what closing the sidebar does; none saved: not asked yet
REMINDER_MODES = ("focus", "normal", "dnd")
WORK = "work"   # the installation's folder a default_workdir that was never saved stands for (work_folder)


class Key(NamedTuple):
    types: Any               # the type (or types) a saved value has
    default: Any             # what a reader takes when the key is missing or its value is not valid
    valid: Callable = None   # more than the type, when needed
    legacy: bool = False     # still read, no longer written
    follows: str = None      # the key whose value it takes while it has none of its own saved


def _backend(value):
    from .backends import is_analysis_id
    return value == "none" or is_analysis_id(value)


def _language(value):
    from .i18n import LANGS
    return value in LANGS


SCHEMA = {
    # The analysis backend chosen on this device, whether the installer left the choice to the user, and config.json's
    # ai_backend when it was chosen (missing: the same as ai_backend). backends.mode reads the three together.
    "ai_backend": Key(str, None, _backend),
    "ai_choice_pending": Key(bool, False),
    "ai_config_backend": Key((str, type(None)), None),
    # None: nothing saved yet, the system's display language (i18n.effective).
    "language": Key(str, None, _language),
    # The handoff target saved as the default (handoff.targets); none: one is suggested each time.
    "handoff_target": Key(str, None, bool),
    # Missing: the installation's work folder (work_folder); null: none suggested.
    "default_workdir": Key((str, type(None)), None),
    "device_save_dir": Key(str, None),         # None: device_files.receive_folder
    "device_handoff_folder": Key(str, None),   # where AI sessions for device messages work (handoff.workspace_view)
    # What the user has added to a handoff's prompt, for a session opened for it and for one that was open already; ""
    # adds nothing. Never saved: the default in the display language (handoff.words).
    "handoff_words_new": Key(str, None),
    "handoff_words_running": Key(str, None),
    # The AI instructions this installation writes (swall.hooks): both on unless the user turned them off. One version
    # had a single switch for both, project_instructions: where that was turned off, the global one is off too, until
    # it has a value of its own (_write_locked gives it one as soon as the other is changed here).
    "project_instructions": Key(bool, True),
    "global_instructions": Key(bool, True, follows="project_instructions"),
    "theme": Key(str, "system", THEMES.__contains__),
    "close_action": Key(str, None, CLOSE_ACTIONS.__contains__),
    # Any string the user saved is shown as it is; the tray registers the default when it cannot parse it.
    "hotkey": Key(str, "Alt+Z"),
    "reminder_mode": Key(str, "normal", REMINDER_MODES.__contains__),
    "group_reminder_modes": Key(dict, {}),
    "auto_popup": Key(dict, {}),
    "remarks": Key(dict, {}),
    "starred": Key(dict, {}),
    "last_chat_group": Key(str, None),
    # Whether Dot Bridge starts at sign-in; the installer or the first start asks.
    "tray_enabled": Key(bool, False),
    # None: never saved, the installer places the shortcut (install_snapshot.shortcut_choice).
    "desktop_shortcut": Key(bool, None),
    # The sidebar's pin. On: it stays out at its edge and above other windows. Off: docked, it tucks itself away once
    # the pointer has left it (swall.dock); floating, it is a window like any other. Never saved: webui._saved_pin.
    "drawer_pinned": Key(bool, False),
    "drawer_on_top": Key(bool, True, legacy=True),   # the pin of the versions that knew no tucking away
    # Whether the sidebar's "quiet for a while" fold of the group list is open (clientapi.group_order).
    "group_list_quiet_open": Key(bool, False),
    # Groups found on this device that the user does not want listed (swall.discovery): key, casefolded → key.
    "discovery_ignored": Key(dict, {}),
    # Where the windows were left: swall.placement checks them.
    "drawer_bounds": Key(list, None),
    "drawer_docked": Key((dict, bool), None),
    "drawer_side": Key(str, None),
    "chat_bounds": Key(list, None),
    "chat_size": Key(list, None, legacy=True),
}
PER_GROUP = ("remarks", "starred", "group_reminder_modes", "auto_popup")


def default(key):
    """A key's default (a copy: a caller may change it)."""
    return copy.copy(SCHEMA[key].default)


def value(settings, key):
    """What a reader takes for key: the saved value when it has the key's type and is valid, else that of the key it
    follows, else the default. settings is the file as read; anything that is not a dict (None, unreadable) has every
    key at its default."""
    spec = SCHEMA[key]
    saved = settings.get(key) if isinstance(settings, dict) else None
    if isinstance(saved, spec.types) and (spec.valid is None or spec.valid(saved)):
        return saved
    return value(settings, spec.follows) if spec.follows else default(key)


def saved(settings, key):
    """Whether the file as read has a value of its own for key: whoever saved it has answered it, whatever the default
    says (value covers a missing one)."""
    return isinstance(settings, dict) and key in settings


def work_folder(root):
    """The folder a default_workdir that was never saved stands for: work in the installation."""
    return root / WORK


def default_workdir(settings, root):
    """The saved default_workdir; the installation's work folder when none was saved; None when it was cleared."""
    if isinstance(settings, dict) and "default_workdir" in settings:
        return value(settings, "default_workdir")
    return str(work_folder(root))


def _unique_object(pairs):
    obj = {}
    for key, item in pairs:
        if key in obj:
            raise ValueError("JSON 对象包含重复字段")
        obj[key] = item
    return obj


def _reject_constant(_value):
    raise ValueError("JSON 含非标准数值")


def _json(raw):
    """Strict UTF-8 JSON: no repeated field, no NaN or Infinity."""
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as error:
        raise ValueError("无效的 UTF-8 JSON") from error


class Unreadable(dict):
    """settings.json that is there but cannot be read (load): empty, so every key is at its default; never written."""


def read(data=None):
    """The file as a dict (this installation's when data is None), with a portable installation's own paths made
    absolute. Raises FileNotFoundError when there is none and ValueError (or another OSError) when it cannot be read."""
    from .portable import paths
    path = locations.settings_file(locations.data_dir(ROOT) if data is None else data)
    settings = paths(path, _json(path.read_bytes()), loading=True)
    if not isinstance(settings, dict):
        raise ValueError(locations.SETTINGS)
    return settings


def load(data=None):
    """The file as a dict for a reader: {} when there is none, an empty Unreadable when it cannot be read."""
    try:
        return read(data)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return Unreadable()


def _check(values):
    if "ai_backend" in values and not (isinstance(values["ai_backend"], str) and _backend(values["ai_backend"])):
        raise ValueError("无效的 AI 后端")


def _write_locked(data, values):
    """Change values in the file (holding its lock); a missing file is started."""
    from .state import write_json
    _check(values)
    try:
        settings = read(data)
    except FileNotFoundError:
        settings = {}
    # Changing a key changes no other: one that follows it and was never saved keeps the value it had.
    values = {**{key: value(settings, key) for key, spec in SCHEMA.items()
                 if spec.follows in values and key not in settings}, **values}
    settings.update(values)
    write_json(locations.settings_file(data), settings)


def write(data, values):
    """Change these keys and keep the others."""
    from .state import _mutex
    with _mutex(data / GUARD):
        _write_locked(data, values)


def write_one(data, key, item):
    write(data, {key: item})


def remove(data, key):
    """Drop one key, so that its default applies again. A missing file or key is left as it is."""
    from .state import _mutex, write_json
    with _mutex(data / GUARD):
        try:
            settings = read(data)
        except FileNotFoundError:
            return
        if key in settings:
            del settings[key]
            write_json(locations.settings_file(data), settings)


def setdefault(data, key, item):
    """In one lock: a saved key stays and its value is returned; a missing one is written as item and item returned."""
    from .state import _mutex
    with _mutex(data / GUARD):
        try:
            settings = read(data)
        except FileNotFoundError:
            settings = {}
        if key in settings:
            return settings[key]
        _write_locked(data, {key: item})
        return item


def update_group(data, field, group, update):
    """Read, change and write one group's entry of a PER_GROUP field in one lock; update returning None removes it."""
    from .state import _mutex, write_json
    with _mutex(data / GUARD):
        try:
            settings = read(data)
        except FileNotFoundError:
            settings = {}
        groups = value(settings, field)
        settings[field] = groups
        item = update(groups.get(group))
        if item is None:
            groups.pop(group, None)
        else:
            groups[group] = item
        write_json(locations.settings_file(data), settings)
        return settings
