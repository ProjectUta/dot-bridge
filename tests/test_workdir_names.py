"""One name for the folder linked to a group: its working folder (工作目录 / working folder / 作業フォルダー).

The group menu, the add group sheet and the card that links a folder call it so; the group's folder card, its button
in the group row, the last page of the setup wizard and their messages say the same, and the Japanese of these texts
writes the word for folder one way. The device projects, a list of their own, keep their name.
"""
from pathlib import Path
import re
import unittest

from swall.catalog import devices
from tests.test_i18n_static import load_catalog_text

I18N = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2" / "i18n"
LANGS = ("zh", "en", "ja")
OTHER = {"zh": "项目文件夹", "en": "project folder", "ja": "プロジェクトフォルダ"}


def catalog(ns):
    return load_catalog_text(ns, (I18N / f"{ns}.js").read_text("utf-8"))


class OneNameTests(unittest.TestCase):
    def texts(self):
        """(lang, where, text) of every text about the group's folder card and the messages of opening it."""
        for ns in ("folders", "wizard"):
            words = catalog(ns)
            for lang in LANGS:
                for key, value in words[lang].items():
                    if key.startswith("pf_"):
                        yield lang, f"{ns}.{key}", value
        words = catalog("transfer")
        for lang in LANGS:
            for key in ("unlinked", "folder_missing"):
                yield lang, f"transfer.{key}", words[lang][key]
        for key in ("project_unlinked", "project_missing", "project_open_failed"):
            for lang, value in zip(LANGS, devices.MESSAGES[key]):
                yield lang, f"catalog {key}", value

    def test_the_group_folder_is_the_working_folder_in_every_text(self):
        texts = list(self.texts())
        self.assertGreater(len(texts), 120)
        for lang, where, value in texts:
            with self.subTest(where=where, lang=lang):
                self.assertNotIn(OTHER[lang], value.casefold() if lang == "en" else value)
                if lang == "ja":
                    self.assertIsNone(re.search("フォルダ(?!ー)", value), value)

    def test_the_titles_and_the_menu_say_the_same(self):
        shell, folders, wizard = catalog("shell"), catalog("folders"), catalog("wizard")
        self.assertEqual([folders[lang]["pf_title"] for lang in LANGS], ["工作目录", "Working folder", "作業フォルダー"])
        self.assertEqual([wizard[lang]["pf_title"] for lang in LANGS], ["工作目录", "Working folders", "作業フォルダー"])
        # The group menu's item, which the folder card's buttons lead to, has the name and three dots.
        self.assertEqual([shell[lang]["menu_workdir"] for lang in LANGS], ["工作目录…", "Working folder…", "作業フォルダー…"])
        self.assertEqual(devices.MESSAGES["project_unlinked"],
                         ("此群未关联工作目录。", "No working folder is linked to this group.",
                          "このグループには作業フォルダーが関連付けられていません。"))


if __name__ == "__main__":
    unittest.main()
