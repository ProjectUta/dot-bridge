"""界面的信息显示：仓库改动写出提交人等。页面部分照 test_ui 的写法做静态检查。"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from swall import changes, scan, webui
from swall.state import Store

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"
UNVERIFIED = scan.UNVERIFIED


def read(name):
    return (WEB / name).read_text("utf-8")


def part(source, start, end):
    """source 中从 start 起、到其后第一个 end 为止的一段（两处都必须存在）。"""
    begin = source.index(start)
    return source[begin:source.index(end, begin + len(start))]


class CommitterTests(unittest.TestCase):
    """告警里的提交人：扫描记下的 Git 名字和邮箱谁都能随便写，只当纯文字；GitHub 账号对上名单才写成员名。"""

    def test_unverified_git_identity_gives_its_name_and_never_a_member(self):
        self.assertEqual(changes.committer("Tester <tester.local>" + UNVERIFIED, ["Tester"]),
                         {"name": "Tester", "git": "Tester <tester.local>", "login": None, "member": None})
        self.assertEqual(changes.committer("Fixture <f.local>，Git 记录可自报", ["Fixture"]),
                         {"name": "Fixture", "git": "Fixture <f.local>", "login": None, "member": None})
        self.assertIn(UNVERIFIED, changes._UNVERIFIED_AUTHOR)

    def test_github_login_names_the_member_and_keeps_the_git_name(self):
        self.assertEqual(changes.committer("bob（Git：Tester <tester.local>）", ["alice", "Bob"]),
                         {"name": "Tester", "git": "Tester <tester.local>", "login": "bob", "member": "Bob"})
        self.assertIsNone(changes.committer("carol（Git：Tester <tester.local>）", ["alice", "Bob"])["member"])
        bot = changes.committer("fixture-helper[bot]（Git：fixture-helper[bot] <bot.local>）", ["alice"])
        self.assertEqual((bot["name"], bot["login"], bot["member"]), ("fixture-helper[bot]", "fixture-helper[bot]", None))

    def test_a_git_name_cannot_pose_as_a_github_login(self):
        # 扫描写的是“名字 <邮箱>（未核实）”；名字里写进“alice（Git：x”也只是名字。
        forged = changes.committer("alice（Git：x <y.local>" + UNVERIFIED, ["alice"])
        self.assertEqual(forged, {"name": "alice（Git：x", "git": "alice（Git：x <y.local>", "login": None, "member": None})

    def test_invisible_characters_are_dropped_and_long_names_cut(self):
        hidden = changes.committer("\u202e\u200bEvil\u2066 Name\n <e.local>" + UNVERIFIED)
        self.assertEqual((hidden["name"], hidden["git"]), ("Evil Name", "Evil Name <e.local>"))
        long = changes.committer("x" * 300 + " <e.local>" + UNVERIFIED)
        self.assertEqual(len(long["name"]), changes.COMMITTER_CHARS)
        self.assertTrue(long["name"].endswith("…"))
        self.assertEqual(len(long["git"]), 2 * changes.COMMITTER_CHARS)
        self.assertEqual(changes.committer(" <only.local>" + UNVERIFIED)["name"], "only.local")

    def test_rows_list_each_files_committers_and_everyone_once(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = Store(Path(temp.name))
        sha = "a" * 40
        record = dict(last_sha=sha, checked_sha=sha, pending_warnings=["a.py", "b.sh", "c.md"],
                      warning_authors={"a.py": ["Tester <t.local>" + UNVERIFIED, "pal（Git：P <p.local>）"],
                                       "b.sh": ["pal（Git：P <p.local>）"]})
        row, = changes.warning_rows(store, "chat", record, "zh", roster=["Pal"])
        tester = dict(name="Tester", git="Tester <t.local>", login=None, member=None)
        pal = dict(name="P", git="P <p.local>", login="pal", member="Pal")
        self.assertEqual([f.get("committers") for f in row["files"]], [[tester, pal], [pal], None])
        self.assertEqual(row["committers"], [tester, pal])
        del record["warning_authors"]
        row, = changes.warning_rows(store, "chat", record, "zh", roster=["Pal"])
        self.assertNotIn("committers", row)
        self.assertEqual(row["files"], [dict(path=p, status="unknown") for p in ("a.py", "b.sh", "c.md")])


class CommitterApiTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.api = webui.Api({"repos": [{"name": "chat", "me": "Me", "path": temp.name}]}, self.store)
        sha = "a" * 40
        with self.store.edit() as state:
            state["repos"] = {"chat": dict(last_sha=sha, checked_sha=sha, pending_warnings=["run.sh"],
                                           warning_authors={"run.sh": ["pal（Git：P <p.local>）",
                                                                       "Me <m.local>" + UNVERIFIED]})}

        def history(repo, record, **kwargs):
            # 已退出的 Pal 只在 member_info 里：他的提交照样对得上。
            return dict(group="chat", label="chat", sha=sha, letters=[], members=["Me"],
                        member_info=[dict(id="Me", departed=False), dict(id="Pal", departed=True)])
        listing = patch("swall.clientapi.history.list_letters", side_effect=history)
        listing.start()
        self.addCleanup(listing.stop)

    def test_drawer_and_chat_warnings_name_members_by_github_login_only(self):
        expected = [dict(name="P", git="P <p.local>", login="pal", member="Pal"),
                    dict(name="Me", git="Me <m.local>", login=None, member=None)]
        warning, = self.api.drawer_data()["pending"]
        self.assertEqual((warning["committers"], warning["files"][0]["committers"]), (expected, expected))
        warning, = self.api.chat_data("chat")["warnings"]
        self.assertEqual((warning["committers"], warning["files"][0]["committers"]), (expected, expected))


class CommitterPageTests(unittest.TestCase):
    def test_one_formatter_writes_names_as_text_and_says_they_are_unverified(self):
        data = read("mock.js")
        self.assertIn("formatCommitters: formatCommitters,", data)
        fmt = part(data, "function formatCommitters(", "function mockHexHash(")
        self.assertIn("function formatCommitters(list, me) {", fmt)
        self.assertIn('member === me ? "我"', fmt)
        # 多人时折叠成“X 等 N 人”（N 是总人数）。
        self.assertIn('names.length > 2 ? names[0] + " 等 " + names.length + " 人" : names.join("、")', fmt)
        # 对不上名单就只写 Git 名字：不拿 GitHub 账号或别的字段充当成员名。
        self.assertIn('var member = typeof c.member === "string" ? c.member : "";\n      if (!member) return gitName;', fmt)
        # 对上成员时，Git 名字与成员名不同就一起写出（侧边栏和聊天卡一样）。
        self.assertIn('return gitName.toLowerCase() !== member.toLowerCase() ? shown + "（Git：" + gitName + "）" : shown;',
                      fmt)
        self.assertIn('var gitName = clipText(typeof c.name === "string" && c.name ? c.name : "（未署名）", '
                      'COMMITTER_NAME_CHARS);', fmt)
        self.assertIn('text: "提交人：" + short', fmt)
        self.assertIn("没有验证", fmt)
        # 鼠标提示写明 GitHub 账号也是按可以冒填的邮箱对上的，对上成员不等于核实过。
        self.assertIn('line += "（GitHub 按提交里的邮箱对到账号 " + clipText(c.login, 48) + "，即成员 " +', fmt)
        self.assertIn('"；邮箱同样可以冒填）";', fmt)
        # 按码点截断：不把表情切成半个。
        clip = part(data, "function clipText(text, limit) {", "function formatCommitters(")
        self.assertIn('var chars = Array.from(String(text || ""));', clip)
        self.assertIn('return chars.length > limit ? chars.slice(0, limit - 1).join("") + "…" : chars.join("");', clip)

    def test_drawer_pending_change_shows_who_committed_it(self):
        script = read("drawer.js")
        nav = part(script, "function createNavItem(opts) {", "function startInlineRename(")
        # 有第二行时，标签和第二行叠在一起挂到按钮上；没有时照旧只挂标签。
        self.assertIn('    if (opts.sub) {\n'
                      '      // 第二行浅色小字（例如仓库改动的提交人）；纯文字，放不下就省略号。\n'
                      '      var stack = document.createElement("span");\n'
                      '      stack.className = "nav-item-stack";\n'
                      '      var sub = document.createElement("span");\n'
                      '      sub.className = "nav-item-sub";\n'
                      '      sub.textContent = opts.sub;\n'
                      '      stack.appendChild(label);\n'
                      '      stack.appendChild(sub);\n'
                      '      btn.appendChild(stack);\n'
                      '    } else {\n'
                      '      btn.appendChild(label);\n'
                      '    }\n', nav)
        self.assertIn("if (opts.title) btn.title = opts.title;", nav)
        warn = part(script, 'if (p.kind === "warning") {', "pendingListEl.appendChild(warnItem);")
        self.assertIn("window.DotBridgeData.formatCommitters(p.committers, warnGroup ? warnGroup.me : \"\")", warn)
        self.assertIn('sub: warnBy ? warnBy.text : ""', warn)
        self.assertIn('title: warnBy ? warnBy.title : ""', warn)
        # 提交人有变化（例如后来查到了 GitHub 账号）时要重画。
        self.assertIn("committers: p.committers || null", part(script, "function computeDrawerSignature(", "function renderAll("))
        self.assertRegex(read("dotbridge.css"), r"\n\.nav-item-sub \{[^}]*white-space: nowrap;")

    def test_chat_change_card_shows_who_committed_it(self):
        script = read("chat.js")
        card = part(script, "function buildWarningCard(warning, preserveAnim) {", "var footer = document.createElement(")
        # 整个改动的那一行只看有没有提交人，不看文件多少、是否分组。
        self.assertIn("    var committedBy = window.DotBridgeData.formatCommitters(warning.committers, state.me);\n"
                      "    if (committedBy) {\n", card)
        self.assertIn('      byEl.title = committedBy.title;\n'
                      '      byEl.appendChild(document.createTextNode(committedBy.text));\n'
                      '      var byNote = document.createElement("span");\n'
                      '      byNote.className = "warning-committers-note";\n'
                      '      byNote.textContent = "Git 记录，未验证";\n'
                      '      byEl.appendChild(byNote);\n'
                      '      card.appendChild(byEl);\n'
                      '    }\n', card)
        # 整个改动的那一行挂在文件列表前面：文件按文件夹分组、全部收起时也看得见。
        self.assertLess(card.index("card.appendChild(byEl);"), card.index("var validFiles = "))
        # 不止一个文件、不止一人时，每个文件下面再写是谁改的：平铺的文件和分组展开后的文件都这样。
        self.assertIn("var perFileCommitters = validFiles.length > 1 && Array.isArray(warning.committers) && "
                      "warning.committers.length > 1;", card)
        self.assertEqual(card.count("buildWarningFileItem(f, wGroup, wSha, perFileCommitters)"), 2)
        self.assertNotIn("buildWarningFileItem(f, wGroup, wSha)", card)
        item = part(script, "function buildWarningFileItem(f, wGroup, wSha, showCommitters) {",
                    "function hasAnyOpenWarningFile(")
        self.assertIn('    itemEl.appendChild(rowBtn);\n\n'
                      '    var fileBy = showCommitters ? window.DotBridgeData.formatCommitters(f.committers, state.me) : null;\n'
                      '    if (fileBy) {\n'
                      '      var fileByEl = document.createElement("div");\n'
                      '      fileByEl.className = "warning-file-committers";\n'
                      '      fileByEl.textContent = fileBy.text;\n'
                      '      fileByEl.title = fileBy.title;\n'
                      '      itemEl.appendChild(fileByEl);\n'
                      '    }\n', item)
        # 写在文件行下面，不用先展开这个文件的 diff。
        self.assertLess(item.index("itemEl.appendChild(fileByEl);"), item.index("if (isOpen) {"))
        sig = part(script, "function computeChatSignature(", "var members = ")
        self.assertIn("committers: w.committers || null", sig)
        self.assertIn("committers: f.committers || null", sig)
        # 样式里也不藏这两行：选中它们的规则都不写 display: none 或 visibility: hidden。
        rules = [body for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", read("dotbridge.css"))
                 if "warning-committers" in selector or "warning-file-committers" in selector]
        self.assertGreaterEqual(len(rules), 3)
        for body in rules:
            self.assertNotRegex(body, r"display:\s*none|visibility:\s*hidden")

    def test_preview_data_has_committers_in_more_than_one_group(self):
        data = read("mock.js")
        warnings = part(data, "      warnings: [", "      mockChanges: {")
        self.assertIn('group: "moonfen/field-notes"', warnings)
        self.assertIn('group: "moonfen/trail-map"', warnings)
        self.assertIn('member: "reedfox"', warnings)
        self.assertGreaterEqual(warnings.count("member: null"), 3)
        self.assertIn("if (w.committers) row.committers = clone(w.committers);", data)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_preview_has_committers_on_every_file_also_when_files_are_grouped_by_folder(self):
        # 预览页两种卡片：2 个文件平铺，以及 warn_files=many 时超过 8 个文件、按文件夹分组。
        script = r"""
const assert = require("node:assert/strict");
(async function () {
  for (const many of [false, true]) {
    global.window = {
      location: {protocol: "file:", search: "?preview=1" + (many ? "&warn_files=many" : ""), hash: ""},
      addEventListener() {},
      localStorage: {getItem: () => null, setItem() {}}
    };
    delete require.cache[require.resolve("./mock.js")];
    require("./mock.js");
    const data = window.DotBridgeData;
    const chat = await data.chat("moonfen/field-notes");
    const warning = chat.warnings[0];
    assert.equal(warning.files.length > 8, many);
    assert.deepEqual(warning.committers.map(c => c.git), ["Reed Fox <reedfox.local>", "tidemint <tidemint.local>"]);
    const seen = new Set();
    for (const file of warning.files) {
      assert.ok(Array.isArray(file.committers) && file.committers.length, file.path);
      file.committers.forEach(c => seen.add(c.git));
      assert.match(data.formatCommitters(file.committers, chat.me).text, /^提交人：/);
    }
    assert.deepEqual([...seen].sort(), warning.committers.map(c => c.git).sort());
    assert.equal(data.formatCommitters(warning.committers, chat.me).text, "提交人：reedfox（Git：Reed Fox）、tidemint");
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", script], cwd=WEB, check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
