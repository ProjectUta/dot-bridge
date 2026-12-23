"""协议升级在本地裸仓库上的端到端测试。"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

import main
from swall import bridgeupgrade as upgrade, bridgetemplate as template, changes, groupadmin, groups, scan, send
from swall import bridgeadmin, bridgemerge, i18n, notices, parser
from swall.gitio import Git
from swall.state import read_json, write_json
from swall.webui import Api
from tests.i18n_node import prelude as i18n_prelude
from tests.test_groupadmin import GroupAdminFixture, KEY


class CatalogTests(unittest.TestCase):
    def test_published_bytes_match_new_bridges(self):
        files = template.render_template("alice", "Linux")
        target = template.upgrade_template()
        latest = template.PUBLISHED[-1]
        self.assertEqual(int(target["VERSION"]), latest["major"])
        self.assertEqual(groupadmin.SUPPORTED_VERSIONS, groupadmin.readable_versions(latest["major"]))
        self.assertTrue(latest["notes"])
        for name in template.UPGRADE_FILES:
            self.assertEqual(target[name], files[".bridge/" + name])
        for name in template.MINOR_FILES:
            self.assertEqual(latest["sha256"][name], hashlib.sha256(target[name]).hexdigest())

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime")
    def test_preview_scenarios(self):
        script = r"""
const assert = require('node:assert/strict');
global.window = { location: {protocol:'file:', search:'?preview=1&upgrade_error=moonfen/field-notes', hash:''},
                  addEventListener(){}, localStorage:{getItem(){return null;}} };
