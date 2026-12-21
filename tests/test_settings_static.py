"""No second default: a setting's default, its list of values and the hotkey are written in swall/settings.py only
(T19 checks the pages; this checks the Python code). A reader that gives a key its own default or reads it its own way
(settings.get("tray_enabled", True), settings.get("reminder_mode") == "focus", "tray_enabled" not in settings, a value
taken as it is without settings.value) would drift from the table."""
from pathlib import Path
import re
import unittest

from swall.settings import CLOSE_ACTIONS, REMINDER_MODES, SCHEMA, THEMES

ROOT = Path(__file__).resolve().parents[1]
# A dict read from settings.json goes by one of these names, or is read and used in one go (read_json(… "settings.json"
# …) or read_json(locations.settings_file(…, with a call inside too) …), backends.read_settings(…), a window's
# self._settings()). hooks.settings_path is another file: a working folder's Claude Code settings.
_RECEIVER = (r'(?:\b(?:settings|saved_settings|saved|previous)|(?:"settings\.json"'
             r'|\bsettings_file\((?:[^()\n]|\([^()\n]*\))*\))'
             r'[^\n]*?\)|\b_settings\(\)|\bread_settings\([^()\n]*\))')
_KEYS = "|".join(map(re.escape, SCHEMA))
# Where the windows were left: swall.placement checks these itself (SCHEMA), and is their one reader.
PLACED = ("drawer_bounds", "drawer_docked", "drawer_side", "chat_bounds", "chat_size")
_READ = "|".join(re.escape(key) for key in SCHEMA if key not in PLACED)
_OWN = r'(?:is\b|[!=]=|in\b|not\s+in\b)'
RULES = (
    # settings.get("key", own default); settings.default(…) is the table's.
    ("own default", re.compile(_RECEIVER + r'\.get\(\s*"(?:' + _KEYS + r')"\s*,(?!\s*(?:prefs\.)?default\()')),
    # settings.get("key") is True / == "…" / in (…): a reading of its own.
    ("own reading", re.compile(_RECEIVER + r'\.get\(\s*"(?:' + _KEYS + r')"\s*\)\s*' + _OWN)),
    # settings.get("key") taken as it is: a value of the wrong type goes on unchecked (settings.value checks it).
    ("raw read", re.compile(_RECEIVER + r'\.get\(\s*"(?:' + _READ + r')"\s*\)(?!\s*' + _OWN + ')')),
    # "key" in settings: whether it was saved at all, a reading of its own (the table's default covers a missing key).
    ("presence", re.compile(r'"(?:' + _KEYS + r')"\s+(?:not\s+)?in\s+' + _RECEIVER)),
    # settings["key"] read (written or deleted is no reading).
    ("subscript", re.compile(r'(?<!del )' + _RECEIVER + r'\[\s*"(?:' + _KEYS + r')"\s*\](?!\s*=(?!=))')),
    ("own list", re.compile(r'[\[(]\s*(?:' + "|".join(re.escape('"' + '", "'.join(values) + '"')
                                                   for values in (THEMES, CLOSE_ACTIONS, REMINDER_MODES)) + r')\s*[\])]')),
    ("own hotkey", re.compile(re.escape('"' + SCHEMA["hotkey"].default + '"'))),
)
# Where a key is read in its own way on purpose: (file, what is matched) → why.
ALLOWED = {
    ("swall/backends.py", 'settings.get("ai_config_backend",'):
        "backends.mode, the one reader of the analysis choice: no ai_config_backend is the same as ai_backend",
    ("swall/backends.py", 'settings.get("ai_backend")'):
        "backends.mode, the one reader of the analysis choice: one this version does not know pauses, it is not ignored",
    ("swall/i18n.py", '"language" not in settings'):
        "i18n.effective, the one reader of the language: none saved yet is the system's display language",
    ("swall/i18n.py", 'settings.get("language")'):
        "i18n.effective: a saved language this version does not know is Chinese, not the system's",
    ("swall/clientapi.py", 'read_settings(self._store.data).get("ai_backend")'):
        "deleting an API key: the key of the backend saved as chosen stays, also while the analysis is paused",
    ("swall/portable.py", '"tray_enabled" not in saved'):
        "a portable copy's first start: a new copy starts at sign-in unless the user chose already",
    ("swall/portable.py", 'saved["tray_enabled"]'):
        "a portable copy's first start: the shortcut it had is put back only when starting at sign-in was chosen",
    ("install_snapshot.py", '"ai_backend" not in settings'):
        "an install from before 0.9.1 kept the choice in config.json only: none saved here yet",
    ("install_snapshot.py", '"tray_enabled" in previous'):
        "the installer stops at a tray_enabled that is neither true nor false instead of reading it as off",
    ("install_snapshot.py", 'previous["tray_enabled"]'):
        "the installer stops at a tray_enabled that is neither true nor false instead of reading it as off",
    ("swall/migration.py", '"handoff_target" in settings'):
        'the old "not set" (null): moved to a target chosen each time',
    ("swall/migration.py", 'settings["handoff_target"]'):
        'the old "not set" (null): moved to a target chosen each time',
    ("swall/maintenance.py", 'settings.get("device_save_dir")'):
        "a portable copy's uninstaller keeps the folders the saved paths name; one that is not a path is skipped",
    ("swall/maintenance.py", 'settings.get("default_workdir")'):
        "a portable copy's uninstaller keeps the folders the saved paths name; one that is not a path is skipped",
    ("swall/running.py", 'settings.get("tray_enabled") is'):
        "the same reading as settings.value, written out: the scheduled scan asks running before it loads anything "
        "but the standard library and health (tests.test_verdict v30)",
    ("swall/verdict.py", 'settings.get("tray_enabled",'):
        "a crash is judged as of a copy that starts at sign-in unless it is known not to (red, not a hint)",
    ("swall/migration_portable.py", 'settings_file(data), {}).get("tray_enabled",'):
        "an old installation from before the key: it started at sign-in",
    ("swall/groupadmin.py", 'settings.get("remarks",'): "the old shape of remarks (one global table), moved to a group",
    ("swall/migration.py", 'settings.get("remarks",'): "the old shape of remarks (one global table), moved to a group",
}


