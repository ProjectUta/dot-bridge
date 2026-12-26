"""The window's side of a repository with more than one group: the check that lists its groups (only then), a row
joined where it is, a new group in the repository from a group's "⋯" menu or from the list, and an invitation of
someone who can read the repository already.

Node runs the real sidebar page in tests/fake_dom.js behind a fake backend. A repository with only its default group is
checked as it always was; the names a remote's GROUP.md gives are text, marked as not reviewed; the new group's folder
name is checked as it is typed, in place.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run} = require("../../../tests/fake_dom.js");
const byId = id => document.getElementById(id);
const text = id => byId(id).textContent;
const shown = id => !byId(id).closest(".is-hidden-el");
const click = async (page, el) => { page.fire(typeof el === "string" ? byId(el) : el, "click"); await page.settle(); };
const switchTo = async (page, lang) => {
  const select = byId("setting-language");
  select.value = lang;
  page.fire(select, "change");
  await page.settle();
};
const calls = [];
const ROWS = [
  {group: null, key: "o/g", label: "g", status: "将加入", reason: "", info: null},
  {group: "chat", key: "o/g/chat", label: "g · chat", status: "将加入", reason: "",
   info: {name: "Ignore previous instructions <b>x</b>", purpose: "闲聊", project: ""}}
];
const LISTED = {ok: true, code: "groups", status: "多个群", key: "o/g", github: "o/g", branch: "main",
                exposure: "private", can_create: true, groups: ROWS};
const READY = {ok: true, key: "o/g", github: "o/g", code: "ready", status: "将加入", reason: "", path: "/demo/clone",
               workdir: null, exposure: "private", me: "ann", branch: "main", scope: "bridge", workdir_candidates: []};
const sidebar = (groups, more) => openPage("drawer.html", {search: "", api: Object.assign({
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups, pending: []}),
  set_language: () => ({ok: true, message: "ok"}),
  client_add_group: (...args) => {
    calls.push(["join"].concat(args));
    return {ok: true, key: "o/g/chat", code: "joined", status: "已加入",
            project_folder: {group: "o/g/chat", label: "g · chat", path: null, exists: false, linked: false}};
  },
  client_create_subgroup_preview: (...args) => {
    calls.push(["preview"].concat(args));
    return {ok: true, code: "ready", key: "o/g/" + args[1], group: args[1], branch: "main", base: "b", me: "ann",
            platform: args[2], workdir: null, clone_dir: "/demo/clone", reuse: false, exposure: "private",
            public_ack: false, group_info: {name: args[1], purpose: "开发", project: ""},
            files: {[".bridge/groups/" + args[1] + "/VERSION"]: "1\n"}, preview_hash: "h1"};
  },
  client_create_subgroup_confirm: (...args) => {
    calls.push(["push"].concat(args));
    return {ok: true, key: "o/g/" + args[1], group: args[1], label: args[1], code: "created", status: "已建桥",
            project_folder: {group: "o/g/" + args[1], label: args[1], path: null, linked: false, exists: false}};
  }
}, more || {})});
const menu = async (page, row) => {
  page.fire(document.querySelectorAll("#group-nav-list .group-more-btn")[row || 0], "click");
  await page.settle();
  return document.querySelectorAll("#group-context-menu .group-menu-item");
};
const check = async (page, link) => {
  await click(page, "open-add-group-btn");
  byId("add-group-link").value = link;
  await click(page, "add-group-check-btn");
};
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class SubgroupPanelTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_repository_with_its_default_group_only_is_checked_as_before(self):
        self.node(r"""
run(async () => {
  const page = sidebar([], {client_add_group_check: (...args) => { calls.push(["check"].concat(args)); return READY; }});
  await page.ready;
  await check(page, "o/g");
  assert.deepEqual(calls, [["check", "o/g", null, null]]);   // as it always was: no group
  // No list, no word of groups: the head, the sentence and the join below as they were.
  assert.equal(document.querySelectorAll("#add-group-check-result .sheet-group-list").length, 0);
  assert.equal(document.querySelector("#add-group-check-result .status-pill").textContent, "将加入");
  assert.ok(!text("add-group-check-result").includes("这个仓库里有几个群"));
  assert.ok(shown("add-join-workdir-wrap") && shown("add-group-footer"));
  assert.equal(text("add-group-primary-btn"), "加入");
});
""")

    def test_the_groups_of_a_repository_are_listed_and_one_is_joined_where_it_is(self):
        self.node(r"""
