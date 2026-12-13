from pathlib import Path
import unittest


WALL = Path(__file__).resolve().parents[1]


class InstallDocsTests(unittest.TestCase):
    def test_hook_docs_cover_extended_stale_commands(self):
        for name in ("README.md", "SPEC.md"):
            with self.subTest(name=name):
                text = (WALL / name).read_text("utf-8")
                self.assertRegex(text, r"main\.py[^。\n]*已消失[^。\n]*追加[^。\n]*保留")

    def test_analysis_example_uses_inline_letter(self):
        text = (WALL / "README.md").read_text("utf-8")
        example = text.split("### 真机分析冒烟测试", 1)[1].split("```powershell", 1)[1].split("```", 1)[0]
        self.assertIn('letter = """---\nfrom: ', example)
        self.assertNotIn("fixtures/inbox", example)
        self.assertNotIn(".glob(", example)

    def test_mac_leftovers_include_record_and_cleanup_command(self):
        text = (WALL / "README.md").read_text("utf-8").split("### 卸载后会留下什么", 1)[1]
        self.assertIn("~/Library/LaunchAgents/.safety-wall-<Label>.record", text)
        self.assertIn("--no-notify --remove-files", text)

    def test_readme_explains_default_cleanup_and_optional_removal(self):
        text = (WALL / "README.md").read_text("utf-8")
        section = text.split("## 卸载与退出群聊", 1)[1].split("\n## ", 1)[0]
        self.assertRegex(section, r"-Leave[^。]*-Stay[^。]*执行第 1 步")
        self.assertRegex(section, r"1\. [^。]*SessionStart[^。]*接了自己操作的保留")
        self.assertRegex(section, r"退出群聊时[^。]*BRIDGE_ME[^。]*删")
        self.assertIn("默认卸载保留安装目录和数据", section)
        self.assertRegex(section, r"-RemoveFiles[^。]*--remove-files[^。]*才删除整个安装目录[^。]*确认")
        self.assertNotIn("删干净", section)
