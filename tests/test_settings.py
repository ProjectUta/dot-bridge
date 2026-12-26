"""swall.settings: every key of settings.json, its default and its check in one table (U10), and T19: the pages'
defaults are the same ones."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from swall import backends, settings
from swall.settings import SCHEMA, value
from swall.state import write_json

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "swall" / "web" / "v2"
# A key written by name: update_setting(data, "key", …), update_group_setting(data, "key", …), setdefault_setting,
# write_one, remove_setting, and the windows' places (_save_window(data, key=…)).
_WRITTEN = re.compile(r"\b(?:update_setting|update_group_setting|setdefault_setting|remove_setting|"
                      r"(?:prefs|settings)\.(?:write_one|update_group|setdefault|remove))"
                      r"\(\s*[^,()]+(?:\([^()]*\))?[^,()]*,\s*\"([a-z_]+)\"")
_WINDOW = re.compile(r"_save_window\([^)]*")


def page_defaults(source):
    """The SETTING_DEFAULTS object a page's script writes down (JSON), or None when it has none."""
    match = re.search(r"\bSETTING_DEFAULTS\s*=\s*(\{.*?\});", source, re.S)
    return json.loads(match[1]) if match else None


def page_list(source, name):
    match = re.search(r"\b" + name + r"\s*=\s*(\[[^\]]*\]);", source)
    return json.loads(match[1]) if match else None


def mismatches(sources):
    """[(page, what)] where a page's defaults or lists are not the ones swall.settings has. sources: {name: text}."""
    found = []
    lists = {"mock.js": {"VALID_REMINDER_MODES": settings.REMINDER_MODES, "VALID_THEMES": settings.THEMES},
             "drawer.js": {"REMIND_MODES": settings.REMINDER_MODES}}
    for name, source in sources.items():
        defaults = page_defaults(source)
        if not defaults:
            found.append((name, "SETTING_DEFAULTS"))
            continue
        for key, given in defaults.items():
            if key not in SCHEMA or SCHEMA[key].default != given:
                found.append((name, key))
        for list_name, expected in lists.get(name, {}).items():
            if page_list(source, list_name) != list(expected):
                found.append((name, list_name))
        # The hotkey's default is written down once in each page: a second "Alt+Z" is a default of its own.
        if source.count(json.dumps(SCHEMA["hotkey"].default)) != 1:
            found.append((name, "hotkey written twice"))
    return found


def written_keys(sources):
    """{key: [file, …]} of the settings keys the code writes by name. sources: {name: text}."""
    keys = {}
    for name, source in sources.items():
        for key in _WRITTEN.findall(source):
            keys.setdefault(key, []).append(name)
        for call in _WINDOW.findall(source):
            for key in re.findall(r"\b([a-z_]+)=", call):
                keys.setdefault(key, []).append(name)
    return keys


def code_sources():
    files = [*sorted((ROOT / "swall").rglob("*.py")), ROOT / "install_snapshot.py", ROOT / "main.py"]
    return {str(path.relative_to(ROOT)): path.read_text("utf-8") for path in files}