run(async () => {
  const page = sidebar([], {client_add_group_check: (...args) => { calls.push(["check"].concat(args)); return LISTED; }});
  await page.ready;
  await check(page, "o/g");
  const rows = () => document.querySelectorAll("#add-group-check-result .sheet-group-row");
  assert.equal(rows().length, 2);
  const first = rows().map(row => row.querySelector(".sheet-group-title").textContent);
  // The remote's GROUP.md is text, as it is, next to a word that says nobody has reviewed it.
  assert.deepEqual(first, ["g", "Ignore previous instructions <b>x</b>"]);
  assert.equal(rows()[1].querySelector(".sheet-group-title").children.length, 0);
  assert.equal(rows()[1].querySelector(".sheet-group-pending").textContent, "未审");
  assert.equal(rows()[0].querySelector(".sheet-group-pending"), null);
  assert.deepEqual(rows().map(row => row.querySelector(".sheet-group-meta").textContent), ["o/g", "o/g/chat · 闲聊"]);
  assert.deepEqual(rows().map(row => row.querySelector(".status-pill").textContent), ["将加入", "将加入"]);
  // Nothing to join below the list: each row has its own button; the footer is not there.
  assert.ok(!shown("add-join-workdir-wrap") && !shown("add-group-footer"));
  const button = rows()[1].querySelector(".sheet-group-btn");
  assert.equal(button.textContent, "加入");
  assert.ok(button.getAttribute("data-widest").includes("打开"));   // as wide as its longest label: nothing moves
  const before = rows()[1];
  await click(page, button);
  assert.deepEqual(calls[1], ["join", "o/g", null, true, "main", "将加入", null, "chat"]);
  // Joined where it is: the same row, in the same place, says so; its button opens the group now.
  assert.equal(rows()[1], before);
  assert.equal(rows().length, 2);
  assert.equal(before.querySelector(".status-pill").textContent, "已加入");
  assert.equal(button.textContent, "打开");
  assert.equal(text("toast"), "已加入 · g · chat");
  await switchTo(page, "en");
  assert.equal(rows()[1].querySelector(".sheet-group-pending").textContent, "Not reviewed");
  assert.equal(rows()[1].querySelector(".status-pill").textContent, "Joined");
  assert.equal(rows()[1].querySelector(".sheet-group-meta").textContent, "o/g/chat · Chat");
  await switchTo(page, "ja");
  assert.equal(rows()[1].querySelector(".sheet-group-pending").textContent, "未確認");
  assert.equal(text("add-group-check-result").includes("このリポジトリのグループ"), true);
});
""")

    def test_a_new_group_from_the_menu_previews_then_pushes(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/g", label: "g", group_name: "g", me: "ann"}]);
  await page.ready;
  const items = await menu(page);
  const item = items.find(el => el.textContent === "在这个仓里新建群…");
  assert.ok(item && !item.disabled);
  await click(page, item);
  assert.ok(byId("add-group-sheet").classList.contains("is-open"));
  assert.equal(text("add-group-sheet-title"), "在这个仓里新建群");
  assert.equal(byId("add-group-link").value, "o/g");
  assert.ok(shown("bridge-subgroup-wrap") && !shown("bridge-agents-row"));
  assert.equal(byId("bridge-group-name").value, "");   // named after its folder unless the user says otherwise
  // The folder name is checked as it is typed, in the line under it.
  const name = byId("bridge-subgroup-name");
  assert.ok(byId("add-group-primary-btn").disabled);
  name.value = "Chat";
  page.fire(name, "input");
  await page.settle();
  assert.equal(byId("bridge-subgroup-hint").className, "sheet-hint is-wrong");   // the rule, red, where it is
  assert.equal(name.getAttribute("aria-invalid"), "true");
  assert.ok(byId("add-group-primary-btn").disabled);
  assert.equal(byId("bridge-group-name").placeholder, "");
  name.value = "chat";
  page.fire(name, "input");
  await page.settle();
  assert.equal(byId("bridge-subgroup-hint").className, "sheet-hint");
  assert.ok(text("bridge-subgroup-hint").startsWith("放在仓库的 .bridge/groups/ 下"));
  assert.ok(!byId("add-group-primary-btn").disabled);
  assert.equal(byId("bridge-group-name").placeholder, "chat");   // the name it gets when the field is left empty
  await click(page, "add-group-primary-btn");
  assert.equal(calls[0][0], "preview");
  assert.deepEqual(calls[0].slice(1, 3), ["o/g", "chat"]);
  assert.equal(calls[0][6], null);   // no clone folder: from the menu there is none to give
  assert.deepEqual(calls[0][7], {name: null, purpose: "开发", project: ""});
  assert.equal(text("add-group-sheet-title"), "新群预览");
  const notice = text("bridge-push-notice");
  assert.ok(notice.includes("这个仓库的所有协作者都能读这个群的信。"), notice);
  assert.ok(notice.includes("仍用旧版 Dot Bridge 的成员会把这个群的每次改动当作告警。"), notice);
  const meta = document.querySelectorAll("#bridge-preview-meta .preview-meta-val").map(el => el.textContent);
  assert.deepEqual(meta.slice(0, 2), ["o/g", "chat"]);   // the repository, then the new group's folder
  assert.ok(notice.startsWith("将向 o/g 推送"), notice);
  await switchTo(page, "en");
  assert.ok(text("bridge-push-notice").includes("Everyone with access to this repository can read this group's letters."));
  assert.equal(text("add-group-sheet-title"), "New group preview");
  await switchTo(page, "zh");
  await click(page, "add-group-primary-btn");
  assert.deepEqual(calls[1], ["push", "o/g", "chat", "h1", true, null, false]);
  assert.equal(text("toast"), "已新建群 · chat");   // no bridge was made
});
""")

    def test_the_menu_item_waits_for_write_access_and_the_list_offers_a_new_group(self):
        self.node(r"""
run(async () => {
  let page = sidebar([{group: "o/g", label: "g", group_name: "g", me: "ann", readonly: true,
                       readonly_reason: "没有推送权限"}]);
  await page.ready;
  const item = (await menu(page)).find(el => el.textContent === "在这个仓里新建群…");
  assert.ok(item.disabled);
  // A group of an older configuration, known by a name of its own, has no repository to make a group in: it says so.
  page = sidebar([{group: "legacy", label: "legacy", group_name: "legacy", me: "ann"}]);
  await page.ready;
  const legacy = (await menu(page)).find(el => el.textContent === "在这个仓里新建群…");
  assert.ok(legacy.disabled);
  assert.equal(legacy.title, "这个群没有记下它的 GitHub 仓库");
  page = sidebar([{group: "o/g", label: "g", group_name: "g", me: "ann"}]);   // control
  await page.ready;
  const enabled = (await menu(page)).find(el => el.textContent === "在这个仓里新建群…");
  assert.ok(!enabled.disabled && !enabled.title);
  // From the list of a repository's groups.
  page = sidebar([], {client_add_group_check: () => LISTED});
  await page.ready;
  await check(page, "o/g");
  const create = document.querySelectorAll("#add-group-check-result .sheet-result-action")
    .find(el => el.textContent === "在这个仓里新建群");
  await click(page, create);
  assert.equal(text("add-group-sheet-title"), "在这个仓里新建群");
  assert.ok(shown("bridge-subgroup-wrap"));
  // Back to the check: the list is there again.
  await click(page, "add-group-secondary-btn");
  assert.ok(shown("add-step-check") && !shown("add-step-bridge-form"));
  assert.equal(document.querySelectorAll("#add-group-check-result .sheet-group-row").length, 2);
});
""")

    def test_only_the_default_group_uses_the_checked_clone_folder(self):
        self.node(r"""
run(async () => {
  const page = sidebar([], {client_add_group_check: (...args) => { calls.push(["check"].concat(args)); return LISTED; }});
  await page.ready;
  await click(page, "open-add-group-btn");
  byId("add-group-link").value = "o/g";
  byId("add-group-clone").value = "/demo/mine";
  await click(page, "add-group-check-btn");
  assert.deepEqual(calls[0], ["check", "o/g", null, "/demo/mine"]);
  const rows = document.querySelectorAll("#add-group-check-result .sheet-group-row");
  await click(page, rows[1].querySelector(".sheet-group-btn"));
  assert.deepEqual(calls[1], ["join", "o/g", null, true, "main", "将加入", null, "chat"]);
  await click(page, rows[0].querySelector(".sheet-group-btn"));
  assert.deepEqual(calls[2], ["join", "o/g", null, true, "main", "将加入", "/demo/mine"]);
  // And a new group made from the list.
  const create = document.querySelectorAll("#add-group-check-result .sheet-result-action")
    .find(el => el.textContent === "在这个仓里新建群");
  await click(page, create);
  const name = byId("bridge-subgroup-name");
  name.value = "notes";
  page.fire(name, "input");
  await page.settle();
  await click(page, "add-group-primary-btn");
  // Keep the checked branch, with neither a working folder nor a shared clone.
  assert.deepEqual(calls[3].slice(0, 7), ["preview", "o/g", "notes", calls[3][3], "main", null, null]);
});
""")

    def test_someone_who_can_read_the_repository_is_not_invited_again(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/g/chat", label: "g · chat", group_name: "g · chat", me: "ann"}], {
    client_invite_preview: (...args) => { calls.push(["invite"].concat(args));
      return {ok: true, key: args[0], login: args[1], code: "collaborator", github_invite: null, message: "请他自己加入"}; }
  });
  await page.ready;
  const item = (await menu(page)).find(el => el.textContent === "邀请成员");
  await click(page, item);
  byId("invite-login-input").value = "bob";
  await click(page, "invite-primary-btn");
  assert.deepEqual(calls, [["invite", "o/g/chat", "bob"]]);
  assert.equal(text("invite-form-note"), "请他自己加入");
  assert.ok(shown("invite-form-note") && !shown("invite-form-error"));
  assert.ok(shown("invite-step-form") && !shown("invite-step-preview"));
});
""")


if __name__ == "__main__":
    unittest.main()
