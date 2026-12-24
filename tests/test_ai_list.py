"""Adding an AI: every place that lists the supported ones has to have it.

swall/tools.py says which AIs Dot Bridge works with (IDS, and NAMES for their product names). Some tables and texts
have to be written once for each of them; this test finds the ones that lack one and names the file to change. Run it
first when adding an AI (docs/specs/SPEC-ai-backend.md, section 2.8, says what else there is to do):

    python -m unittest tests.test_ai_list
"""
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import install_snapshot
from swall import backends, handoff, hooks, i18n, portable, send, setupapi, tools

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "swall" / "web" / "v2"
READMES = ("README.md", "README.en.md", "README.ja.md")
FAKE = ("nimbus", "Nimbus Code")   # no part of it is in the name of another AI
# The first step for a new AI (section 2.8), and what is made from it.
FIRST = {"swall/tools.py URL_SCHEMES", "swall/tools.py NAMES", "swall/handoff.py CLI_LABELS"}

# The ids written out one after the other ("claude", "codex", ... / claude|codex|... / claude_path, codex_path, ...):
# found by the first two, so that a new list is found as well. Not the link schemes (claude://): URL_SCHEMES has those.
LISTED = re.compile(r"\bclaude(_path)?\b(?!://)\W{1,6}codex\1?\b")
# Files with such a list today. One that has none any more is taken out here.
WITH_LISTS = {"install_mac.sh", "install_snapshot.py", "install_windows.ps1", "main.py", "swall/handoff.py",
              "swall/portable.py", "swall/web/v2/mock.js", *READMES}


def read(name):
    return (ROOT / name).read_text("utf-8")


def between(text, start, end):
    """The part of text from start to the next end; both have to be there."""
    at = text.index(start)
    return text[at:text.index(end, at)]


def id_lists(name):
    """{line number: [(the text of a list, the suffix of its ids), ...]} of the lists of ids in a file. A list may go on
    in the next line; it ends where another one starts (the same sentence in three languages)."""
    text = read(name)
    matches, found = list(LISTED.finditer(text)), {}
    for match, following in zip(matches, [*(m.start() for m in matches[1:]), len(text)]):
        lines = text[match.start():following].split("\n", 2)
        found.setdefault(text.count("\n", 0, match.start()) + 1, []).append(("\n".join(lines[:2]), match[1] or ""))
    return found


def labels():
    """What the texts call each AI: the name in backends.LABELS or, before a new one is there, its product name."""
    return [backends.LABELS.get(backend, tools.NAMES.get(backend, backend)) for backend in tools.IDS]


def left_out(text, names):
    """The names a text leaves out although it has another of them; none for a text that names no AI."""
    return [name for name in names if name not in text] if any(name in text for name in names) else []


def lists_them(line, suffix):
    """Whether a line of a page's messages or of a document (.md) names two of the AIs or more."""
    if suffix == ".md":
        return bool(re.search(r"Claude[^.。]{0,16}Codex", line))
    return sum(name in line for name in labels()) >= 2


def sentences():
    """{place: text} of the messages of the interface that name two of the AIs or more, and of the lines of the READMEs
    and of SPEC.md that name two side by side ("Claude, Codex", "the Claude desktop app, Codex"): they list them."""
    files = [*sorted((V2 / "i18n").glob("*.js")), *sorted((ROOT / "swall" / "catalog").glob("*.py")),
             *(ROOT / name for name in (*READMES, "SPEC.md"))]
    return {f"{path.relative_to(ROOT).as_posix()}:{number}": line for path in files
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1)
            if lists_them(line, path.suffix)}


def has_command(backend):
    try:
        return bool(install_snapshot.install_command(backend))
    except ValueError:
        return False


