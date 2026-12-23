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
from tests.ui_css import sheet
from tests.i18n_node import page_element, prelude as i18n_prelude

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"
UNVERIFIED = scan.UNVERIFIED


def read(name):
    return (WEB / name).read_text("utf-8")


def part(source, start, end):
    """source 中从 start 起、到其后第一个 end 为止的一段（两处都必须存在）。"""
    begin = source.index(start)
    return source[begin:source.index(end, begin + len(start))]


def run_node(test, script):
    """在 web/v2 下用 node 跑一段脚本，断言失败时把 node 的报错当作测试的报错；没有 node 时跳过。"""
    if not shutil.which("node"):
        test.skipTest("JavaScript runtime")
    result = subprocess.run(["node", "-e", script], cwd=WEB, capture_output=True, encoding="utf-8",
                            errors="replace", timeout=30)
    test.assertEqual(result.returncode, 0, result.stderr)


# 聊天卡片照应用里的样子打开（tests/fake_dom.js 读 chat.html、按页面顺序加载它的脚本），后端是假的。
# 群 o/g：我和另外四人在群（ann 有备注 Annie），eve 在名单上还没入群，old 已退出。各测试改 chat 再 open()。
CHAT_PAGE = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const reed = {name: "Reed Fox", git: "Reed Fox <r.local>", login: "reedfox", member: "ann"};
const mint = {name: "tidemint", git: "tidemint <t.local>", login: null, member: null};
const mine = {name: "Me", git: "Me <m.local>", login: "me", member: "me"};
const letter = (name, fields) => Object.assign({filename: name, folder: "inbox", key: "inbox/" + name,
  title: "T " + name, time: "2026-01-0" + name.slice(1) + "T00:00:00Z"}, fields);
const chat = {ok: true, group: "o/g", label: "G", me: "me", sha: "s1", truncated: 0,
  members: [{id: "ann", display_name: "Annie"}, {id: "me", display_name: "me"}, "bob", "cy", "dee"],
  member_info: [{id: "eve", display_name: "eve"}, {id: "old", display_name: "Oldie", departed: true}],
  messages: [], warnings: []};
const api = {
  client_handshake: () => ({ok: true, language: "zh"}),
  client_chat_target: () => ({ok: true, group: "o/g", chat_open: true}),
  chat_data: () => JSON.parse(JSON.stringify(chat)),
  get_state: () => ({ok: true, language: "zh"}),
  client_theme: () => "light",
  client_chat_focus: () => ({ok: true})
};
let page;
const open = async () => { page = openPage("chat.html", {api}); await page.ready; };
const text = node => page.text(node);
const cardOf = name => document.querySelectorAll(".msg-card").find(c => text(c.querySelector(".msg-title")) === "T " + name);
"""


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
        # 对不上名单就只写 Git 名字：不拿 GitHub 账号或别的字段充当成员名。
        self.assertIn('var member = typeof c.member === "string" ? c.member : "";\n      if (!member) return gitName;', fmt)
        self.assertIn("COMMITTER_NAME_CHARS);", fmt)
        limit = int(re.search(r"var COMMITTER_NAME_CHARS = (\d+);", data).group(1))
        # 写出来的字（中文界面），由 mock.js 里这一个格式化函数给出。
        run_node(self, i18n_prelude() + r"""
const assert = require("node:assert/strict");
global.window = {location: {protocol: "file:", search: "", hash: ""}, addEventListener() {},
                 localStorage: {getItem: () => null, setItem() {}}};
require("./mock.js");
const fmt = window.DotBridgeData.formatCommitters;
const reed = {name: "Reed Fox", git: "Reed Fox <r.local>", login: "reedfox", member: "reedfox"};
const mint = {name: "tidemint", git: "tidemint <t.local>", login: null, member: null};
const mine = {name: "Me", git: "Me <m.local>", login: "me", member: "me"};
assert.equal(fmt([], "me"), null);
// 成员是我就写“我”；对上成员时，Git 名字与成员名不同（不计大小写）就一起写出（侧边栏和聊天卡一样）。
assert.equal(fmt([mine], "me").names, "我");
assert.equal(fmt([Object.assign({}, mine, {name: "Mo"})], "me").names, "我（Git：Mo）");
assert.equal(fmt([reed], "me").names, "reedfox（Git：Reed Fox）");
assert.equal(fmt([Object.assign({}, reed, {name: "ReedFox"})], "me").names, "reedfox");
// 对不上名单就只写 Git 名字：不拿 GitHub 账号充当成员名。没署名的写“（未署名）”。
assert.equal(fmt([{name: "Pine", login: "pinesail", member: null}], "me").names, "Pine");
assert.equal(fmt([{git: "<x.local>"}], "me").names, "（未署名）");
// 两人用顿号连起来；多人时折叠成“X 等 N 人”（N 是总人数）。
assert.equal(fmt([reed, mint], "me").names, "reedfox（Git：Reed Fox）、tidemint");
assert.equal(fmt([mint, reed, mine], "me").names, "tidemint 等 3 人");
const both = fmt([reed, mint], "me");
assert.equal(both.text, "提交人：reedfox（Git：Reed Fox）、tidemint");
// 鼠标提示说没有验证，并写明 GitHub 账号也是按可以冒填的邮箱对上的，对上成员不等于核实过。
assert.deepEqual(both.title.split("\n"), [
  "提交人取自 Git 记录，名字和邮箱谁都能随便填，没有验证：",
  "· Reed Fox <r.local>（GitHub 按提交里的邮箱对到账号 reedfox，即成员 reedfox；邮箱同样可以冒填）",
  "· tidemint <t.local>"]);
