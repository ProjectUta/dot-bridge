"""Sign a small in-memory portable release. No network or real signing keys."""
import hashlib
import io
import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from tests.test_updates import sign_fixture

from swall import maintenance, updates, replace_portable
from swall.state import Store


class SignedUpdateTests(unittest.TestCase):
    def test_only_confirmed_signed_package_reaches_worker(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                self.scenario(changed)

    def scenario(self, changed):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            store = Store(root / "data")
            (root / "runtime").mkdir()
            versions = dict(python="3.13", mingit="2.0", gh="1.0" if changed else "2.0")
            local = root / "runtime/portable.json"
            local.write_bytes(json.dumps(versions).encode())
            old_tool = root / ("runtime/gh-" + versions["gh"]) / "bin/gh.exe"
            old_tool.parent.mkdir(parents=True)
            old_tool.write_bytes(b"old")
            versions["gh"] = "2.0"
            component = io.BytesIO()
            with zipfile.ZipFile(component, "w") as z:
                z.writestr("bin/gh.exe", b"new")
            package = component.getvalue()
            runtime = {k: dict(version=v, release="1.0.1", size=len(package),
                               name=f"runtime-{replace_portable.COMPONENTS[k]}-{v}.zip",
                               sha256=hashlib.sha256(package).hexdigest()) for k, v in versions.items()}
            (root / "swall").mkdir()
            (root / "swall/VERSION").write_bytes(b"1.0.0")
            (root / "swall/obsolete").touch()
            old = ["main.py", "Dot Bridge.exe", "Uninstall.exe"]
            for name in old:
                (root / name).write_bytes(b"previous")
            (root / updates.RECEIPT).write_bytes(json.dumps(
                dict.fromkeys(old + ["swall/VERSION", "swall/obsolete"], "")).encode())
            (root / "config.json").write_bytes(b"untouched")
            files = {"main.py": b"new", "swall/VERSION": b"1.1.0",
                     "Dot Bridge.exe": b"x", "Uninstall.exe": b"x"}
            hashes = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
            files[updates.RECEIPT] = json.dumps(hashes).encode()
            hashes[updates.RECEIPT] = hashlib.sha256(files[updates.RECEIPT]).hexdigest()
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as bundle:
                for name, data in files.items():
                    bundle.writestr(name, data)
            # The code package of the portable app; dot-bridge-1.1.0.zip is the macOS package (never downloaded here).
            asset = "dot-bridge-windows-1.1.0.zip"
            payload = buffer.getvalue()
            meta = dict(size=len(payload), sha256=hashlib.sha256(payload).hexdigest())
            raw = json.dumps(dict(version="1.1.0", published="2026-01-01T00:00:00Z", min_upgrade_from=None,
                                  notes=dict(en="Hi", zh="Hi", ja="Hi"), files=hashes, runtime=runtime,
                                  assets={asset:meta, "dot-bridge-1.1.0.zip":meta, "INSTALL-WITH-AI.md":meta})).encode()
            key, signature = sign_fixture(raw)
            keys = [key]
            url = "https://github.com/" + updates.DEFAULT_SOURCE + "/releases/download/v1.1.0/"
            objects = {"release.json":raw, "release.json.sig":signature, asset:payload}
            latest = json.dumps(dict(draft=False, prerelease=False, assets=[
                dict(name=k, browser_download_url=url+k) for k in objects])).encode()
            component_name = runtime["gh"]["name"]
            objects[component_name] = package
            calls = []
            def fetch(address):
                key = address.split("/")[-1]
                if key == component_name:
                    self.assertIn("/v1.0.1/", address)
                calls.append(key)
                return io.BytesIO(latest if key == "latest" else objects[key])
            with (patch.object(updates.sys, "platform", "win32"), patch.object(updates, "_trusted_keys", return_value=keys),
                  patch.object(maintenance, "worker") as worker):
                updates.check(store, {}, manual=True, fetch=fetch)
                self.assertEqual(updates.status(store, {}, "en")["available"], "1.1.0")
                plan = updates._plan(store, {}, "en")[0]
                self.assertEqual(component_name in plan["files"]["modified"], changed)
                digest = plan["preview_hash"]
                self.assertFalse(updates.install(store, {}, "en", digest, False, fetch=fetch)["ok"])
                self.assertNotIn(asset, calls)
                objects[asset] = b"x" * len(payload)
                self.assertFalse(updates.install(store, {}, "en", digest, True, fetch=fetch)["ok"])
                worker.assert_not_called()
                objects[asset] = payload
                if changed:
                    objects[component_name] = b"x" * len(package)
                    self.assertFalse(updates.install(store, {}, "en", digest, True, fetch=fetch)["ok"])
                    worker.assert_not_called()
                    objects[component_name] = package
                (store.data / "tray.json").write_bytes(b'{"session":"example"}')
                calls.clear()
                result = updates.install(store, {}, "en", digest, True, fetch=fetch)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["code"], "launched")
                self.assertEqual(json.loads((store.data / "tray-quit.json").read_bytes()),
                                 dict(session="example", reason="update"))
                self.assertEqual(calls, [asset, component_name] if changed else [asset])
                stage = Path(worker.call_args.kwargs["stage"])
                self.assertTrue(stage.is_relative_to(store.data / "update/stage"))
                self.assertEqual((stage / "runtime").exists(), changed)

                def snapshot():
                    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
                            if p.is_file() and not p.is_relative_to(store.data)}

                before = snapshot()
                def failed_restart(root):
                    raise OSError("tray did not start")

                # Fail after launchers, main.py and runtime have already been replaced.
                rename = Path.rename

                def locked(path, target):
                    if path == stage / "swall/VERSION":
                        raise PermissionError("locked")
                    return rename(path, target)

                with patch.object(Path, "rename", locked), self.assertRaises(PermissionError):
                    replace_portable.swap(root, stage, self.fail)
                self.assertEqual(snapshot(), before)
                with self.assertRaises(OSError):
                    replace_portable.swap(root, stage, failed_restart)
                self.assertEqual(snapshot(), before)
                restore = Mock()
                register = Mock(return_value=restore)
                with (patch.object(replace_portable.runpy, "run_path", return_value={"update_version": register}),
                      patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True),
                      patch.object(subprocess, "run", side_effect=[None, OSError("no icon")]) as launch,
                      self.assertRaises(OSError)):
                    replace_portable.swap(root, stage, replace_portable.restart)
                self.assertEqual(launch.call_args.args[0][0], root / "Dot Bridge.exe")
                restore.assert_called_once_with()
                self.assertEqual(snapshot(), before)
                replace_portable.swap(root, stage, lambda root: None)
                self.assertEqual((root / "config.json").read_bytes(), b"untouched")
                self.assertFalse((root / "swall/obsolete").exists())
                self.assertEqual(json.loads(local.read_bytes()), versions)
                self.assertEqual((root / "runtime/gh-2.0/bin/gh.exe").read_bytes(), b"new" if changed else b"old")
                self.assertEqual((root / "swall/VERSION").read_bytes(), b"1.1.0")
                objects["release.json"] = raw + b" "
                updates.check(store, {}, manual=True, fetch=fetch)
                self.assertEqual(updates.status(store, {}, "en")["error"], "unverified")
                self.assertEqual(calls.count(asset), 1)
