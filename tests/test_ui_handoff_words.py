"""The settings' card for the words that go along with a handoff, on the page: Node runs the real sidebar in
tests/fake_dom.js with the preview's data, as in tests/test_ui_in_place.py."""
import shutil
import unittest

from tests.test_ui_in_place import PageTest

CARD = r"""
const sent = [], field = kind => $("words-" + kind), preview = () => text($("words-preview"));
const press = async (page, el) => { page.fire(el, "click"); await page.settle(); };
const type = async (page, kind, words) => { page.fire(field(kind), "focus"); field(kind).value = words;
  page.fire(field(kind), "input"); await page.settle(); };
const speak = async (page, lang) => { await window.DotBridgeData.setPreferences({language: lang}); sent.pop();
  DotBridgeI18n.setLang(lang); await page.settle(); };
const isOpen = () => $("words-card").classList.contains("is-open");
const start = async more => {
  const page = openPage("drawer.html", {search: "?preview=1&lang=zh&open=settings" + (more || ""), hash: ""});
  await page.ready;
  await page.settle();
  const D = window.DotBridgeData, real = D.setPreferences.bind(D);
  D.setPreferences = values => { sent.push(copy(values)); return real(values); };
  return page;
};
"""


@unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
class WordsCardTests(PageTest):
    def node(self, script):
        super().node(CARD + script)

    def test_what_was_changed_is_saved_and_nothing_else(self):
        self.node(r"""
run(async () => {
  const page = await start();
  assert.equal(text($("words-setting-val")), "默认");
  await press(page, $("open-words-btn"));
  const first = field("new").value;
  assert.deepEqual([isOpen(), $("save-words-btn").disabled, $("words-new-reset").disabled], [true, true, true]);
  assert.ok(first.startsWith("先恢复这个项目的上下文") && preview().includes(first), preview());
  await type(page, "running", " 先看 git status \n再说 ");
  assert.ok(preview().includes("“先看 git status 再说”") && !preview().includes(first), preview());
  await press(page, $("save-words-btn"));
  assert.deepEqual([sent, isOpen(), text($("words-setting-val"))],
    [[{handoff_words: {running: "先看 git status \n再说"}}], false, "自己写的"]);
  await press(page, $("open-words-btn"));
  assert.equal(field("running").value, "先看 git status \n再说");
  await press(page, $("words-running-reset"));
  await type(page, "new", "");      // nothing is added: not the default again
  await press(page, $("save-words-btn"));
  assert.deepEqual([sent[1], text($("words-setting-val"))], [{handoff_words: {new: "", running: ""}}, "不加"]);
  await press(page, $("open-words-btn"));
  assert.equal(field("new").value, "");
  await press(page, $("words-new-reset"));
  assert.equal(field("new").value, first);
});
""")

    def test_refused_it_says_why_and_what_was_written_stays(self):
        self.node(r"""
run(async () => {
  const page = await start("&words=fail");
  await press(page, $("open-words-btn"));
  await type(page, "new", "mine");
  await press(page, $("save-words-btn"));
  assert.deepEqual([isOpen(), field("new").value, $("save-words-btn").disabled], [true, "mine", false]);
  assert.ok(text($("words-error")));
  await press(page, $("close-words-btn"));
  await press(page, $("open-words-btn"));
  assert.deepEqual([field("new").value, text($("words-error"))], ["mine", ""]);
  await press(page, $("cancel-words-btn"));
  await press(page, $("open-words-btn"));
  assert.ok(field("new").value.startsWith("先恢复"));
});
""")

    def test_left_unsaved_in_one_field_the_other_follows_the_display_language(self):
        # It was kept with both fields: opened in another language, the first language's default went as the user's own.
        self.node(r"""
run(async () => {
  const page = await start();
  await press(page, $("open-words-btn"));
  await type(page, "running", "mine");
  await speak(page, "en");          // the card open
  assert.ok(field("new").value.startsWith("First pick up"), field("new").value);
  await press(page, $("close-words-btn"));
  await speak(page, "ja");          // and closed
  await press(page, $("open-words-btn"));
  assert.ok(field("new").value.startsWith("まず"), field("new").value);
  assert.equal(field("running").value, "mine");
  await press(page, $("save-words-btn"));
  assert.deepEqual(sent, [{handoff_words: {running: "mine"}}]);
  await speak(page, "en");
  await press(page, $("open-words-btn"));
  assert.ok(field("new").value.startsWith("First pick up"), field("new").value);
});
""")


if __name__ == "__main__":
    unittest.main()
