"""Offline signed-update integration and RFC 8032 section 7.1 known answers."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from swall import health, updates, verdict, webui
from swall.state import Store, write_json
from swall.tray import core
from tests.i18n_node import prelude as i18n_prelude


class Ed25519Tests(unittest.TestCase):
    def test_rfc8032(self):
        for key, message, signature in [
            ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", b"",
             "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
             "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
            ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", b"\x72",
             "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
             "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
            ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", b"\xaf\x82",
             "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
             "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
            ("ec172b93ad5e563bf4932c70e1245034c35467ef2efd4d64ebf819683467e2bf", hashlib.sha512(b"abc").digest(),
             "dc2a4459e7369633a52b1bf277839a00201009a3efbf3ecb69bea2186c26b589"
             "09351fc9ac90b3ecfdfbc7c66431e0303dca179c138ac17ad9bef1177331a704"),
        ]:
            public, sig = bytes.fromhex(key), bytes.fromhex(signature)
            with self.subTest(key=key):
                self.assertTrue(updates.ed25519_verify(public, message, sig))
                self.assertFalse(updates.ed25519_verify(public, message + b"!", sig))
                large = int.from_bytes(sig[32:], "little") + updates.L
                self.assertFalse(updates.ed25519_verify(public, message, sig[:32] + large.to_bytes(32, "little")))
                self.assertFalse(updates.ed25519_verify(public, message, sig[:-1]))
        identity = bytes([1]) + bytes(31)
        self.assertFalse(updates.ed25519_verify(identity, b"", identity + bytes(32)))
        for y in (updates.P, 1 + 2**255):
            with self.assertRaises(ValueError):
                updates._decode(y.to_bytes(32, "little"))


def encoded(value):
    return json.dumps(value).encode()


def sign_fixture(raw):
    # Throwaway scalars for synthetic releases. No key material in fixtures.
    def point(n):
        x, y, z, _ = updates._multiply(n, updates.BASE)
        inv = pow(z, -1, updates.P)
        return (y * inv % updates.P | (x * inv % updates.P & 1) << 255).to_bytes(32, "little")

    a, r = secrets.randbelow(updates.L), secrets.randbelow(updates.L)
    public, nonce = point(a), point(r)
    kid = hashlib.sha256(public).hexdigest()[:16]
    k = int.from_bytes(hashlib.sha512(nonce + public + raw).digest(), "little")
    sig = nonce + ((r + k*a) % updates.L).to_bytes(32, "little")
    return (dict(key_id=kid, public_key=base64.b64encode(public).decode()),
            encoded(dict(key_id=kid, signature=base64.b64encode(sig).decode())))


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = Store(self.root / "data")
        self.store.data.mkdir()
        (self.root / "swall").mkdir()
        (self.root / "swall/VERSION").write_bytes(b"0.9.9\n")
        write_json(self.root / updates.RECEIPT, {"same": "1"*64, "old": "2"*64, "edited": "3"*64})
        write_json(self.store.data / "settings.json", {"language": "en"})
        self.config = dict(repos=[], ai_backend="none", update_source="example/demo")
        write_json(self.root / "config.json", self.config)
        self.api = webui.Api(self.config, self.store)
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("install_mac.sh", b"fixture")
        self.exe, self.zip = "DotBridge-Setup-0.10.0.exe", "dot-bridge-0.10.0.zip"
        self.data = {self.exe: b"test", self.zip: archive.getvalue(), "INSTALL-WITH-AI.md": b"guide"}
        self.manifest = dict(version="0.10.0", published="2026-01-01T00:00:00Z", min_upgrade_from=None,
                             notes=dict(zh="说明", ja="説明", en="Release <text>"),
                             files={"same": "1"*64, "new": "4"*64, "edited": "5"*64, updates.RECEIPT: "6"*64},
                             assets={n: dict(sha256=hashlib.sha256(v).hexdigest(), size=len(v))
                                     for n, v in self.data.items()})
        self.prefix = "https://github.com/example/demo/releases/download/v0.10.0/"
        self.latest = dict(draft=False, prerelease=False, assets=[
            dict(name=n, browser_download_url=self.prefix + n)
            for n in [*self.data, "release.json", "release.json.sig"]])
        self.keys = []
        self.publish()
        for target, options in [("_trusted_keys", {"return_value": self.keys}),
                                ("_fetch", {"side_effect": self.fetch}), ("_launch", {})]:
            mock = patch.object(updates, target, **options)
            setattr(self, target, mock.start())
            self.addCleanup(mock.stop)

    def publish(self):
        raw = encoded(self.manifest)
        public, sig = sign_fixture(raw)
        self.keys[:] = [public]
        self.data.update({"release.json": raw, "release.json.sig": sig})

    def fetch(self, url):
        if url == "https://api.github.com/repos/example/demo/releases/latest":
            return io.BytesIO(encoded(self.latest))
        self.assertTrue(url.startswith(self.prefix))
        return io.BytesIO(self.data[url[len(self.prefix):]])

    def test_signatures_and_rotation(self):
        raw, sig = self.data["release.json"], self.data["release.json.sig"]
        other, _ = sign_fixture(raw)
        self.assertEqual(updates.verify_manifest(raw, sig, [other, *self.keys]), self.manifest)
        for keys in ([], [other], [dict(self.keys[0], revoked=True)], [dict(other, key_id=self.keys[0]["key_id"])]):
            with self.assertRaises(updates.Unverified):
                updates.verify_manifest(raw, sig, keys)
        bad = encoded(dict(json.loads(sig), signature=base64.b64encode(bytes(64)).decode()))
        with self.assertRaises(updates.Unverified):
            updates.verify_manifest(raw, bad)
        for pos in range(len(raw)):
            with self.assertRaises(updates.Unverified):
                updates.verify_manifest(raw[:pos] + bytes([raw[pos] ^ 1]) + raw[pos+1:], sig)

    def test_untrusted_or_unsigned_health(self):
        self.keys.clear()
        result = self.api.client_update_check_now()
        self.assertIsNone(result["available"])
        self.assertEqual(result["error"], "unverified")
        report = verdict.one_shot(self.store.data, health.now())
        self.assertIn("UPDATE_UNVERIFIED", [f.code for f in report.hints])
        self.assertFalse(self.api.client_update_preview()["ok"])
        self.assertFalse(self.api.client_notices()["notices"])
        self.publish()
        self.latest["assets"].pop()
        self.assertEqual(self.api.client_update_check_now()["error"], "unverified")

    def test_daily_retry_and_catchup(self):
        self._fetch.side_effect = OSError("offline")
        now = 1700000000
        updates.check(self.store, self.config, now=now)
        self.assertEqual(self.api.client_update_status()["error"], "network")
        self.assertFalse(self.api.client_notices()["notices"])
        updates.check(self.store, self.config, now=now + 60)
        self.assertEqual(self._fetch.call_count, 1)
        self._fetch.side_effect = self.fetch
        updates.check(self.store, self.config, now=now + 86400)
        self.assertEqual(self._fetch.call_count, 4)
        updates.check(self.store, self.config, now=now + 4*86400)
        self.assertEqual(self._fetch.call_count, 7)
        self.assertEqual(self.api.client_update_status()["available"], "0.10.0")
        self.assertEqual([n["kind"] for n in self.store.read()["notices"]], ["update"])

    def test_ignore_old_bad_and_prerelease(self):
        for version in ("0.9.8", "0.9.9", "0.9.9+build", "0.11.0-rc.1", "0.11", "01.2.3"):
            self.manifest["version"] = version
            self.publish()
            self.assertIsNone(self.api.client_update_check_now()["available"])
        self._fetch.reset_mock()
        for flag in ("draft", "prerelease"):
            self.latest[flag] = True
            self.assertIsNone(self.api.client_update_check_now()["available"])
            self.latest[flag] = False
        self.assertEqual(self._fetch.call_count, 2)
        self.assertFalse(self.api.client_notices()["notices"])

    def test_source_and_urls(self):
        self.assertEqual(updates.source({}), "ProjectUta/dot-bridge")
        for bad in ("a/b/c", "https://github.com/a/b", "a/..", "a/b?c", "a/b#c", "a/ b", 0):
            with self.assertRaises(ValueError):
                updates.source(dict(update_source=bad))
        for url in ("http://github.com/", "https://example.invalid/", "https://github.com/another/repo/"):
            self.latest["assets"][-2]["browser_download_url"] = url + "release.json"
            self.assertEqual(self.api.client_update_check_now()["error"], "invalid")
        self.assertEqual(self._fetch.call_count, 3)

    def test_preview_and_user_consent(self):
        status = self.api.client_update_check_now()
        self.assertEqual(status["notes"], "Release <text>")
        self.assertEqual(self.api.client_notices()["notices"][0]["kind"], "update")
        self.assertEqual(self._fetch.call_count, 3)
        # The files of the Windows package: a Mac lists only what its installer installs (its own test, below).
        with patch.object(updates.analyze, "run_analysis", return_value=({"opinion": "example"}, None)) as ai, \
                patch.object(sys, "platform", "win32"):
            preview = self.api.client_update_preview()
            self.assertIn(b"Release <text>", ai.call_args.args[4])
        self.assertEqual(preview["model_opinion"], "example")
        self.assertEqual(preview["opinion_label"], "Model opinion")
        self.assertEqual(preview["files"], {"added": ["new"], "modified": ["edited", updates.RECEIPT],
                                            "removed": ["old"]})
        token = preview["preview_hash"]
        for args in ((token,), (token, False), (token, 1), ("stale", True)):
            self.assertFalse(self.api.client_update_install(*args)["ok"])
        self.keys.clear()
        self.assertFalse(self.api.client_update_install(token, True)["ok"])
        self.assertEqual(self.api.client_update_status()["error"], "unverified")
        self.assertEqual(self._fetch.call_count, 3)
        self._launch.assert_not_called()

    def test_each_system_updates_from_its_own_package(self):
        # r-install M3: dot-bridge-X.zip stays the macOS package (install_mac.sh in it), the name Macs on every
        # version download; the portable Windows app takes its code package dot-bridge-windows-X.zip.
        m = dict(version="0.10.0")
        (self.root / "runtime").mkdir()
        (self.root / "runtime/portable.json").write_text("{}")
        with patch.object(sys, "platform", "win32"):
            self.assertEqual(updates._asset_name(m, self.root), "dot-bridge-windows-0.10.0.zip")
        (self.root / "runtime/portable.json").unlink()
        for platform, name in (("darwin", self.zip), ("win32", self.exe)):
            with patch.object(sys, "platform", platform):
                self.assertEqual(updates._asset_name(m, self.root), name)
        # A Mac's preview lists what changes in the macOS package; Windows, in the code package.
        self.manifest["mac_files"] = {"install_mac.sh": "7"*64}
        self.publish()
        self.api.client_update_check_now()
        for platform, files in (("darwin", {"added": ["install_mac.sh"], "modified": [],
                                            "removed": sorted(["edited", "old", "same", updates.RECEIPT])}),
                                ("win32", {"added": ["new"], "modified": ["edited", updates.RECEIPT],
                                           "removed": ["old"]})):
            with patch.object(sys, "platform", platform):
                self.assertEqual(updates._plan(self.store, self.config, "en")[0]["files"], files)
        self.manifest["mac_files"] = {"../a": "0"*64}
        self.publish()
        self.assertEqual(self.api.client_update_check_now()["error"], "invalid")

    def test_a_mac_preview_lists_only_what_its_installer_installs(self):
        # The macOS package also has what install_mac.sh leaves out: listed, each update would show these as new.
        left_out = {".gitattributes", ".gitignore", "INSTALL-WITH-AI.md", "README.en.md", "README.ja.md", "SPEC.md",
                    "docs/multigroup.md"}
        (self.root / updates.RECEIPT).unlink()   # a Mac's installation has none: its files are hashed
        (self.root / "README.md").write_bytes(b"same")
        (self.root / "main.py").write_bytes(b"before")
        installed = {"README.md": hashlib.sha256(b"same").hexdigest(), "main.py": "5"*64, "swall/VERSION": "6"*64,
                     "swall/new.py": "4"*64}
        self.manifest["mac_files"] = {**installed, **dict.fromkeys(left_out, "7"*64)}
        self.publish()
        self.api.client_update_check_now()
        with patch.object(sys, "platform", "darwin"):
            files = updates._plan(self.store, self.config, "en")[0]["files"]
        self.assertEqual(files, {"added": ["swall/new.py"], "modified": ["main.py", "swall/VERSION"], "removed": []})
        # What the preview would show if it took the package as it is.
        whole = updates.changed_files(updates._installed(self.root), self.manifest["mac_files"])
        self.assertEqual(set(whole["added"]), left_out | {"swall/new.py"})

    def test_download_rejection(self):
        with patch.object(sys, "platform", "win32"):
            self.manifest["min_upgrade_from"] = "0.9.10"
            self.publish()
            self.assertFalse(self.api.client_update_check_now()["can_install"])
            self.manifest["min_upgrade_from"] = None
            self.publish()
            self.assertTrue(self.api.client_update_check_now()["can_install"])
            token = self.api.client_update_preview()["preview_hash"]
            for data, reason in ((b"X", "size"), (b"testX", "size"), (b"nope", "SHA-256")):
                self.data[self.exe] = data
                result = self.api.client_update_install(token, True)
                self.assertFalse(result["ok"])
                self.assertIn(reason, result["error"])
                self.assertFalse(list((self.store.data / "update").iterdir()))
        self._launch.assert_not_called()

    def test_launch_and_tray_exit(self):
        for platform in ("win32", "darwin"):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                self.assertTrue(self.api.client_update_check_now()["can_install"])
                tray = core.Tray(self.store.data, None)
                token = self.api.client_update_preview()["preview_hash"]
                result = self.api.client_update_install(token, True)
                self.assertEqual(result.get("result"), "launched", result)
                root, cmd, folder = self._launch.call_args.args
                self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
                self.assertEqual(root, self.root)
                if platform == "win32":
                    self.assertEqual(folder.parent, self.store.data / "update")
                    self.assertEqual(cmd, [str(folder / self.exe), f"/UPDATEFROM={root}", "/LANG=en",
                                           "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
                else:
                    self.assertFalse(folder.is_relative_to(root))
                    self.assertEqual(cmd, ["/bin/bash", str(folder / "install_mac.sh"), "--install-dir", str(root),
                                           "--language", "en"])
                    self.assertEqual((folder / "install_mac.sh").read_bytes(), b"fixture")
                tray.refresh()
                self.assertTrue(tray.exit_for_update)
                self.assertFalse(core.Tray(self.store.data, None).exit_for_update)

    def test_tray_manual(self):
        tray = core.Tray(self.store.data, None)
        self.assertIn(("update", "Check for updates"), tray.menu())
        with patch.object(core, "Thread") as thread, patch.object(core.desktop, "open_review"):
            tray.act("update")
            thread.return_value.start.assert_called_once()
            options = thread.call_args.kwargs
            options["target"](*options["args"])
            options["target"](*options["args"])
        self.assertEqual(self._fetch.call_count, 6)
        self.assertEqual(len(self.api.client_notices()["notices"]), 1)

    def test_scan_checks_without_groups(self):
        from swall.scan import scan
        config = dict(self.config, max_analyses_per_scan=0)
        self.assertEqual(scan(config, self.store), [])
        self.assertEqual(scan(config, self.store), [])
        self.assertEqual(self._fetch.call_count, 3)
        self.assertEqual(self.api.client_update_status()["available"], "0.10.0")

    def test_malformed_signed_inputs(self):
        for field, invalid in (("assets", {}), ("notes", {"en": "missing"}), ("files", {"../a": "0"*64}),
                               ("published", "yesterday"), ("min_upgrade_from", "broken")):
            with self.subTest(field=field), patch.dict(self.manifest, {field: invalid}):
                self.publish()
                status = self.api.client_update_check_now()
                self.assertIsNone(status["available"])
                self.assertEqual(status["error"], "invalid")

    def test_redirects(self):
        request = updates.Request(self.prefix + "release.json")
        handler = updates._GitHubRedirect()
        for target in ("http://objects.githubusercontent.com/test", "https://example.invalid/test"):
            with self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "", {}, target)
        url = "https://release-assets.githubusercontent.com/example"
        self.assertEqual(handler.redirect_request(request, None, 302, "", {}, url).full_url, url)

    def test_launch_failure_cleans_download(self):
        with patch.object(sys, "platform", "win32"):
            self.api.client_update_check_now()
            token = self.api.client_update_preview()["preview_hash"]
            self._launch.side_effect = OSError
            result = self.api.client_update_install(token, True)
            self.assertFalse(result["ok"])
            self.assertFalse(list((self.store.data / "update").iterdir()))


@unittest.skipUnless(shutil.which("node"), "Node required for drawer")
class UpdateDrawerTests(unittest.TestCase):
    def run_drawer(self, script):
        dom = r"""
