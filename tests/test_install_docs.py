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

    def test_portable_move_and_source_uninstall(self):
        text = (WALL / "README.md").read_text("utf-8")
        for token in ("整体移动文件夹", "Dot Bridge.exe", "DPAPI", "单独登录", "Uninstall.exe"):
            self.assertIn(token, text)
        script = (WALL / "uninstall_windows.ps1").read_text("utf-8-sig")
        self.assertNotIn("再复制 config.json", script)
        self.assertIn("重新输入 API 密钥", script)

    def test_windows_removal_is_bound_and_requires_a_person(self):
        script = (WALL / "uninstall_windows.ps1").read_text("utf-8-sig")
        for token in ("$" + "{dir}及本安装的", "$entry.DotBridgeRoot -ieq $dir", "Read-Host $prompt",
                      "Remove-Item -LiteralPath $apps"):
            self.assertIn(token, script)
        self.assertNotIn("ConfirmPath", script)
        # Every way of uninstalling, the Apps entry's -NoNotify too, takes back the Claude settings, by one rule.
        self.assertIn("$cleanSettings = $isInstall", script)
        self.assertNotIn("--drop-identity", script)
        # The portable app's uninstall dialog says what its step does: takes back, never "restores backups" (it
        # keeps the user's backup and only says so; the details are in what it says at the end). Its labels do not
        # wrap: the line stays of the order of the others.
        from swall import i18n
        for language, kept in (("zh", "备份"), ("en", "backups"), ("ja", "バックアップ")):
            line = i18n.t("remove_hooks", language)
            self.assertIn(kept, line)
            self.assertNotRegex(line, "恢复备份|Restore backups|バックアップを復元")
            others = [i18n.t(key, language) for key in ("remove_stop", "remove_links", "remove_app", "remove_keep")]
            self.assertLessEqual(len(line), 1.5 * max(map(len, others)), line)

    def test_download_blocks_check_exact_names_and_clean_up(self):
        text = (WALL / "README.md").read_text("utf-8")
        for token in ("DotBridge-Setup-$version.exe", '"$hash  $exe"', "不能证明发布者身份",
                      "来源不明", "组织策略", "ZIP 不能单独安装", "-Python $env:SAFETY_WALL_PYTHON"):
            self.assertIn(token, text)
        mac = (WALL / "install_mac.sh").read_text("utf-8")
        self.assertLess(mac.index("输入 YES 下载"), mac.index('fetch_python_archive "$url"'))
        self.assertIn('while [[ -z $backend ]]', mac)
        self.assertLess(mac.index('--finish "$install_dir" --check-only'), mac.index("bootstrap_attempted=1"))
        self.assertLess(mac.index("publish_dotbridge 1"), mac.index("committed=1"))
        self.assertIn("Downgrade / 降级", mac)

    def test_guide_requires_explicit_upgrade_and_human_control(self):
        guide = (WALL / "INSTALL-WITH-AI.md").read_text("utf-8")
        for token in ("DotBridge-Setup-{{VERSION}}.exe", "{{SHA256}}", "{{URL}}",
                      # r-install S11: macOS installs from its package again, checked before it is extracted.
                      "{{MAC_URL}}", "'{{MAC_SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -",
                      "bash install_mac.sh --detect"):
            self.assertEqual(guide.count(token), 3, token)
        for token in ("升级", "upgrade", "更新", "登录", "sign in", "ログイン"):
            self.assertIn(token, guide)

    def test_readme_installs_macos_from_its_checked_package(self):
        # r-install S11: README keeps one-step macOS install from the Release (the package it also updates from).
        for name in ("README.md", "README.en.md", "README.ja.md"):
            with self.subTest(name=name):
                text = (WALL / name).read_text("utf-8")
                section = text.split("### 3. macOS", 1)[1].split("\n### ", 1)[0]
                block = section.split("```bash", 1)[1].split("```", 1)[0]
                self.assertLess(block.index('shasum -a 256 -c "$zip.sha256"'), block.index("unzip"))
                self.assertLess(block.index("unzip"), block.index("bash install_mac.sh"))
                # Pasted into Terminal it runs in the login shell, zsh on macOS, where read -p reads from a
                # coprocess: the prompt is printed by itself, as both shells take it. The version's dots are a
                # bracket expression, never an escape that one shell's quoting would take away.
                self.assertIn("printf 'Release version (e.g. 0.9.1): '\n  read -r version\n", block)
                self.assertNotRegex(block, r"\bread\b[^\n]*\s-[A-Za-z]*p")
                self.assertIn("=~ ^[0-9]+[.][0-9]+[.][0-9]+$ ]]", block)
                self.assertIn("dot-bridge-<", section)
                self.assertNotIn("源码安装（进阶）", text.split("### 2.", 1)[1].split("### 3.", 1)[0])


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
        self.assertIn("两种选择都执行第 1 步", section)
        # Two choices on uninstalling: leaving the group chats, or only reinstalling or moving (no "stay" any more).
        for name, heading in (("README.md", "## 卸载与退出群聊"), ("README.en.md", "## Uninstall or leave groups"),
                              ("README.ja.md", "## アンインストールとグループからの退会")):
            whole = (WALL / name).read_text("utf-8")
            part = whole.split(heading, 1)[1].split("\n## ", 1)[0]
            self.assertNotRegex(whole, r"-Stay\b|--stay\b")   # the command table neither
            self.assertIn("uninstall_windows.ps1 -Leave -DryRun", part)
            self.assertIn("uninstall_mac.sh --leave --dry-run", part)
        self.assertRegex(section, r"1\. [^。]*SessionStart[^。]*接了自己操作的保留")
        self.assertRegex(section, r"BRIDGE_ME[^。]*记录收回：原来没有的删掉，原来是别的值的改回")
        self.assertIn("默认卸载保留安装目录和数据", section)
        self.assertRegex(section, r"-RemoveFiles[^。]*--remove-files[^。]*才删除整个安装目录[^。]*确认")
        self.assertNotIn("删干净", section)
