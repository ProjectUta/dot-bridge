"""The chat card (chat.html, chat.js) in every interface language.

Node runs the real page in tests/fake_dom.js with the preview data of mock.js. A page switched to a language
without reloading must read like the page opened in it; a switch must not lose what is being typed, the
selection, the caret or an open panel; in English and Japanese the card shows no Chinese of its own, only the
letters, names and other content that come with the data.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.ui_css import sheet
from tests.i18n_node import assert_switch_matches_direct

WEB = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"
CJK_RUN = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿＀-￯　-〿]+")

# Preview states of the chat card (mock.js query parameters); "" and the device chat are in test_i18n_front.
CHAT_STATES = ("open=to", "open=confirm", "open=reply-confirm", "open=warning", "warn_files=many&open=warning",
               "group=moonfen/sketchbook")

HEAD = r"""
const assert = require("node:assert/strict");
const {openPage, run, visibleTexts} = require("../../../tests/fake_dom.js");
const byId = id => document.getElementById(id);
const toLang = lang => window.dispatchEvent({type: "storage", key: "dotbridge_v2_language", newValue: JSON.stringify(lang)});
"""

# The card opened in each language, and what came with the data: the chat target, the group's letters and
# warnings with each file's change, the review state, the letter text in the composer and the send confirmation,
# and the committer lines that DotBridgeData.formatCommitters (mock.js, not the card) writes. The texts are those
# of visibleTexts() and the labels those of every element, both without the controls that dotbridge.css hides
# in this mode (.device-only-el in a group chat, .group-only-el in a device chat).
_SHOWN = HEAD + r"""
const [query, ...langs] = process.argv.slice(1);
const shownTexts = off => document.querySelectorAll("*")
  .filter(el => !el.closest(".is-hidden-el, [hidden], script, style, template, #toast, " + off))
  .flatMap(el => el.childNodes.filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim()));
const shownLabels = off => document.querySelectorAll("[title], [aria-label], [placeholder]")
  .filter(el => !el.closest("script, template, " + off))
  .flatMap(el => ["title", "aria-label", "placeholder"].map(name => el.getAttribute(name))).filter(Boolean);
