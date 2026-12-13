import hashlib
from pathlib import Path
import unittest

from swall.parser import (FormatError, Letter, parse_absent, parse_departed, parse_letter, parse_roster, roster_table,
                          same_except_ticks, valid_filename)


NAME = "20261204-1230-同步.md"
MEMBERS = {"Ann", "Bo", "Cat"}
TEXT = (
    "---\nfrom: Ann\nto: Bo, Cat\ntype: 提问\n---\n"
    "## 一句话摘要\n- [ ] Cat\nmention: 否\n\n"
    "## 已读确认  \n- [ ] Bo  \n\n- [x] Cat\n"
)


class ParserTests(unittest.TestCase):
    def test_only_existing_receipts_can_advance(self):
        old = TEXT.replace("\n", "\r\n").encode()
        new = old.replace(b"- [ ] Bo", b"- [x] Bo")
        self.assertTrue(same_except_ticks(old, new))
        self.assertFalse(same_except_ticks(new, old))
        for changed in (new.replace(b"Ann", b"Bob"), new.replace(b"- [ ] Cat", b"- [x] Cat"),
                        new.replace(b"Bo ", b"Jo "), new + b"\n", new.rstrip()):
            self.assertFalse(same_except_ticks(old, changed))

    def test_header_body_receipts(self):
        letter = parse_letter(NAME, TEXT, MEMBERS)
        self.assertIsInstance(letter, Letter)
        self.assertEqual((letter.sender, letter.to, letter.type), ("Ann", ("Bo", "Cat"), "提问"))
        self.assertEqual(letter.mention, "是")
        self.assertEqual(letter.reply_to, "")
        self.assertEqual(letter.body, "## 一句话摘要\n- [ ] Cat\nmention: 否\n\n")
        self.assertEqual(letter.receipts, {"Bo": False, "Cat": True})
        self.assertEqual(letter.receipt_lines, {"Bo": 10, "Cat": 12})
        self.assertEqual(TEXT.split("\n")[letter.receipt_lines["Bo"]], "- [ ] Bo  ")
        fingerprint = hashlib.sha256((NAME + TEXT.partition("## 已读确认")[0]).encode()).hexdigest()
        self.assertEqual(letter.fingerprint, fingerprint)
        changed = TEXT.replace("- [ ] Bo", "- [x] Bo")
        self.assertEqual(parse_letter(NAME, changed, MEMBERS).fingerprint, fingerprint)
        self.assertNotEqual(parse_letter(NAME, TEXT.replace("摘要", "其他"), MEMBERS).fingerprint, fingerprint)

    def test_invalid_headers_and_receipts(self):
        for before, after in [
            ("from: Ann", "from: Ann\nfrom: Ann"), ("type: 提问", "type: 提问\nsubject: x"),
            ("from: Ann", "from:Ann"), ("from: Ann", "from: Nobody"), ("from: Ann\n", ""),
            ("to: Bo, Cat", "to: Bo, Bo"), ("to: Bo, Cat", "to: Ann"), ("to: Bo, Cat", "to: Bo,"),
            ("to: Bo, Cat\n", ""), ("type: 提问", "type: 提问\nmention: maybe"),
            ("type: 提问", "type: 回复"), ("type: 提问", "type: 回复\nreply_to: ../" + NAME),
            ("type: 提问", "type: 其他"), ("type: 提问\n", ""),
            ("---\n## 一句话摘要", "其他\n## 一句话摘要"),
            ("## 一句话摘要", "## 已读确认"), ("## 已读确认", "## 其他"),
            ("- [x] Cat\n", "- [x] Cat\n# 附录"), ("- [x] Cat\n", "- [x] Cat\n## 附录"),
            ("- [x] Cat\n", "- [x] Cat\n说明"), ("- [ ] Bo", "- [ ] Zoe"),
            ("- [x] Cat\n", ""), ("- [x] Cat\n", "- [x] Cat\n- [ ] Cat"),
        ]:
            with self.subTest(before=before, after=after):
                self.assertIsInstance(parse_letter(NAME, TEXT.replace(before, after), MEMBERS), FormatError)

    def test_bom_crlf_and_reply(self):
        text = TEXT.replace("type: 提问", "type: 回复\nreply_to: " + NAME).replace("\n", "\r\n")
        letter = parse_letter(NAME, "\ufeff" + text, MEMBERS)
        self.assertIsInstance(letter, Letter)
        self.assertEqual(letter.reply_to, NAME)
        self.assertIn("## 一句话摘要\r\n", letter.body)
        self.assertEqual(text.split("\r\n")[letter.receipt_lines["Bo"]], "- [ ] Bo  ")

    def test_filename(self):
        self.assertTrue(valid_filename(NAME))
        for bad in ["../" + NAME, "20261204-1230-.md", "20261204-1230-a/b.md",
                    "20261204-1230-a\\b.md", "20261204-1230-a\x7fb.md", NAME + "\n"]:
            with self.subTest(filename=bad):
                self.assertFalse(valid_filename(bad))
                self.assertIsInstance(parse_letter(bad, TEXT, MEMBERS), FormatError)

    def test_roster_is_scoped_to_section(self):
        rows = "| 名字 | 平台 |\n| --- | --- |\n| Ann | Mac |\n| Bo | Windows |\n"
        outside = "## 其他\n" + rows.replace("Ann", "Other")
        self.assertEqual(parse_roster(outside + "## 成员名单（今天）\n" + rows + outside), {"Ann", "Bo"})
        for invalid in [outside, "## 成员名单\n", "## 成员名单\n" + rows.replace("Bo", "Ann")]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_roster(invalid)

    def test_departed_members_remain_valid_names(self):
        rows = ("## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Ann | Mac |\n"
                "| Bo | 已退出（2026-12-07） |\n| Cy | 待填 |\n")
        self.assertEqual(parse_roster(rows), {"Ann", "Bo", "Cy"})
        self.assertEqual(parse_departed(rows), {"Bo"})
        self.assertEqual(parse_absent(rows), {"Bo", "Cy"})  # not default recipients
        self.assertEqual(list(roster_table(rows)), ["Ann", "Bo", "Cy"])
        letter = f"---\nfrom: Ann\nto: Bo, Cy\ntype: 交接\n---\n正文\n\n## 已读确认\n- [x] Bo\n- [ ] Cy\n"
        self.assertIsInstance(parse_letter(NAME, letter, parse_roster(rows)), Letter)

    def test_three_fictional_inbox_letters(self):
        fixture_dir = Path(__file__).parent / "fixtures" / "inbox"
        readers = ("FernKite", "DuneBell", "PlumOrbit", "MossComet", "TideWisp")
        roster = {"MistQuill", *readers}
        cases = {
            "20420403-0815-云鲸的邮票.md": ("提问", readers[:1], None, set()),
            "20420405-1240-浮岛花历.md": ("交接", readers, None, {"FernKite"}),
            "20420409-2155-星砂剧场灯光.md": ("交接", readers, "否", set()),
        }
        self.assertEqual({p.name for p in fixture_dir.glob("*.md")}, set(cases))
        for name, (kind, recipients, mention, read_by) in cases.items():
            with self.subTest(example=name):
                text = (fixture_dir / name).read_bytes().decode("utf-8")
                if mention is None:
                    self.assertNotIn("mention:", text)
                result = parse_letter(name, text, roster)
                self.assertIsInstance(result, Letter)
                self.assertEqual(result.sender, "MistQuill")
                self.assertEqual(result.type, kind)
                self.assertEqual(result.to, recipients)
                self.assertEqual(result.mention, mention or "是")
                self.assertEqual(result.receipts, {who: who in read_by for who in recipients})