require('./mock.js');
(async () => {
  const api = window.DotBridgeData;
  const key = 'moonfen/field-notes';
  assert((await api.upgradeBridgeStatus(key)).can_upgrade);
  const denied = await api.upgradeBridgeStatus('moonfen/sketchbook');
  assert(denied.available && !denied.has_push && !denied.can_upgrade);
  assert((await api.upgradeBridgePreview('moonfen/trail-map')).overwrite_warning);
  const p = await api.upgradeBridgePreview(key);
  assert((await api.upgradeBridgeConfirm(key, p.preview_hash, true)).error);
  assert((await api.notices()).notices.some(n => n.kind === 'update' && n.text.includes('自动更新')));
  const group = 'moonfen/trail-map';
  window.location.search = '?preview=1&upgrade_merge=clean';
  const clean = await api.upgradeBridgePreview(group);
  assert(clean.can_confirm && clean.merge.counts.keep && clean.merge.counts.add && !clean.merge.counts.conflict);
  window.location.search = '?preview=1&upgrade_merge=conflict';
  const conflict = await api.upgradeBridgePreview(group);
  assert(!conflict.can_confirm && conflict.merge.groups.conflict[0].group_diff);
  for (const preview of [p, clean, conflict]) {
    assert(!("interpretation" in preview));
    for (const item of Object.values(preview.merge.groups).flat()) {
      assert(!("label" in item || "explanation" in item || "explain_status" in item));
    }
  }
  assert(!(await api.upgradeBridgeConfirm(group, conflict.preview_hash, true)).ok);
  assert((await api.upgradeBridgeConfirm(group, conflict.preview_hash, true, {'conflict-1':'group'})).ok);
  assert((await api.upgradeBridgeStatus(group)).customized);
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        subprocess.run(["node", "-e", i18n_prelude() + script], cwd=template.ROOT / "swall/web/v2", check=True, timeout=10)


class MergeTests(unittest.TestCase):
    @staticmethod
    def plan(base, group, target):
        def files(text):
            return {"PROTOCOL.md": text, "TEMPLATE.md": b"example", "VERSION": b"1\n"}
        return bridgemerge.plan(files(base), files(group), files(target), "three-way")

    def test_adjacent_replacements_choose_only_overlapping_line(self):
        report, parts = self.plan(b"A\nB\nC", b"team\nB\nC", b"new\nadded\nC")
        self.assertEqual(report["counts"], dict(keep=0, add=1, conflict=1))
        result = bridgemerge.render(report, parts, {"conflict-1": "group"}, require_all=True)
        self.assertEqual(result["PROTOCOL.md"], b"team\nadded\nC")
        self.assertTrue(bridgemerge.match_received(report, parts, result))
        result["PROTOCOL.md"] += b"unrelated"
        self.assertFalse(bridgemerge.match_received(report, parts, result))

    def test_competing_insertions_and_identical_edits(self):
        report, parts = self.plan(b"A\r\nB\nC\n", b"team\nA\r\nC\n", b"new\nA\r\nC\n")
        self.assertEqual(report["counts"], dict(keep=1, add=0, conflict=1))
        self.assertEqual(report["groups"]["conflict"][0]["original"], "")
        result = bridgemerge.render(report, parts, {"conflict-1": "template"}, require_all=True)
        self.assertEqual(result["PROTOCOL.md"], b"new\nA\r\nC\n")

    def test_bad_model_output_cannot_select_a_conflict(self):
        report, parts = self.plan(b"old", b"local", b"new")
        bridgemerge.prepare_analysis(report)
        fake = Mock(return_value=({"lines": ["one", "two"]}, None))
        self.assertEqual(bridgemerge.annotate(report, fake, {}, 1), 0)
        item, = report["groups"]["conflict"]
        self.assertEqual(item["explain_status"], "error")
        with self.assertRaisesRegex(ValueError, "逐处"):
            bridgemerge.render(report, parts, {}, require_all=True)


class UpgradeTests(GroupAdminFixture):
    @staticmethod
    def seed_files(root):
        for path, data in template.render_template("bob", "Linux").items():
            dest = root / path
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(data)
        (root / "project.txt").write_bytes(b"private")

    def setUp(self):
        super().setUp()
        self.work.run("remote", "set-url", "origin", str(self.origin))
        self.repo = dict(key=KEY, github=KEY, label="星图", me="bob", scope="bridge",
                         path=str(self.work.repo), branch="main")
        self.save_config()
        self.baseline(self.tip)
        self.api = Api(read_json(self.config), self.store, config_path=self.config)
        self.remote = Git(self.origin)
        self.original = template.upgrade_template()
        for name in ("swall.invites.follow_up", "swall.scan._resolve_authors"):
            stub = patch(name)
            stub.start()
            self.addCleanup(stub.stop)

    def save_config(self):
        write_json(self.config, dict(read_json(self.config), repos=[self.repo]))

    def baseline(self, sha):
        with self.store.edit() as state:
            state["version"] = scan.STATE_VERSION
            state["repos"][KEY] = dict(approved_sha=sha, last_sha=sha, checked_sha=sha,
                                       pending_warnings=[], scan_inputs=self.repo)

    def record(self):
        return self.store.read()["repos"][KEY]

    def release(self, major=1):
        folder = self.folder / "templates"
        folder.mkdir(exist_ok=True)
        target = {name: data + b"\nrevision\n" for name, data in self.original.items()}
        target["VERSION"] = f"{major}\n".encode()
        for name, raw in target.items():
            (folder / name).write_bytes(raw)
        row = dict(major=major, minor=template.PUBLISHED[-1]["minor"] + 1 if major == 1 else 0, notes="示例版本",
                   sha256={n: hashlib.sha256(target[n]).hexdigest() for n in template.MINOR_FILES})
        for obj, name, value in ((template, "TEMPLATE", folder), (template, "PUBLISHED", [*template.PUBLISHED, row]),
                                 (groupadmin, "SUPPORTED_VERSIONS", groupadmin.readable_versions(major))):
            stub = patch.object(obj, name, value)
            stub.start()
            self.addCleanup(stub.stop)
        return target

    def run_scan(self, **options):
        self.assertEqual(scan.scan(read_json(self.config), self.store, launch=Mock(),
                                   config_path=self.config, **options), [])

    def status(self):
        result = self.api.client_upgrade_bridge_status(KEY)
        self.assertTrue(result["ok"], result)
        return result

    def assert_comparison_only(self, preview):
        self.assertNotIn("interpretation", preview)
        self.assertEqual(bridgemerge.pending(preview["merge"]), [])
        for items in preview["merge"]["groups"].values():
            for item in items:
                self.assertTrue({"label", "explanation", "explain_status"}.isdisjoint(item))

    def preview(self):
        result = self.api.client_upgrade_bridge_preview(KEY)
        self.assertTrue(result["ok"], result)
        self.assert_comparison_only(result)
        return result

    def confirm(self, preview):
        return self.api.client_upgrade_bridge_confirm(KEY, preview["preview_hash"], True)

    def head(self):
        return self.remote.text("rev-parse", "main")

    def test_major_and_compatibility(self):
        target = self.release(2)
        self.assertEqual(groupadmin.SUPPORTED_VERSIONS, {1, 2})
        self.assertTrue(groupadmin.supported_version(self.work, {}))
        self.assertTrue(groupadmin.supported_version(self.work, self.work.objects(self.tip, ".bridge")))
        self.assertEqual(self.status()["classification"], "older-major")
        self.assertTrue(self.status()["can_upgrade"])
        p = self.preview()
        self.assertFalse(p["overwrite_warning"])
        self.assertEqual(p["version"], "2.0")
        self.assertEqual(p["notes"], "示例版本")
        self.assertIn("-1\n+2", p["diffs"][".bridge/VERSION"])
        self.assertFalse(self.api.client_upgrade_bridge_confirm(KEY, p["preview_hash"], False)["ok"])
        self.assertFalse(self.api.client_upgrade_bridge_confirm(KEY, "0"*64)["ok"])
        self.assertEqual(self.head(), self.tip)
        result = self.confirm(p)
        self.assertTrue(result["ok"], result)
        sha = self.head()
        self.assertEqual(self.remote.text("show", "-s", "--format=%P", sha), self.tip)
        self.assertEqual(set(self.remote.diff_modes(self.tip, sha)), {".bridge/" + n for n in target})
        for name, raw in target.items():
            self.assertEqual(self.remote.blob(sha, ".bridge/" + name), raw)
        self.assertEqual(self.record()["approved_sha"], sha)
        self.assertEqual(self.status()["classification"], "up-to-date")
        self.run_scan()
        self.assertFalse(self.record()["pending_warnings"])
        self.baseline(self.tip)  # 同一提交在另一台机器上必须告警
        self.run_scan()
        self.assertIn(".bridge/VERSION", self.record()["pending_warnings"])
        self.assertEqual(self.record()["approved_sha"], self.tip)

    def test_n_minus_two_and_newer_are_readonly(self):
        self.release(2)
        for number in (0, 3):
            sha = self.publish(".bridge/VERSION", f"{number}\n".encode())
            self.run_scan()
            self.assertTrue(self.record()["protocol_readonly"])
            self.assertFalse(groups.analysis_allowed(self.repo, self.record()))
            with self.assertRaisesRegex(ValueError, "只读"):
                groups.require_writable(self.repo, self.store)
            scan.ack(self.store, KEY, sha)
            s = self.status()
            self.assertEqual(s["classification"], "newer-major" if number == 3 else "older-major")
            self.assertTrue(s["readonly"])
            self.assertFalse(s["available"] or s["can_upgrade"])
            self.assertIn("请更新 Dot Bridge", s["reason"])
            self.assertFalse(self.api.client_upgrade_bridge_preview(KEY)["ok"])
        self.assertNotIn(1, groupadmin.readable_versions(3))

    def test_customized_client_and_cli_previews_skip_analysis(self):
        self.release()
        custom = self.publish(".bridge/PROTOCOL.md", b"custom\n")
        self.run_scan()
        self.assertEqual(self.status()["classification"], "clean-known")
        self.assertFalse(self.api.client_upgrade_bridge_preview(KEY)["ok"])
        self.assertEqual(self.head(), custom)
        scan.ack(self.store, KEY, custom)
        with patch.object(send, "push_candidate") as push:
            self.run_scan()
            push.assert_not_called()
        self.assertTrue(self.status()["customized"])
        args = ["upgrade-bridge", KEY]
        kw = dict(config=read_json(self.config), store=self.store)
        with patch("swall.backends.selection", return_value=("claude", "")), \
                patch.object(changes, "explain_change") as ai, patch.object(bridgemerge, "annotate") as annotate:
            p = self.preview()
            self.assertFalse(p["overwrite_warning"])
            self.assertEqual(p["merge"]["original_sha"], self.tip)
            self.assertIn("custom", p["merged_files"][".bridge/PROTOCOL.md"])
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(main.main(args, **kw), 0)
            ai.assert_not_called()
            annotate.assert_not_called()
            self.assertNotIn("模型意见", output.getvalue())
            self.assertNotIn("暂无解读", output.getvalue())
            for text in ("示例版本", "保留", p["preview_hash"], "VERSION"):
                self.assertIn(text, output.getvalue())
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main.main(args + ["--confirm", p["preview_hash"]], **kw), 0)
        self.assertEqual(json.loads(output.getvalue())["sha"], self.head())

    def merged_fixture(self, conflicts=True):
        path = ".bridge/PROTOCOL.md"
        base = b"title\none\nA\ntwo\nB\nthree\nC\nfour\n"
        original = self.publish(path, base)
        ours = base.replace(b"three", b"team handoff")
        if conflicts:
            ours = ours.replace(b"one", b"local one").replace(b"two", b"local two")
        custom = self.publish(path, ours)
        self.work.fetch("main")
        self.baseline(custom)
        target = base.replace(b"one", b"new one").replace(b"two", b"new two").replace(b"four", b"new four")
        self.release(2)
        (template.TEMPLATE / "PROTOCOL.md").write_bytes(target)
        template.PUBLISHED[-1]["sha256"]["PROTOCOL.md"] = hashlib.sha256(target).hexdigest()
        template.PUBLISHED.insert(-1, dict(major=1, minor=2, notes="base", sha256={
            "PROTOCOL.md": hashlib.sha256(base).hexdigest(),
            "TEMPLATE.md": hashlib.sha256(self.original["TEMPLATE.md"]).hexdigest()}))
        return original, custom

    def test_merge_uses_latest_reviewed_original_without_analysis_or_locked_permission_lookup(self):
        original, custom = self.merged_fixture(conflicts=False)

        has_push = upgrade._has_push

        def check_permission(*args):
            self.assertFalse(groups.delivery_guard(self.repo, self.store).active())
            return has_push(*args)

        with patch.object(upgrade, "_has_push", side_effect=check_permission) as permission, \
                patch("swall.backends.selection", return_value=("claude", "")), \
                patch("swall.bridgemerge.run_analysis") as items, patch("swall.changes.run_analysis") as overall:
            p = self.preview()
            permission.assert_called_once()
            items.assert_not_called()
            overall.assert_not_called()
        report = p["merge"]
        self.assertEqual((report["mode"], report["original_sha"], report["original_version"]),
                         ("three-way", original, "1.2"))
        self.assertEqual(report["counts"], dict(keep=1, add=5, conflict=0))
        self.assertIn("保留 1", report["summary"])
        for kind, rows in report["groups"].items():
            for item in rows:
                self.assertTrue(item["group_diff"] if kind == "keep" else item["template_diff"])
        self.assertTrue(p["can_confirm"])
        self.assertEqual(self.head(), custom)
        combined = b"title\nnew one\nA\nnew two\nB\nteam handoff\nC\nnew four\n"
        self.assertEqual(p["merged_files"][".bridge/PROTOCOL.md"], combined.decode())
        self.assertTrue(self.confirm(p)["ok"])
        merged = self.head()
        self.assertEqual(self.remote.blob(merged, ".bridge/PROTOCOL.md"), combined)
        self.assertTrue(self.status()["customized"])
        # 下一小版也不能覆盖合并后保留的本群约定。
        template.PUBLISHED.append(dict(template.PUBLISHED[-1], minor=1))
        with patch.object(send, "push_candidate") as push:
            self.run_scan()
            push.assert_not_called()

    def test_conflicts_require_every_choice_and_receiver_sees_resolved_groups(self):
        original, custom = self.merged_fixture()
        p = self.preview()
        self.assertFalse(p["can_confirm"])
        self.assertEqual(p["merge"]["counts"], dict(keep=1, add=3, conflict=2))
        one, two = p["merge"]["groups"]["conflict"]
        self.assertEqual([one[k] for k in ("original", "group", "template")], ["one\n", "local one\n", "new one\n"])
        self.assertIn("-one", one["group_diff"])
        self.assertIn("+new one", one["template_diff"])
        for invalid in ({}, {one["id"]: "template"}, {one["id"]: "group", two["id"]: "mine"},
                        {"extra": "group"}, ["bad"]):
            with self.subTest(invalid=invalid):
                result = self.api.client_upgrade_bridge_confirm(KEY, p["preview_hash"], True, invalid)
                self.assertFalse(result["ok"], result)
                self.assertEqual(self.head(), custom)
        selections = {one["id"]: "group", two["id"]: "template"}
        resolved = self.api.client_upgrade_bridge_preview(KEY, selections)
        self.assertTrue(resolved["can_confirm"], resolved)
        self.assert_comparison_only(resolved)
        self.assertNotEqual(resolved["preview_hash"], p["preview_hash"])
        self.assertFalse(self.api.client_upgrade_bridge_confirm(
            KEY, resolved["preview_hash"], True, {one["id"]: "template"})["ok"])
        self.assertTrue(self.confirm(resolved)["ok"])
        sha = self.head()
        self.assertEqual(self.remote.blob(sha, ".bridge/PROTOCOL.md"),
                         b"title\nlocal one\nA\nnew two\nB\nteam handoff\nC\nnew four\n")
        self.baseline(custom)
        def analyzer(patch, config):
            if "bridge_items" in patch:
                return dict(lines=["公告说明。"] * len(patch["bridge_items"])), None
            return dict(summary="改动", detail="说明"), None
        with patch.object(scan.backends, "selection", return_value=("claude", "")):
            self.run_scan(change_analyzer=analyzer)
        record = self.record()
        self.assertEqual(record["approved_sha"], custom)
        self.assertIn(".bridge/PROTOCOL.md", record["pending_warnings"])
        row, = changes.warning_rows(self.store, KEY, record, record["scan_inputs"]["analysis_language"])
        received = row["merge"]
        self.assertEqual(received["counts"], p["merge"]["counts"])
        self.assertEqual(received["original_sha"], original)
        self.assertEqual([i["choice"] for i in received["groups"]["conflict"]], ["group", "template"])
        self.assertEqual(received["groups"]["keep"][0]["explanation"], "公告说明。")
        self.assertEqual(self.api.get_change(KEY, sha, ".bridge/PROTOCOL.md")["merge"], received)
        scan.ack(self.store, KEY, sha)
        self.assertNotIn("merge_id", self.record())
        self.assertTrue(self.status()["customized"])

    def test_cli_conflict_answers_bind_to_preview(self):
        self.merged_fixture()
        p = self.preview()
        args = ["upgrade-bridge", KEY, "--confirm", p["preview_hash"],
                "--choose", "conflict-1=template", "--choose", "conflict-2=group"]
        with redirect_stdout(StringIO()):
            self.assertEqual(main.main(args, config=read_json(self.config), store=self.store), 0)
        raw = self.remote.blob(self.head(), ".bridge/PROTOCOL.md")
        self.assertIn(b"new one", raw)
        self.assertIn(b"local two", raw)

    def test_no_original_overwrites_only_after_warning_and_confirmation(self):
        target = self.release(2)
        # 旧模板不在本机清单中。不能拿尚未审核的远端历史当作原模板。
        template.PUBLISHED[:] = template.PUBLISHED[-1:]
        with patch("swall.changes.explain_change") as ai:
            p = self.preview()
            ai.assert_not_called()
        self.assertIn("整份覆盖", p["overwrite_warning"])
        self.assertEqual(p["merge"]["mode"], "overwrite")
        self.assertIsNone(p["merge"]["original_sha"])
        self.assertEqual(p["merge"]["counts"]["keep"], 0)
        self.assertEqual(self.head(), self.tip)
        self.assertTrue(self.confirm(p)["ok"])
        for name, data in target.items():
            self.assertEqual(self.remote.blob(self.head(), ".bridge/" + name), data)

    def test_recheck_permissions_and_remote_tip(self):
        self.release(2)
        p = self.preview()
        self.push = False
        s = self.status()
        self.assertTrue(s["available"])
        self.assertFalse(s["can_upgrade"] or s["has_push"])
        self.assertIn("写权限", s["reason"])
        self.assertFalse(self.confirm(p)["ok"])
        self.push = True
        self.repo.update(readonly=True)
        self.save_config()
        self.assertFalse(self.status()["can_upgrade"])
        self.assertFalse(self.confirm(p)["ok"])
        self.repo.pop("readonly")
        self.save_config()
        changed = self.publish("project.txt", b"new")
        self.assertFalse(self.confirm(p)["ok"])
        self.assertEqual(self.head(), changed)
        self.assertEqual(self.preview()["base"], changed)
        for name in template.UPGRADE_FILES:
            with self.subTest(name=name):
                self.publish(".bridge/" + name, self.original[name] + b"\n")
                self.assertFalse(self.api.client_upgrade_bridge_preview(KEY)["ok"])
                self.publish(".bridge/" + name, self.original[name])

    def test_unapproved_extra_path_never_pushed(self):
        self.release(2)
        plan = upgrade._plan

        def invalid(*args):
            edits, *rest = plan(*args)
            edits[".bridge/contracts.md"] = (b"100644", b"100644", b"x")
            return edits, *rest

        with patch.object(upgrade, "_plan", invalid):
            self.assertFalse(self.api.client_upgrade_bridge_preview(KEY)["ok"])
        p = self.preview()
        build = send._build

        def tampered(git, base, edits, *args):
            return build(git, base, dict(edits, **{".bridge/README.md": (b"100644", b"100644", b"x")}), *args)

        with patch.object(send, "_build", tampered):
            self.assertFalse(self.confirm(p)["ok"])
        self.assertEqual(self.head(), self.tip)

    def test_remote_ahead_self_publish_keeps_unrelated_warning(self):
        self.release(2)
        changed = self.publish(".bridge/README.md", b"not reviewed")
        p = self.preview()
        self.assertEqual(p["base"], changed)
        self.assertEqual(p["approved"], self.tip)
        self.assertTrue(self.confirm(p)["ok"])
        new_tip = self.head()
        self.assertEqual(self.remote.text("rev-parse", new_tip + "^"), changed)
        self.assertEqual(self.record()["approved_sha"], self.tip)
        self.run_scan()
        self.assertEqual(self.record()["pending_warnings"], [".bridge/README.md"])
        self.assertEqual(self.record()["approved_sha"], self.tip)
        scan.ack(self.store, KEY, new_tip)
        self.assertEqual(self.status()["classification"], "up-to-date")

    def test_whole_repo_uses_last_reviewed_protocol_until_ack(self):
        self.repo["scope"] = "repo"
        self.save_config()
        with self.store.edit() as state:
            state["repos"][KEY].pop("approved_sha")
        self.assertEqual(self.status()["classification"], "up-to-date")
        sha = self.publish(".bridge/TEMPLATE.md", b"changed")
        self.run_scan()
        self.assertEqual(self.status()["classification"], "up-to-date")
        scan.ack(self.store, KEY, sha)
        self.assertEqual(self.status()["classification"], "customized")

    def test_manual_lost_lease_and_changed_target_need_new_preview(self):
        self.release(2)
        p = self.preview()
        with patch.object(send, "push_candidate", return_value=False) as push:
            result = self.confirm(p)
            self.assertFalse(result["ok"])
            self.assertIn("推送失败", result["error"])
            push.assert_called_once()
        # 预览凭据仍在，但即使远端没动也要重新计算目标内容和说明的哈希。
        template.PUBLISHED[-1]["notes"] = "new notes"
        self.assertFalse(self.confirm(p)["ok"])
        self.assertEqual(self.head(), self.tip)

    def test_legacy_version_is_implicit_and_never_written_by_auto(self):
        self.release()
        sha = self.publish(".bridge/VERSION", None)
        self.work.fetch("main")
        self.baseline(sha)
        self.assertEqual(self.status()["major"], 1)
        self.run_scan()
        self.assertNotEqual(self.head(), sha)
        self.assertNotIn("VERSION", self.remote.objects(self.head(), ".bridge"))

    def test_real_lease_race_does_not_overwrite_or_retry(self):
        self.release()
        publish = send.push_candidate
        winners = []

        def race(*args):
            winners.append(self.publish("project.txt", b"concurrent push"))
            return publish(*args)

        with patch.object(send, "push_candidate", side_effect=race) as push:
            self.run_scan()
            push.assert_called_once()
        self.assertEqual(winners, [self.head()])
        self.assertEqual(self.record()["approved_sha"], self.tip)
        self.assertFalse(self.store.read().get("notices"))
        self.run_scan()
        self.assertEqual(self.remote.text("rev-parse", "main^"), winners[0])
        self.assertEqual(self.remote.blob("main", "project.txt"), b"concurrent push")

    def test_failed_local_checkout_after_push_recovers_without_self_alert(self):
        self.release(2)
        p = self.preview()
        with patch.object(groupadmin, "update_copy", side_effect=PermissionError):
            result = self.confirm(p)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.record()["approved_sha"], self.tip)
        self.run_scan()
        self.assertEqual(self.record()["approved_sha"], result["sha"])
        self.assertFalse(self.record()["pending_warnings"])

    def test_unknown_minor_with_no_template_changes_has_no_banner(self):
        old = (Path(__file__).with_name("fixtures") / "protocol-1.0.md").read_bytes()
        path = ".bridge/PROTOCOL.md"
        self.publish(path, old)
        current = self.publish(path, self.original["PROTOCOL.md"])
        self.work.fetch("main")
        self.baseline(current)
        folder = self.folder / "templates"
        folder.mkdir()
        for name, raw in self.original.items():
            (folder / name).write_bytes(old if name == "PROTOCOL.md" else raw)
        with patch.object(template, "TEMPLATE", folder), \
                patch.object(template, "PUBLISHED", template.PUBLISHED[:1]):
            status = self.status()
            self.assertEqual(status["target_version"], "1.0")
            self.assertTrue(status["customized"])
            self.assertFalse(status["available"] or status["can_upgrade"])
            self.assertFalse(status["reason"])

    def test_same_base_still_offers_missing_version(self):
        self.publish(".bridge/TEMPLATE.md", self.original["TEMPLATE.md"] + b"\nlocal\n")
        custom = self.publish(".bridge/VERSION", None)
        self.work.fetch("main")
        self.baseline(custom)
        self.assertTrue(self.status()["available"])
        self.assertEqual(self.preview()["merge"]["counts"]["add"], 1)

    def test_customized_1_0_still_offers_1_1(self):
        old = Path(__file__).with_name("fixtures") / "protocol-1.0.md"
        self.publish(".bridge/PROTOCOL.md", old.read_bytes())
        custom = self.publish(".bridge/TEMPLATE.md", self.original["TEMPLATE.md"] + b"\nlocal\n")
        self.work.fetch("main")
        self.baseline(custom)
        status = self.status()
        self.assertTrue(status["available"] and status["can_upgrade"])
        self.assertEqual(status["target_version"], "1.1")
        preview = self.preview()
        self.assertEqual(preview["merge"]["original_version"], "1.0")
        self.assertGreater(preview["merge"]["counts"]["add"], 0)
        self.assertTrue(preview["can_confirm"])
        self.assertTrue(self.confirm(preview)["ok"])
        # 已经合入 1.1 后仍带着本群改动，历史中能匹配的原模板仍是 1.0。
        status = self.status()
        self.assertTrue(status["customized"])
        self.assertFalse(status["available"] or status["can_upgrade"])

    def test_conflict_without_additions_still_needs_a_choice(self):
        self.release()
        (self.writer.repo / ".bridge/TEMPLATE.md").write_bytes(self.original["TEMPLATE.md"] + b"custom\n")
        custom = self.publish(".bridge/PROTOCOL.md", self.original["PROTOCOL.md"] + b"custom\n")
        self.work.fetch("main")
        self.baseline(custom)
        self.assertTrue(self.status()["can_upgrade"])
        preview = self.preview()
        self.assertEqual(preview["merge"]["counts"], dict(keep=0, add=0, conflict=2))
        self.assertFalse(preview["can_confirm"])

    def test_published_send_protocol_auto_upgrade(self):
        old = Path(__file__).with_name("fixtures") / "protocol-1.0.md"
        path = ".bridge/PROTOCOL.md"
        prior = self.publish(path, old.read_bytes())
        self.work.fetch("main")
        self.baseline(prior)
        self.assertEqual(upgrade.classify(self.work, prior)["minor"], 0)
        self.assertEqual(upgrade.version(template.PUBLISHED[-1]), "1.1")
        self.run_scan()
        current = self.head()
        self.assertEqual(self.record()["approved_sha"], current)
        self.assertEqual(set(self.remote.diff_modes(prior, current)), {path})
        self.assertEqual(self.remote.blob(current, path), self.original["PROTOCOL.md"])
        self.assertIn(b"main.py send --confirm", self.remote.blob(current, path))

    def test_no_upgrade_goes_out_over_a_name_that_is_not_confirmed(self):
        """The name is one that only the upgrade's own file is like, or came after the preview."""
        from tests.test_bridgeroot import commit_files
        tip = commit_files(self.remote, {".bridge/TEMPLATE.md": None, ".bridge/template.md": b"our own"}, self.folder)
        self.work.fetch("main")
        self.baseline(tip)
        self.release(2)
        self.run_scan()   # one name alone: nothing to list
        self.assertEqual(self.record()["pending_warnings"], [])
        shown = self.api.client_upgrade_bridge_preview(KEY)   # said before anything is chosen
        self.assertFalse(shown["ok"])
        self.assertIn("升级要写 .bridge/TEMPLATE.md，但电脑可能把 .bridge/template.md 当成同一个名字", shown["error"])
        self.assertIn("may take .bridge/template.md for the same name", i18n.diagnostic(shown["error"], "en"))
        self.assertEqual(self.head(), tip)
        # Another member's name that no scan has seen yet: not said to be the upgrade's.
        tip = commit_files(self.remote, {".bridge/template.md": None, ".Bridge/x.md": b"x"}, self.folder)
        shown = self.confirm(self.preview())
        self.assertFalse(shown["ok"])
        self.assertIn("请审核后重新预览", shown["error"])
        self.assertEqual(self.head(), tip)
        # Positive control: without it the upgrade goes out.
        commit_files(self.remote, {".Bridge/x.md": None}, self.folder)
        shown = self.confirm(self.preview())
        self.assertTrue(shown["ok"], shown)
        self.assertIn("TEMPLATE.md", self.remote.objects(self.head(), ".bridge"))

    def test_an_automatic_upgrade_waits_for_a_name_to_be_confirmed(self):
        from tests.test_bridgeroot import commit_files
        self.release()
        tip = commit_files(self.remote, {".Bridge/PROTOCOL.md": b"other"}, self.folder)
        self.run_scan()
        self.assertEqual((self.head(), self.record()["pending_warnings"]), (tip, [".Bridge"]))
        self.assertIsNone(upgrade.auto_upgrade(self.config, self.store, self.repo, None))
        self.assertEqual(self.head(), tip)
        # Positive control: confirmed, it goes out by itself.
        scan.ack(self.store, KEY, tip)
        self.run_scan()
        self.run_scan()
        self.assertEqual(self.remote.text("rev-parse", "main^"), tip)

    def test_an_automatic_upgrade_that_a_name_stops_says_so_once(self):
        from tests.test_bridgeroot import commit_files
        pair = [".bridge/PROTOCOL.md", ".bridge/protocol\u200d.md"]
        tip = commit_files(self.remote, {pair[1]: b"other"}, self.folder)
        self.run_scan()
        self.assertCountEqual(self.record()["pending_warnings"], pair)
        self.release()

        def scanned():
            """The times GitHub was asked by one more scan, and the notices there are."""
            calls = self.gh.call_count
            self.run_scan()
            return self.gh.call_count - calls, self.store.read().get("notices", [])

        self.assertEqual(scanned(), (0, []))   # the warning says it while it waits
        scan.ack(self.store, KEY, tip)
        self.push = False
        self.assertEqual(scanned()[1], [])     # another member's to push, not this device's
        self.push = True
        asked, (notice,) = scanned()
        self.assertGreater(asked, 0)
        self.assertEqual((notice["kind"], notice["params"]["version"]), ("update", upgrade.version(template.PUBLISHED[-1])))
        for lang in i18n.LANGS:
            text = notices.render(notice, lang)["text"]
            self.assertIn(pair[0], text)
            self.assertIn(".bridge/protocol<U+200D>.md", text)
        self.assertEqual(scanned(), (0, [notice]))
        self.assertEqual(scanned(), (0, [notice]))
        self.assertEqual((self.head(), self.record()["approved_sha"]), (tip, tip))
        # Another version is said again.
        template.PUBLISHED.append(dict(template.PUBLISHED[-1], minor=template.PUBLISHED[-1]["minor"] + 1))
        self.assertEqual(len(scanned()[1]), 2)
        # Positive control: with the name gone, and that reviewed, it goes out by itself.
        sha = commit_files(self.remote, {pair[1]: None}, self.folder)
        self.run_scan()
        scan.ack(self.store, KEY, sha)
        self.run_scan()
        self.assertEqual(self.remote.text("rev-parse", "main^"), sha)

    def test_minor_automatic_one_lease_attempt_and_success(self):
        expected = self.release()
        self.push = False
        with patch.object(send, "push_candidate", return_value=False) as push:
            self.run_scan()
            push.assert_not_called()
            self.push = True
            self.repo.update(readonly=True)
            self.save_config()
            self.run_scan()
            push.assert_not_called()
            self.repo.pop("readonly")
            self.save_config()
            self.run_scan()
            push.assert_called_once()
            self.assertFalse(self.store.read().get("notices"))
            self.assertEqual(self.head(), self.tip)
        original = Git.run
        attempts = []

        def observe(git, *args, **kw):
            if args[0] == "push":
                attempts.append(args)
            return original(git, *args, **kw)

        with patch.object(Git, "run", observe):
            self.run_scan()  # unchanged fast path
            self.run_scan()
        self.assertEqual(len(attempts), 1)
        self.assertIn("--force-with-lease=refs/heads/main:" + self.tip, attempts[0])
        sha = self.head()
        self.assertEqual(self.remote.text("rev-parse", sha + "^"), self.tip)
        self.assertEqual(set(self.remote.diff_modes(self.tip, sha)), {".bridge/" + n for n in template.MINOR_FILES})
        for name in template.MINOR_FILES:
            self.assertEqual(self.remote.blob(sha, ".bridge/" + name), expected[name])
        self.assertEqual(self.record()["approved_sha"], sha)
        notice, = self.store.read()["notices"]
        self.assertIn("星图", notice["text"])
        self.assertIn("自动更新到 1.2", notice["text"])

    def test_receives_exact_template_and_only_that_range(self):
        target = self.release()
        self.push = False
        protocol = ".bridge/PROTOCOL.md"
        example = ".bridge/TEMPLATE.md"
        (self.writer.repo / example).write_bytes(target["TEMPLATE.md"])
        sha = self.publish(protocol, target["PROTOCOL.md"])
        with patch.object(scan, "Snapshot", side_effect=ValueError("interrupted")):
            failures = scan.scan(read_json(self.config), self.store, launch=Mock(), config_path=self.config)
        self.assertTrue(failures)
        self.assertEqual(self.record()["approved_sha"], self.tip)
        self.assertFalse(self.store.read().get("notices"))
        self.run_scan()
        self.assertEqual(self.record()["approved_sha"], sha)
        self.assertFalse(self.record()["pending_warnings"])
        notice, = self.store.read()["notices"]
        self.assertIn("自带模板一致", notice["text"])
        self.assertIn("1.2", notice["text"])
        self.publish(protocol, target["PROTOCOL.md"] + b"\r")
        self.run_scan()
        self.assertIn(protocol, self.record()["pending_warnings"])
        self.publish(protocol, target["PROTOCOL.md"])
        self.run_scan()
        self.assertIn(protocol, self.record()["pending_warnings"])
        self.assertEqual(len(self.store.read()["notices"]), 1)

    def test_version_touch_or_unknown_intermediate_bytes_always_warn(self):
        target = self.release()
        self.push = False
        protocol = ".bridge/PROTOCOL.md"
        example = ".bridge/TEMPLATE.md"
        self.publish(protocol, b"not a release")
        (self.writer.repo / example).write_bytes(target["TEMPLATE.md"])
        sha = self.publish(protocol, target["PROTOCOL.md"])
        self.run_scan()
        self.assertIn(protocol, self.record()["pending_warnings"])
        scan.ack(self.store, KEY, sha)
        (self.writer.repo / ".bridge/VERSION").write_bytes(b"1 \n")
        (self.writer.repo / example).write_bytes(self.original["TEMPLATE.md"])
        self.publish(protocol, self.original["PROTOCOL.md"])
        self.run_scan()
        self.assertIn(".bridge/VERSION", self.record()["pending_warnings"])
        self.assertIn(protocol, self.record()["pending_warnings"])
        self.assertFalse(self.store.read().get("notices"))

    def test_other_known_minor_is_accepted_even_when_not_latest(self):
        self.release()
        self.push = False
        sha = self.publish(".bridge/PROTOCOL.md", b"local")
        self.work.fetch("main")
        self.baseline(sha)
        restored = self.publish(".bridge/PROTOCOL.md", self.original["PROTOCOL.md"])
        self.run_scan()
        self.assertFalse(self.record()["pending_warnings"])
        self.assertEqual(self.record()["approved_sha"], restored)
        self.assertIn("1.1", self.store.read()["notices"][0]["text"])

    def own_roster_push(self):
        raw = self.work.contracts(self.tip)
        revised = parser.invite_row(raw, "carol", platform="Linux")
        return bridgeadmin.membership_push(self.work, "main", ".bridge", self.tip, raw, revised, self.store,
                                           "加入群聊成员名单", KEY)

    def test_an_own_roster_push_does_not_hold_back_the_upgrade_taken_in_next(self):
        # T15: a push of this device's own (send.push_own) is seen by the next scan, without a warning, and is no
        # longer waited for; another member's upgrade to the published template right after is taken in as usual,
        # also while an own push of the roster that never went out is still noted.
        target = self.release()
        self.push = False
        mine = self.own_roster_push()
        self.assertEqual(self.store.read()["own_commits"], {KEY: {mine: [".bridge/contracts.md"]}})
        self.run_scan()
        self.assertEqual((self.record()["pending_warnings"], self.record()["approved_sha"]), ([], mine))
        self.assertFalse(self.store.read().get("own_commits"))
        self.writer.run("pull", "--ff-only")
        (self.writer.repo / ".bridge/TEMPLATE.md").write_bytes(target["TEMPLATE.md"])
        sha = self.publish(".bridge/PROTOCOL.md", target["PROTOCOL.md"])
        with self.store.edit() as state:
            state["own_commits"] = {KEY: {"d" * 40: [".bridge/contracts.md"]}}
        self.run_scan()
        self.assertEqual((self.record()["pending_warnings"], self.record()["approved_sha"]), ([], sha))
        notice, = self.store.read()["notices"]
        self.assertIn("1.2", notice["text"])

    def test_control_an_own_upgrade_in_the_range_is_not_taken_in_as_another_members(self):
        # The same upgrade noted as this device's own: no warning (its paths are its own) and no notice that another
        # member's upgrade was taken in.
        target = self.release()
        self.push = False
        (self.writer.repo / ".bridge/TEMPLATE.md").write_bytes(target["TEMPLATE.md"])
        sha = self.publish(".bridge/PROTOCOL.md", target["PROTOCOL.md"])
        with self.store.edit() as state:
            state["own_commits"] = {KEY: {sha: [".bridge/PROTOCOL.md", ".bridge/TEMPLATE.md"]}}
        self.run_scan()
        self.assertEqual((self.record()["pending_warnings"], self.record()["approved_sha"]), ([], sha))
        self.assertFalse(self.store.read().get("notices"))
        self.assertFalse(self.store.read().get("own_commits"))

    def test_reject_mixed_range_and_unknown_versions(self):
        target = self.release()
        self.push = False
        protocol = ".bridge/PROTOCOL.md"
        example = ".bridge/TEMPLATE.md"
        (self.writer.repo / "project.txt").write_bytes(b"changed")
        (self.writer.repo / example).write_bytes(target["TEMPLATE.md"])
        sha = self.publish(protocol, target["PROTOCOL.md"])
        self.run_scan()
        self.assertIn(protocol, self.record()["pending_warnings"])
        scan.ack(self.store, KEY, sha)
        self.publish("project.txt", b"other")
        self.publish("project.txt", b"changed")
        (self.writer.repo / example).write_bytes(self.original["TEMPLATE.md"])
        sha = self.publish(protocol, self.original["PROTOCOL.md"])
        self.run_scan()
        self.assertIn(protocol, self.record()["pending_warnings"])
        scan.ack(self.store, KEY, sha)
        (self.writer.repo / example).write_bytes(target["TEMPLATE.md"])
        self.publish(protocol, target["PROTOCOL.md"])
        with patch.object(template, "PUBLISHED", template.PUBLISHED[:1]):
            self.run_scan()
        self.assertIn(protocol, self.record()["pending_warnings"])
        self.assertFalse(self.store.read().get("notices"))
