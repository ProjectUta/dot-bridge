"""The sidebar's group panels in every interface language: adding a group and creating a bridge, inviting a member,
leaving a group (drawer.js from "预览通用组件" to "通知信箱面板", the groupadmin catalog).

Node runs the real sidebar page in tests/fake_dom.js with the preview data of mock.js or a fake backend. A panel
switched to a language without reloading must read exactly like the panel opened in that language, keep what was
typed and what is in flight, and show none of its own Chinese text in en or ja.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
const defer = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
const byId = id => document.getElementById(id);
const text = id => byId(id).textContent;
const shown = id => !byId(id).closest(".is-hidden-el");
const switchTo = async (page, lang) => {
  const select = byId("setting-language");
  select.value = lang;
  page.fire(select, "change");
  await page.settle();
};
// A sidebar with one writable group behind a fake backend; api adds or replaces methods, search is the
// page's query ("?open=invite").
const sidebar = (api, search) => openPage("drawer.html", {search: search || "", api: Object.assign({
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}], pending: []}),
  set_language: () => ({ok: true, message: "ok"})
}, api)});
"""

# Preview states past the first step of a panel: steps run in the preview page (mock.js data) before the dump.
# ["type", id, value], ["tick", id], ["click", id or "first:selector" or "last:selector"].
STATES = {
    "check-will-join": ("open=add-group", [["type", "add-group-link", "owner/demo"], ["click", "add-group-check-btn"]]),
    "check-read-only": ("open=add-group", [["type", "add-group-link", "owner/readonly"],
                                           ["click", "add-group-check-btn"]]),
    "check-no-bridge": ("open=add-group", [["type", "add-group-link", "owner/nobridge"],
                                           ["click", "add-group-check-btn"]]),
    "check-added-request": ("open=add-group", [["type", "add-group-link", "demo/reed-songs"],
                                               ["click", "add-group-check-btn"],
                                               ["click", "last:.sheet-result-action"]]),
    "empty-link": ("open=add-group", [["click", "add-group-check-btn"]]),
    "bridge-form": ("open=add-group", [["type", "add-group-link", "owner/nobridge"], ["click", "add-group-check-btn"],
                                       ["click", "first:.sheet-result-action"]]),
    "bridge-preview": ("open=add-group", [["type", "add-group-link", "owner/nobridge"],
                                          ["click", "add-group-check-btn"], ["click", "first:.sheet-result-action"],
                                          ["tick", "bridge-agents-line"], ["type", "bridge-workdir", "/demo/clone"],
                                          ["click", "add-group-primary-btn"],
                                          ["click", "last:#bridge-preview-files .preview-file-row"]]),
    "invite-preview": ("open=invite", [["type", "invite-login-input", "newbie"], ["click", "invite-primary-btn"]]),
    "invite-empty": ("open=invite", [["click", "invite-primary-btn"]]),
    "leave": ("open=leave", []),
    "mute": ("open=mute", [["click", "first:#mute-group-files .preview-file-row"]]),
    "group-info-preview": ("open=group-info", [["type", "group-info-name", "新名字"],
                                               ["click", "group-info-primary-btn"]]),
}

# argv: JSON {name: [query, steps]}, then languages. For each state and language: opened in the language, and
# opened in zh, driven the same way and switched from the settings select. One node process, one clock.
DUMP = r"""
const {openPage, run, visibleTexts, labelledAttrs} = require("../../../tests/fake_dom.js");
const [statesJson, ...langs] = process.argv.slice(1);
const states = JSON.parse(statesJson);
const NOW = Date.now();
const RealDate = Date;
global.Date = class extends RealDate {
  constructor(...args) { super(...(args.length ? args : [NOW])); }
  static now() { return NOW; }
};
const find = target => {
  const at = target.indexOf(":");
  if (at === -1) return document.getElementById(target);
  const all = document.querySelectorAll(target.slice(at + 1));
  return target.startsWith("first:") ? all[0] : all[all.length - 1];
};
run(async () => {
  const out = {};
  for (const [name, [query, steps]] of Object.entries(states)) {
    for (const lang of langs) {
      for (const mode of ["direct", "switch"]) {
        const page = openPage("drawer.html", {search: "?preview=1&lang=" + (mode === "switch" ? "zh" : lang) + "&" + query,
                                              hash: ""});
        await page.ready;
        for (const [kind, target, value] of steps) {
          const el = find(target);
          if (!el) throw new Error(name + ": no " + target);
          if (kind === "type") el.value = value;
          else if (kind === "tick") el.checked = true;
          else if (typeof el.onclick === "function") el.onclick();
          else page.fire(el, "click");
          await page.settle();
        }
        if (mode === "switch") {
          const select = document.getElementById("setting-language");
          select.value = lang;
          page.fire(select, "change");
          await page.settle();
        }
        // What the open group panel shows, text and labels: the panel's own words are checked there.
        const panel = ["add-group-sheet", "invite-sheet", "group-info-sheet", "leave-group-card", "mute-group-card"]
          .map(id => document.getElementById(id))
          .filter(root => root.classList.contains("is-open"))
          .flatMap(root => [root].concat(root.querySelectorAll("*")))
          .filter(el => !el.closest(".is-hidden-el, [hidden]"))
          .flatMap(el => el.childNodes.filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim())
            .concat(["title", "aria-label", "placeholder"].map(a => el.getAttribute(a)).filter(Boolean)));
        out[[name, lang, mode].join(" ")] = {lang: document.documentElement.getAttribute("lang"),
                                             texts: visibleTexts(), attrs: labelledAttrs(), panel};
        await page.settle();
      }
    }
  }
  console.log(JSON.stringify(out));
});
"""