assert.equal(fmt([mine], "me").title.split("\n")[1], "· Me <m.local>（GitHub 按提交里的邮箱对到账号 me，即成员 我；邮箱同样可以冒填）");
// 名字按码点截断到 LIMIT 个字，最后一个是省略号，表情不切成半个。
const cut = Array.from(fmt([{name: "😀".repeat(80)}], "me").names);
assert.equal(cut.length, LIMIT);
assert.equal(cut[LIMIT - 1], "…");
assert.ok(cut.slice(0, -1).every(c => c === "😀"));
""".replace("LIMIT", str(limit)))
        # 按码点截断：不把表情切成半个。
        clip = part(data, "function clipText(text, limit) {", "function formatCommitters(")
        self.assertIn('var chars = Array.from(String(text || ""));', clip)
        self.assertIn('return chars.length > limit ? chars.slice(0, limit - 1).join("") + "…" : chars.join("");', clip)

    def test_drawer_pending_change_shows_who_committed_it(self):
        script = read("drawer.js")
        nav = part(script, "function createNavItem(opts) {", "function startInlineRename(")
        self.assertIn("if (opts.title) btn.title = opts.title;", nav)
        warn = part(script, 'if (p.kind === "warning") {', "return warnItem;")
        self.assertIn("window.DotBridgeData.formatCommitters(p.committers, warnGroup ? warnGroup.me : \"\")", warn)
        self.assertIn('sub: warnBy ? warnBy.brief : ""', warn)
        self.assertIn('title: warnBy ? warnBy.title : ""', warn)
        # 提交人有变化（例如后来查到了 GitHub 账号）时要重画。
        self.assertIn("committers: p.committers || null", part(script, "function computeDrawerSignature(", "function renderAll("))
        self.assertRegex(read("dotbridge.css"), r"\n\.nav-item-sub \{[^}]*white-space: nowrap;")
        # 侧边栏里看到的：有第二行时，标签和第二行（提交人）叠在一起挂到按钮上，鼠标提示是说明；没有时照旧只挂标签。
        run_node(self, r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const committers = [{name: "Reed Fox", git: "Reed Fox <r.local>", login: "reedfox", member: "reedfox"},
                    {name: "tidemint", git: "tidemint <t.local>", login: null, member: null}];
const page = openPage("drawer.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, language: "zh", groups: [{group: "o/g", label: "G", me: "reedfox", members: ["reedfox"]}],
    pending: [{kind: "warning", group: "o/g", sha: "abc1234", title: "改了两处", committers},
              {kind: "warning", group: "o/g", sha: "def5678", title: "又改了一处"}]})
}});
run(async () => {
  await page.ready;
  const item = title => document.querySelectorAll(".nav-item").find(btn =>
    btn.querySelectorAll(".nav-item-label").some(label => page.text(label) === title));
  const two = item("改了两处");
  const by = window.DotBridgeData.formatCommitters(committers, "reedfox");  // the group's me
  assert.equal(by.text, "提交人：我（Git：Reed Fox）、tidemint");
  const stack = two.querySelector(".nav-item-stack");
  assert.equal(stack.parentNode, two);
  assert.deepEqual(stack.children.map(c => [c.className, page.text(c)]),
                   [["nav-item-label", "改了两处"], ["nav-item-sub", by.brief]]);  // short in the list, whole in the tip
  assert.equal(by.brief, "提交人：我 和另外 1 人");
  assert.equal(two.title, by.title);
  const one = item("又改了一处");
  assert.equal(one.querySelector(".nav-item-stack"), null);
  assert.equal(one.querySelector(".nav-item-label").parentNode, one);
  assert.equal(one.title, "");
});
""")

    def test_chat_change_card_shows_who_committed_it(self):
        script = read("chat.js")
        card = part(script, "function buildWarningCard(warning, preserveAnim) {", "var footer = document.createElement(")
        # 整个改动的那一行只看有没有提交人，不看文件多少、是否分组。
        self.assertIn("    var committedBy = window.DotBridgeData.formatCommitters(warning.committers, state.me);\n"
                      "    if (committedBy) {\n", card)
        # 卡片上看到的：提交人（我写成“我”），后面跟一句“Git 记录，未验证”，鼠标提示是格式化函数给的说明。
        run_node(self, CHAT_PAGE + r"""
chat.warnings = [{sha: "abc1234", group: "o/g", committers: [mine, mint],
  files: [{path: "a/x.txt", status: "M", committers: [mine]}, {path: "b/y.txt", status: "A", committers: [mint]}]}];
run(async () => {
  await open();
  const card = document.querySelector(".warning-card");
  const by = card.querySelector(".warning-committers");
  assert.equal(by.parentNode, card);
  assert.deepEqual(by.childNodes.map(n => n.nodeType === 3 ? n.textContent : n.className + ":" + text(n)),
                   ["提交人：我、tidemint", "warning-committers-note:Git 记录，未验证"]);
  assert.equal(by.title, window.DotBridgeData.formatCommitters([mine, mint], "me").title);
  assert.ok(card.children.indexOf(by) < card.children.indexOf(card.querySelector(".warning-files")));
});
""")
        # 整个改动的那一行挂在文件列表前面：文件按文件夹分组、全部收起时也看得见。
        self.assertLess(card.index("card.appendChild(byEl);"), card.index("var validFiles = "))
        # 不止一个文件、不止一人时，每个文件下面再写是谁改的：平铺的文件和分组展开后的文件都这样。
        self.assertIn("var perFileCommitters = validFiles.length > 1 && Array.isArray(warning.committers) && "
                      "warning.committers.length > 1;", card)
        self.assertEqual(card.count("buildWarningFileItem(f, wGroup, wSha, perFileCommitters)"), 2)
        self.assertNotIn("buildWarningFileItem(f, wGroup, wSha)", card)
        item = part(script, "function buildWarningFileItem(f, wGroup, wSha, showCommitters) {",
                    "function hasAnyOpenWarningFile(")
        self.assertIn('    var fileBy = showCommitters ? window.DotBridgeData.formatCommitters(f.committers, state.me) : null;\n'
                      '    if (fileBy) {\n'
                      '      var fileByEl = document.createElement("div");\n'
                      '      fileByEl.className = "warning-file-committers";\n'
                      '      fileByEl.textContent = fileBy.text;\n'
                      '      fileByEl.title = fileBy.title;\n'
                      '      itemEl.appendChild(fileByEl);\n'
                      '    }\n', item)
        # 写在文件行下面，不用先展开这个文件的 diff。
        self.assertLess(item.index("itemEl.appendChild(rowBtn);"), item.index("itemEl.appendChild(fileByEl);"))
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

    def test_chat_change_card_says_under_the_path_why_a_name_warns(self):
        run_node(self, CHAT_PAGE + r"""
const files = [{path: ".bridge/protocol.md", status: "A", name_note: "like PROTOCOL.md"},
               {path: ".bridge/notes.txt", status: "A"}];
chat.warnings = [{sha: "abc1234", group: "o/g", files}];
run(async () => {
  await open();
  const items = () => document.querySelectorAll(".warning-file-item");
  const [named, plain] = items();
  // On a line of its own right under the row, not in the path, and there before the file is opened.
  assert.deepEqual(named.children.map(c => [c.className, text(c)]).slice(1), [["warning-file-summary", "like PROTOCOL.md"]]);
  assert.equal(text(named.querySelector(".warning-file-path")), ".bridge/protocol.md");
  assert.ok(named.classList.contains("is-name"));
  assert.equal(plain.children.length, 1);
  assert.ok(!plain.classList.contains("is-name"));
  // A note that comes with a later scan of the same commit shows without anything else changing.
  files[1].name_note = "like Notes.txt";
  await window.DotBridgeV2.refresh(true);
  await page.settle();
  assert.equal(text(items()[1].querySelector(".warning-file-summary")), "like Notes.txt");
  // A path with a character that draws nothing shows by its label, also in the folder heading of a long list; the
  // path stays the key.
  const odd = ".bridge/In\u200dbox/a.md", label = ".bridge/In<U+200D>box/a.md";
  files.push({path: odd, label, status: "A"});
  await window.DotBridgeV2.refresh(true);
  await page.settle();
  assert.equal(text(items()[2].querySelector(".warning-file-path")), label);
  const asked = [];
  api.get_change = (group, sha, path) => { asked.push(path); return {diff: null, diff_note: "", detail: "", explain_status: "none"}; };
  items()[2].querySelector(".warning-file-row").click();
  await page.settle();
  assert.deepEqual(asked, [odd]);
  for (let n = 0; n < 8; n += 1) files.push({path: ".bridge/inbox/" + n + ".md", status: "A"});
  await window.DotBridgeV2.refresh(true);
  await page.settle();
  const headings = document.querySelectorAll(".warning-group-path").map(text);
  assert.ok(headings.includes(".bridge/In<U+200D>box"), headings.join());
  assert.ok(headings.includes(".bridge/inbox"));
});
""")
        rules = {" ".join(selector.split()): body for selector, body in
                 re.findall(r"([^{}]+)\{([^{}]*)\}", read("dotbridge.css")) if "is-name" in selector}
        self.assertEqual(len(rules), 2)
        self.assertRegex(next(body for selector, body in rules.items() if "summary" not in selector), r"white-space:\s*normal")
        self.assertRegex(next(body for selector, body in rules.items() if "summary" in selector), r"overflow-wrap:\s*anywhere")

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
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=WEB, check=True, timeout=10)


