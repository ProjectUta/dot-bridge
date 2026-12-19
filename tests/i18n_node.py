"""Helpers for page tests that hold in every interface language and wherever an attribute is added.

prelude(): the require() lines for i18n.js and its catalogs, in the order a page loads them, for node scripts
that load the page scripts by hand (before mock.js). page_element(): an element's tag and attributes from a
page's markup, in any order, so adding data-i18n or data-i18n-attr does not break a test.
page_dumps(), page_dump() and assert_switch_matches_direct(): a preview page switched to a language without
reloading must read exactly like the same page opened in that language (tests/fake_dom.js, one node process per
page and query).
"""
from html.parser import HTMLParser
import json
import re
import subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[1] / "swall" / "web" / "v2"


def prelude(page="drawer.html"):
    """require() lines for i18n.js and every catalog, in the order the page loads them (run from web/v2)."""
    scripts = re.findall(r'<script src="(i18n[^"]*\.js)"(?: defer)?></script>', (V2 / page).read_text("utf-8"))
    return "".join(f'require("./{src}");\n' for src in scripts)


class _Ids(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.found.setdefault(attrs["id"], (tag, attrs))


def page_element(markup, element_id):
    """(tag, attributes) of the element with this id in the markup of a page or of a part of it."""
    parser = _Ids()
    parser.feed(markup)
    parser.close()
    return parser.found[element_id]


# argv: page, query, then "language:mode" pairs. "direct" opens the preview page in the language; "switch" opens
# it in zh and switches the way a person would: the sidebar's settings select, the chat card through the preview
# sidebar's storage event, setup through DotBridgeI18n.setLang. One node process opens the page once per pair,
# each time with fresh page scripts, and prints a JSON list of what the page showed.
_DUMP = r"""
const {openPage, run, visibleTexts, labelledAttrs} = require("../../../tests/fake_dom.js");
const [file, query, ...pairs] = process.argv.slice(1);
// One clock for every page of the run, so a minute passing between two of them changes no time on screen.
const NOW = Date.now();
const RealDate = Date;
global.Date = class extends RealDate {
  constructor(...args) { super(...(args.length ? args : [NOW])); }
  static now() { return NOW; }
};
run(async () => {
  const out = [];
  for (const pair of pairs) {
    const [lang, mode] = pair.split(":");
    const page = openPage(file, {search: "?preview=1&lang=" + (mode === "switch" ? "zh" : lang) +
                                         (query ? "&" + query : ""), hash: ""});
    await page.ready;
    if (mode === "switch") {
      if (file === "drawer.html") {
        const select = document.getElementById("setting-language");
        select.value = lang;
        page.fire(select, "change");
      } else if (file === "chat.html") {
        window.dispatchEvent({type: "storage", key: "dotbridge_v2_language", newValue: JSON.stringify(lang)});
      } else {
        DotBridgeI18n.setLang(lang);
      }
      await page.settle();
    }
    out.push({lang: document.documentElement.getAttribute("lang"), title: document.title,
              texts: visibleTexts(), attrs: labelledAttrs()});
    await page.settle();  // let this page go quiet before the next one
  }
  console.log(JSON.stringify(out));
});
"""


def page_dumps(page, query, runs):
    """What a preview page shows (texts, labelled attributes, <html lang>, title) for each (lang, mode) in runs,
    "direct" (opened in lang) or "switch" (opened in zh, switched to lang); one node process for all of them."""
    runs = list(runs)
    result = subprocess.run(["node", "-e", _DUMP, page, query] + [f"{lang}:{mode}" for lang, mode in runs], cwd=V2,
                            capture_output=True, encoding="utf-8", errors="replace", timeout=180)
    if result.returncode:
        raise AssertionError(f"{page}?{query} {runs}: {result.stderr}")
    dumps = json.loads(result.stdout.strip().splitlines()[-1])
    return dict(zip(runs, dumps))


def page_dump(page, query, lang, mode):
    """page_dumps() for one language and mode."""
    return page_dumps(page, query, [(lang, mode)])[lang, mode]


def assert_switch_matches_direct(test, cases, langs=("en", "ja")):
    """For each (page, mock.js query) and language: switched without reloading == opened in that language."""
    for page, query in cases:
        dumps = page_dumps(page, query, [(lang, mode) for lang in langs for mode in ("direct", "switch")])
        for lang in langs:
            with test.subTest(page=page, query=query, lang=lang):
                direct = dumps[lang, "direct"]
                test.assertEqual(direct["lang"], lang)
                test.assertEqual(dumps[lang, "switch"], direct)
