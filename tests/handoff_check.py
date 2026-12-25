"""Optional Windows journey through the real handoff dialog with the real backend.

Run python -m unittest tests.handoff_check with Node.js 22 or later and Microsoft Edge installed. The chat card runs in
headless Edge, driven over the DevTools protocol by tests/handoff_check.mjs, with the page's own CSP. Its pywebview API
is this process's real webui.Api: a DevTools binding hands each call to the driver, which posts it to a local HTTP
bridge here. A temporary group with a real Git origin. Nothing is opened: the link opener,
the terminal launcher, the clipboard and the system folder picker are recorders. The step log and screenshots go to
HANDOFF_CHECK_OUT (default build/handoff-check).

The journey: Hand off to AI… on a waiting letter of a group without a working folder; an AI target cannot go until a
folder is linked from the dialog; linked, it opens there; the card shows where the letter went and that it is read
at once, with nothing to undo; its receipt cannot go out (test_offline) and is given up, and it waits again; a default
chosen from the button's menu, then one press hands it off there, without the dialog; from "Somewhere else this
time…", a handoff that only opens the handoff folder (no read); the same letter handed to the Claude Code session
running in the working folder (the dialog's tick writes the folder's hooks for running sessions, with the reminder that
was off; the session recorded there is chosen; the driver then lets that session take a prompt: test_prompt), and the
card says a session picked it up; a letter read before (an older version marked it read when it handed it off) goes
again from its record. Then the ways back: read since a session picked it up and pushed at once (test_push), unread
here, it stays through a full scan (test_scan), and read here again nothing more is pushed; marked as read, its button
goes grey where it is, and given up offline it waits again; ignored, Stop ignoring brings it back; marked as new from
its record, it stays new while the card stays open and after it is closed.
"""
import io
import json
import os
import shutil
import subprocess
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlsplit

from swall import backends, desktop, handoff, i18n, outbox, scan, send, session_inbox, webui
from swall.gitio import Git, GitError
from swall.parser import parse_letter
from swall.state import Store, write_json
from tests.git_fixture import RepositoryFixture

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "swall/web/v2"
OUT = Path(os.environ.get("HANDOFF_CHECK_OUT") or ROOT / "build/handoff-check")
GROUP = "example-org/orchard-notes"
INBOX, ARCHIVE = ".bridge/inbox", ".bridge/archive"
FIRST = "20261210-1000-pears.md"
SECOND = "20261210-1100-apples.md"
THIRD = "20261210-0900-plums.md"   # read before, by an older version, when it was handed off
SESSION = "c0ffee00-0b5e-4d1e-9a11-000000000001"   # a Claude Code session running in the working folder
ROSTER = "## 成员名单\n| 名字 | 平台 |\n| --- | --- |\n| Fern | PC |\n| Wren | PC |\n"


def _edge():
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES")):
        if base and (Path(base) / "Microsoft/Edge/Application/msedge.exe").is_file():
            return Path(base) / "Microsoft/Edge/Application/msedge.exe"
    return None