class MemberLineTests(unittest.TestCase):
    """标题下的成员行：人数加名字，放不下省略号；点开小面板列全部成员。"""

    def test_header_line_is_a_button_with_a_panel(self):
        page = read("chat.html")
        self.assertIn('<button class="chat-sub chat-members-btn is-hidden-el group-only-el" id="chat-members" type="button" '
                      'aria-haspopup="dialog" aria-expanded="false" aria-controls="chat-members-panel"', page)
        self.assertIn('<span class="chat-members-text" id="chat-members-text"></span>', page)
        tag, attrs = page_element(page, "chat-members-panel")
        self.assertEqual((tag, attrs.get("class"), attrs.get("role"), attrs.get("aria-label")),
                         ("div", "members-panel is-hidden-el group-only-el", "dialog", "群成员"))

    def test_line_counts_members_and_puts_me_first(self):
        script = read("chat.js")
        roster = part(script, "function memberRoster() {", "function renderMemberLine() {")
        # Everyone in the group, me first; those who muted the group are in it too, in a group of their own (L4).
        self.assertIn("var meFirst = inGroup.filter(function (m) { return m.id === me; }).concat(inGroup.filter("
                      "function (m) { return m.id !== me; }));", roster)
        self.assertIn("active: meFirst.filter(function (m) { return !m.muted; }),", roster)
        self.assertIn("departed: rest.filter(function (m) { return m.departed; })", roster)
        line = part(script, "function renderMemberLine() {", "function renderMembersPanel(")
        # 人数加名字：我写“我”、排第一，其余照名单顺序，有备注的写备注；没入群的和退出的不算。
        run_node(self, CHAT_PAGE + r"""
run(async () => {
  await open();
  assert.equal(text(document.getElementById("chat-members-text")), "5 位成员：我、Annie、bob、cy、dee");
});
""")
        # 没有群、或群里没有在群成员时整行藏起来并关上面板；面板开着时随数据刷新重画。
        self.assertIn('      chatMembersTextEl.textContent = "";\n'
                      '      chatMembersEl.classList.add("is-hidden-el");\n'
                      '      setMembersPanelOpen(false);\n'
                      '      return;\n', line)
        self.assertIn('    chatMembersEl.classList.remove("is-hidden-el");\n'
                      '    if (membersPanelOpen) renderMembersPanel(roster);\n', line)
        header = part(script, "function renderHeader() {", "function renderFeed(")
        self.assertEqual(header.count("renderMemberLine();"), 2)
        self.assertNotIn('createTextNode(" · ")', header)

    def test_panel_lists_me_first_and_departed_last_in_grey(self):
        script = read("chat.js")
        panel = part(script, "function renderMembersPanel(roster) {", "function setMembersPanelOpen(")
        self.assertLess(panel.index("roster.active.forEach"), panel.index("roster.notJoined.forEach"))
        self.assertLess(panel.index("roster.notJoined.forEach"), panel.index("roster.departed.forEach"))
        self.assertIn("el.textContent = text;", panel)
        # 点开成员行：我排第一，有备注的写“备注（账号）”，没入群的和退出的排在最后、灰色，每行的鼠标提示就是这一行。
        run_node(self, CHAT_PAGE + r"""
run(async () => {
  await open();
  page.fire(document.getElementById("chat-members"), "click");
  const rows = document.querySelectorAll("#chat-members-panel .members-panel-row");
  assert.deepEqual(rows.map(r => [text(r), r.className]), [
    ["我（me）", "members-panel-row is-me"], ["Annie（ann）", "members-panel-row"], ["bob", "members-panel-row"],
    ["cy", "members-panel-row"], ["dee", "members-panel-row"],
    ["eve（未入群）", "members-panel-row is-departed"], ["Oldie（old）（已退出）", "members-panel-row is-departed"]]);
  assert.ok(rows.every(r => r.title === text(r)));
});
""")
        self.assertRegex(read("dotbridge.css"), r"\n\.members-panel-row\.is-departed \{ color: var\(--ink-muted\); \}")

    def test_panel_opens_without_dragging_the_window_and_closes_like_a_menu(self):
        script = read("chat.js")
        wiring = part(script, "if (chatMembersEl && membersPanelEl) {", "toSelectAllEl.addEventListener(")
        # 标题栏是拖动区（bindWindowDrag，在捕获阶段听）：成员面板是 dialog，拖动区不从它开始拖；按下也不往外传。
        self.assertIn('window.DotBridgeData.bindWindowDrag(document.getElementById("chat-head"), "chat");', script)
        self.assertIn('id="chat-members-panel" role="dialog"', read("chat.html"))
        self.assertIn("[role='dialog']", part(read("mock.js"), "bindWindowDrag: function", "region.addEventListener("))
        self.assertIn('el.addEventListener("mousedown", function (ev) { ev.stopPropagation(); });', wiring)
        self.assertIn("[chatMembersEl, membersPanelEl].forEach", wiring)
        self.assertIn('chatMembersEl.addEventListener("click", function (ev) {\n'
                      '      ev.stopPropagation();\n'
                      '      if (state.toDropdownOpen) setToDropdownOpen(false);\n'
                      '      setMembersPanelOpen(!membersPanelOpen);\n'
                      '    });', wiring)
        self.assertIn('if (ev.key === "Escape" && membersPanelOpen) setMembersPanelOpen(false);', wiring)
        # 点别处就关：在捕获阶段听，点到会截住冒泡的控件（例如“发给”小框）也关。
        self.assertIn('document.addEventListener("click", function (ev) {\n'
                      '      if (membersPanelOpen && !chatMembersEl.contains(ev.target) && !membersPanelEl.contains(ev.target)) {\n'
                      '        setMembersPanelOpen(false);\n'
                      '      }\n'
                      '    }, true);', wiring)
        opener = part(script, "function setMembersPanelOpen(open) {", "function renderHeader() {")
        self.assertIn('chatMembersEl.setAttribute("aria-expanded", membersPanelOpen ? "true" : "false");', opener)

    def test_line_shrinks_with_an_ellipsis_and_leaves_the_right_side_alone(self):
        css = read("dotbridge.css")
        self.assertRegex(css, r"\n\.chat-members-text \{\s*min-width: 0;\s*overflow: hidden;\s*text-overflow: ellipsis;"
                              r"\s*white-space: nowrap;\s*\}")
        # 左边（徽标、群名、成员行）可以缩，右边按钮区（筛选按钮和关闭按钮）不缩，不会被成员行挤掉。
        self.assertRegex(css, r"\n\.chat-head-left \{[^}]*min-width: 0;")
        self.assertRegex(css, r"\n\.chat-head-right \{[^}]*flex-shrink: 0;")
        self.assertIn(".chat-title-col { min-width: 0; position: relative; }", css)

    def test_device_chat_shows_the_device_line_instead_of_the_members(self):
        # 和另一台设备私聊时没有群成员：成员行和面板只在群聊里显示，设备的信息写在另一行。
        # 设备的会话往它的标题行整个写文字（textContent），给它成员行就会把成员行里的文字和 ▾ 一起冲掉。
        page = read("chat.html")
        self.assertIn('<div class="chat-sub device-only-el is-remote-too" id="device-chat-sub"></div>',
                      part(page, '<div class="chat-title-col">', '<div class="chat-head-right">'))
        css = read("dotbridge.css")
        self.assertIn(".chat-window.is-device-mode .group-only-el {\n  display: none !important;\n}", css)
        self.assertIn(".chat-window:not(.is-device-mode) .device-only-el {\n  display: none !important;\n}", css)
        script = read("chat.js")
        self.assertIn('var deviceChatSubEl = document.getElementById("device-chat-sub");', script)
        host = part(script, "window.DotBridgeDevices.createChatController)({", "})")
        self.assertIn("chatMembersEl: deviceChatSubEl,", host)
        self.assertNotIn("chatMembersEl: chatMembersEl", host)
        self.assertNotIn("chatMembersTextEl", host)
        # 进设备私聊（以及换群）时离开原来的群：开着的成员面板同“发给”小框一起关上。
        leave = part(script, "function leaveGroup() {", "function switchComposerGroup(")
        self.assertIn("    setToDropdownOpen(false);\n    setMembersPanelOpen(false);\n", leave)
        self.assertIn("leaveGroup();", part(script, "if (!inDeviceMode && state.groupId) {", "}"))
        self.assertIn("leaveGroup();", part(script, "function switchComposerGroup(group) {", "}"))
        self.assertIn("host.chatMembersEl.textContent = subParts.join(", read("devices.js"))


