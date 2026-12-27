"""The windows' side of a group's own information (GROUP.md): the "Group info…" panel of a group's "⋯" menu, the three
fields of a new bridge and the name it goes by once pushed, the rename field that, cleared, gives the group its own
name back, and the chat card, where a new letter in a group for chatting starts as 闲聊.

Node runs the real sidebar page in tests/fake_dom.js behind a fake backend. The panel previews, then pushes, the fields
as typed; it starts from the group's reviewed GROUP.md and never from the name given on this device (that one stays
here); a read-only group shows them only. The purposes are wire values shown in the page's language.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.i18n_node import assert_switch_matches_direct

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
const INFO = {name: "观测站", purpose: "闲聊", project: "example-org/tiny-tool"};
const sidebar = (groups, more) => openPage("drawer.html", {search: "", api: Object.assign({
  client_handshake: () => ({ok: true, language: "zh"}),
  get_settings: () => ({ok: true, language: "zh", theme: "light", options: [], backend: null}),
  drawer_data: () => ({ok: true, groups, pending: []}),
  set_language: () => ({ok: true, message: "ok"}),
  set_group_label: (...args) => { calls.push(["label"].concat(args)); return {ok: true, group: args[0], label: "x"}; },
  client_group_info_preview: (...args) => {
    calls.push(["preview"].concat(args));
    return {ok: true, key: args[0], branch: "main", name: args[1], purpose: args[2], project: args[3],
            files: {".bridge/GROUP.md": "---\nname: " + args[1] + "\n---\n"}, preview_hash: "h1"};
  },
  client_group_info_confirm: (...args) => { calls.push(["push"].concat(args)); return {ok: true, key: args[0], label: args[1]}; }
}, more || {})});
const menu = async (page, row) => {
  page.fire(document.querySelectorAll("#group-nav-list .group-more-btn")[row || 0], "click");
  await page.settle();
  return document.querySelectorAll("#group-context-menu .group-menu-item");
};
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class GroupInfoPanelTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_panel_previews_then_pushes_what_was_typed(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/g", label: "观测站", group_name: "观测站", me: "ann", info: INFO}]);
  await page.ready;
  const items = await menu(page);
  // Right after "Rename".
  assert.deepEqual(items.slice(0, 2).map(el => el.textContent), ["改显示名", "群信息…"]);
  await click(page, items[1]);
  assert.ok(byId("group-info-sheet").classList.contains("is-open"));
  assert.deepEqual([text("group-info-sheet-title"), text("group-info-sheet-sub")], ["群信息", "观测站"]);
  assert.deepEqual([byId("group-info-name").value, byId("group-info-purpose").value, byId("group-info-project").value],
                   ["观测站", "闲聊", "example-org/tiny-tool"]);
  assert.deepEqual(byId("group-info-purpose").options.map(o => o.textContent), ["开发", "闲聊", "其他"]);
  assert.ok(shown("group-info-hint") && !shown("group-info-readonly") && !shown("group-info-renamed"));
  byId("group-info-name").value = "  新名字 ";
  byId("group-info-purpose").value = "其他";
  byId("group-info-project").value = "";
  await click(page, "group-info-primary-btn");
  assert.deepEqual(calls, [["preview", "o/g", "新名字", "其他", ""]]);
  assert.deepEqual([text("group-info-sheet-title"), text("group-info-primary-btn"), text("group-info-secondary-btn")],
                   ["群信息预览", "推送", "返回修改"]);
  const rows = () => document.querySelectorAll("#group-info-preview-meta .preview-meta-val").map(el => el.textContent);
  assert.deepEqual(rows().slice(0, 3), ["o/g", "新名字", "其他"]);
  assert.equal(text("group-info-push-notice"), "将向 o/g 推送仅含 .bridge/GROUP.md 的提交");
  // The purpose is a wire value: shown in the language, sent as it is.
  await switchTo(page, "ja");
  assert.deepEqual(rows().slice(0, 3), ["o/g", "新名字", "その他"]);
  assert.deepEqual([text("group-info-sheet-title"), text("group-info-primary-btn")], ["グループ情報のプレビュー", "プッシュ"]);
  await click(page, "group-info-secondary-btn");
  assert.deepEqual(byId("group-info-purpose").options.map(o => o.textContent), ["開発", "雑談", "その他"]);
  assert.equal(byId("group-info-purpose").value, "其他");
  await click(page, "group-info-primary-btn");
  await click(page, "group-info-primary-btn");
  assert.deepEqual(calls[2], ["push", "o/g", "新名字", "其他", "", "h1", true]);
  assert.ok(!byId("group-info-sheet").classList.contains("is-open"));
  assert.equal(text("toast"), "グループ情報をプッシュしました");
});
""")

    def test_it_starts_from_the_groups_own_name_and_shows_a_read_only_groups(self):
        self.node(r"""
run(async () => {
  // Renamed here: the field has the group's own name, never the one given on this device, and says why the sidebar
  // keeps showing that one.
  let page = sidebar([{group: "o/g", label: "我的叫法", group_name: "观测站", renamed: true, me: "ann", info: INFO}],
                     {set_group_label: () => ({ok: false, error: "x"})});
  await page.ready;
  await click(page, (await menu(page))[1]);
  assert.equal(byId("group-info-name").value, "观测站");
  assert.ok(shown("group-info-renamed") && shown("group-info-hint") && !shown("group-info-readonly"));
  // Direct children of .field-note share a single grid cell. Stack the two notes inside that cell.
  assert.ok(byId("group-info-renamed").parentNode === byId("group-info-hint").parentNode);
  assert.ok(byId("group-info-renamed").parentNode.parentNode === byId("group-info-form-error").parentNode);
  // No GROUP.md yet: the repository's name, 开发.
  page = sidebar([{group: "o/side", label: "side", group_name: "side", me: "ann"}]);
  await page.ready;
  await click(page, (await menu(page))[1]);
  assert.deepEqual([byId("group-info-name").value, byId("group-info-purpose").value, byId("group-info-project").value],
                   ["side", "开发", ""]);
  // Read-only: shown, not changed, with or without a local name.
  for (const renamed of [false, true]) {
    page = sidebar([{group: "o/ro", label: renamed ? "Local" : "RO", renamed, group_name: "RO", me: "ann",
                     readonly: true, readonly_reason: "没有推送权限", info: INFO}]);
    await page.ready;
    await click(page, (await menu(page))[1]);
    assert.ok(["group-info-name", "group-info-purpose", "group-info-project", "group-info-primary-btn"]
      .every(id => byId(id).disabled));
    assert.ok(shown("group-info-readonly") && !shown("group-info-hint"));
    assert.equal(shown("group-info-renamed"), renamed);
    assert.ok(byId("group-info-renamed").parentNode === byId("group-info-readonly").parentNode);
    await click(page, "group-info-primary-btn");
  }
  assert.equal(calls.filter(c => c[0] === "preview").length, 0);
});
""")

    def test_a_cleared_rename_field_gives_the_group_its_name_back(self):
        self.node(r"""
const rename = async (page, value, how) => {
  await click(page, (await menu(page))[0]);
  const field = document.querySelector(".group-rename-input");
  field.value = value;
  if (how === "blur") page.fire(field, "blur");
  else page.fire(field, "keydown", {key: "Enter"});
  await page.settle();
};
run(async () => {
  // Renamed here: cleared, Enter or a click elsewhere takes the name given here away.
  let page = sidebar([{group: "o/g", label: "我的叫法", group_name: "观测站", renamed: true, me: "ann"}]);
  await page.ready;
  await rename(page, "", "enter");
  await rename(page, "   ", "blur");
  assert.deepEqual(calls, [["label", "o/g", ""], ["label", "o/g", ""]]);
  // Control: not renamed here, it goes by its own name already: nothing is saved, and nothing said.
  page = sidebar([{group: "o/side", label: "side", group_name: "side", me: "ann"}]);
  await page.ready;
  await rename(page, "", "enter");
  await rename(page, "", "blur");
  assert.equal(calls.length, 2);
  assert.equal(document.querySelector(".group-rename-input"), null);
  assert.equal(text("toast"), "");
  await rename(page, "新名", "enter");
  assert.deepEqual(calls[2], ["label", "o/side", "新名"]);
});
""")

    def test_a_new_bridge_gets_its_group_md_fields(self):
        self.node(r"""
run(async () => {
  const page = sidebar([{group: "o/g", label: "G", me: "ann"}], {
    client_add_group_check: () => ({ok: false, status: "no_bridge", code: "no_bridge", key: "o/new-repo", branch: "main",
                                    path: "/clone/b", can_create: true, error: "该仓库还没有桥", workdir_candidates: []}),
    client_create_bridge_preview: (...args) => { calls.push(["bridge"].concat(args)); return {ok: false, error: "stop"}; }
  });
  await page.ready;
  await click(page, "open-add-group-btn");
  byId("add-group-link").value = "o/new-repo";
  await click(page, "add-group-check-btn");
  await click(page, document.querySelector("#add-group-check-result .sheet-result-action"));
  assert.ok(shown("bridge-group-name"));
  assert.deepEqual([byId("bridge-group-name").value, byId("bridge-group-purpose").value, byId("bridge-group-project").value],
                   ["new-repo", "开发", ""]);
  byId("bridge-group-name").value = "新群";
  byId("bridge-group-purpose").value = "闲聊";
  await click(page, "add-group-primary-btn");
  assert.deepEqual(calls[0][7], {name: "新群", purpose: "闲聊", project: ""});
  await switchTo(page, "en");
  assert.deepEqual(byId("bridge-group-purpose").options.map(o => o.textContent), ["Development", "Chat", "Other"]);
  assert.equal(byId("bridge-group-purpose").value, "闲聊");
});
""")

    def test_a_new_bridge_goes_by_the_name_given_on_its_form(self):
        self.node(r"""
run(async () => {
  let label = "新群";
  const page = sidebar([{group: "o/g", label: "G", me: "ann"}], {
    client_add_group_check: () => ({ok: false, status: "no_bridge", code: "no_bridge", key: "o/new-repo", branch: "main",
                                    path: "/clone/b", can_create: true, error: "该仓库还没有桥", workdir_candidates: []}),
    client_create_bridge_preview: (...args) => ({ok: true, key: "o/new-repo", branch: "main", platform: "Windows",
      exposure: "private", group_info: args[6], files: {".bridge/GROUP.md": "---\nname: 新群\npurpose: 闲聊\n---\n"},
      preview_hash: "h"}),
    client_create_bridge_confirm: () => ({ok: true, key: "o/new-repo", label, code: "created", status: "已建桥",
      project_folder: {group: "o/new-repo", label, path: null, linked: false, exists: false}})
  });
  await page.ready;
  await click(page, "open-add-group-btn");
  byId("add-group-link").value = "o/new-repo";
  await click(page, "add-group-check-btn");
  await click(page, document.querySelector("#add-group-check-result .sheet-result-action"));
  byId("bridge-group-name").value = "新群";
  await click(page, "add-group-primary-btn");   // the preview
  await click(page, "add-group-primary-btn");   // pushed
  // The toast and the done page take the backend's label (GROUP.md's name), not the repository's from the key.
  assert.equal(text("toast"), "已建桥 · 新群");
  assert.equal(text("add-group-sheet-sub"), "新群");
  assert.match(text("add-done-banner"), /新群/);
  assert.doesNotMatch(text("add-done-banner"), /new-repo/);
});
""")

    def test_a_new_letter_in_a_group_for_chatting_starts_as_chat(self):
        # GROUP.md's purpose 闲聊 (chat_data.purpose): the composer's type turns to 闲聊 when the group opens; control:
        # another group keeps the type chosen last, and a draft waiting in the composer keeps its type.
        self.node(r"""
run(async () => {
  let target = "o/dev", version = 1;
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: "zh"}),
    client_chat_target: () => ({ok: true, group: target, chat_open: true}),
    chat_data: group => ({ok: true, group, label: group, me: "me", members: ["me", "ann"], messages: [],
                          purpose: {"o/dev": "开发", "o/chat": "闲聊"}[group] || null}),
    get_state: () => ({ok: true, language: "zh"}), client_theme: () => "light"}});
  await page.ready;
  await page.settle();
  const open = async group => {
    target = group;
    version += 1;
    await window.DotBridgeV2.refresh({version, groups: null, kinds: null});
    await page.settle();
  };
  const chips = () => document.querySelectorAll("#chip-type-group .type-chip");
  const chosen = () => chips().filter(el => el.classList.contains("is-on")).map(el => el.textContent);
  const choose = async type => { page.fire(chips().find(el => el.textContent === type), "click"); await page.settle(); };
  assert.equal(text("chat-title"), "o/dev");
  await choose("提问");
  assert.deepEqual(chosen(), ["提问"]);
  await open("o/chat");
  assert.deepEqual(chosen(), ["闲聊"]);
  await choose("请求");
  await open("o/old");                  // A new group does not inherit another group's selection.
  assert.deepEqual(chosen(), ["闲聊"]);
  await open("o/dev");
  assert.deepEqual(chosen(), ["提问"]);
  byId("composer-input").value = "草稿";   // a draft left in another group is that group's
  await open("o/chat");
  assert.deepEqual(chosen(), ["请求"]);
  byId("composer-input").value = "还没写完";
  await choose("交接");
  await open("o/dev");
  await open("o/chat");
  assert.equal(byId("composer-input").value, "还没写完");
  assert.deepEqual(chosen(), ["交接"]);
});
""")

    def test_the_panel_switches_in_place(self):
        assert_switch_matches_direct(self, [("drawer.html", "open=group-info")])


if __name__ == "__main__":
    unittest.main()