run(async () => {
  const out = {};
  for (const lang of langs) {
    const page = openPage("chat.html", {search: "?preview=1&lang=" + lang + (query ? "&" + query : ""), hash: ""});
    await page.ready;
    const D = window.DotBridgeData;
    const target = await D.chatTarget();
    const group = (query.match(/(?:^|&)group=([^&]+)/) || [])[1] || (target && target.group);
    const chat = group ? await D.chat(group) : null;
    const warnings = (chat && chat.warnings) || [];
    const committers = warnings.flatMap(w => [w].concat(w.files || []))
      .map(item => D.formatCommitters(item.committers, chat.me));
    const changes = await Promise.all(warnings.flatMap(w => (w.files || []).map(f => D.getChange(w.group, w.sha, f.path))));
    const data = [target, chat, await D.getState(), committers, changes,
                  byId("composer-input").value, byId("send-confirm-preview").textContent];
    const off = byId("chat-window").classList.contains("is-device-mode") ? ".group-only-el" : ".device-only-el";
    out[lang] = {title: document.title, texts: shownTexts(off), attrs: shownLabels(off), data: JSON.stringify(data)};
    await page.settle();
  }
  console.log(JSON.stringify(out));
});
"""


def catalog(ns):
    text = (WEB / "i18n" / f"{ns}.js").read_text("utf-8").strip()
    return json.loads(text[text.index("{"):text.rindex(")")])


def values(value):
    return list(value.values()) if isinstance(value, dict) else [value]


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class ChatLanguageTests(unittest.TestCase):
    def node(self, script, *args):
        result = subprocess.run(["node", "-e", script, *args], cwd=WEB, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_switched_chat_states_read_like_the_states_opened_in_the_language(self):
        assert_switch_matches_direct(self, [("chat.html", query) for query in CHAT_STATES])

    def shown(self, query):
        return json.loads(self.node(_SHOWN, query, "zh", "en", "ja").strip().splitlines()[-1])

    def test_english_and_japanese_cards_show_chinese_only_in_content(self):
        # Every run of CJK characters on an English card comes with the data. On a Japanese card, a run that the
        # Chinese card shows of its own (not from the data) must be Japanese too: part of a ja catalog value.
        # Wire values come with the data but are shown in the language: a text that is exactly the Chinese wire
        # value (a letter type tag, a file status) fails where the language writes it otherwise.
        # The other way round, the Chinese and Japanese cards show none of the card's own English: no part of a
        # chat catalog value that English writes otherwise than that language, unless it comes with the data.
        ja_text = "".join(v for path in sorted((WEB / "i18n").glob("*.js"))
                          for value in catalog(path.stem).get("ja", {}).values() for v in values(value))
        common = catalog("common")
        wire = {lang: {zh for key, zh in common["zh"].items()
                       if key.startswith(("letter_type_", "risk_", "join_status_", "file_status_"))
                       and common[lang][key] != zh} for lang in ("en", "ja")}
        self.assertIn("提问", wire["en"])
        chat = catalog("chat")
        en_own = {lang: {piece.strip() for key, value in chat["en"].items() if value != chat[lang][key]
                         for text in values(value) for piece in re.split(r"\{[a-z_]+\}", text)
                         if re.search(r"[A-Za-z]{3}", piece)} for lang in ("zh", "ja")}
        self.assertIn("Mark as read", en_own["zh"] & en_own["ja"])
        self.assertIn("New", en_own["zh"])  # the zh badge has a word of its own
        for query in ("",) + CHAT_STATES:
            shown = self.shown(query)
            zh_own = {run for text in shown["zh"]["texts"] + shown["zh"]["attrs"] + [shown["zh"]["title"]]
                      for run in CJK_RUN.findall(text) if run not in shown["zh"]["data"]}
            self.assertTrue(zh_own, query)  # the Chinese card has words of its own: the check below has teeth
            en_shown = {piece for text in shown["en"]["texts"] + shown["en"]["attrs"] + [shown["en"]["title"]]
                        for piece in en_own["zh"] | en_own["ja"] if piece in text and piece not in shown["en"]["data"]}
            self.assertTrue(en_shown, query)  # so has the English card: the English check has teeth too
            for lang in ("en", "ja"):
                page = shown[lang]
                with self.subTest(query=query, lang=lang):
                    for text in page["texts"] + page["attrs"] + [page["title"]]:
                        self.assertNotIn(text, wire[lang], "a wire value shown as it is")
                        for run in CJK_RUN.findall(text):
                            if lang == "en":
                                self.assertTrue(run in page["data"], f"{text!r} on the English card")
                            elif run in zh_own and run not in page["data"]:
                                self.assertTrue(run in ja_text, f"{text!r} on the Japanese card")
            for lang in ("zh", "ja"):
                page = shown[lang]
                with self.subTest(query=query, lang=lang, words="English"):
                    for text in page["texts"] + page["attrs"] + [page["title"]]:
                        english = [piece for piece in en_own[lang] if piece in text and piece not in page["data"]]
                        self.assertEqual(english, [], f"{text!r} on the {lang} card")

    def test_a_switch_keeps_typing_selection_caret_and_open_panels(self):
        self.node(HEAD + r"""