def places():
    """{place: function(id, product name) → whether it has this AI}"""
    mock, devices = read("swall/web/v2/mock.js"), read("swall/web/v2/devices.js")
    labels = between(mock, "var HANDOFF_LABELS = {", "};")
    folders = between(mock, "var HANDOFF_APP_FOLDER = {", "};")
    rows = between(mock, "      cli: [\n", "\n      ],")
    badges = between(devices, "function formatTargetLabel(", "};")
    opened = read("swall/handoff.py")

    found = {
        "swall/tools.py NAMES": lambda b, n: b in tools.NAMES,
        "swall/tools.py URL_SCHEMES": lambda b, n: b in tools.URL_SCHEMES,
        "swall/tools.py APP_FOLDER": lambda b, n: b in tools.APP_FOLDER,
        "swall/tools.py MAC_APPS": lambda b, n: b in tools.MAC_APPS,
        # Codex comes with npm: where that puts it is asked of npm's own shim (backends._npm_prefix).
        "swall/tools.py CLI_FALLBACKS": lambda b, n: b == "codex" or set(tools.CLI_FALLBACKS.get(b, ())) == {
            "win32", "darwin", "linux"},
        "swall/backends.py LABELS": lambda b, n: b in dict(backends.LABELS),
        "swall/backends.py AUTH_ENV": lambda b, n: b in backends.AUTH_ENV,
        "swall/backends.py _<id>_result (and _invocation, analyze)": lambda b, n: hasattr(backends, f"_{b}_result"),
        "swall/handoff.py TARGETS": lambda b, n: {b, b + "-cli"} <= set(handoff.TARGETS),
        "swall/handoff.py CLI_LABELS": lambda b, n: b in handoff.CLI_LABELS,
        "swall/handoff.py open_handoff (the app's link)": lambda b, n: f'"{tools.URL_SCHEMES.get(b, b)}://' in opened,
        "swall/setupapi.py GUIDES": lambda b, n: b in setupapi.GUIDES,
        "swall/hooks.py targets (its global instruction file)": lambda b, n: any(n in key for key in hooks.targets()),
        "swall/portable.py _FIELDS": lambda b, n: b + "_path" in portable._FIELDS,
        "swall/send.py _AI_INSTR_RE": lambda b, n: bool(send._AI_INSTR_RE.search(f"请{n}执行")),
        "swall/i18n.py _FIELDS (backend)": lambda b, n: backends.LABELS.get(b, n) in i18n._FIELDS["backend"].split("|"),
        "config.example.json": lambda b, n: f'"{b}_path"' in read("config.example.json"),
        "install_snapshot.py CLI_BACKENDS": lambda b, n: b in install_snapshot.CLI_BACKENDS,
        "install_snapshot.py install_command": lambda b, n: has_command(b),
        "swall/web/v2/mock.js HANDOFF_LABELS": lambda b, n: bool(
            re.search(rf"\b{b}: ", labels) and re.search(rf'"{b}-cli":', labels)),
        "swall/web/v2/mock.js HANDOFF_APP_FOLDER": lambda b, n: bool(re.search(rf"\b{b}: ", folders)),
        "swall/web/v2/mock.js createSetupMockState (cli)": lambda b, n: f'id: "{b}"' in rows,
        "swall/web/v2/devices.js formatTargetLabel": lambda b, n: f'"{b}": "card_target_' in badges,
    }
    for name in READMES:
        found[f"{name} (its product name)"] = lambda b, n, text=read(name): n in text
    files = [*ROOT.glob("*.py"), *ROOT.glob("*.sh"), *ROOT.glob("*.ps1"), *(ROOT / "swall").rglob("*.py"), *V2.rglob("*.js")]
    for name in (*READMES, *sorted(path.relative_to(ROOT).as_posix() for path in files)):
        for line, lists in id_lists(name).items():
            found[f"{name}:{line} (a list of the ids)"] = lambda b, n, lists=lists: all(
                re.search(rf"\b{b}{suffix}\b", text) for text, suffix in lists)
    for place, text in sentences().items():
        found[f"{place} (a sentence that names them)"] = lambda b, n, text=text: backends.LABELS.get(b, n) in text
    return found


