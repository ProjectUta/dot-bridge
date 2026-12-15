import json
from pathlib import Path
from string import Formatter
import sys
from tempfile import TemporaryDirectory
import unittest

from swall import backends, i18n


class LanguageTests(unittest.TestCase):
    def test_catalogs_have_identical_keys_and_substitutions(self):
        catalogs = i18n.CATALOGS
        self.assertEqual(set(catalogs), {"zh", "en", "ja"})
        for lang, catalog in catalogs.items():
            self.assertEqual(catalog.keys(), catalogs["zh"].keys())
            for key, source in catalogs["zh"].items():
                with self.subTest(lang=lang, key=key):
                    fields = {field for _, field, _, _ in Formatter().parse(source) if field}
                    actual = {field for _, field, _, _ in Formatter().parse(catalog[key]) if field}
                    self.assertEqual(actual, fields)
                    self.assertTrue(i18n.t(key, lang, **dict.fromkeys(fields, "test")))

    def test_saved_device_notices_use_connection_wording_after_upgrade(self):
        for old, new in (("本机已被移出设备名单", "本机已断开连接，已停止收发消息"),
                         ("申请已过期，请重新申请", "连接请求已过期，请重新连接"),
                         ("申请已被拒绝或删除，请重新申请", "连接请求已被拒绝或删除，请重新连接"),
                         ("本机申请已被替换，请重新申请", "连接请求已被替换，请重新连接")):
            for lang in ("zh", "en", "ja"):
                self.assertEqual(i18n.diagnostic(old, lang), i18n.t(new, lang))

    def test_default_and_independent_settings(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            settings = data / "settings.json"
            self.assertEqual(i18n.current(data), "zh")
            for raw in ('null', '{', '{"language":[]}', '{"language":"fr"}',
                        '{"language":"ja","language":"en"}'):
                settings.write_text(raw, encoding="utf-8")
                self.assertEqual(i18n.current(data), "zh")
            settings.write_text('{"extra":42}', encoding="utf-8")
            i18n.save(data, "en")
            # Without a local, confirmed choice, a config default never enables analysis.
            self.assertEqual(backends.selection({"ai_backend": "agy"}, data)[0], "none")
            backends.save_selection({"codex_path": sys.executable}, data, "codex")
            self.assertEqual(i18n.current(data), "en")
            i18n.save(data, "ja")
            self.assertEqual(json.loads(settings.read_text("utf-8")),
                             {"language": "ja", "ai_backend": "codex", "ai_choice_pending": False,
                              "ai_config_backend": None, "extra": 42})