class SchemaTests(unittest.TestCase):
    def test_a_reader_takes_the_default_for_a_missing_wrong_or_unreadable_value(self):
        for key, spec in SCHEMA.items():
            with self.subTest(key=key):
                self.assertEqual(value({}, key), spec.default)
                self.assertEqual(value(None, key), spec.default)
                self.assertEqual(value(settings.Unreadable(), key), spec.default)
        self.assertEqual(value({"theme": "dark"}, "theme"), "dark")
        self.assertEqual(value({"theme": "sepia"}, "theme"), "system")
        self.assertEqual(value({"hotkey": "Nonsense"}, "hotkey"), "Nonsense")   # shown as saved
        self.assertEqual(value({"hotkey": 5}, "hotkey"), "Alt+Z")
        self.assertIs(value({"tray_enabled": "yes"}, "tray_enabled"), False)     # only true is on
        self.assertIs(value({"drawer_on_top": "no"}, "drawer_on_top"), True)     # only false is off
        self.assertIs(value({"drawer_on_top": False}, "drawer_on_top"), False)
        self.assertIs(value({"project_instructions": 1}, "project_instructions"), True)     # only false is off
        self.assertIs(value({"drawer_pinned": 1}, "drawer_pinned"), False)       # only true is on
        self.assertIs(value({"drawer_pinned": True}, "drawer_pinned"), True)
        self.assertEqual(value({"reminder_mode": "loud"}, "reminder_mode"), "normal")
        self.assertIsNone(value({"close_action": "minimize"}, "close_action"))
        self.assertIsNone(value({"handoff_target": ""}, "handoff_target"))
        self.assertEqual(value({"language": "fr"}, "language"), None)
        self.assertEqual(value({"ai_backend": "future-ai"}, "ai_backend"), None)
        self.assertEqual(value({"ai_backend": "api-gemini"}, "ai_backend"), "api-gemini")
        # A default is a copy: a caller that changes it changes no one else's.
        value({}, "remarks")["x"] = 1
        self.assertEqual(value({}, "remarks"), {})

    def test_the_global_instructions_follow_the_single_switch_until_they_have_a_value_of_their_own(self):
        # One version had one switch for both, project_instructions: off there is off for both.
        project, global_ = "project_instructions", "global_instructions"
        for settings_, expected in (({}, True), ({project: False}, False), ({project: True}, True),
                                    ({project: False, global_: True}, True), ({project: True, global_: False}, False),
                                    ({project: False, global_: "no"}, False)):
            with self.subTest(settings=settings_):
                self.assertIs(value(settings_, global_), expected)
        self.assertEqual([key for key, spec in SCHEMA.items() if spec.follows], [global_])
        # Here each is changed on its own: turning the one off leaves the other as it was, on or off.
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            for saved, change, both in (({}, False, (False, True)), ({project: False}, True, (True, False)),
                                        ({project: False, global_: True}, True, (True, True))):
                with self.subTest(saved=saved, change=change):
                    write_json(data / "settings.json", saved)
                    settings.write(data, {project: change})
                    now = settings.load(data)
                    self.assertEqual((value(now, project), value(now, global_)), both)
            write_json(data / "settings.json", {})   # a change of anything else saves neither
            settings.write(data, {"theme": "dark"})
            self.assertEqual(settings.load(data), {"theme": "dark"})

    def test_the_default_working_folder_is_the_installations_work_folder_until_one_is_saved_or_cleared(self):
        root = Path("install")
        self.assertEqual(settings.default_workdir({}, root), str(root / "work"))
        self.assertEqual(settings.default_workdir(settings.Unreadable(), root), str(root / "work"))
        self.assertEqual(settings.default_workdir({"default_workdir": "elsewhere"}, root), "elsewhere")
        self.assertIsNone(settings.default_workdir({"default_workdir": None}, root))   # cleared: none suggested

    def test_the_lists_are_the_ones_the_readers_check(self):
        self.assertIs(backends.REMINDER_MODES, settings.REMINDER_MODES)
        from swall import clientapi
        self.assertIs(clientapi.CLOSE_ACTIONS, settings.CLOSE_ACTIONS)
        self.assertIs(clientapi.THEMES, settings.THEMES)
        from swall.tray import core
        self.assertEqual(core.DEFAULT_HOTKEY, SCHEMA["hotkey"].default)
        self.assertEqual(settings.PER_GROUP, ("remarks", "starred", "group_reminder_modes", "auto_popup"))
        self.assertTrue(all(SCHEMA[key].default == {} for key in settings.PER_GROUP))

    def test_every_key_the_code_writes_is_in_the_schema(self):
        keys = written_keys(code_sources())
        self.assertGreater(len(keys), 15)   # the pattern still finds the writers
        self.assertEqual({key: files for key, files in keys.items() if key not in SCHEMA}, {})
        # client_set_preferences writes the keys it accepts (auto_handoff_paused goes to config.json: autohandoff.pause;
        # handoff_words to a key for each kind of session).
        from swall import clientapi
        import inspect
        accepted = set(re.findall(r'"([a-z_]+)"', re.search(r"values\.keys\(\) - \{([^}]*)\}",
                                                           inspect.getsource(clientapi.ClientApi)).group(1)))
        self.assertEqual(accepted - set(SCHEMA), {"global_confirm", "auto_handoff_paused", "handoff_words"})
        from swall import handoff
        self.assertLessEqual(set(handoff.WORDS.values()), set(SCHEMA))

    def test_positive_control_a_key_written_outside_the_schema_is_found(self):
        source = ('backends.update_setting(self._store.data, "secret_mode", True)\n'
                  'backends.update_group_setting(store.data, "group_colors", group, update)\n'
                  'row.setdefault("code", "join_failed")\n'   # a dict's, not the file's
                  '_save_window(api._store.data, chat_bounds=rect, chat_zoom=2)\n')
        keys = written_keys({"x.py": source})
        self.assertEqual({k for k in keys if k not in SCHEMA}, {"secret_mode", "group_colors", "chat_zoom"})

    def test_an_analysis_backend_this_version_does_not_know_never_blocks_the_other_settings(self):
        # Downgraded below the version that saved it: the rest can still be changed, and so can the backend.
        with tempfile.TemporaryDirectory() as tmp, patch.object(backends, "_sync_hooks"):
            data = Path(tmp) / "data"
            data.mkdir()
            (data / "settings.json").write_text('{"ai_backend": "future-ai", "theme": "dark"}', "utf-8")
            backends.update_setting(data, "theme", "light")
            backends.update_settings(data, {"reminder_mode": "dnd"})
            self.assertEqual(backends.read_settings(data),
                             {"ai_backend": "future-ai", "theme": "light", "reminder_mode": "dnd"})
            backends.save_selection({}, data, "none")
            self.assertEqual(backends.read_settings(data)["ai_backend"], "none")
            # Writing one it does not know is refused, and nothing is written.
            before = (data / "settings.json").read_bytes()
            for wrong in ("future-ai", None, 3):
                with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, "无效的 AI 后端"):
                    backends.update_settings(data, {"ai_backend": wrong, "theme": "dark"})
            self.assertEqual((data / "settings.json").read_bytes(), before)

    def test_load_tells_a_missing_file_from_an_unreadable_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.assertEqual(settings.load(data), {})
            self.assertNotIsInstance(settings.load(data), settings.Unreadable)
            for raw in (b"{", b"[]", b'{"a": 1, "a": 2}', b'{"a": NaN}'):
                with self.subTest(raw=raw):
                    (data / "settings.json").write_bytes(raw)
                    self.assertIsInstance(settings.load(data), settings.Unreadable)
                    with self.assertRaises(ValueError):
                        backends.update_setting(data, "theme", "dark")
                    self.assertEqual((data / "settings.json").read_bytes(), raw)   # never written over