def lacking(ids, names):
    """["place: id", ...]: what is still to be added, for the AIs ids with their product names."""
    return [f"{place}: {backend}" for place, has in places().items() for backend in ids if not has(backend, names[backend])]


def missing():
    """What is still to be added for the AIs of swall/tools.py IDS."""
    return lacking(tools.IDS, {backend: tools.NAMES.get(backend, backend) for backend in tools.IDS})


class SupportedListTests(unittest.TestCase):
    def test_every_list_has_every_supported_ai(self):
        found = missing()
        self.assertFalse(found, "\nAn AI of swall/tools.py IDS is not in these places. Add it there (docs/specs/"
                                "SPEC-ai-backend.md, section 2.8):\n" + "\n".join(found))
        self.assertEqual(tuple(tools.NAMES), tools.IDS)

    def test_positive_control_an_ai_that_is_nowhere_is_missed_in_every_place(self):
        # So no check above passes whatever is in its file, and each one names its place.
        backend, name = FAKE
        self.assertEqual(lacking([backend], {backend: name}), [f"{place}: {backend}" for place in places()])

    def test_positive_control_an_ai_that_is_only_in_tools_is_missed_in_every_other_place(self):
        # Where section 2.8 starts: it is one of IDS, and no other table knows it.
        backend, name = FAKE
        with patch.dict(tools.URL_SCHEMES, {backend: backend}), patch.dict(tools.NAMES, {backend: name}), \
                patch.object(tools, "IDS", (*tools.IDS, backend)), \
                patch.dict(handoff.CLI_LABELS, {backend: name + " CLI"}):   # made from NAMES when it is imported
            found = [line for line in missing() if line.endswith(f": {backend}")]
            self.assertEqual(found, [f"{place}: {backend}" for place in places() if place not in FIRST])
        self.assertGreater(len(found), 50)

    def test_the_lists_and_the_sentences_are_found_where_they_are(self):
        # Without this, a pattern that finds nothing any more would leave its files out of the check.
        listed = {place.partition(":")[0] for place in places() if place.endswith("(a list of the ids)")}
        self.assertLessEqual(WITH_LISTS, listed)
        named = {place.partition(":")[0] for place in sentences()}
        self.assertLessEqual(set(READMES), named)   # the interface and SPEC.md list them nowhere now
        for name in READMES:   # the sentence about sessions that are running, with a word after "Claude"
            self.assertTrue(any(text.startswith("- **") for place, text in sentences().items()
                                if place.startswith(name + ":")), name)

    def test_no_message_of_the_interface_lists_the_ais(self):
        # The windows name only the AIs that are installed. The one place that says which are supported (the setup
        # wizard, when there is none) has them from tools.NAMES.
        self.assertEqual({place: line for place, line in sentences().items() if place.startswith("swall/")}, {})
        for line, listed in (('"hint": "Open this folder in Claude Code, Codex, or Antigravity",', True),
                             ('"hint": "Open this folder in your AI tool",', False)):   # positive control
            self.assertEqual([lists_them(line, suffix) for suffix in (".js", ".py")], [listed] * 2, line)

    def test_the_guide_for_an_ai_names_every_ai_or_none(self):
        # INSTALL-WITH-AI.md is pasted into whichever AI one has, and names none so far.
        names = labels()
        self.assertEqual(left_out(read("INSTALL-WITH-AI.md"), names), [])
        self.assertEqual(left_out("Paste this into Claude or Codex.", names), names[2:])   # positive control
        self.assertIn("Antigravity", names[2:])

    def test_the_names_come_from_one_table(self):
        for backend, label in (("claude", "Claude Code CLI"), ("codex", "Codex CLI"), ("agy", "Antigravity CLI")):
            self.assertEqual(handoff.CLI_LABELS[backend], label)
        self.assertEqual(handoff.CLI_LABELS, {backend: name + " CLI" for backend, name in tools.NAMES.items()})
        for backend, name in tools.NAMES.items():
            self.assertIn(backends.LABELS.get(backend, name), name)   # the app has the product's name or a part of it


if __name__ == "__main__":
    unittest.main()