run(async () => {
  const page = openPage("chat.html", {search: "?preview=1&lang=zh", hash: ""});
  await page.ready;
  const input = byId("composer-input");
  assert.ok(!byId("reply-bar").classList.contains("is-hidden-el"));  // the preview opens a letter: a reply
  assert.match(byId("reply-bar-text").textContent, /^回复 /);
  page.fire(byId("chat-members"), "click");
  await page.settle();
  assert.ok(!byId("chat-members-panel").classList.contains("is-hidden-el"));
  input.value = "草稿：先别发 draft";
  page.fire(input, "input");
  input.focus();
  input.selectionStart = 3;
  input.selectionEnd = 5;
  input.selectionDirection = "backward";
  const inline = document.querySelector(".reply-inline-input");
  if (inline) inline.value = "inline 回复";
  toLang("en");
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "en");
  assert.ok(byId("composer-input") === input, "the composer was replaced");
  assert.equal(input.value, "草稿：先别发 draft");
  assert.ok(document.activeElement === input, "the composer lost the focus");
  assert.deepEqual([input.selectionStart, input.selectionEnd, input.selectionDirection], [3, 5, "backward"]);
  assert.equal(input.placeholder, "Write a reply…");
  assert.equal(byId("composer-send").textContent, "Send");
  assert.match(byId("reply-bar-text").textContent, /^Reply to /);
  assert.ok(!byId("chat-members-panel").classList.contains("is-hidden-el"));
  assert.match(byId("chat-members-panel").textContent, /^Members \(\d+\)/);
  assert.match(byId("chat-members-text").textContent, /^\d+ members?: Me, /);
  if (inline) assert.equal(document.querySelector(".reply-inline-input").value, "inline 回复");
  assert.match(document.title, /^Dot Bridge · /);
  toLang("ja");
  await page.settle();
  assert.equal(input.value, "草稿：先别发 draft");
  assert.ok(document.activeElement === input, "the composer lost the focus");
  assert.deepEqual([input.selectionStart, input.selectionEnd], [3, 5]);
  assert.equal(input.placeholder, "返信を入力…");
  assert.equal(byId("composer-send").textContent, "送信");
  assert.match(byId("chat-members-panel").textContent, /^メンバー（\d+ 人）/);
});
""")

    def test_a_switch_redraws_an_open_send_confirmation_and_the_recipient_list(self):
        self.node(HEAD + r"""