def catalog():
    text = (WEB / "i18n" / "groupadmin.js").read_text("utf-8").strip()
    return json.loads(text[len('DotBridgeI18n.add("groupadmin", '):-2])


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class GroupAdminLanguageTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_group_admin_panels_switch_in_place(self):
        assert_switch_matches_direct(self, [("drawer.html", "open=add-group"), ("drawer.html", "open=invite"),
                                            ("drawer.html", "open=leave"), ("drawer.html", "open=group-info")])

    def test_every_step_reads_like_the_step_opened_in_the_language(self):
        result = subprocess.run(["node", "-e", DUMP, json.dumps(STATES), "en", "ja"], cwd=WEB, capture_output=True,
                                encoding="utf-8", errors="replace", timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr)
        dumps = json.loads(result.stdout.strip().splitlines()[-1])
        # The open panel must not keep its own Chinese (the zh catalog: pieces between placeholders, found inside
        # a line when five characters or more, as a whole line when shorter) in en or ja. Sample content and the
        # preview's backend replies (mock.js) may stay: the comment to be posted names the "添加群组" button.
        zh = catalog()["zh"]
        own = {piece.strip() for value in zh.values() for piece in re.split(r"\{[a-z_]+\}", value)
               if re.search(r"[\u4e00-\u9fff]", piece)}
        for name in STATES:
            for lang in ("en", "ja"):
                with self.subTest(state=name, lang=lang):
                    direct, switched = dumps[f"{name} {lang} direct"], dumps[f"{name} {lang} switch"]
                    self.assertEqual(direct["lang"], lang)
                    self.assertEqual(switched, direct)
                    self.assertTrue(direct["panel"], name)
                    lines = [line.strip() for t in direct["panel"] for line in t.split("\n")]
                    left = sorted({piece for piece in own for line in lines
                                   if (piece in line if len(piece) >= 5 else piece == line)})
                    self.assertEqual(left, [], name)
        # The steps were reached: each state shows what it is about.
        self.assertIn("Ready to join", dumps["check-will-join en direct"]["texts"])
        self.assertIn("No push access · Joining read-only doesn't post a comment. After joining you can read letters "
                      "but not send letters, invite members or edit status.", dumps["check-read-only en direct"]["texts"])
        self.assertIn("No bridge yet", dumps["check-no-bridge en direct"]["texts"])
        self.assertTrue(any(t.startswith("@") and "リポジトリの閲覧者に公開されます" in t
                            for t in dumps["check-added-request ja direct"]["texts"]))
        self.assertIn("Repository: owner/nobridge", dumps["bridge-form en direct"]["texts"])
        self.assertIn("A commit with only the files above will be pushed to owner/nobridge",
                      dumps["bridge-preview en direct"]["texts"])
        self.assertIn("作業フォルダー", dumps["bridge-preview ja direct"]["texts"])
        self.assertIn("Organization repository", dumps["invite-preview en direct"]["texts"])
        self.assertIn("招待する GitHub ユーザー名を入力してください", dumps["invite-empty ja direct"]["texts"])
        self.assertIn("Leave group", dumps["leave en direct"]["texts"])

    def test_choose_clone_and_link_a_separate_working_folder(self):
        self.node(r"""
const checks = [], joins = [];
const page = sidebar({
  client_choose_workdir: () => ({path: "/demo/clone"}),
  client_add_group_check: (...args) => {
    checks.push(args);
    return {ok: true, code: "ready", status: "将加入", key: "o/n", branch: "main", path: args[2], reuse: true};
  },
  client_add_group: (...args) => { joins.push(args); return {ok: false, code: "join_failed"}; }
});
run(async () => {
  await page.ready;
  const click = async id => { page.fire(byId(id), "click"); await page.settle(); };
  await click("open-add-group-btn");
  byId("add-group-link").value = "o/n";
  await click("add-group-check-btn");
  await click("add-group-browse");
  assert.equal(byId("add-group-clone").value, "/demo/clone");
  assert.ok(!shown("add-group-check-result"));
  await click("add-group-check-btn");
  assert.deepEqual(checks[1], ["o/n", "main", "/demo/clone"]);
  await switchTo(page, "en");
  assert.match(text("add-group-check-result"), /Existing clone/);
  byId("add-group-workdir").value = "/demo/work";
  await click("add-group-primary-btn");
  assert.deepEqual(joins, [["o/n", "/demo/work", true, "main", "将加入", "/demo/clone"]]);
});
""")

    def test_typed_input_and_requests_in_flight_stay_through_a_switch(self):
        self.node(r"""
const check = defer(), join = defer();
const page = sidebar({client_add_group_check: () => check.promise, client_add_group: () => join.promise});
run(async () => {
  await page.ready;
  page.fire(byId("open-add-group-btn"), "click");
  await page.settle();
  byId("add-group-link").value = "owner/name";
  byId("add-group-branch").value = "dev";
  DotBridgeI18n.setLang("en");                      // the redraw runs at the switch itself
  assert.deepEqual([text("add-group-sheet-title"), byId("add-group-link").value, byId("add-group-branch").value],
                   ["Add a project or group", "owner/name", "dev"]);
  assert.equal(byId("add-group-link").placeholder, "owner/repo or a GitHub URL");
  page.fire(byId("add-group-check-btn"), "click");
  await page.settle();
  assert.equal(text("add-group-check-btn"), "Checking…");
  DotBridgeI18n.setLang("ja");
  assert.equal(text("add-group-check-btn"), "確認中…");
  check.resolve({ok: true, status: "将加入", key: "owner/name", branch: "dev", me: "ann"});
  await page.settle();
  assert.equal(text("add-group-check-btn"), "確認");
  assert.equal(document.querySelector("#add-group-check-result .status-pill").textContent, "参加可能");
  assert.equal(document.querySelector(".sheet-result-desc").textContent,
               "ブリッジが見つかりました · ブランチ dev · アカウント ann。確定すると参加します。");
  assert.equal(text("add-group-primary-btn"), "参加");
  byId("add-group-workdir").value = "/work/name";
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  assert.equal(text("add-join-progress"), "クローンしてグループを登録しています…");
  assert.deepEqual([text("add-group-primary-btn"), byId("add-group-primary-btn").disabled], ["参加", true]);
  // Back and forth while the join runs: the box is the panel's own text, never joinStrings'.
  for (const [lang, progress] of [["zh", "正在克隆并登记群组，请稍候…"], ["en", "Cloning and adding the group…"],
                                  ["zh", "正在克隆并登记群组，请稍候…"], ["en", "Cloning and adding the group…"]]) {
    await switchTo(page, lang);
    assert.equal(text("add-join-progress"), progress, lang);
  }
  const desc = document.querySelector(".sheet-result-desc");
  assert.equal(desc.textContent, "Bridge found · Branch dev · Account ann. Confirm to join.");
  join.resolve({ok: false, error: ""});
  await page.settle();
  assert.ok(shown("add-join-error") && !shown("add-join-progress"));
  assert.equal(text("add-join-error"), "Operation failed. Check the repository, branch, clone folder and permissions.");
  await switchTo(page, "zh");
  assert.equal(text("add-join-error"), "操作失败，请检查仓库、分支、克隆目录及权限。");
  // The progress box the reply cleared is not written back by the switch.
  assert.ok(!shown("add-join-progress"));
  assert.equal(text("add-join-progress"), "");
  assert.equal(document.querySelector(".sheet-result-desc"), desc);   // written again in place, not rebuilt
  assert.deepEqual([byId("add-group-link").value, byId("add-group-branch").value, byId("add-group-workdir").value],
                   ["owner/name", "dev", "/work/name"]);
});
""")

    def test_a_write_request_in_flight_ends_in_the_language_shown(self):
        self.node(r"""
const preview = defer(), post = defer();
const answers = [preview.promise, post.promise];
const page = sidebar({
  client_add_group_check: () => ({ok: true, status: "已添加", key: "o/r", can_request: true}),
  client_write_request: () => answers.shift()
});
run(async () => {
  await page.ready;
  page.fire(byId("open-add-group-btn"), "click");
  await page.settle();
  byId("add-group-link").value = "o/r";
  page.fire(byId("add-group-check-btn"), "click");
  await page.settle();
  const buttons = () => document.querySelectorAll("#add-group-check-result .sheet-result-action");
  const button = buttons()[buttons().length - 1];
  assert.equal(button.textContent, "申请写权限…");
  button.onclick();
  await page.settle();
  assert.equal(button.textContent, "检查中…");
  await switchTo(page, "en");
  assert.equal(button.textContent, "Checking…");
  preview.resolve({ok: true, preview: {login: "ann", body: "join request"}});
  await page.settle();
  const pre = document.querySelector("#add-group-check-result pre");
  const said = pre.previousElementSibling || pre.parentNode.children[pre.parentNode.children.indexOf(pre) - 1];
  assert.equal(said.textContent, "@ann · This commit comment will be visible to repository readers");
  assert.equal(pre.textContent, "join request");           // only the comment itself is shown as code
  assert.equal(button.textContent, "Post comment");
  await switchTo(page, "ja");
  assert.equal(buttons()[buttons().length - 1], button);   // the same button: its click still posts this preview
  assert.equal(said.textContent, "@ann · 次のコミットコメントはリポジトリの閲覧者に公開されます");
  assert.equal(pre.textContent, "join request");
  assert.equal(button.textContent, "コメントを投稿");
  button.onclick();
  await page.settle();
  assert.equal(button.textContent, "送信中…");
  post.resolve({ok: false, error: ""});
  await page.settle();
  // The backend gave no reason: one sentence, in an error box, without a second one that only guesses.
  assert.equal(said.textContent, "送信できたか確認できませんでした。リポジトリを確認してください。自動では再試行しません。");
  assert.ok(said.className.includes("sheet-error") && pre.classList.contains("is-hidden-el"));
  await switchTo(page, "en");
  assert.equal(said.textContent, "Could not confirm delivery. Check the repository. It will not be retried automatically.");
});
""")

    def test_codes_and_wire_values_decide_not_the_backends_sentences(self):
        # no_bridge and create_bridge are codes (no_bridge also the check's status); a failed
        # call's error is shown as the backend gave it, whatever its language; readonly_reason is a wire value.
        self.node(r"""
let answer = null;
const page = sidebar({client_add_group_check: () => answer});
const results = [];
async function check(res) {
  answer = res;
  byId("add-group-link").value = "owner/x";
  page.fire(byId("add-group-check-btn"), "click");
  await page.settle();
  const box = byId("add-group-check-result");
  results.push([box.querySelector(".status-pill").textContent, box.querySelector(".sheet-result-desc").textContent,
                box.querySelectorAll(".sheet-result-action").map(b => b.textContent).join("|")]);
}
run(async () => {
  await page.ready;
  await switchTo(page, "en");
  page.fire(byId("open-add-group-btn"), "click");
  await page.settle();
  await check({ok: false, code: "no_bridge", can_create: true, error: "No bridge in this repository"});
  await check({ok: false, status: "no_bridge", can_create: false, error: "该仓库还没有桥"});
  await check({ok: false, code: "create_bridge", error: "This repository has no bridge. Use create-bridge."});
  await check({ok: false, error: "该仓库还没有桥，请使用 create-bridge 建桥"});    // a sentence alone decides nothing
  await check({ok: false, code: "join_failed", error: "请检查仓库、分支、克隆目录和权限"});
  await switchTo(page, "ja");
  await check({ok: false, error: "Repository not found"});
  await switchTo(page, "en");
  await check({ok: false, error: ""});
  await check(null);
  await check({ok: true, status: "只读加入", key: "o/x", reason: "没有推送权限"});
  await check({ok: true, status: "只读加入", key: "o/x", reason: "该群协议版本较新，请更新 Dot Bridge"});
  await check({ok: true, status: "只读加入", key: "o/x", reason: "Written by the backend"});
  await check({ok: true, status: "已添加", key: "o/x"});
  const readOnly = "Joining read-only doesn't post a comment. After joining you can read letters but not send letters, "
    + "invite members or edit status.";
  assert.deepEqual(results, [
    ["No bridge yet", "A bridge is the .bridge/ folder in the repository, where the group's letters are kept. "
      + "You can create one here.", "Create a bridge here"],
    ["No bridge yet", "Creating a bridge needs push access", ""],
    ["No bridge yet", "Creating a bridge needs push access", ""],
    ["Check failed", "该仓库还没有桥，请使用 create-bridge 建桥", ""],
    ["Check failed", "请检查仓库、分支、克隆目录和权限", ""],
    ["確認に失敗", "Repository not found", ""],
    ["Check failed", "Operation failed. Check the repository, branch, clone folder and permissions.", ""],
    ["Check failed", "Check failed. Dot Bridge did not respond.", ""],
    ["Join read-only", "No push access · " + readOnly, ""],
    ["Join read-only", "This group uses a newer protocol. Update Dot Bridge. · " + readOnly, ""],
    ["Join read-only", "Written by the backend · " + readOnly, ""],
    ["Already added", "This repository is already in your groups. No need to add it again.", "Open group"]
  ]);
  assert.equal(text("add-group-primary-btn"), "Join read-only");   // still from the last read-only answer
});
""")

    def test_bridge_steps_in_the_language_and_joining_says_nothing_twice(self):
        self.node(r"""
run(async () => {
  // Creating a bridge: the form's failure, the preview with AGENTS.md folded by the user, the push in flight.
  const pushing = defer();
  let bridgePreview = {ok: false, error: ""};
  let page = sidebar({
    client_add_group_check: () => ({ok: false, status: "no_bridge", can_create: true, key: "o/n"}),
    client_create_bridge_preview: () => bridgePreview,
    client_create_bridge_confirm: () => pushing.promise,
    open_chat: () => ({ok: true})
  });
  await page.ready;
  page.fire(byId("open-add-group-btn"), "click");
  await page.settle();
  byId("add-group-link").value = "o/n";
  page.fire(byId("add-group-check-btn"), "click");
  await page.settle();
  page.fire(document.querySelector("#add-group-check-result .sheet-result-action"), "click");
  await page.settle();
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  assert.equal(text("bridge-form-error"), "操作失败，请检查仓库、分支、克隆目录及权限。");
  await switchTo(page, "en");
  assert.equal(text("bridge-form-error"), "Operation failed. Check the repository, branch, clone folder and permissions.");
  bridgePreview = {ok: true, key: "o/n", branch: "main", platform: "Windows", preview_hash: "h",
                   files: {"AGENTS.md": "# agents\n", ".bridge/VERSION": "2\n"}};
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  const agentsOpen = () => !document.querySelector("#bridge-agents-callout pre").classList.contains("is-hidden-el");
  assert.ok(agentsOpen());                                  // open when the preview arrives
  page.fire(document.querySelector("#bridge-agents-callout .preview-file-row"), "click");
  assert.ok(!agentsOpen());
  await switchTo(page, "ja");
  assert.equal(document.querySelector("#bridge-agents-callout .pill-warn").textContent, "ルートの変更");
  assert.ok(!agentsOpen());                                 // drawn again, still folded as the user left it
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  assert.equal(text("bridge-push-progress"), "ブリッジのコミットをプッシュしてグループを登録しています…");
  await switchTo(page, "en");
  assert.deepEqual([text("bridge-push-progress"), text("add-group-primary-btn")],
                   ["Pushing the bridge commit and adding the group…", "Confirm push"]);
  pushing.resolve({ok: true, key: "o/n"});
  await page.settle();
  assert.deepEqual([text("toast"), byId("add-group-sheet").classList.contains("is-open")], ["", false]);
  await page.settle();

  // Joining, whatever status it answers: the sheet closes and the group's chat opens. Nothing more is said.
  let joinAnswer = null;
  const opened = [];
  page = sidebar({
    client_add_group_check: () => ({ok: true, status: "将加入", key: "o/n", branch: "main", me: "ann"}),
    client_add_group: () => joinAnswer,
    open_chat: group => { opened.push(group); return {ok: true}; }
  });
  await page.ready;
  async function join(status) {
    joinAnswer = Object.assign({ok: true, key: "o/n"}, status === undefined ? {} : {status});
    page.fire(byId("open-add-group-btn"), "click");
    await page.settle();
    byId("add-group-link").value = "o/n";
    page.fire(byId("add-group-check-btn"), "click");
    await page.settle();
    page.fire(byId("add-group-primary-btn"), "click");
    await page.settle();
    assert.deepEqual([text("toast"), byId("add-group-sheet").classList.contains("is-open"), opened.splice(0)],
                     ["", false, ["o/n"]], String(status));
  }
  for (const status of ["已加入", "只读加入", "已添加", undefined]) await join(status);

  // Joined without push access: the sheet stays to offer the request for it, and says itself what has happened.
  joinAnswer = {ok: true, key: "o/n", status: "只读加入", can_request: true};
  page.fire(byId("open-add-group-btn"), "click");
  byId("add-group-link").value = "o/n";
  page.fire(byId("add-group-check-btn"), "click");
  await page.settle();
  page.fire(byId("add-group-primary-btn"), "click");
  await page.settle();
  const said = () => [".status-pill", ".sheet-result-desc"].map(sel =>
    document.querySelector("#add-group-check-result " + sel).textContent);
  assert.deepEqual([text("toast"), byId("add-group-sheet").classList.contains("is-open")], ["", true]);
  assert.deepEqual(said(), ["已只读加入", "已加到你的群组列表，目前只能读信。"]);
  await switchTo(page, "en");
  assert.deepEqual(said(), ["Joined read-only", "The group is in your list. For now you can only read its letters."]);
});
""")

    def test_invite_and_leave_follow_a_switch_and_keep_their_state(self):
        self.node(r"""
run(async () => {
  // Invite: typed login, a preview in flight, then an opened file, through three switches; then sending.
  const preview = defer(), sending = defer();
  let page = sidebar({client_invite_preview: () => preview.promise, client_invite_confirm: () => sending.promise},
                     "?open=invite");
  await page.ready;
  assert.ok(byId("invite-sheet").classList.contains("is-open"));
  assert.deepEqual([text("invite-sheet-title"), text("invite-secondary-btn"), text("invite-primary-btn")],
                   ["邀请成员", "取消", "预览"]);
  byId("invite-login-input").value = "bob";
  await switchTo(page, "en");
  assert.deepEqual([text("invite-sheet-title"), text("invite-secondary-btn"), text("invite-primary-btn")],
                   ["Invite members", "Cancel", "Preview"]);
  assert.equal(byId("invite-login-input").placeholder, "e.g. bob");
  page.fire(byId("invite-primary-btn"), "click");
  await page.settle();
  assert.equal(text("invite-primary-btn"), "Preparing…");
  await switchTo(page, "ja");
  assert.equal(text("invite-primary-btn"), "作成中…");
  preview.resolve({ok: true, key: "o/g", login: "bob", owner_type: "User", branch: "main", preview_hash: "h1",
                   files: {".bridge/contracts.md": "| ann | Windows |\n| bob | 待填 |\n"}});
  await page.settle();
  const labels = () => document.querySelectorAll("#invite-preview-meta .preview-meta-key").map(el => el.textContent);
  assert.deepEqual(labels(), ["グループ", "招待するアカウント", "リポジトリの種類", "ブランチ", "プレビューのハッシュ"]);
  assert.equal(text("invite-added-row"), "+ | bob | 待填 |");
  assert.equal(text("invite-push-notice"), "o/g に .bridge/contracts.md だけを含むコミットをプッシュします");
  page.fire(document.querySelector("#invite-full-file .preview-file-row"), "click");
  await switchTo(page, "en");
  assert.deepEqual(labels(), ["Group", "Invitee", "Repository type", "Branch", "Preview hash"]);
  assert.ok(document.querySelectorAll("#invite-preview-meta .preview-meta-val").some(el => el.textContent === "Personal repository"));
  assert.equal(text("invite-push-notice"), "A commit with only .bridge/contracts.md will be pushed to o/g");
  assert.ok(!document.querySelector("#invite-full-file pre").classList.contains("is-hidden-el"));   // still open
  assert.deepEqual([text("invite-sheet-title"), text("invite-secondary-btn"), text("invite-primary-btn")],
                   ["Invitation preview", "Back to edit", "Send invite"]);
  page.fire(byId("invite-secondary-btn"), "click");
  await page.settle();
  assert.equal(byId("invite-login-input").value, "bob");
  // Preview again (the same answer) and send: the progress line follows a switch, and a failure without a
  // message gets this panel's own sentence, which follows the next switch while the cleared progress stays away.
  page.fire(byId("invite-primary-btn"), "click");
  await page.settle();
  page.fire(byId("invite-primary-btn"), "click");
  await page.settle();
  assert.equal(text("invite-push-progress"), "Sending the invitation…");
  await switchTo(page, "ja");
  assert.equal(text("invite-push-progress"), "招待を送信しています…");
  assert.equal(text("invite-primary-btn"), "招待を送信");        // the line above the button says it is being sent
  sending.resolve({ok: false, error: ""});
  await page.settle();
  assert.equal(text("invite-preview-error"), "招待を送信できませんでした。戻って再プレビューしてください。");
  await switchTo(page, "en");
  assert.equal(text("invite-preview-error"), "Could not send the invitation. Go back and preview again.");
  assert.ok(shown("invite-preview-error") && !shown("invite-push-progress"));
  await page.settle();

  // Leave: the loading line, the description the panel writes itself, the button in flight, a failure.
  const leavePreview = defer(), leaving = defer();
  page = sidebar({client_leave_group_preview: () => leavePreview.promise,
                  client_leave_group_confirm: () => leaving.promise}, "?open=leave");
  await page.ready;
  assert.ok(byId("leave-group-card").classList.contains("is-open"));
  assert.equal(text("leave-group-desc"), "正在获取退出说明…");
  await switchTo(page, "en");
  assert.equal(text("leave-group-desc"), "Loading leave details…");
  assert.equal(document.querySelector("#leave-group-card .remark-title").textContent, "Leave group");
  leavePreview.resolve({ok: true, preview_hash: "h2", local_only: true});
  await page.settle();
  assert.equal(text("leave-group-desc"), "A read-only group can't notify the other members. It is only removed from this device.");
  await switchTo(page, "ja");
  assert.equal(text("leave-group-desc"), "読み取り専用のグループでは他のメンバーに通知できません。この端末から削除するだけです。");
  assert.deepEqual([text("cancel-leave-group-btn"), text("confirm-leave-group-btn")], ["キャンセル", "グループを退出"]);
  page.fire(byId("confirm-leave-group-btn"), "click");
  await page.settle();
  assert.equal(text("confirm-leave-group-btn"), "退出中…");
  await switchTo(page, "en");
  assert.equal(text("confirm-leave-group-btn"), "Leaving…");
  leaving.resolve({ok: false, error: ""});
  await page.settle();
  assert.deepEqual([text("confirm-leave-group-btn"), text("leave-group-error")], ["Leave group", "Could not leave the group"]);
  await switchTo(page, "zh");
  assert.deepEqual([text("confirm-leave-group-btn"), text("leave-group-error")], ["退出群", "退出群失败"]);
  await page.settle();

  // Leave previews that cannot be confirmed: no check hash, and a failure without a message.
  page = sidebar({client_leave_group_preview: () => ({ok: true, preview_hash: "", local_only: false})}, "?open=leave");
  await page.ready;
  await page.settle();
  assert.equal(text("leave-group-error"), "预览结果缺少校验哈希，请关闭后重试");
  assert.ok(byId("confirm-leave-group-btn").disabled);
  await switchTo(page, "en");
  assert.equal(text("leave-group-error"), "The preview has no check hash. Close it and try again.");
  await page.settle();
  page = sidebar({client_leave_group_preview: () => ({ok: false, error: ""})}, "?open=leave");
  await page.ready;
  await page.settle();
  assert.equal(text("leave-group-error"), "获取退出说明失败");
  await switchTo(page, "ja");
  assert.equal(text("leave-group-error"), "退出の説明を取得できませんでした");
  assert.ok(!shown("leave-group-desc"));
  assert.equal(text("leave-group-desc"), "");    // the loading line it replaced is not written back
  await page.settle();

  // A read-only group cannot invite: its readonly_reason, a wire value, in the language.
  page = sidebar({client_handshake: () => ({ok: true, language: "ja"}),
                  drawer_data: () => ({ok: true, language: "ja", pending: [],
                    groups: [{group: "o/ro", label: "RO", me: "ann", readonly: true, readonly_reason: "没有推送权限"}]})},
                 "?open=invite");
  await page.ready;
  assert.equal(DotBridgeI18n.lang(), "ja");
  assert.equal(text("toast"), "プッシュ権限がありません");
  assert.ok(!byId("invite-sheet").classList.contains("is-open"));
});
""")
    def test_previews_out_at_a_switch_end_in_the_language_shown(self):
        # The leave description and the invitation note are the backend's, worded in the language of the request. The
        # backend runs one operation on a group at a time: nothing is asked for while a request is out.
        self.node(r"""
let language = "zh", holding = false, failing = "", serial = 0;
const held = [], busy = new Set(), refused = [], asked = [], confirmed = [], receipts = {};
function operate(key, work) {
  if (busy.has(key)) { refused.push(key); return {ok: false, error: "Another operation is running"}; }
  const answer = key === failing ? {ok: false, error: "Not now"} : work(language);
  if (!holding) return answer;
  busy.add(key);
  return new Promise(resolve => held.push(() => { busy.delete(key); resolve(answer); }));
}
const receipt = key => (receipts[key] = "hash-" + (++serial));
const confirm = (key, hash) => operate(key, () => {
  confirmed.push([key, hash === receipts[key]]);
  return hash === receipts[key] ? {ok: true, key, version: "2.0", sha: "b".repeat(40)} : {ok: false, error: "Preview again"};
});
const turn = lang => { language = lang; DotBridgeI18n.setLang(lang); };
async function release(page, until) {       // answers one at a time, in the order they were asked for
  while (held.length && !(until && until())) { held.shift()(); await page.settle(); }
}

const DESC = {zh: "退出后会通知其他成员", en: "The others will be told.", ja: "他のメンバーに通知されます。"};
const open = search => sidebar({
  client_handshake: () => ({ok: true, language}),
  drawer_data: () => ({ok: true, language, pending: [], groups: [{group: "o/g", label: "G", me: "ann", members: ["ann"]}]}),
  client_leave_group_preview: key => operate(key, lang => ({ok: true, key, local_only: false, description: DESC[lang],
                                                            preview_hash: receipt(key)})),
  client_leave_group_confirm: confirm,
  client_invite_preview: (key, login) => operate(key, lang => ({ok: true, key, login, owner_type: "User", files: {},
    github_invite_note: "note-" + login + "-" + lang, preview_hash: receipt(key)})),
  client_invite_confirm: (key, login, hash) => confirm(key, hash)
}, search);
const type = (page, value) => { byId("invite-login-input").value = value; page.fire(byId("invite-login-input"), "input"); };
run(async () => {
  // Leave: switched while the card is loading. If the request in the new language fails, the first answer is shown.
  holding = true;
  let page = open("?open=leave");
  await page.ready;
  turn("en");
  failing = "o/g";
  await release(page);
  assert.deepEqual([text("leave-group-desc"), byId("confirm-leave-group-btn").disabled, shown("leave-group-error")],
                   [DESC.zh, false, false]);
  failing = "";
  language = "zh";

  // Otherwise the answer is the one in the new language; then twice while the words are out, and a failure.
  page = open("?open=leave");
  await page.ready;
  turn("en");
  await page.settle();
  assert.equal(text("leave-group-desc"), "Loading leave details…");
  await release(page);
  assert.equal(text("leave-group-desc"), DESC.en);
  turn("zh");
  await page.settle();
  turn("ja");
  await page.settle();
  await release(page);
  assert.equal(text("leave-group-desc"), DESC.ja);
  holding = false;
  failing = "o/g";
  turn("en");
  await page.settle();
  assert.deepEqual([text("leave-group-desc"), byId("confirm-leave-group-btn").disabled, shown("leave-group-error")],
                   [DESC.ja, false, false]);
  failing = "";
  // Confirmed while the words are out: the answer's hash is confirmed, after it.
  holding = true;
  turn("zh");
  await page.settle();
  page.fire(byId("confirm-leave-group-btn"), "click");
  await page.settle();
  assert.deepEqual(confirmed, []);
  held.shift()();                        // the words are here, the confirmation goes out
  await page.settle();
  assert.equal(confirmed.length, 1);
  turn("en");                            // nothing else is asked for meanwhile
  await page.settle();
  await release(page);
  assert.deepEqual([confirmed, refused], [[["o/g", true]], []]);
  assert.ok(!byId("leave-group-card").classList.contains("is-open"));

  // Invite: the same, and back to the form while the words are out.
  confirmed.length = 0;
  holding = true;
  page = open("?open=invite");
  await page.ready;
  type(page, "bob");
  page.fire(byId("invite-primary-btn"), "click");
  await page.settle();
  turn("en");
  await page.settle();
  await release(page);
  assert.equal(text("invite-push-notice"), "note-bob-en");
  turn("zh");
  await page.settle();
  turn("ja");
  await page.settle();
  await release(page);
  assert.equal(text("invite-push-notice"), "note-bob-ja");
  turn("en");
  await page.settle();
  page.fire(byId("invite-secondary-btn"), "click");       // back to edit
  type(page, "carol");
  page.fire(byId("invite-primary-btn"), "click");
  await page.settle();
  assert.equal(held.length, 1);                           // the request about carol waits for the answer about bob
  held.shift()();
  await page.settle();
  assert.ok(shown("invite-step-form") && !shown("invite-step-preview"), "bob's late answer opens nothing");
  assert.equal(text("invite-push-notice"), "note-bob-ja");
  await release(page);
  assert.equal(text("invite-push-notice"), "note-carol-en");
  turn("ja");
  await page.settle();
  page.fire(byId("invite-primary-btn"), "click");
  await page.settle();
  held.shift()();
  await page.settle();
  assert.equal(confirmed.length, 1);
  turn("en");
  await page.settle();
  await release(page);
  assert.deepEqual([confirmed, refused], [[["o/g", true]], []]);
  await page.settle();
});
""")


if __name__ == "__main__":
    unittest.main()