class PendingGroupsTests(unittest.TestCase):
    """侧边栏待审：聊天窗口开着也列出所有群，按群分小标题，当前打开的群排第一，每条只写“发件人 · 标题”。"""

    def test_every_group_is_listed_even_while_the_chat_is_open(self):
        script = read("drawer.js")
        self.assertNotIn("filterGroup", script)
        render = part(script, "function renderPending(pending) {", "function renderStarred(")
        self.assertIn("var buckets = orderPendingByGroup(pending, groups, syncPendingLead(state.chatTarget));", render)
        # 聊天窗口开着也不筛掉别的群：打开的群只用来排序。
        self.assertEqual(render.count("state.chatTarget"), 1)
        self.assertNotIn("buckets = buckets", render)
        self.assertNotIn("buckets.filter(", render)
        self.assertIn('sorted.push({ kind: "group-head", group: bucket.group, count: bucket.items.length,\n'
                      '                      label: getGroupLabel(bucket.group) || first.label || bucket.group });', render)
        head = part(read("drawer.js"), "function createPendingGroupHead(head) {", "function renderPending(")
        self.assertIn("count.textContent = String(head.count);\n    el.appendChild(label);\n    el.appendChild(count);", head)
        self.assertIn("var showHeads = groups.length > 1 || buckets.length > 1;", render)
        self.assertIn("build: function () { return createPendingGroupHead(p); }", render)
        # 群名只在小标题里写一次，条目里不再带群名。
        self.assertNotIn("getGroupLabel(p.group)", render)
        self.assertIn("label: warnTitle,", render)
        self.assertIn('labelParts.push({ text: " · " + title });', render)

    def test_the_open_chat_group_comes_first_and_changes_lead_each_group(self):
        order = part(read("drawer.js"), "function orderPendingByGroup(list, groups, target) {",
                     "function getVisiblePendingLetters(")
        # 和自己的设备私聊时聊天窗口里没有群，哪个群都不提到最前。
        self.assertIn("var current = (target && target.chatOpen && !target.device && target.group) ? target.group : null;",
                      order)
        # 其余的群从 1 起按群组列表排，当前打开的群是 0，排第一。
        self.assertIn("if (g && g.group && !Object.prototype.hasOwnProperty.call(rank, g.group)) rank[g.group] = i + 1;",
                      order)
        self.assertIn("if (current) rank[current] = 0;", order)
        self.assertIn("buckets.sort(function (a, b) { return rankOf(a.group) - rankOf(b.group); });", order)
        self.assertIn('return (a.kind === "warning" ? 0 : 1) - (b.kind === "warning" ? 0 : 1);', order)
        # 聊天窗口开着时也列出所有群：这里只排先后，不按当前群把别的群筛掉。分组的循环整段钉住；
        # 打开的群（参数 target 和由它得出的 current）只在算排名时用到，也不另读 state.chatTarget。
        self.assertIn('    (Array.isArray(list) ? list : []).forEach(function (p) {\n'
                      '      if (!p) return;\n'
                      '      var key = p.group || "";\n'
                      '      if (!byGroup[key]) {\n'
                      '        byGroup[key] = { group: key, items: [] };\n'
                      '        buckets.push(byGroup[key]);\n'
                      '      }\n'
                      '      byGroup[key].items.push(p);\n'
                      '    });\n', order)
        self.assertNotRegex(order, r"!==?\s*current\b|\bcurrent\s*!==?")
        self.assertEqual((order.count("current"), order.count("target")), (3, 6))
        self.assertNotIn("chatTarget", order)
        self.assertNotIn(".filter(", order)

    def test_selection_and_batch_order_follow_the_shown_order(self):
        visible = part(read("drawer.js"), "function getVisiblePendingLetters(data, target) {",
                       "function prunePendingSelection(")
        self.assertIn("orderPendingByGroup(list, groups, target).forEach(function (bucket) {", visible)
        # 多选、拖选只收信，不收告警。
        self.assertIn('if (p.kind === "warning" || !p.queue_key) return;', visible)
        self.assertNotIn("target.group", visible)
        self.assertRegex(read("dotbridge.css"), r"\n\.nav-subhead \{[^}]*justify-content: space-between;")

    def test_a_double_click_opens_only_the_item_clicked_first(self):
        # 点开一项会让它的群排到最上面、列表随即重排；双击的第二下落在挪过来的别的项上，不能把那一项打开，
        # 也不能顺手清掉它的 New。待审的信和告警都只认第一下（按键触发的点击 detail 是 0，照常打开）。
        render = part(read("drawer.js"), "function renderPending(pending) {", "function renderStarred(")
        guard = "if (ev && ev.detail > 1) return;"
        self.assertEqual(render.count(guard), 2)
        for start, end in (('if (p.kind === "warning") {', "return warnItem;"),
                           ('var queueKey = p.queue_key || "";', "return item;")):
            click = part(part(render, start, end), "onClick: function (ev) {", "onContextMenu:")
            self.assertLess(click.index(guard), click.index("applyOptimisticTarget("), start)