run(async () => {
  let page = openPage("chat.html", {search: "?preview=1&lang=zh&open=confirm", hash: ""});
  await page.ready;
  // The backend's local checks name their kind by a code; the status file line comes with the preview.
  const D = window.DotBridgeData;
  const preview = D.composePreview.bind(D);
  D.composePreview = async (...args) => Object.assign(await preview(...args), {
    warnings: [{kind: "local_path", matches: ["D:/a", "D:/b"]}, {kind: "", matches: ["x"]}, {kind: "later_kind", matches: ["y"]}],
    status_path: "status/mistfin.md", status_line: "- mistfin"});
  page.fire(byId("send-cancel-btn"), "click");
  page.fire(byId("composer-send"), "click");
  await page.settle();
  const warnings = () => document.querySelectorAll(".send-confirm-warning-item").map(item => item.textContent);
  assert.deepEqual(warnings(), ["提醒（本机路径）：D:/a、D:/b", "提醒（内容检查）：x", "提醒（later_kind）：y"]);
  assert.equal(byId("send-confirm-status").textContent, "状态文件更新：status/mistfin.md · - mistfin");
  const letter = byId("send-confirm-preview").textContent;
  const draft = byId("composer-input").value;
  assert.ok(!byId("send-confirm").classList.contains("is-hidden-el"));
  assert.equal(byId("send-confirm-title").textContent, "回复 · 发送前确认");  // the preview replies to the open letter
  // The group it goes to, by name and key, on a line of its own (T44).
  const group = () => byId("send-confirm-group").textContent;
  assert.equal(group(), "群：月沼观测站（moonfen/field-notes）");   // its name, then its key
  toLang("ja");
  await page.settle();
  assert.ok(!byId("send-confirm").classList.contains("is-hidden-el"));
  assert.equal(byId("send-confirm-title").textContent, "返信 · 送信前の確認");
  assert.match(byId("send-confirm-meta").textContent, /^宛先 /);
  assert.match(group(), /^グループ：.+（moonfen\/field-notes）$/);
  assert.deepEqual(warnings(), ["注意（ローカルパス）：D:/a、D:/b", "注意（内容チェック）：x", "注意（later_kind）：y"]);
  assert.equal(byId("send-confirm-status").textContent, "ステータスファイルの更新：status/mistfin.md · - mistfin");
  assert.equal(byId("send-confirm-preview").textContent, letter);
  assert.equal(byId("composer-input").value, draft);
  assert.equal(byId("send-cancel-btn").textContent, "編集に戻る");
  toLang("en");
  await page.settle();
  assert.deepEqual(warnings(), ["Warning (Local path): D:/a, D:/b", "Warning (Content check): x", "Warning (later_kind): y"]);
  assert.match(group(), /^Group: .+ \(moonfen\/field-notes\)$/);
  await page.settle();

  page = openPage("chat.html", {search: "?preview=1&lang=zh&open=to", hash: ""});
  await page.ready;
  assert.ok(!byId("to-dropdown").classList.contains("is-hidden-el"));
  const options = () => document.querySelectorAll("#to-option-list .to-option");
  const who = options()[1].getAttribute("data-recipient-id");
  options()[1].focus();
  toLang("en");
  await page.settle();
  assert.ok(!byId("to-dropdown").classList.contains("is-hidden-el"));
  assert.match(byId("chip-to-label").textContent, /^To: /);
  // the feed's redraw draws the list again: the focus stays on the same person
  assert.equal(document.activeElement.getAttribute("data-recipient-id"), who);
  assert.ok(document.activeElement === options()[1], "the focus is not in the list");
  assert.equal(document.querySelector("#to-select-all .to-option-name").textContent, "All members");
});
""")

    def test_recipients_are_listed_with_the_language_separator_and_counted_in_all(self):
        # Two recipients are joined with the language's list separator; of more, the chip names the first one and
        # says how many others there are (the count must fit the smallest card), and a letter's line the first ones
        # and the number of all recipients.
        self.node(HEAD + r"""
const want = {
  zh: ["发给：reedfox、pinesail", "发给：reedfox 和另外 2 人", "→ 我、pinesail 等 4 人"],
  en: ["To: reedfox, pinesail", "To: reedfox +2", "→ Me, pinesail and others (4 total)"],
  ja: ["宛先：reedfox、pinesail", "宛先：reedfox ほか 2 人", "→ 自分、pinesail など 4 人"]
};
run(async () => {
  for (const lang of ["zh", "en", "ja"]) {
    const page = openPage("chat.html", {search: "?preview=1&lang=" + lang, hash: ""});
    await page.ready;
    const D = window.DotBridgeData;
    const chat = D.chat.bind(D);
    D.chat = async (...args) => {
      const res = await chat(...args);
      const last = res.messages[res.messages.length - 1];
      res.members = [res.me, "reedfox", "pinesail", "glowfern", "ashwren", "duskmoth"];
      Object.assign(last, {sender: "reedfox", from: "reedfox", to: [res.me, "pinesail", "glowfern", "ashwren"]});
      return res;
    };
    await window.DotBridgeV2.refresh();
    await page.settle();
    const option = i => document.querySelectorAll("#to-option-list .to-option")[i];
    page.fire(byId("to-select-all"), "click");          // everyone
    page.fire(byId("to-select-all"), "click");          // no one
    page.fire(option(0), "click");
    page.fire(option(1), "click");
    await page.settle();
    const two = byId("chip-to-label").textContent;
    page.fire(option(2), "click");
    await page.settle();
    const lines = visibleTexts().filter(text => text.startsWith("→"));
    assert.deepEqual([two, byId("chip-to-label").textContent, lines.includes(want[lang][2])], [want[lang][0], want[lang][1], true],
                     lang + ": " + lines.join(" | "));
  }
});
""")

    def test_an_open_warning_file_asks_again_in_the_new_language(self):
        # The backend writes a file's change notes (diff_note, error) in the language of the request
        # (changes.py). A switch asks again for every open file; an answer to a request made before the switch
        # is not shown, and a file opened again after a switch is not served from the old answers.
        self.node(HEAD + r"""
