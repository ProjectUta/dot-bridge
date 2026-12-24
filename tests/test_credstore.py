import base64
import ctypes as ct
import json
from pathlib import Path
import subprocess
import unittest
import tempfile
from unittest.mock import Mock, patch

from swall import apibackends, credstore, locations


KEY = "canary-'\"\\secret-1234"
PROVIDER = "api-openai"


class CredentialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = patch.object(credstore, "ROOT", Path(temp.name))
        root.start()
        self.addCleanup(root.stop)

    def test_migrate_once_after_verified_write_on_both_platforms(self):
        url = "https://example.invalid"
        blob = credstore._binding(url) + b"." + base64.b64encode(KEY.encode())
        current = credstore._target(PROVIDER)
        legacy = current.replace("Dot Bridge API ", "Sage API ")
        for platform, method in (("win32", "_windows"), ("darwin", "_mac")):
            for failure in ("save", "verify", None):
                with self.subTest(platform=platform, failure=failure):
                    vault = {legacy: blob}
                    calls = []

                    def native(action, target, value):
                        calls.append((action, target))
                        if action == "save":
                            if failure == "save":
                                raise OSError(KEY)
                            if failure != "verify":
                                vault[target] = value
                        elif action == "load":
                            return vault.get(target)
                        else:
                            del vault[target]

                    with patch("sys.platform", platform), patch.object(credstore, method, side_effect=native):
                        if failure:
                            with self.assertWarns(RuntimeWarning):
                                self.assertEqual(credstore._load(PROVIDER, url), KEY)
                            self.assertEqual(vault, {legacy: blob})
                            self.assertNotIn(("delete", legacy), calls)
                        else:
                            self.assertEqual(credstore._load(PROVIDER, url), KEY)
                            self.assertEqual(vault, {current: blob})
                            self.assertEqual(calls, [("load", current), ("load", legacy), ("save", current),
                                                     ("load", current), ("delete", legacy)])
                            vault[legacy] = b"stale"
                            with self.assertRaisesRegex(ValueError, "地址"):
                                credstore._load(PROVIDER, url + "/changed")
                            self.assertEqual(credstore._load(PROVIDER, url), KEY)
                            credstore.delete(PROVIDER)
                            self.assertFalse(vault)

    def test_full_uninstall_deletes_both_names_for_only_the_selected_install(self):
        root = credstore.ROOT.resolve() / "other"
        root.mkdir()
        name = "api-0123abcd"
        (root / "config.json").write_text(json.dumps({"api_backends": {name: {}, "api-bad": {}}}), "utf-8")
        with patch("sys.platform", "win32"), patch.object(credstore, "_windows") as vault:
            credstore.remove_install_credentials(root)
        expected = {credstore._target(provider, brand, root=root)
                    for brand in ("Dot Bridge", "Sage") for provider in (*credstore.PROVIDERS, name)}
        self.assertEqual({call.args for call in vault.call_args_list},
                         {("delete", name, None) for name in expected})
        self.assertNotIn(credstore._target(PROVIDER), expected)

    def test_upgrade_keeps_key_id_binding_and_selection_without_touching_native_store(self):
        url = apibackends.DEFAULTS[PROVIDER]["base_url"]
        blob = credstore._binding(url) + b"." + base64.b64encode(KEY.encode())
        for brand in ("Dot Bridge", "Sage"):
            config = dict(api_backends=apibackends.DEFAULTS.copy(), ai_backend=PROVIDER)
            vault = {credstore._target(PROVIDER, brand): blob}

            def read_only(action, target, value):
                self.assertEqual(action, "load")
                return vault.get(target)

            with patch("sys.platform", "win32"), patch.object(credstore, "_windows", side_effect=read_only) as store:
                path = credstore.ROOT / "config.json"
                path.write_text(json.dumps(config), encoding="utf-8")
                config = locations.read_config(path)
                migrated = json.dumps(config)
                store.reset_mock()
                apibackends.migrate(config)
                store.assert_not_called()
                self.assertEqual(json.dumps(config), migrated)
                self.assertEqual(config["ai_backend"], PROVIDER)
                self.assertEqual(config["api_backends"], {
                    PROVIDER: dict(apibackends.DEFAULTS[PROVIDER], provider="openai", format="openai",
                                   models=[apibackends.DEFAULTS[PROVIDER]["model"]], label=apibackends.LABELS[PROVIDER])})
                self.assertEqual(credstore._load(PROVIDER, url, migrate=False), KEY)
                with self.assertRaisesRegex(ValueError, "地址"):
                    credstore._load(PROVIDER, url + "/moved", migrate=False)

    def test_explicit_repair_or_removal_of_unreadable_portable_key(self):
        name = "api-a1b2c3d4"
        with patch("sys.platform", "win32"), patch.object(credstore, "bundled", return_value=True), \
                patch.object(credstore, "_dpapi", side_effect=lambda data, encrypt: data[::-1]):
            path = credstore._file(credstore.ROOT, name)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"unreadable")
            with self.assertRaisesRegex(OSError, "config"), credstore.deleting(name):
                self.assertFalse(path.exists())
                raise OSError("config")
            self.assertEqual(path.read_bytes(), b"unreadable")
            with credstore.replacing(name, KEY, "https://example.invalid"):
                self.assertEqual(credstore._load(name, "https://example.invalid"), KEY)
            with credstore.deleting(name):
                self.assertFalse(path.exists())

    def test_entry_names_are_restricted(self):
        for name in ("api-00000000", "api-ffffffff", PROVIDER):
            self.assertIn(name, credstore._target(name))
        for name in ("api-../escape", "api-123", "api-AAAAAAAA", "api-12345678\n", "github", None, {}):
            with self.assertRaises(ValueError):
                credstore._target(name)

    def test_keychain_old_account_and_service(self):
        target = credstore._target(PROVIDER).replace("Dot Bridge", "Sage")
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 44)) as run:
            for action in ("load", "delete"):
                credstore._mac(action, target, None)
                self.assertEqual(run.call_args.args[0][-4:], ["-a", "Sage", "-s", target])

    def test_windows_generic_credentials(self):
        native = Mock()
        buffers = []

        def save(ptr, flags):
            row = ptr._obj
            self.assertEqual((row.Type, row.Persist, row.UserName, flags), (1, 2, "Dot Bridge", 0))
            self.assertTrue(row.TargetName.startswith("Dot Bridge API api-openai "))
            buffers.append(row)
            buffers.append(ct.create_string_buffer(ct.string_at(row.CredentialBlob, row.CredentialBlobSize)))
            row.CredentialBlob = ct.addressof(buffers[-1])
            return True

        def load(target, kind, flags, output):
            self.assertEqual((target, kind, flags), (buffers[0].TargetName, 1, 0))
            ct.cast(output, ct.POINTER(ct.POINTER(credstore._Credential)))[0] = ct.pointer(buffers[0])
            return True

        native.CredWriteW.side_effect = save
        native.CredReadW.side_effect = load
        with (patch("sys.platform", "win32"), patch.object(ct, "WinDLL", return_value=native, create=True),
              patch.object(ct, "get_last_error", return_value=1168, create=True) as error):
            self.assertEqual(credstore.save(PROVIDER, KEY), "尾号 1234")
            self.assertEqual(credstore.load(PROVIDER), "尾号 1234")
            self.assertEqual(credstore._load(PROVIDER), KEY)
            self.assertEqual(native.CredFree.call_count, 3)
            credstore.delete(PROVIDER)
            native.CredDeleteW.assert_called_with(buffers[0].TargetName, 1, 0)
            native.CredReadW.side_effect = None
            native.CredReadW.return_value = native.CredDeleteW.return_value = False
            self.assertIsNone(credstore.load(PROVIDER))
            credstore.delete(PROVIDER)
            error.return_value = 5
            with self.assertRaisesRegex(ValueError, "凭据库"):
                credstore.load(PROVIDER)

    def test_keychain_stdin_and_address_binding(self):
        with patch("sys.platform", "darwin"), patch("subprocess.run") as run:
            url = "https://example.invalid"
            def keychain(args, **kwargs):
                blob = credstore._binding(url) + b"." + base64.b64encode(KEY.encode())
                return subprocess.CompletedProcess(args, 0, stdout=blob)
            run.side_effect = keychain
            self.assertEqual(credstore.save(PROVIDER, KEY, url), "尾号 1234")
            args, = run.call_args_list[0].args
            self.assertEqual(args, ["/usr/bin/security", "-i"])
            command = run.call_args_list[0].kwargs["input"]
            self.assertEqual(len(command.splitlines()), 1)
            self.assertIn(b'add-generic-password -U -a "Dot Bridge" -s "Dot Bridge API api-openai ', command)
            blob = command.split(b" -w ")[1]
            self.assertEqual(base64.b64decode(blob.split(b".")[1]), KEY.encode())
            run.side_effect = None
            run.return_value = subprocess.CompletedProcess([], 0, stdout=blob)
            self.assertEqual(credstore.load(PROVIDER, url), "尾号 1234")
            self.assertEqual(run.call_args.args[0][1:3], ["find-generic-password", "-w"])
            with self.assertRaisesRegex(ValueError, "地址"):
                credstore._load(PROVIDER, url + "/v2")
            run.return_value = subprocess.CompletedProcess([], 44)
            self.assertIsNone(credstore.load(PROVIDER))
            credstore.delete(PROVIDER)
            self.assertEqual(run.call_args.args[0][1], "delete-generic-password")
            for call in run.call_args_list:
                self.assertNotIn(KEY, str(call.args))
                self.assertNotIn(base64.b64encode(KEY.encode()).decode(), str(call.args))
                self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
            run.side_effect = subprocess.TimeoutExpired(KEY, 15, output=KEY)
            with self.assertRaisesRegex(ValueError, "凭据库") as caught:
                credstore.save(PROVIDER, KEY)
            self.assertNotIn(KEY, str(caught.exception))
            self.assertIsNone(caught.exception.__context__)

    def test_target_is_per_provider_and_install(self):
        with patch.object(credstore, "ROOT", Path("first")):
            first = credstore._target(PROVIDER)
            self.assertNotEqual(first, credstore._target("api-gemini"))
            self.assertNotIn("first", first)
        with patch.object(credstore, "ROOT", Path("second")):
            self.assertNotEqual(first, credstore._target(PROVIDER))

    def test_invalid_input_and_unsupported_os(self):
        with patch("sys.platform", "linux"):
            for action in (credstore.load, credstore.delete):
                with self.assertRaisesRegex(ValueError, "不支持"):
                    action(PROVIDER)
            with self.assertRaisesRegex(ValueError, "不支持"):
                credstore.save(PROVIDER, KEY)
        with patch("subprocess.run") as run:
            for bad in ("", "abcd", KEY + "\n", KEY + "\x00", "a" * 2600, None, {}):
                with self.assertRaisesRegex(ValueError, "格式"):
                    credstore.save(PROVIDER, bad)
            with self.assertRaisesRegex(ValueError, "服务商"):
                credstore.delete(KEY)
            run.assert_not_called()
