import unittest

from swall.richtext import drawn_text, parse, visible


def span(text, *, bold=False, code=False):
    return {"text": text, "bold": bold, "code": code}


class RichTextTests(unittest.TestCase):
    def test_headings_paragraphs_quotes_and_rules(self):
        self.assertEqual(parse("# 一\r\n## 二\n### 三\n段一\n段二\n\n> 甲\n> 乙\n---\n#### 原样"), [
            *({"type": "heading", "level": level, "inlines": [span(title)]}
              for level, title in enumerate("一二三", 1)),
            {"type": "paragraph", "inlines": [span("段一\n段二")]},
            {"type": "quote", "inlines": [span("甲\n乙")]}, {"type": "rule"},
            {"type": "paragraph", "inlines": [span("#### 原样")]},
        ])
        self.assertEqual(parse(" \n\n"), [])
        self.assertEqual(parse("- item\n- - -\n__bold__")[-2:], [
            {"type": "rule"}, {"type": "paragraph", "inlines": [span("bold", bold=True)]}])

    def test_lists_inline_marks_and_text_links(self):
        blocks = parse("- **粗体** 和 `代码`\n* [帮助](https://example.org/a(b))\n1. 甲\n2. 乙")
        self.assertEqual(blocks, [
            {"type": "list", "ordered": False, "items": [
                [span("粗体", bold=True), span(" 和 "), span("代码", code=True)],
                [span("帮助 (https://example.org/a(b))")]]},
            {"type": "list", "ordered": True, "items": [[span("甲")], [span("乙")]]},
        ])
        self.assertEqual(parse("**`code`**")[0]["inlines"], [span("code", bold=True, code=True)])

    def test_a_list_inside_another_keeps_its_place_and_the_numbers_go_on(self):
        source = "1. 甲\n\n   - a\n   - b\n     1) 深\n\n2. 乙\n\t* c\n3. 丙\n\n段\n\n  - 单独\n    - 套着\n段\n    - 不是"
        shape = [(b["type"], b.get("level", 0), b.get("start", 1), ["".join(s["text"] for s in item) for item in b.get("items", [])])
                 for b in parse(source)]
        self.assertEqual(shape, [
            ("list", 0, 1, ["甲"]), ("list", 1, 1, ["a", "b"]), ("list", 2, 1, ["深"]),
            ("list", 0, 2, ["乙"]), ("list", 1, 1, ["c"]), ("list", 0, 3, ["丙"]), ("paragraph", 0, 1, []),
            ("list", 0, 1, ["单独"]), ("list", 1, 1, ["套着"]), ("paragraph", 0, 1, [])])
        self.assertEqual(drawn_text(source), "1. 甲\n\n  - a\n  - b\n\n    1. 深\n\n2. 乙\n\n  - c\n\n3. 丙\n\n段\n\n"
                                             "- 单独\n\n  - 套着\n\n段\n    - 不是")
        deep = parse("\n".join("  " * n + "- x" for n in range(6)))
        self.assertEqual([b.get("level", 0) for b in deep], [0, 1, 2, 3, 3, 3])
        # Four columns in and not inside a list: as written.
        self.assertEqual([b["type"] for b in parse("    - 代码")], ["paragraph"])

    def test_code_fence_preserves_source_and_unknown_syntax_stays_text(self):
        self.assertEqual(parse("```py\n**literal**\n\n<script>\n```\n\n![image](url)"), [
            {"type": "code", "text": "**literal**\n\n<script>"},
            {"type": "paragraph", "inlines": [span("![image](url)")]},
        ])
        literal = "<img src=x onerror=alert(1)><script>alert(2)</script>\n*未闭合"
        self.assertEqual(parse(literal), [{"type": "paragraph", "inlines": [span(literal)]}])
        link = parse("[点此](javascript:alert(1))")[0]["inlines"]
        self.assertEqual(link, [span("点此 (javascript:alert(1))")])

    def test_drawn_text_is_the_text_of_the_blocks(self):
        source = ("# 标题\n段一 **粗** `码` [链接](https://example.org)\n\n- 甲\n- 乙\n7. 丙\n\n> 引\n> 用\n---\n"
                  "```NOT-DRAWN info\n代码\n```\n~~~ ALSO-NOT-DRAWN\n波浪\n~~~")
        self.assertEqual(drawn_text(source), "标题\n\n段一 粗 码 链接 (https://example.org)\n\n- 甲\n- 乙\n\n7. 丙\n\n"
                                             "> 引\n> 用\n\n---\n\n代码\n\n波浪")
        self.assertEqual(drawn_text(" \n"), "")

    def test_visible_drops_characters_that_draw_nothing(self):
        hidden = ("\x00\x07\r\x1b\x7f\x85\u00ad\u034f\u061c\u115f\u180e\u200b\u200c\u200d\u200e\u202e\u2060\u2066"
                  "\u3164\ufe0f\ufeff\uffa0\U000e0001\U000e0041\U000e0100")
        self.assertEqual(visible(f"甲{hidden}乙 👍 é\tz\n"), "甲乙 👍 é\tz\n")