const NOTE = {zh: "二进制文件", en: "Binary file", ja: "バイナリファイル"};
const notes = () => document.querySelectorAll(".warning-diff-note").map(note => note.textContent);
async function open(hold) {
  const page = openPage("chat.html", {search: "?preview=1&lang=zh&open=warning", hash: ""});
  await page.ready;
  const asked = [];
  window.DotBridgeData.getChange = (group, sha, path) => {
    const lang = DotBridgeI18n.lang();
    const answer = {ok: true, explain_status: "none", diff: null, diff_note: NOTE[lang]};
    if (!hold) { asked.push(lang); return Promise.resolve(answer); }
    return new Promise(resolve => asked.push({lang, path, answer: () => resolve(answer)}));
  };
  const path = document.querySelectorAll(".warning-file-item").find(item => !item.classList.contains("is-open"))
    .querySelector(".warning-file-path").textContent;
  const row = () => document.querySelectorAll(".warning-file-item")
    .find(item => item.querySelector(".warning-file-path").textContent === path).querySelector(".warning-file-row");
  return {page, asked, path, row};
}
run(async () => {
  // open, then switch
  let t = await open(false);
  t.page.fire(t.row(), "click");
  await t.page.settle();
  assert.deepEqual([notes(), t.asked], [[NOTE.zh], ["zh"]]);
  toLang("en");
  await t.page.settle();
  // both open files: the one the preview opens and the one opened here
  assert.deepEqual([notes(), t.asked], [[NOTE.en, NOTE.en], ["zh", "en", "en"]]);
  await t.page.settle();

  // opened, closed, switched, opened again
  t = await open(false);
  t.page.fire(t.row(), "click");
  await t.page.settle();
  t.page.fire(t.row(), "click");
  await t.page.settle();
  toLang("ja");
  await t.page.settle();
  t.page.fire(t.row(), "click");
  await t.page.settle();
  // the file the preview opens is asked again at the switch, the other one when it opens
  assert.deepEqual([notes(), t.asked], [[NOTE.ja, NOTE.ja], ["zh", "ja", "ja"]]);
  await t.page.settle();

  // asked in zh, switched before the answer came
  t = await open(true);
  t.page.fire(t.row(), "click");
  await t.page.settle();
  assert.deepEqual(t.asked.map(a => a.lang), ["zh"]);
  toLang("ja");
  await t.page.settle();
  t.asked[0].answer();                                   // the zh answer arrives after the switch
  await t.page.settle();
  assert.ok(!notes().includes(NOTE.zh), notes().join("|"));
  const again = t.asked.filter(a => a.path === t.path).map(a => a.lang);
  assert.deepEqual(again, ["zh", "ja"]);
  t.asked.slice(1).forEach(a => a.answer());
  await t.page.settle();
  assert.ok(notes().length > 0 && notes().every(note => note === NOTE.ja), notes().join("|"));
});
""")

    def test_a_group_reopened_from_the_cache_after_a_switch_gets_the_new_words_once_shown(self):
        # prepare() draws a group seen before from its cache at once, with the words the backend wrote then;
        # the refresh that presentation.py runs as soon as the card is shown (refresh(true)) asks again, and the
        # backend's words in the new language replace them (the signature holds them).
        self.node(HEAD + r"""