def own_defaults(sources):
    """[(file, line, rule, text)] of the readings in sources ({name: text}) that are not the table's."""
    found = []
    for name, text in sources.items():
        for rule, pattern in RULES:
            for match in pattern.finditer(text):
                if (name, match.group(0)) not in ALLOWED:
                    found.append((name, text.count("\n", 0, match.start()) + 1, rule, match.group(0)))
    return found


def sources():
    files = [ROOT / "main.py", ROOT / "install_snapshot.py", *(ROOT / "swall").rglob("*.py")]
    return {f.relative_to(ROOT).as_posix(): f.read_text("utf-8") for f in sorted(files)
            if f != ROOT / "swall" / "settings.py"}


class StaticTests(unittest.TestCase):
    def test_no_reader_has_a_default_of_its_own(self):
        found = sources()
        self.assertGreater(len(found), 80)
        self.assertEqual(own_defaults(found), [])

    def test_every_allowed_reading_is_still_there(self):
        # An allowance nothing needs any more is taken out, so that it does not cover a new one.
        found = sources()
        for (name, text), why in ALLOWED.items():
            with self.subTest(name=name, why=why):
                self.assertIn(text, found[name])

    def test_positive_control_each_kind_is_found(self):
        source = ('enabled = settings.get("tray_enabled", True)\n'
                  'mode = settings.get("reminder_mode", "normal")\n'
                  'fast = settings.get("reminder_mode") == "focus"\n'
                  'skip = saved_settings.get("ai_backend") == "none"\n'
                  'shown = read_json(data / "settings.json", {}).get("theme", "light")\n'
                  'MODES = ("focus", "normal", "dnd")\n'
                  'hotkey = "Alt+Z"\n'
                  'pending = settings.get("ai_choice_pending", prefs.default("ai_choice_pending"))\n'
                  'config_default = config.get("ai_backend", "none")\n'
                  'folder = self._settings().get("device_save_dir")\n'
                  'if "tray_enabled" not in saved:\n'
                  'on = saved["tray_enabled"]\n'
                  'active = backends.read_settings(data).get("ai_backend")\n'
                  'saved["tray_enabled"] = True\n'          # written: no reading
                  'del settings["handoff_target"]\n'
                  'dock = settings.get("drawer_docked")\n'   # swall.placement's
                  'kept = read_json(locations.settings_file(data), {}).get("tray_enabled", True)\n'
                  'nested = read_json(locations.settings_file(locations.data_dir(root)), {}).get("theme", "light")\n'
                  'local = read_json(hooks.settings_path(repo), {}).get("theme", "light")\n')   # not ours
        self.assertEqual(sorted((line, rule) for _, line, rule, _ in own_defaults({"x.py": source})),
                         [(1, "own default"), (2, "own default"), (3, "own reading"), (4, "own reading"),
                          (5, "own default"), (6, "own list"), (7, "own hotkey"), (10, "raw read"), (11, "presence"),
                          (12, "subscript"), (13, "raw read"), (17, "own default"), (18, "own default")])


if __name__ == "__main__":
    unittest.main()