class ReaderTests(unittest.TestCase):
    """Readers that take a key through the table: a saved value of the wrong type or a cleared one."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        from swall.state import Store
        self.store = Store(Path(temp.name) / "data")
        self.store.data.mkdir()

    def test_other_versions_group_preferences_survive_saving(self):
        data = self.store.data
        other = {"last_chat_by_repo": {"o/g": "o/g/chat"}, "group_colors": {"o/g/chat": "blue"}}
        settings.write(data, other)
        self.assertEqual(settings.load(data), other)
        settings.write_one(data, "last_chat_group", "o/g")
        settings.update_group(data, "auto_popup", "o/g", lambda _: True)
        self.assertEqual(settings.read(data), dict(other, last_chat_group="o/g", auto_popup={"o/g": True}))

    def test_files_from_devices_go_to_the_receive_folder_when_the_saved_one_is_not_a_folder_name(self):
        # A hand-broken device_save_dir: the preferences show the receive folder, and receiving a file failed.
        from swall import device_files
        from swall.state import safe_child
        members = {"members": [{"id": "a" * 32, "name": "Kai"}]}
        chosen = str(self.store.data.parent / "saved")
        for saved, folder in ((5, None), ([], None), (None, None), (chosen, chosen)):
            with self.subTest(saved=saved):
                backends.update_setting(self.store.data, "device_save_dir", saved)
                self.assertEqual(device_files.destination(self.store, members, "a" * 32),
                                 safe_child(device_files.save_folder(self.store, folder), "Kai"))

    def test_a_device_card_is_still_looked_for_in_the_work_folder_when_the_default_one_was_cleared(self):
        # default_workdir saved as null: none suggested in the preferences; a card's folder is still looked for in
        # the installation's work folder, as before.
        from swall import device_project
        work = self.store.data.parent / "work"
        work.mkdir()
        backends.update_setting(self.store.data, "default_workdir", None)
        tried = []

        def workspace(config, store, project, folder):
            tried.append(Path(folder))
            raise ValueError("not this one")

        with patch.object(device_project, "workspace", side_effect=workspace), \
                patch.object(device_project, "default_folder", return_value=self.store.data.parent / "x" / "y"):
            device_project.suggest({"repos": []}, self.store, {"repo": "acme/chat", "branch": "main"})
        self.assertEqual(tried, [work])


class PageDefaultsTests(unittest.TestCase):
    """T19: a page's default of a setting is the backend's."""

    def sources(self):
        return {name: (PAGES / name).read_text("utf-8") for name in ("drawer.js", "mock.js")}

    def test_t19_the_pages_defaults_are_the_schemas(self):
        self.assertEqual(mismatches(self.sources()), [])

    def test_t19_positive_control_a_changed_default_is_found(self):
        sources = self.sources()
        changed = dict(sources, **{"mock.js": sources["mock.js"].replace('"tray_enabled": false', '"tray_enabled": true')})
        self.assertNotEqual(changed["mock.js"], sources["mock.js"])
        self.assertEqual(mismatches(changed), [("mock.js", "tray_enabled")])
        again = dict(sources, **{"drawer.js": sources["drawer.js"] + '\nvar fallback = "Alt+Z";\n'})
        self.assertEqual(mismatches(again), [("drawer.js", "hotkey written twice")])
        modes = dict(sources, **{"drawer.js": sources["drawer.js"].replace(
            'REMIND_MODES = ["focus", "normal", "dnd"]', 'REMIND_MODES = ["focus", "normal"]')})
        self.assertEqual(mismatches(modes), [("drawer.js", "REMIND_MODES")])
        gone = dict(sources, **{"mock.js": sources["mock.js"].replace("SETTING_DEFAULTS =", "OTHER_DEFAULTS =")})
        self.assertIn(("mock.js", "SETTING_DEFAULTS"), mismatches(gone))


if __name__ == "__main__":
    unittest.main()