let language = "zh";
let group = "o/a";
const TITLE = {zh: "仓库改动：1 个文件", en: "Repository changes (1 file)"};
const chat = g => ({ok: true, group: g, label: g, me: "me", sha: "s-" + g, members: ["me", "ann"],
  warnings: [{group: g, sha: "f".repeat(40), title: TITLE[language], files: [{path: "a.py", status: "M"}],
              explain_status: "none", detail: ""}],
  messages: [{filename: "a.md", folder: "inbox", key: "inbox/a.md", sender: "ann", to: ["me"], title: "A " + g,
              time: "2026-01-01T00:00:00Z"}]});
const reads = [];
const page = openPage("chat.html", {api: {
  client_handshake: () => ({ok: true, language: "zh"}),
  client_chat_target: () => ({ok: true, group, chat_open: true}),
  chat_data: g => { reads.push(g || group); return chat(g || group); },
  get_state: () => ({ok: true, language}),
  client_theme: () => "light",
  client_chat_focus: () => ({ok: true})
}});
const title = () => document.querySelector(".warning-title").textContent;
run(async () => {
  await page.ready;
  assert.equal(title(), TITLE.zh);
  group = "o/b";
  await window.DotBridgeV2.refresh();
  await page.settle();
  language = "en";
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.deepEqual([DotBridgeI18n.lang(), title()], ["en", TITLE.en]);
  group = "o/a";
  await window.DotBridgeV2.prepare({group: "o/a"});
  await page.settle();
  const before = reads.length;
  await window.DotBridgeV2.refresh(true);
  await page.settle();
  assert.deepEqual([reads.slice(before), title(), DotBridgeI18n.lang()], [["o/a"], TITLE.en, "en"]);
});
""")

    def test_leaving_a_device_chat_after_a_switch_gives_the_group_composer_in_that_language(self):
        # devices.js puts back the placeholder and send button it found when the device chat opened; the card
        # then writes them in the language of the moment (host.renderComposerChrome).
        self.node(HEAD + r"""
run(async () => {
  const page = openPage("chat.html", {search: "?preview=1&lang=zh&devices=active&device=1", hash: ""});
  await page.ready;
  toLang("en");
  await page.settle();
  const D = window.DotBridgeData;
  const chat = D.chat;
  D.chatTarget = async () => ({group: "moonfen/field-notes", chat_open: true});
  D.chat = async () => null;                            // no answer for the group yet: nothing is drawn
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.ok(!byId("chat-window").classList.contains("is-device-mode"));
  assert.equal(byId("composer-send").textContent, "Send");
  assert.equal(byId("composer-input").placeholder, "Write a message…");
  D.chat = chat;
  await window.DotBridgeV2.refresh();
  await page.settle();
  assert.equal(byId("composer-send").textContent, "Send");
  assert.match(byId("composer-input").placeholder, /^Write a (message|reply)…$/);
  assert.match(byId("chip-to-label").textContent, /^To: /);
  assert.match(document.title, /^Dot Bridge · /);
  assert.ok(!visibleTexts().some(text => /^(发送|全部|待审)/.test(text)), visibleTexts().join("|"));
});
""")

    def test_the_card_waiting_for_its_first_group_is_in_the_language_of_the_handshake(self):
        # The backend gives the language when the page connects; the chat target has not come yet.
        self.node(HEAD + r"""
run(async () => {
  const page = openPage("chat.html", {api: {
    client_handshake: () => ({ok: true, language: "ja"}),
    client_chat_target: () => new Promise(() => {})
  }});
  await page.settle();
  assert.equal(document.documentElement.getAttribute("lang"), "ja");
  assert.equal(document.title, "Dot Bridge · グループチャット");
  assert.equal(byId("chat-title").textContent, "グループチャット");
  assert.equal(byId("filter-pending-btn").textContent, "レビュー待ち");
  assert.equal(byId("chip-to-label").textContent, "宛先：全員");
  assert.equal(byId("composer-input").placeholder, "メッセージを入力…");
  assert.equal(byId("composer-send").textContent, "送信");
  assert.deepEqual(document.querySelectorAll("#chip-type-group button").map(chip => chip.textContent),
                   ["質問", "依頼", "引き継ぎ", "雑談"]);
});
""")

    def test_letters_go_out_with_the_wire_type_whatever_the_language(self):
        self.node(HEAD + r"""
