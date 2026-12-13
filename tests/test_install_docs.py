from pathlib import Path
import re
import unittest


WALL = Path(__file__).resolve().parents[1]


class InstallDocsTests(unittest.TestCase):
    def test_readme_translations_match_commands_structure_and_links(self):
        names = ["README.md", "README.en.md", "README.ja.md"]
        switcher = list(zip(("中文", "English", "日本語"), names))
        fences = re.compile(rb"^```[^\r\n]*\r?\n.*?^```(?=\r?$)", re.M | re.S)

        def contents(data):
            prose = fences.sub(b"", data).decode("utf-8")
            headings = re.findall(r"^(#+) ", prose, re.M)
            commands = re.findall(r"^\| (`[^|]+) \|", prose, re.M)
            links = re.findall(r"\]\(([^)]+)\)", prose)
            return fences.findall(data), headings, commands, links

        original = contents((WALL / names[0]).read_bytes())
        self.assertTrue(original[0])
        for name in names:
            with self.subTest(name=name):
                data = (WALL / name).read_bytes()
                line = data.splitlines()[0].decode("utf-8")
                self.assertEqual(re.findall(r"\[([^]]+)\]\(([^)]+)\)", line), switcher)
                self.assertEqual(contents(data), original)

    def test_move_requires_relinking_and_key_reentry(self):
        text = (WALL / "README.md").read_text("utf-8")
        for token in ("不要移动旧目录或复制 config.json", "绝对路径", "重新输入密钥", "关联工作目录", "删除旧安装"):
            self.assertIn(token, text)
        script = (WALL / "uninstall_windows.ps1").read_text("utf-8-sig")
        self.assertNotIn("再复制 config.json", script)
        self.assertIn("重新输入 API 密钥", script)

    def test_windows_removal_is_bound_and_requires_a_person(self):
        script = (WALL / "uninstall_windows.ps1").read_text("utf-8-sig")
        for token in ("$" + "{dir}及本安装的", "$entry.DotBridgeRoot -ieq $dir", "Read-Host $prompt",
                      "Claude SessionStart hooks", "BRIDGE_ME", "Remove-Item -LiteralPath $apps"):
            self.assertIn(token, script)
        self.assertNotIn("ConfirmPath", script)

    def test_download_blocks_check_exact_names_and_clean_up(self):
        text = (WALL / "README.md").read_text("utf-8")
        for token in ("DotBridge-Setup-$version.exe", '"$hash  $exe"', "不能证明发布者身份",
                      "来源不明", "组织策略", '"$hash  $zip"', "if ($LASTEXITCODE)",
                      "Remove-Item -LiteralPath $dir.FullName", "trap 'rm -rf", "shasum -a 256 -c -"):
            self.assertIn(token, text)
        mac = (WALL / "install_mac.sh").read_text("utf-8")
        self.assertLess(mac.index("输入 YES 下载"), mac.index('fetch_python_archive "$url"'))
        self.assertIn('while [[ -z $backend ]]', mac)
        self.assertLess(mac.index('--finish "$install_dir" --check-only'), mac.index("bootstrap_attempted=1"))
        self.assertLess(mac.index("publish_dotbridge 1"), mac.index("committed=1"))
        self.assertIn("Downgrade / 降级", mac)

    def test_guide_requires_explicit_upgrade_and_human_control(self):
        guide = (WALL / "INSTALL-WITH-AI.md").read_text("utf-8")
        for token in ("SAFETY_WALL_PYTHON", "api-openai", "api-anthropic", "api-gemini"):
            self.assertEqual(guide.count(token), 3)
        for token in ("选择保留时从第 5 步的命令中省略", "a pending decision stays pending", "未確定の選択は保留",
                      "保留当前设置", "Keep current", "現在の設定を維持", "每分钟后台扫描",
                      "background scans every minute", "毎分バックグラウンド", "wizard choices, sign-in and secrets",
                      "Stop on unknown", "設定不明", "设置未知"):
            self.assertIn(token, guide)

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
        self.assertIn(".safety-wall-retained-<设备号>-<inode>", text)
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