class StarredGroupTests(unittest.TestCase):
    def test_starred_topic_names_its_group_in_grey_when_there_are_several_groups(self):
        script = read("drawer.js")
        starred = part(script, "function renderStarred(starred) {", "function renderFooter(")
        self.assertIn("var manyGroups = Boolean(state.data && Array.isArray(state.data.groups) && "
                      "state.data.groups.length > 1);", starred)
        self.assertIn('[{ text: title }, { text: " · " + starGroupLabel, className: "nav-item-group" }]', starred)
        self.assertIn('title: starGroupLabel ? title + " · " + starGroupLabel : "",', starred)
        # 只有一个群时照旧只写标题。
        self.assertIn('var starGroupLabel = manyGroups ? (getGroupLabel(s.group) || s.label || s.group || "") : "";',
                      starred)
        nav = part(script, "function createNavItem(opts) {", "function startInlineRename(")
        self.assertIn("partEl.textContent = part.text;", nav)
        self.assertRegex(read("dotbridge.css"), r"\.nav-item:hover \.nav-item-label \.nav-item-group \{\s*"
                                           r"color: var\(--ink-faint\);")


class RecipientsTests(unittest.TestCase):
    """卡片发件人后面写发给谁、类型和“@我”；回复条写“回复 reedfox：标题”。只是显示。"""

    def test_card_says_who_the_letter_went_to(self):
        script = read("chat.js")
        to = part(script, "function formatRecipients(msg) {", "function mentionsMe(msg) {")
        self.assertIn('var senderId = msg.sender || msg.from || "";', to)
        self.assertIn("return !m.departed && !m.muted && m.id !== senderId;", to)   # everyone: not those who muted it
        self.assertIn('if (everyone.length > 1 && everyone.every(function (m) { return to.indexOf(m.id) !== -1; })) '
                      'return ', to)
        # “我”排第一；超过三人时折叠。
        self.assertIn("var ordered = to.filter(function (id) { return id === me; }).concat(to.filter(function (id) "
                      "{ return id !== me; }));", to)
        # 卡片上看到的：发给发件人以外的全部在群成员时写“全体”；我写“我”、排第一，有备注的写备注；三人以内用顿号连起来，
        # 超过三人写前两个加总人数；没写收件人的不写。
        run_node(self, CHAT_PAGE + r"""
chat.messages = [
  letter("m1", {sender: "ann", to: ["me", "bob", "cy", "dee"]}),
  letter("m2", {sender: "bob", to: ["cy", "me"]}),
  letter("m3", {sender: "old", to: ["bob", "cy", "me", "eve"]}),
  letter("m4", {sender: "me", to: ["ann", "bob", "cy", "eve"]}),
  letter("m5", {sender: "ann", to: ["bob", "cy", "eve"]}),
  letter("m6", {sender: "ann", to: []})];
run(async () => {
  await open();
  const to = name => { const el = cardOf(name).querySelector(".msg-to"); return el ? text(el) : null; };
  assert.deepEqual(["m1", "m2", "m3", "m4", "m5", "m6"].map(to),
                   ["→ 全体", "→ 我、cy", "→ 我、bob 等 4 人", "→ Annie、bob 等 4 人", "→ bob、cy、eve", null]);
});
""")

    def test_card_meta_adds_type_and_mention_after_the_sender(self):
        script = read("chat.js")
        meta = part(script, 'who.className = "msg-who";', "meta.appendChild(who);")
        sender = meta.index("formatMessageSender(m, isMine)")
        for needle in ('toEl.className = "msg-to";', 'typeTag.className = "msg-type-tag";',
                       'mentionTag.className = "msg-mention-tag";'):
            self.assertGreater(meta.index(needle), sender, needle)
            self.assertLess(meta.index(needle), meta.index("if (m.delivery_failed) {"), needle)
        self.assertIn('          who.appendChild(mentionTag);\n        }\n      }\n', meta)
        # 三样都挂到发件人那一行上、紧跟发件人：发给谁、信的类型、@ 到我时的“@我”（格式错误的信不挂）。
        run_node(self, CHAT_PAGE + r"""
chat.messages = [
  letter("m1", {sender: "ann", to: ["me", "bob"], type: "提问", mention: true}),
  letter("m2", {sender: "bob", to: ["me"], type: "请求"}),
  letter("m3", {sender: "cy", to: ["bob"], mention: true}),
  letter("m4", {sender: "me", to: ["me", "bob"], mention: true}),
  letter("m5", {sender: "dee", to: ["me"], type: "提问", mention: true, format_error: "bad"})];
run(async () => {
  await open();
  const who = name => cardOf(name).querySelector(".msg-who").childNodes
    .filter(n => n.nodeType === 3 || /^msg-(to|type-tag|mention-tag)$/.test(n.className))
    .map(n => n.nodeType === 3 ? n.textContent : n.className + ":" + text(n));
  assert.deepEqual(who("m1"), ["Annie (ann)", "msg-to:→ 我、bob", "msg-type-tag:提问", "msg-mention-tag:@我"]);
  assert.deepEqual(who("m2"), ["bob", "msg-to:→ 我", "msg-type-tag:请求"]);
  assert.deepEqual(who("m3"), ["cy", "msg-to:→ bob"]);
  assert.deepEqual(who("m4"), ["我", "msg-to:→ 我、bob"]);
  assert.deepEqual(who("m5"), ["dee"]);
});
""")
        mention = part(script, "function mentionsMe(msg) {", "function setToDropdownOpen(")
        self.assertIn("msg.mention === true && me && senderId !== me && Array.isArray(msg.to) && "
                      "msg.to.indexOf(me) !== -1", mention)
        css = sheet("dotbridge.css")
        self.assertRegex(css, r"\n\.msg-to \{[^}]*font-size: 11\.5px;[^}]*color: var\(--ink-muted\);")
        self.assertRegex(css, r"\n\.msg-mention-tag \{\s*color: var\(--blue\);")
        self.assertLess(css.index("\n.msg-to {"), css.index("\n.msg-time {"))

    def test_reply_bar_names_the_sender_and_nothing_else_changes(self):
        script = read("chat.js")
        bar = part(script, "function renderReplyBar() {", "function activateReplyForMessage(")
        self.assertIn("var replyTo = state.replyTarget.sender;", bar)
        # 回复条看到的：“回复 发件人：标题”，我写“我”，有备注的写备注，没有发件人时只写“回复：”；鼠标提示同一句。
        run_node(self, CHAT_PAGE + r"""
chat.messages = [letter("m1", {sender: "ann"}), letter("m2", {sender: "bob"}), letter("m3", {sender: "me"}),
                 letter("m4", {})];
run(async () => {
  await open();
  const bar = document.getElementById("reply-bar-text");
  const seen = [];
  for (const name of ["m1", "m2", "m3", "m4"]) {
    await window.DotBridgeV2.focus("o/g", name);
    await page.settle();
    seen.push(text(bar));
    assert.equal(bar.title, text(bar));
  }
  assert.deepEqual(seen, ["回复 Annie：T m1", "回复 bob：T m2", "回复 我：T m3", "回复：T m4"]);
});
""")
        activate = part(script, "function activateReplyForMessage(msg) {", "function clearReplyTarget(")
        # 回复逻辑不动：仍按原来的方式定回复对象和默认收件人。
        self.assertIn('sender: msg.sender || msg.from || ""', activate)
        self.assertIn("state.selectedRecipients = resolveDefaultReplySender(msg);", activate)
        # 点卡片进入回复、再点退出回复，和从侧边栏点信进入回复，这三处照原样。
        click = part(script, "function toggleLetter() {", 'card.addEventListener("click", function (ev) {')
        self.assertIn('        if (isCurrentlyOpen) {\n'
                      '          state.expandedId = null;\n'
                      '          state.focusId = null;\n'
                      '          state.lastAppliedFocus = null;\n'
                      '          clearReplyTarget(true);\n', click)
        self.assertIn('          state.lastAppliedFocus = msgKey;\n'
                      '          activateReplyForMessage(m);\n', click)
        self.assertIn('          drawOpened(m, focusCall, { preserveAnim: true });\n'
                      '          markMessageSeen(m, true);\n', click)   # opened by the user: overrides "mark as unseen"
        self.assertIn('              if (focusMsg) {\n'
                      '                activateReplyForMessage(focusMsg);\n'
                      '              }\n', script)


if __name__ == "__main__":
    unittest.main()