run(async () => {
  const page = openPage("chat.html", {search: "?preview=1&lang=en", hash: ""});
  await page.ready;
  const D = window.DotBridgeData;
  const types = [];
  const preview = D.composePreview.bind(D);
  D.composePreview = (...args) => { types.push(args[2]); return preview(...args); };
  const send = async text => {
    byId("composer-input").value = text;
    page.fire(byId("composer-input"), "input");
    page.fire(byId("composer-send"), "click");
    await page.settle();
  };
  await send("a reply");                                // the preview opens a letter: a reply
  assert.match(byId("send-confirm-meta").textContent, /^To .* · Reply to “/);
  page.fire(byId("send-cancel-btn"), "click");
  page.fire(byId("reply-bar-close"), "click");
  await page.settle();
  const chips = document.querySelectorAll("#chip-type-group button");
  assert.deepEqual(chips.map(chip => chip.textContent), ["Question", "Request", "Handoff", "Chat"]);
  page.fire(chips[1], "click");
  await send("a request");
  assert.match(byId("send-confirm-meta").textContent, /^Request · To /);
  assert.deepEqual(types, ["回复", "请求"]);
});
""")

    def test_warning_files_are_tallied_in_status_code_order(self):
        # Each folder of a large repository change counts its files by status: added, modified, deleted, renamed,
        # in that order in every language (the order is kept by the status code, not by the shown word).
        self.node(HEAD + r"""
run(async () => {
  for (const [lang, words] of [["en", ["Added", "Modified", "Deleted", "Renamed"]], ["ja", ["追加", "変更", "削除", "名前変更"]]]) {
    const page = openPage("chat.html", {search: "?preview=1&lang=" + lang + "&warn_files=many&open=warning", hash: ""});
    await page.ready;
    const folders = new Map();
    document.querySelectorAll(".warning-group-tally").forEach(tally => {
      const [word, count] = tally.textContent.split(" ");
      assert.ok(words.includes(word) && /^\d+$/.test(count), tally.textContent);
      folders.set(tally.parentNode, (folders.get(tally.parentNode) || []).concat([words.indexOf(word)]));
    });
    const orders = [...folders.values()];
    assert.ok(orders.some(order => order.length > 1), "no folder with two statuses");
    orders.forEach(order => assert.deepEqual(order, order.slice().sort((a, b) => a - b)));
    await page.settle();
  }
});
""")

    def test_english_tallies_move_below_before_they_squeeze_the_folder_name(self):
        # Layout is not run here (screenshots check it): the English rule follows the folder name's own rule.
        css = sheet("dotbridge.css")
        self.assertRegex(css, r"\n\.warning-group-main \{[^}]*flex: 1 1 140px;[^}]*\}\n/\*[^*]*\*/\n"
                              r":root:lang\(en\) \.warning-group-main \{\s*flex-basis: 200px;\s*\}")

    def test_the_chat_catalog_is_complete_and_its_constants_are_keys(self):
        cat = catalog("chat")
        self.assertEqual(set(cat["zh"]), set(cat["en"]))
        self.assertEqual(set(cat["zh"]), set(cat["ja"]))
        script = (WEB / "chat.js").read_text("utf-8")
        marked = " ".join(re.findall(r'data-i18n(?:-attr)?="([^"]*)"', (WEB / "chat.html").read_text("utf-8")))
        used = set(re.findall(r'"chat\.([a-z][a-z0-9_]*)"', script)) | set(re.findall(r"chat\.([a-z][a-z0-9_]*)", marked))
        self.assertEqual(sorted(set(cat["zh"]) - used), [])  # no key that nothing shows
        self.assertEqual(sorted(used - set(cat["zh"])), [])


if __name__ == "__main__":
    unittest.main()
