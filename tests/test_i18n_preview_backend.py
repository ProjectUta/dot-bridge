"""The preview's stand-in backend (mock.js from mockHttps on), setup and My Devices in every language.

Node runs the real pages in tests/fake_dom.js with the preview data in mock.js. The stand-in answers the way
the app's backend does: in the language the page is set to, with the error codes the client checks next to
the sentences, and it follows the page when the language changes.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from swall import i18n, runtime
from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
// Chinese characters or full-width punctuation: none may be left in an English answer.
const HAN = /[㐀-鿿　-〿＀-￯]/;
const english = (label, text) => {
  assert.equal(typeof text, "string", label);
  assert.ok(text.trim(), label + ": empty");
  assert.ok(!HAN.test(text), label + ": " + text);
};
"""

# Preview states whose text comes from the stand-in backend (mock.js from mockHttps on): the settings card
# (the AI backend select and the language select), a device warning, the setup tool errors, the GitHub step's
# plaintext token, the model API providers and the key's tail, and the finish step's list.
SWITCH_CASES = [("drawer.html", "open=settings"), ("drawer.html", "devices=reset"),
                ("setup.html", "step=tools"), ("setup.html", "step=github&state=plaintext"),
                ("setup.html", "step=ai&state=active-api"), ("setup.html", "step=finish")]


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class PreviewBackendTests(unittest.TestCase):
    def node(self, script):
        result = subprocess.run(["node", "-e", HEAD + script], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_preview_states_switch_in_place(self):
        assert_switch_matches_direct(self, SWITCH_CASES)

    def test_preview_opens_and_stays_in_the_language_of_the_page(self):
        # ?lang= sets the stand-in's language (the settings select showed 中文), drawer_data
        # carries it, the select's switch reaches setup's data too, and its message is in the new language.
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en&open=settings", hash: ""});
run(async () => {
  await page.ready;
  assert.equal(document.getElementById("setting-language").value, "en");
  const api = window.DotBridgeData;
  assert.equal((await api.drawer()).language, "en");
  assert.equal((await api.getSettings()).language, "en");
  english("no-AI option", (await api.getSettings()).options.find(o => o.id === "none").label);
  const select = document.getElementById("setting-language");
  select.value = "ja";
  page.fire(select, "change");
  await page.settle();
  assert.equal(DotBridgeI18n.lang(), "ja");
  assert.equal((await api.drawer()).language, "ja");
  assert.equal((await api.preferences()).language, "ja");
  const res = await api.setLanguage("en");
  assert.equal((await api.preferences()).language, "en");   // setup's data follows at once
  DotBridgeI18n.setLang("en");                      // the sidebar switches before it shows the message
  assert.equal(res.message, "Interface language switched to English.");
});
""")

    def test_answers_are_in_the_page_language_and_carry_their_codes(self):
        self.node(r"""
const page = openPage("drawer.html", {search: "?preview=1&lang=en&update=available&update_install_error=1" +
                                              "&update_ai=none&devices=reset", hash: ""});
run(async () => {
  await page.ready;
  const api = window.DotBridgeData;
  const answers = async () => ({
    check: await api.addGroupCheck("moonfen/nobridge-demo"),
    join: await api.addGroup("moonfen/nobridge-demo", null, true),
    request: await api.writeRequest("moonfen/error-demo", null, true),
    announce: await api.announceSend(["moonfen/field-notes"], "hello", "f".repeat(64)),
    readonly: await api.upgradeBridgeStatus("moonfen/sketchbook"),
    writable: await api.upgradeBridgeStatus("moonfen/field-notes"),
    install: await api.updateInstall("a".repeat(64), true),
    unconfirmed: await api.updateInstall("a".repeat(64)),
    changed: await api.updateInstall("b".repeat(64), true),
    preview: await api.updatePreview(),
    devices: await api.devicesStatus(),
    errors: [
      await api.addGroupCheck("not a link"), await api.setReminderMode("loud"), await api.setGroupLabel("x", ""),
      await api.invitePreview("moonfen/field-notes", "bad login!"), await api.announcePreview([], "x"),
      await api.createBridgeConfirm("moonfen/nobridge-demo", "0", false), await api.setupFinish(),
      await api.setPreferences({}), await api.setPreferences({language: "fr"}), await api.devicesMessages("x"),
      await api.composePreview("moonfen/field-notes", [], "提问", "", "hi", false, null)
    ]
  });
  const en = await answers();
  assert.equal(en.check.code, "no_bridge");
  assert.equal(en.check.status, "no_bridge");
  assert.equal(en.join.code, "create_bridge");
  assert.equal(en.request.code, "join_failed");
  assert.equal(en.announce.code, "preview_changed");
  assert.equal(en.readonly.reason_code, "no_push");
  assert.equal(en.writable.reason_code, "");
  assert.equal(en.install.code, "sha_mismatch");
  assert.equal(en.unconfirmed.code, "confirm_required");
  assert.equal(en.changed.code, "preview_changed");
  assert.equal(en.preview.analysis_code, "no_ai");
  assert.equal(en.preview.opinion_label, "Model opinion");
  [en.join, en.request, en.announce, en.install, en.unconfirmed, en.changed].concat(en.errors).forEach((res, i) => {
    assert.equal(res.ok, false, "answer " + i);
    english("error " + i, res.error);
  });
  english("upgrade reason", en.readonly.reason);
  english("no-AI analysis", en.preview.analysis_error);
  english("update notes", en.preview.notes);
  // The reset warning names the device that did it, as it is called (user content).
  english("device warning", en.devices.warning.replace("新电脑", "New PC"));
  en.devices.devices.forEach(d => assert.ok(d.name));

  DotBridgeI18n.setLang("ja");
  const ja = await answers();
  const T = key => DotBridgeI18n.T(key);
  assert.equal(ja.join.error, T("preview.no_bridge_join"));
  assert.equal(ja.readonly.reason, T("preview.upgrade_needs_write"));
  assert.equal(ja.preview.opinion_label, "モデルの意見");
  assert.equal(ja.errors[0].error, T("preview.repo_link_invalid"));
  assert.deepEqual([ja.check.code, ja.join.code, ja.request.code, ja.announce.code, ja.readonly.reason_code,
                    ja.install.code, ja.unconfirmed.code, ja.changed.code, ja.preview.analysis_code],
                   ["no_bridge", "create_bridge", "join_failed", "preview_changed", "no_push",
                    "sha_mismatch", "confirm_required", "preview_changed", "no_ai"]);
  DotBridgeI18n.setLang("zh");
  assert.equal((await api.addGroup("moonfen/nobridge-demo", null, true)).error, "该仓库还没有桥，请使用 create-bridge 建桥");
  await page.settle();

  // The protocol upgrade's merge summary is one sentence, with the en plural taken from the conflicts.
  const mixed = openPage("drawer.html", {search: "?preview=1&lang=en&upgrade_merge=mixed", hash: ""});
  await mixed.ready;
  const summary = async key => (await window.DotBridgeData.upgradeBridgePreview(key)).merge.summary;
  assert.equal(await summary("moonfen/tide-log"), "Kept from this group: 1. New: 2. 0 conflicts need your choice.");
  assert.equal(await summary("moonfen/reed-survey"), "Kept from this group: 1. New: 1. 1 conflict needs your choice.");
  DotBridgeI18n.setLang("ja");
  assert.equal(await summary("moonfen/reed-survey"),
               DotBridgeI18n.T("preview.upgrade_merge_summary", {keep: 1, add: 1, conflict: 1}));
  await mixed.settle();
});
""")

    def test_setup_opened_in_a_language_shows_the_backend_text_in_it(self):
        # The setup data is made while mock.js loads, before the page has a language: what it says is worked out
        # when the page asks for it. The labels only screen readers say are in the language too.
        self.node(r"""
run(async () => {
  for (const [lang, gh, tail, provider, labels] of [
      ["en", "gh cannot run or is too old.", "Saved (ending 4821)", "OpenAI-compatible API",
       ["Setup steps", "Wizard progress", "AI backend mode", "Close"]],
      ["ja", "gh を実行できないか、バージョンが古すぎます。", "保存済み（末尾 4821）", "OpenAI 互換 API",
       ["セットアップの手順", "セットアップの進行状況", "AI バックエンドの方式", "閉じる"]]]) {
    for (const [query, wanted] of [["step=tools&state=old-gh", [gh]], ["step=ai&state=active-api", [tail, provider]]]) {
      const page = openPage("setup.html", {search: "?preview=1&lang=" + lang + "&" + query, hash: ""});
      await page.ready;
      const texts = visibleTexts();
      wanted.forEach(text => assert.ok(texts.some(shown => shown.includes(text)),
                                       lang + " " + query + " " + text + ": " + texts.join(" | ")));
      assert.ok(!texts.some(shown => shown.includes("兼容")), lang + " " + query + ": " + texts.join(" | "));
      assert.deepEqual([".setup-rail", ".setup-rail nav", ".setup-choice-grid", "#setup-dialog-close"]
        .map(selector => document.querySelector(selector).getAttribute("aria-label")), labels);
      await page.settle();
    }
  }
});
""")

    def test_missing_tools_read_as_the_backend_says_it(self):
        # The same words as runtime.detect(), which compares Git's version and looks at gh's options, not its version.
        needed = ".".join(map(str, runtime.MINIMUM["git"]))
        self.assertNotIn("gh", runtime.MINIMUM)
        said = {lang: [i18n.diagnostic(f"找不到可用的 {name}", lang).rstrip(".。") for name in ("git", "gh")]
                for lang in i18n.LANGS}
        self.node(r"""
run(async () => {
  const [needed, said] = """ + json.dumps([needed, said]) + r""";
  for (const lang of ["zh", "en", "ja"]) {
    const page = openPage("setup.html", {search: "?preview=1&state=missing&lang=" + lang, hash: ""});
    await page.ready;
    const {git, gh} = await window.DotBridgeData.setupStatus();
    assert.ok(git.error.startsWith(said[lang][0]), git.error);
    assert.deepEqual(git.error.match(/[0-9.]*[0-9]/g), [needed]);
    assert.equal(gh.error.replace(/[.。]$/, ""), said[lang][1]);
    await page.settle();
  }
});
""")

    def test_many_file_warning_and_skipped_analysis_read_in_the_language(self):
        # The chat card asks for its data again on its next refresh after a switch, so it is opened in the
        # language here (the card's own redraw is the chat page's). Sample data made while mock.js loads (the deleted
        # file's note, the first review's baseline notice) is in the language too.
        self.node(r"""
run(async () => {
  for (const [query, wanted] of [["warn_files=many", "Repo changes (60)"], ["state=skip", "No AI analysis"]]) {
    const page = openPage("chat.html", {search: "?preview=1&lang=en&" + query, hash: ""});
    await page.ready;
    assert.ok(visibleTexts().includes(wanted), query + ": " + visibleTexts().join(" | "));
    await page.settle();
  }
  let page = openPage("chat.html", {search: "?preview=1&lang=ja&warn_files=many", hash: ""});
  await page.ready;
  assert.ok(visibleTexts().includes("リポジトリの変更（60）"));
  await page.settle();
  for (const lang of ["en", "ja"]) {
    page = openPage("chat.html", {search: "?preview=1&lang=" + lang + "&warn_files=many", hash: ""});
    await page.ready;
    const api = window.DotBridgeData;
    const warning = (await api.chat()).warnings[0];
    const note = (await api.getChange(warning.group, warning.sha, "tests/test_legacy_xml.py")).diff_note;
    assert.equal(note, DotBridgeI18n.T("preview.diff_note_deleted"));
    await page.settle();
    page = openPage("chat.html", {search: "?preview=1&lang=" + lang + "&state=first-review", hash: ""});
    await page.ready;
    const first = (await window.DotBridgeData.chat()).warnings.find(w => w.first_run);
    assert.equal(first.baseline_notice, DotBridgeI18n.T("preview.baseline_notice"));
    if (lang === "en") [note, first.baseline_notice].forEach((text, i) => english("sample " + i, text));
    await page.settle();
  }
});
""")

    def test_device_names_in_the_discovery_prompt_use_the_list_separator(self):
        self.node(r"""
run(async () => {
  for (const [lang, names] of [["ja", "desk、laptop"], ["en", "desk, laptop"]]) {
    const page = openPage("drawer.html", {search: "?preview=1&lang=" + lang, hash: ""});
    await page.ready;
    window.DotBridgeData.devicesDiscover = () => Promise.resolve({ok: true, account: "Fern", repositories: [
      {key: "Fern/dot-bridge-devices", tail: "x", devices: [{id: "1", name: "desk"}, {id: "2", name: "laptop"}]}]});
    page.fire(document.querySelector(".devices-enable-btn"), "click");
    await page.settle();
    const found = document.querySelectorAll(".device-banner--info").map(el => el.textContent);
    assert.ok(found.some(text => text.includes(names)), lang + ": " + found.join(" | "));
    await page.settle();
  }
});
""")

    def test_typed_input_and_choices_survive_a_switch_from_outside_the_wizard(self):
        # Setup asks the backend again after a language set elsewhere (handshake, another
        # window); the key, model and provider being entered and the unsaved preferences must stay.
        self.node(r"""
run(async () => {
  let page = openPage("setup.html", {search: "?preview=1&lang=zh&step=ai&state=active-api", hash: ""});
  await page.ready;
  const byId = id => document.getElementById(id);
  const protocol = byId("ai-api-protocol");
  protocol.value = "api-gemini";
  page.fire(protocol, "change");
  await page.settle();
  byId("ai-api-model-input").value = "typed-model";
  page.fire(byId("ai-api-model-input"), "input");
  byId("ai-api-key-input").value = "sk-typed-0000";
  page.fire(byId("ai-api-key-input"), "input");
  const aiKept = when => {
    assert.equal(byId("ai-api-protocol").value, "api-gemini", when);
    assert.equal(byId("ai-api-model-input").value, "typed-model", when);
    assert.equal(byId("ai-api-key-input").value, "sk-typed-0000", when);
    assert.equal(byId("ai-api-model-label").textContent, "Model", when);
  };
  DotBridgeI18n.setLang("en");
  aiKept("at the switch");
  await page.settle();
  aiKept("after the backend answered again");
  await page.settle();

  page = openPage("setup.html", {search: "?preview=1&lang=zh&state=logged-out&step=prefs", hash: ""});
  await page.ready;
  const chips = () => byId("pref-handoff-list").querySelectorAll(".setup-option-chip");
  const pick = chips().findIndex(chip => chip.getAttribute("aria-checked") === "false");
  page.fire(chips()[pick], "click");
  byId("pref-workdir-input").value = "/work/team-notes";
  page.fire(byId("pref-workdir-input"), "input");
  const prefsKept = when => {
    assert.equal(chips()[pick].getAttribute("aria-checked"), "true", when);
    assert.equal(byId("pref-workdir-input").value, "/work/team-notes", when);
    assert.equal(byId("pref-workdir-label").textContent, "デフォルト作業フォルダー（任意）", when);
  };
  DotBridgeI18n.setLang("ja");
  prefsKept("at the switch");
  await page.settle();
  prefsKept("after the backend answered again");
});
""")

    def test_github_login_times_out_in_the_page_language(self):
        # ?gh_login=timeout: the device code is shown, nobody enters it, and the backend gives up.
        self.node(r"""
const page = openPage("setup.html", {search: "?preview=1&lang=en&state=logged-out", hash: ""});
run(async () => {
  await page.ready;
  const api = window.DotBridgeData;
  const started = await api.setupGhLogin(true);
  assert.equal(started.ok, true);
  const seen = [];
  for (let i = 0; i < 4; i++) seen.push((await api.setupGhPoll(started.job)).phase);
  assert.deepEqual(seen, ["device", "device", "device", "device"]);
  const end = await api.setupGhPoll(started.job);
  assert.ok(end.ok === true && end.phase === "recheck", JSON.stringify(end));   // without the query: no timeout
});
""")
        self.node(r"""
const page = openPage("setup.html", {search: "?preview=1&lang=ja&state=logged-out&gh_login=timeout", hash: ""});
run(async () => {
  await page.ready;
  const api = window.DotBridgeData;
  const started = await api.setupGhLogin(true);
  for (let i = 0; i < 4; i++) assert.equal((await api.setupGhPoll(started.job)).phase, "device");
  const end = await api.setupGhPoll(started.job);
  assert.equal(end.ok, false);
  assert.equal(end.done, true);
  assert.equal(end.error, DotBridgeI18n.T("preview.gh_auth_timeout"));
  assert.ok(end.error.startsWith("GitHub の認証がタイムアウトしました"));
});
""")

    def test_named_tables_and_catalog_avoid_retired_words(self):
        # Words the translations no longer use, so that one idea reads the same across the app: in the named
        # tables of setup.js and devices.js, the preview catalog and mock.js from mockHttps on. GitHub's own
        # "device authorization" (デバイス認証) stays.
        mock = (WEB / "mock.js").read_text("utf-8")
        sources = {"setup.js": (WEB / "setup.js").read_text("utf-8"),
                   "devices.js": (WEB / "devices.js").read_text("utf-8"),
                   "i18n/preview.js": (WEB / "i18n" / "preview.js").read_text("utf-8"),
                   "mock.js": mock[mock.index("  function mockHttps(rest) {"):]}
        retired = ["引き渡", "書簡", "既読レシート", "AI に渡す", "AI分析", "パソコン", "引き継ぎ書", "作業フォルダ(?!ー)",
                   "デバイス(?!認証)"] + ['"[^"\n]*' + word for word in ("clone root", "handoff sheet", "Setup Wizard")]
        for name, text in sources.items():
            for word in retired:
                with self.subTest(file=name, word=word):
                    self.assertEqual(re.findall(".*" + word + ".*", text), [])

    def test_leaving_a_device_chat_redraws_the_composer_in_the_language_now_shown(self):
        # No text saved at start-up is put back; the chat page's
        # renderComposerChrome draws its placeholder and send label for the language of the moment.
        self.node(r"""
const page = openPage("chat.html", {search: "?preview=1&lang=zh&devices=active", hash: ""});
run(async () => {
  await page.ready;
  const make = tag => document.createElement(tag);
  const input = make("textarea");
  const send = make("button");
  input.placeholder = "写一句消息…";
  send.textContent = "发送";
  const calls = [];
  const host = {chatWindowEl: make("div"), chatBadgeEl: make("span"), chatTitleEl: make("div"),
    chatMembersEl: make("div"), chatFeedEl: make("div"), composerInputEl: input, composerSendEl: send,
    deviceToChipEl: make("button"), deviceTaskChipEl: make("button"), deviceDirBarEl: make("div"),
    deviceDirLabelEl: make("span"), deviceDirInputEl: make("input"), deviceDirCountEl: make("span"),
    deviceLockedNoticeEl: make("div"), onToast() {}, onUpdateJumpLatest() {},
    setChildren(el, nodes) { el.replaceChildren(...nodes); },
    getLanguage: () => DotBridgeI18n.lang(),
    renderComposerChrome() {
      calls.push(DotBridgeI18n.lang());
      input.placeholder = DotBridgeI18n.lang() === "en" ? "Write a message..." : "写一句消息…";
      send.textContent = DotBridgeI18n.lang() === "en" ? "Send" : "发送";
    }};
  const chat = window.DotBridgeDevices.createChatController(host);
  await chat.refresh("1".repeat(32));
  await page.settle();
  assert.equal(chat.isActive(), true);
  DotBridgeI18n.setLang("en");
  await page.settle();
  assert.deepEqual(calls, []);
  chat.exit();
  assert.deepEqual(calls, ["en"]);
  assert.equal(input.placeholder, "Write a message...");
  assert.equal(send.textContent, "Send");
  assert.equal(input.disabled, false);
  assert.equal(send.disabled, false);
});
""")


if __name__ == "__main__":
    unittest.main()