class _Bridge(BaseHTTPRequestHandler):
    """Serves the v2 pages and answers POST /api/<method> with the real Api (only the methods a page may call)."""
    api = None
    methods = ()
    calls = None
    extra = {}   # the driver's own steps (not page calls): what the background worker and a scan would do
    # Answered here and not run: a scan, an update check or a device search would go out to the network.
    stubs = {"client_scan_now": {"ok": True}, "client_update_check_now": {"ok": True},
             "client_devices_discover": {"ok": True, "devices": []}}

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path.lstrip("/")
        file = (WEB / path).resolve()
        if not file.is_relative_to(WEB.resolve()) or not file.is_file():
            self.send_error(404)
            return
        kind = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                ".png": "image/png", ".ico": "image/x-icon"}.get(file.suffix, "application/octet-stream")
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        name = urlsplit(self.path).path.removeprefix("/api/")
        args = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"[]")
        call = [name, args, None]   # written down before it runs: a call that never returns shows as unfinished
        type(self).calls.append(call)
        if name in self.extra:
            result = self.extra[name](*args)
        elif name not in self.methods:
            result = {"ok": False, "error": "not exposed: " + name}
        elif name in self.stubs:
            result = self.stubs[name]
        else:
            try:
                result = getattr(self.api, name)(*args)
            except Exception as error:   # the page sees what pywebview would give it
                result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
        call[2] = "ok" if not isinstance(result, dict) or result.get("ok", True) else "failed"
        body = json.dumps(result, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@unittest.skipUnless(os.name == "nt", "Windows desktop journey")
@unittest.skipUnless(_edge(), "Microsoft Edge is not installed")
@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class HandoffJourney(RepositoryFixture):
    clone_names = ("writer", "reader")
    author, email = "Fixture", "fixture@example.invalid"

    @staticmethod
    def seed_files(root):
        inbox = root / INBOX
        inbox.mkdir(parents=True)
        (inbox.parent / "contracts.md").write_text(ROSTER, encoding="utf8")
        (inbox.parent / "PROTOCOL.md").write_text("# Protocol\n", encoding="utf8")
        for name, body, tick in ((FIRST, "Pears are ripe.", " "), (SECOND, "Apples next week.", " "),
                                 (THIRD, "Plums are done.", "x")):
            text = f"---\nfrom: Fern\nto: Wren\ntype: 请求\n---\n{body}\n## 已读确认\n- [{tick}] Wren\n"
            (inbox / name).write_bytes(text.encode())

    def setUp(self):
        super().setUp()
        _, self.reader = self.clones
        self.sha = self.reader.pin("main")
        install = self.folder / "install"
        self.store = Store(install / "data")
        self.work = self.folder / "work" / "orchard-notes"
        self.work.mkdir(parents=True)
        Git(self.work.parent).run("init", "-q", self.work.name)
        Git(self.work).run("remote", "add", "origin", "https://github.com/" + GROUP)   # never fetched
        config = json.loads((ROOT / "config.example.json").read_text("utf-8-sig"))
        config.update(ai_backend="none", claude_path="claude", repos=[
            dict(github=GROUP, branch="main", me="Wren", path=str(self.reader.repo), scope="bridge")])
        self.config_path = install / "config.json"
        write_json(self.config_path, config)
        i18n.save(self.store.data, "zh")
        backends.save_selection(config, self.store.data, "none")
        self.api = webui.Api(config, self.store, client=True, config_path=self.config_path)
        self.api._reload_groups()
        with self.store.edit() as state:
            state["repos"][GROUP] = dict(checked_sha=self.sha, approved_sha=self.sha,
                                         scan_inputs={"me": "Wren"})
        for name in (FIRST, SECOND):
            item = send.inbox_read_item(self.api._config, self.api._repos[GROUP], self.sha, name, state=None)
            raw = self.reader.blob(self.sha, f"{INBOX}/{name}").decode()
            self.store.put(dict(item, raw=raw, parsed={"sender": "Fern", "to": ["Wren"], "type": "请求",
                                                       "body": raw}))
        # THIRD as the version before the handoff redo left it: read, its handoff file and where it went kept.
        raw = self.reader.blob(self.sha, f"{INBOX}/{THIRD}").decode()
        letter = parse_letter(THIRD, raw, self.reader.roster(self.sha))
        self.third = self.store.key(GROUP, THIRD, letter.fingerprint)
        note = self.store.handoff_path(dict(repo=GROUP, filename=THIRD, fingerprint=letter.fingerprint))
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("# old handoff of " + THIRD + "\n", encoding="utf-8")
        with self.store.edit() as state:
            state["handled"][self.third] = "marked_read"
            state["handoffs"] = {self.third: [dict(id="0" * 32, at=1000.0, target="codex", mode="new", workspace=None,
                                                   note=handoff.note_name(self.store, note), token=None,
                                                   outcome="legacy", session=None, claimed_at=None,
                                                   migrated_at=time.time())]}
        self.opened, self.launched, self.copied = [], [], []
        for target, value in (
                (patch.object(handoff, "_open_target", side_effect=self.opened.append), None),
                (patch.object(handoff, "_launch_cli", side_effect=lambda argv, cwd, script:
                              self.launched.append([argv, str(cwd)])), None),
                (patch.object(handoff, "_copy_text", side_effect=self.copied.append), None),
                (patch.object(webui, "available_targets", return_value=["codex", "claude-cli"]), None),
                (patch("swall.backends.command_prefix", return_value=["claude"]), None),
                (patch.object(desktop, "launch", return_value=True), None),
                (patch("swall.updates.check"), None),
                (patch.object(webui.Api, "client_choose_workdir", lambda api, start=None: {"path": str(self.work)}),
                 None)):
            target.start()
            self.addCleanup(target.stop)
        _Bridge.api, _Bridge.calls = self.api, []
        _Bridge.methods = set(webui._METHODS)
        _Bridge.extra = {"test_push": self.push, "test_offline": self.offline, "test_scan": self.scan,
                         "test_prompt": self.prompt}
        self.said = []
        # The session's SessionStart hook recorded it there (the folder gets linked from the dialog).
        session_inbox.register(self.store.data, self.work.resolve(), SESSION, source="startup", started=time.time())
        self.remote = Git(self.origin)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Bridge)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        OUT.mkdir(parents=True, exist_ok=True)

    def push(self):
        """What the delivery worker does as soon as something is queued."""
        changed = outbox.drain_group(self.api._config, self.api._repos[GROUP], self.store)
        self.api._refresh(groups=[GROUP], kinds=["history", "pending"])   # as the worker does after a drain
        rows = [[r["status"], r.get("last_error")] for r in self.store.read()["outbox"].values()]
        return {"ok": True, "changed": changed, "tip": self.remote.text("rev-parse", "main"), "outbox": rows}

    def offline(self):
        """The same without a network: what is queued was tried, and stays."""
        with patch.object(Git, "fetch", side_effect=GitError("offline")):
            return self.push()

    def prompt(self):
        """The user says something in the running session: its UserPromptSubmit hook, then what the window's
        watcher does when a session took a handoff (handoff.settle_sessions, a refresh)."""
        out = io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(json.dumps({"session_id": SESSION, "prompt": "继续"}).encode()), encoding="utf-8")
        code = session_inbox.run(["handoff-inbox", "--repo", str(self.work.resolve())], self.store.data, stdin=stdin,
                                 stdout=out)
        self.said.append(out.getvalue())
        settled = handoff.settle_sessions(self.store, self.api._config, config_path=self.config_path)
        self.api._refresh(groups=[GROUP], kinds=["history", "pending"])
        return {"ok": code == 0 and settled, "said": out.getvalue()}

    def scan(self):
        """A full scan (as after an upgrade or a changed configuration)."""
        with self.store.edit() as state:
            record = state["repos"][GROUP]
            record.setdefault("last_sha", self.sha)
            record.setdefault("pending_warnings", [])
            record["scan_incomplete"] = True
        with patch("swall.invites.follow_up"):
            failures = scan.scan(dict(self.api._config, max_analyses_per_scan=0, max_change_analyses_per_scan=0),
                                 Store(self.store.data), launch=lambda focus=None: 0, gh_runner=lambda *a, **k: "[]",
                                 config_path=self.config_path)
        self.api._refresh()   # a scan's changes reach the windows (webui._watch_ui) as a full refresh
        return {"ok": not failures, "failures": failures}

    def test_hand_off_link_a_folder_hand_off_again_and_only_open_the_file(self):
        profile = OUT / "edge-profile"
        shutil.rmtree(profile, ignore_errors=True)
        url = f"http://127.0.0.1:{self.server.server_address[1]}"
        (OUT / "steps.log").unlink(missing_ok=True)
        try:
            result = subprocess.run(["node", str(ROOT / "tests/handoff_check.mjs"), url, str(_edge()), str(profile),
                                     str(OUT), GROUP, FIRST, SECOND, THIRD], capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=300)
        except subprocess.TimeoutExpired as error:
            # Killed (Edge is left to the job that runs the tests). What it said so far comes with the error.
            said = [part.decode("utf-8", "replace") if isinstance(part, bytes) else part or ""
                    for part in (error.stdout, error.stderr)]
            result = subprocess.CompletedProcess(error.cmd, 1, said[0], said[1] + "\ntimed out")
        (OUT / "node-stdout.txt").write_text(result.stdout, encoding="utf-8")
        (OUT / "node-stderr.txt").write_text(result.stderr, encoding="utf-8")
        (OUT / "api-calls.json").write_text(json.dumps(_Bridge.calls, ensure_ascii=False, indent=1, default=str),
                                            encoding="utf-8")
        shutil.rmtree(profile, ignore_errors=True)
        self.assertEqual(result.returncode, 0, result.stderr[-4000:] + result.stdout[-2000:])
        steps = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        self.assertTrue(steps and steps[-1].get("step") == "done", steps[-3:])
        work = str(self.work.resolve())
        state = self.store.read()
        # Linked from the dialog, then the AI opened there and nowhere else; the CLI started there.
        self.assertEqual(Path(self.api._repos[GROUP]["workdir"]).resolve(), self.work.resolve())
        links = [url for url in self.opened if url.startswith("codex://")]
        self.assertEqual(len(links), 1, self.opened)
        self.assertEqual(parse_qs(urlsplit(links[0]).query)["path"], [work])
        self.assertEqual([cwd for _, cwd in self.launched], [work])
        # The handoff file opened from the card's record, and the group's own folder for "only open the file":
        # the only things of Dot Bridge's data that were opened.
        own = self.store.handoff_dir(GROUP).resolve()
        files = [Path(p) for p in self.opened if not p.startswith("codex://")]
        self.assertEqual([(p.parent == own, p.suffix) for p in files], [(True, ".md"), (False, "")])
        self.assertEqual(files[1], own)
        for _, cwd in self.launched:
            self.assertFalse(Path(cwd).is_relative_to(self.store.data.resolve()))
        # Every attempt recorded. FIRST was read (twice handed to an AI, once by its button) and given up each time,
        # then ignored and back: it waits. SECOND was pushed once, unread here, then read here again.
        second = self.store.key(GROUP, SECOND, parse_letter(SECOND, self.reader.blob(self.sha, f"{INBOX}/{SECOND}")
                                                            .decode(), self.reader.roster(self.sha)).fingerprint)
        self.assertEqual((state["outbox"], state["handled"]), ({}, {self.third: "marked_read", second: "marked_read"}))
        self.assertEqual(state.get("local_unread"), {})
        # Marked as new last, and not seen again by the refreshes that followed while it was open.
        self.assertEqual([key for key in state["seen"] if json.loads(key)[1] == FIRST], [])
        names = [call[0] for call in _Bridge.calls]
        self.assertLess(max(i for i, n in enumerate(names) if n == "client_mark_seen"),
                        max(i for i, n in enumerate(names) if n == "client_mark_unseen"))
        self.assertEqual([i["filename"] for i in self.store.pending()], [FIRST])
        receipts = self.remote.text("log", "--format=%s", self.sha + "..main").splitlines()
        self.assertEqual(receipts, ["标记已读"])   # one push, for SECOND, and none after it was read here again
        self.assertIn(b"- [x] Wren", self.remote.blob("main", f"{ARCHIVE}/{SECOND}"))
        self.assertIn(b"- [ ] Wren", self.remote.blob("main", f"{INBOX}/{FIRST}"))
        by_name = {json.loads(key)[1]: [r["outcome"] for r in rows] for key, rows in state["handoffs"].items()}
        self.assertEqual(by_name, {FIRST: ["prefilled", "started"], SECOND: ["folder", "claimed"],
                                   THIRD: ["legacy", "clipboard"]})
        # The running session: the user's tick wrote the folder's hooks (the analysis backend is none: nothing else
        # would have), the chosen session took it on its prompt, and that is the only line it said.
        record = next(r for key, rows in state["handoffs"].items() if json.loads(key)[1] == SECOND for r in rows
                      if r["outcome"] == "claimed")
        self.assertEqual((record["mode"], record["session"], record["claimed_by"]),
                         ("running", session_inbox.session_key(SESSION), session_inbox.session_key(SESSION)))
        settings = json.loads((self.work / ".claude/settings.local.json").read_text("utf-8"))
        self.assertEqual(sorted(settings["hooks"]), ["FileChanged", "PermissionRequest", "SessionEnd", "SessionStart",
                                                       "UserPromptSubmit"])
        note = self.store.handoff_dir(GROUP) / record["note"].split("/")[-1]
        self.assertEqual([line.strip() for line in self.said],
                         [handoff.said(self.store.data, note, "zh", kind="running")])
        # The read letter went again with its own handoff file, from the group's folder, as one prompt.
        prompt, = self.copied
        self.assertIn(str(self.store.handoff_path(dict(repo=GROUP, filename=THIRD,
                                                       fingerprint=json.loads(self.third)[2]))), prompt)
        self.assertNotIn("handoff_many", [call[0] for call in _Bridge.calls])
        self.assertIn(quote(work, safe=""), links[0])