const assert = require("node:assert/strict");
const tick = () => new Promise(resolve => setImmediate(resolve));
const elements = new Map();
function element() {
  return {
    children: [], style: {setProperty(key, value) { this[key] = value; }}, classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
    addEventListener(name, fn) { this["on" + name] = fn; },
    setAttribute() {}, getAttribute() {}, querySelector() {}, querySelectorAll() { return []; },
    get childNodes() { return this.children; }, get firstChild() { return this.children[0]; },
    appendChild(child) { this.children.push(child); },
    insertBefore(child, at) { this.children.splice(at ? this.children.indexOf(at) : this.children.length, 0, child); },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); }
  };
}
function get(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
global.document = {getElementById: get, createElement: element, documentElement: element(),
                   querySelectorAll() { return []; }, addEventListener() {}};
global.requestAnimationFrame = () => {};
global.window = {addEventListener() {}, DotBridgeData: {
  language: "en", createRefresher: fn => fn, startCard() {}, applyInitialChrome() {}, getQueryParam() {},
  bindWindowDrag() {}, onReady() {}, onConnectFailed() {}, placeToast() {}, startLanguage: () => "en",
  getState: async () => null
}};
"""
        subprocess.run(["node", "-e", i18n_prelude() + dom + script], cwd=Path(updates.__file__).parent / "web/v2",
                       timeout=10, check=True)

    def test_release_notes_while_preview_pending_or_failed(self):
        self.run_drawer(r"""
const notes = "- First <item>\n- Second";
let finish;
Object.assign(window.DotBridgeData, {
  updateStatus: async () => ({ok: true, available: "0.10.3", notes, can_install: true}),
  updatePreview: () => new Promise(resolve => { finish = resolve; })
});
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
const body = get("app-update-modal-body");
const rendered = () => body.children.flatMap(card => card.children)
  .filter(el => el.className === "upgrade-notes-text").map(el => el.textContent);
const confirm = get("app-update-confirm-open-btn");
(async () => {
  get("setting-view-update-btn").onclick();
  await tick();
  assert.deepEqual(rendered(), [notes]);
  assert.equal(confirm.disabled, true);
  finish({ok: false, error: "Preview failed"});
  await tick();
  assert.deepEqual(rendered(), [notes]);
  assert.equal(confirm.disabled, true);
  get("app-update-retry-btn").onclick();
  finish({ok: true, version: "0.10.4", notes: ""});
  await tick();
  assert.deepEqual(rendered(), []);
  get("app-update-retry-btn").onclick();
  finish({ok: true, version: "0.10.4", notes: "New notes", can_install: true, preview_hash: "example"});
  await tick();
  assert.deepEqual(rendered(), ["New notes"]);
  assert.equal(confirm.disabled, false);
})().catch(error => { console.error(error); process.exitCode = 1; });
""")

    def test_newer_protocol_prompts_for_app_update_without_offering_downgrade(self):
        self.run_drawer(r"""
const api = window.DotBridgeData;
let statuses;
Object.assign(api, {
  language: "zh", chatTarget: async () => null, notices: async () => null, getSettings: async () => ({}),
  drawer: async () => ({groups: Object.keys(statuses).map(group => ({group})), pending: [], starred: []}),
  upgradeBridgeStatus: async group => statuses[group]
});
require("./handoff_dialog.js");   // as drawer.html, before drawer.js
require("./workdir_field.js");
require("./discovered.js");
require("./drawer.js");
const banner = get("upgrade-banner-slot");
const flatten = el => [el, ...el.children.flatMap(flatten)];
const labels = cls => flatten(banner).filter(el => el.className === cls).map(el => el.textContent);
async function render(groups) {
  statuses = groups;
  await window.DotBridgeV2.refresh({kinds: ["scan"]});
  await tick();
}
(async () => {
  const newer = {ok: true, classification: "newer-major", supported: false, available: false, target_version: "1.1"};
  await render({Lake: newer});
  assert.match(labels("upgrade-banner-title")[0], /Lake.*请更新 Dot Bridge/);
  assert.deepEqual(labels("upgrade-banner-btn"), []);
  api.language = "en";
  await render({Lake: newer, Hill: newer, Bay: {ok: true, available: true, can_upgrade: true, target_version: "1.1"}});
  assert.deepEqual(labels("upgrade-banner-title"), ["Bay can upgrade protocol to 1.1"]);
  assert.match(labels("upgrade-banner-reason")[0], /2 groups.*update Dot Bridge/);
  assert.deepEqual(labels("upgrade-banner-btn"), ["View update"]);
  await render({Bay: {ok: true, classification: "customized", available: false}});
  assert.equal(banner.children.length, 0);
})().catch(error => { console.error(error); process.exitCode = 1; });
""")


class SupervisorTests(unittest.TestCase):
    def test_cleanup_after_standin_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "data/update/fake setup"
            folder.mkdir(parents=True)
            write_json(root / "data/tray.json", dict(left="quit"))      # nothing to start again
            command = [sys.executable, "-I", "-c", "from pathlib import Path; Path('ran').touch()"]
            child = updates._launch(root, command, folder)
            self.assertEqual(child.wait(timeout=20), 0)
            self.assertTrue((root / "ran").exists())
            self.assertFalse(folder.exists())

    def test_dot_bridge_runs_again_afterwards_unless_the_user_has_quit_it(self):
        # code: the installer's; the tray and the login setting as they are when it has ended.
        for code, left, tray_enabled, started in (
                (0, "update", False, "open"), (0, "update", None, "open"), (0, "update", True, "open"),
                (0, None, False, "open"), (1, "update", False, "tray"), (1, "update", True, "tray"),
                (0, "quit", False, None), (1, "quit", True, None), (0, "missing", "missing", "open")):
            with self.subTest(code=code, left=left, tray_enabled=tray_enabled), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "data/update/new").mkdir(parents=True)
                if left != "missing":
                    write_json(root / "data/tray.json", {"session": "s", **({"left": left} if left else {})})
                    write_json(root / "data/settings.json", {} if tray_enabled is None else {"tray_enabled": tray_enabled})
                before, calls = os.getcwd(), []
                self.addCleanup(os.chdir, before)

                def popen(command, **options):
                    calls.append(command)
                    return SimpleNamespace(wait=lambda: code)

                try:
                    os.chdir(root)
                    argv = ["-c", "data/update/new", str(root / "data/tray.json"), str(root / "venv/pythonw"),
                            "setup", "/SILENT"]
                    with patch.object(sys, "argv", argv), \
                            patch("subprocess.Popen", popen), patch("builtins.print"):
                        exec(compile(updates._SUPERVISOR, "supervisor", "exec"), {})
                finally:
                    os.chdir(before)
                self.assertEqual(calls[0], ["setup", "/SILENT"])
                self.assertEqual(calls[1:], [[str(root / "venv/pythonw"), "-I", "main.py", started]] if started else [])
                self.assertFalse((root / "data/update/new").exists())

    @unittest.skipUnless(shutil.which("node"), "Node required for mock presets")
    def test_mock_presets(self):
        script = """
const assert = require("node:assert/strict");
(async function() {
  for (const mode of ["available", "error", "none"]) {
    global.window = {location: {protocol: "file:", search: "?preview=1&lang=en&update=" + mode},
                     addEventListener() {}};
    delete require.cache[require.resolve("./mock.js")];
    require("./mock.js");
    const api = window.DotBridgeData;
    const status = await api.updateCheckNow();
    const preview = await api.updatePreview();
    assert.equal(status.can_install, mode === "available");
    assert.equal(preview.ok, mode === "available");
    if (preview.ok) assert.equal(preview.opinion_label, "Model opinion");
    assert.equal(status.error, mode === "error" ? "unverified" : null);
    assert.equal((await api.updateInstall(preview.preview_hash)).ok, false);
    assert.equal((await api.updateInstall(preview.preview_hash, true)).ok, mode === "available");
    assert.equal((await api.notices()).notices.some(n => n.id === "notice-update"), mode === "available");
  }
})().catch(e => { console.error(e); process.exit(1); });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=Path(updates.__file__).parent / "web/v2",
                       timeout=15, check=True)
