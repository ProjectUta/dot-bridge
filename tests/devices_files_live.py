"""Manual GitHub check. Creates and deletes private repositories on the active gh account.

PowerShell (from the worktree, using the desktop Python environment):
    $env:DOTBRIDGE_LIVE_GITHUB = '1'
    python -B tests/devices_files_live.py  # add --step11 to test fresh-folder handoff

--workdir selects the parent of a fresh disposable directory. Requires git, gh,
private repo and deletion permissions, and the desktop thumbnail codec.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def require_opt_in():
    if os.environ.get("DOTBRIDGE_LIVE_GITHUB") != "1":
        sys.exit("FAIL refused live GitHub check. Set DOTBRIDGE_LIVE_GITHUB=1 to opt in.")


if __name__ == "__main__":
    require_opt_in()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    sys.stdout.reconfigure(errors="backslashreplace")

import main as bridge_cli
from swall import device_cloud, device_files as files, device_mail as mail, device_project
from swall import device_repo, device_scan, device_thumbs, devices, gitio, remote_groups, send, toolrun
from swall.state import Store, write_json


CONFIG = dict(repos=[], max_letter_bytes=65536, ai_backend="none")
DESK, LAPTOP = "Desk", "Notebook"
TEXT = "Audio and cover for review"
MIB = 1024 ** 2
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


class Failure(Exception):
    """Only controlled diagnostics may be displayed. Never echo gh output or exceptions."""


def check(condition, message):
    if not condition:
        raise Failure(message)


@contextmanager
def step(label):
    print("RUN ", label, flush=True)
    try:
        yield
    except BaseException as error:
        detail = str(error) if isinstance(error, Failure) else type(error).__name__
        if isinstance(error, send.GitHubHttpError):
            detail += f" HTTP {error.status}"
        frame = error.__traceback__
        while frame.tb_next:
            frame = frame.tb_next
        print(f"FAIL {label} ({detail}, {Path(frame.tb_frame.f_code.co_filename).name}:{frame.tb_lineno})",
              flush=True)
        raise
    else:
        print("PASS", label, flush=True)


def safe_parent(path):
    path = path.absolute()
    check(path.drive.casefold() == ROOT.drive.casefold(), "use the worktree drive")
    check(not path.is_relative_to(ROOT), "workdir inside worktree")
    check(all(p.rstrip(" .").casefold() not in (".bridge", ".git", "") for p in path.parts),
          "unsafe workdir component")
    # Check from the drive down. Stop at a link or install boundary before
    # probing any deeper paths, even when the requested leaf doesn't exist.
    for folder in (*reversed(path.parents), path):
        check(folder.resolve() == folder and not folder.is_symlink(), "workdir must not traverse links")
        check(not any((folder / marker).exists() for marker in (
            "config.json", "swall", "Dot Bridge.cmd", "Dot Bridge.exe", ".git",
            "data/state.json", "data/settings.json", "data/gitconfig")),
            "workdir inside an installation or repository")
    return path


def install(root, name):
    data = root / name / "data"
    check(data.resolve() == data and not data.parent.exists(), "expected a fresh installation")
    data.mkdir(parents=True)
    write_json(data.parent / "config.json", CONFIG)
    write_json(data / "settings.json", dict(language="zh", ai_backend="none"))
    return Store(data)


class GitHub:
    def __init__(self):
        require_opt_in()
        self.exe, self.run, self.user = device_repo.account(CONFIG, None)
        suffix = secrets.token_hex(3)
        owner = self.user["login"]
        self.device = f"{owner}/dot-bridge-devices-live-{suffix}"
        self.project = f"{owner}/handoff-live-{suffix}"
        self.fresh = f"{owner}/fresh-live-{suffix}"
        self.created = {}

    def api(self, route, *args):
        return json.loads(self.run([self.exe, "api", route, *args]))

    def create(self, key, argv):
        # Record the POST response immediately, even if enable later fails to clone or push.
        check(key in (self.device, self.project, self.fresh) and key not in self.created, "unexpected repository")
        check("name=" + key.split("/")[1] in argv and "private=true" in argv, "unsafe creation")
        print("Creating private repo", key, flush=True)
        self.created[key] = None
        raw = self.run(argv)
        repo = json.loads(raw)
        check(repo["full_name"] == key and repo["owner"]["id"] == self.user["id"]
              and repo["private"] is True and type(repo["id"]) is int, "unexpected creation response")
        self.created[key] = repo["id"]
        return raw

    def enable_runner(self, argv):
        if argv[1:3] == ["api", "user/repos"] and "POST" in argv:
            return self.create(self.device, argv)
        return self.run(argv)

    def discovery_runner(self, argv):
        # Keep real discovery, but never probe markers in unrelated private repositories.
        if argv[2].startswith("user/repos?"):
            page = 1
            while True:
                rows = self.api(argv[2].rsplit("=", 1)[0] + "=" + str(page))
                found = [r for r in rows if r["full_name"] == self.device]
                if found or len(rows) < 100:
                    return json.dumps(found).encode()
                page += 1
        return self.run(argv)

    def cleanup(self):
        failed = []
        for key, repo_id in reversed(self.created.items()):
            try:
                with step("10 delete " + key):
                    check(repo_id is not None, "creation uncertain, verify manually")
                    current = self.api("repos/" + key)
                    check(current["id"] == repo_id and current["full_name"] == key
                          and current["owner"]["id"] == self.user["id"], "repository identity changed")
                    self.run([self.exe, "repo", "delete", key, "--yes"])
            except BaseException:
                failed.append(key)
        if failed:
            print("FAIL 10 check and delete manually if created by this run:", *failed, flush=True)
            raise Failure("repository cleanup incomplete")


def change(store, action, runner=None, **values):
    preview = devices.change(CONFIG, store, action, values, runner=runner)
    check(preview["ok"] and preview["action"] == action, "preview failed")
    return devices.change(CONFIG, store, action, values, preview["preview_hash"], runner)


def pair(gh, a, b):
    with step("1 preview and confirm private device repo " + gh.device):
        first = change(a, "enable", gh.enable_runner, name=DESK, repository=gh.device.split("/")[1])
        check(first["status"] == "active" and first["key"] == gh.device
              and a.read()["devices"]["repo"]["repo_id"] == gh.created[gh.device], "wrong binding")
    with step("2 discover, compare pairing codes, approve and verify both rosters"):
        for attempt in range(5):
            found = devices.discover(CONFIG, b, gh.discovery_runner)["repositories"]
            if found:
                break
            time.sleep(2)
        check(len(found) == 1 and found[0]["key"] == gh.device, "temporary repo not discovered")
        waiting = change(b, "join", key=gh.device, tail=found[0]["tail"], name=LAPTOP)
        check(waiting["status"] == "waiting", "B did not enter waiting state")
        devices.sync(CONFIG, a)
        request, = devices.status(a)["requests"]
        codes = request["code"], waiting["code"]
        check(all(re.fullmatch(r"[0-9]{3} [0-9]{3}", code) for code in codes), "invalid code format")
        print(f"Pairing codes A={codes[0]}  B={codes[1]}", flush=True)
        check(codes[0] == codes[1] and request["id"] == waiting["me"], "pairing mismatch")
        change(a, "approve", id=request["id"], request_hash=request["request_hash"])
        devices.sync(CONFIG, b)
        expected = {first["me"]: DESK, waiting["me"]: LAPTOP}
        for store in (a, b):
            status = devices.status(store)
            check(status["status"] == "active" and len(status["devices"]) == 2
                  and {m["id"]: m["name"] for m in status["devices"]} == expected, "roster mismatch")
        return first["me"], waiting["me"]


def sync(store):
    devices.sync(CONFIG, store)
    wait_downloads()
    check(devices.status(store)["status"] == "active", "device no longer active")


def wait_downloads():
    deadline = time.monotonic() + 300
    while True:
        with files.GUARD:
            if not files.BUSY:
                return
        check(time.monotonic() < deadline, "download worker timeout")
        time.sleep(0.1)


def publish(a, peer, *paths):
    status = devices.status(a)
    values = dict(me=status["me"], tail=status["tail"], to=peer, body=TEXT, files=list(map(str, paths)))
    job = mail.enqueue(CONFIG, a, values)["job"]
    sync(a)
    state = a.read()
    data = state["devices"]
    check(job not in state["outbox"], "upload or push still in outbox")
    item, = [m for m in data["messages"].values() if m["seq"] == data["seq"] and m["from"] == status["me"]]
    check(item["to"] == peer and item["body"] == TEXT and len(item["files"]) == len(paths),
          "wrong published envelope")
    for path, info in zip(paths, item["files"]):
        check(info["name"] == path.name and info["sha256"] == sha(path)
              and info["size"] == path.stat().st_size, "signed manifest mismatch")
    return item


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(gh, pin):
    result = gh.api(f"repos/{gh.device}/git/trees/{pin}?recursive=1")
    check(not result["truncated"], "incomplete Git tree")
    blobs = {r["path"]: r for r in result["tree"] if r["type"] != "tree"}
    check(sum(r["size"] for r in blobs.values()) < 65536, "unexpected Git payload size")
    return {path: row["sha"] for path, row in blobs.items()}


def verify_cloud(gh, a, item, before):
    base = "repos/" + gh.device
    release, = gh.api(base + "/releases")
    check(release["draft"] is True and release["tag_name"] == device_cloud.tag(item)
          and not gh.api(base + "/tags"), "expected one draft and zero tags")
    assets = {r["id"]: (r["name"], r["size"], r["state"]) for r in release["assets"]}
    check(len(assets) == 2, "expected two assets")
    for i, f in enumerate(item["files"], 1):
        check(f["release"] == release["id"] and assets[f["asset"]] ==
              (f'{i}-{f["sha256"][:16]}', f["size"], "uploaded"), "asset mismatch")
    data = a.read()["devices"]
    head = gh.api(base + "/git/ref/heads/" + data["repo"]["branch"])["object"]["sha"]
    check(head == data["pin"], "remote head differs from sent pin")
    path = device_repo.LETTERS + "/" + mail.filename(item)
    check(tree(gh, head) == before | {path: item["blob_id"]}, "expected only the signed envelope in Git")
    blob = gh.api(base + "/git/blobs/" + item["blob_id"])
    check(hashlib.sha256(base64.b64decode(blob["content"])).hexdigest() == item["id"],
          "GitHub envelope differs from verified message")


def bubble(store, peer, key, expected):
    row, = [f for m in mail.messages(store, peer)["messages"] for f in m.get("files", []) if f["id"] == key]
    check(row["state"] == expected, f"expected {expected}, got {row['state']}")
    return row


def saved(store, peer, key, source):
    view = bubble(store, peer, key, "saved")
    row = files.record(store.read(), key)
    path = store.data.parent / "文件" / DESK / source.name
    check(row["scan_passed"] is True and view["local"] and Path(row["path"]) == path
          and path.resolve() == path and sha(path) == sha(source), "scan, destination or SHA-256 mismatch")
    return path


def audio(path, size):
    # A random prefix would fail the real scanner's M4A type check.
    header = b"\x00\x00\x00\x14ftypM4A \x00\x00\x00\x00M4A "
    path.write_bytes(header + os.urandom(size - len(header)))
    check(not device_scan.classify(path, path.name), "unexpected risky random fixture")
    return path


def resume(a, b, sender, peer, root):
    source = audio(root / "long.m4a", 20 * MIB)
    item = publish(a, peer, source)
    key = item["id"] + "-0"
    route = "/assets/" + str(item["files"][0]["asset"])
    cutoff = 10 * MIB
    request = device_cloud.Cloud.request
    responses = []
    remaining = cutoff

    def intercept(cloud, suffix, *args, **kwargs):
        response = request(cloud, suffix, *args, **kwargs)
        if suffix == route and kwargs.get("binary"):
            offset = kwargs.get("offset", 0)
            responses.append((offset, response.status, response.headers.get("Content-Range")))
            if len(responses) == 1:
                read = response.read

                def interrupted(size):
                    nonlocal remaining
                    if not remaining:
                        raise OSError("simulated interruption")
                    chunk = read(min(size, remaining))
                    remaining -= len(chunk)
                    return chunk

                response.read = interrupted
        return response

    with patch.object(device_cloud.Cloud, "request", intercept):
        sync(b)
        part = files.partial(b, key)
        check(remaining == 0 and part.stat().st_size == cutoff, "missing 10 MiB partial")
        bubble(b, sender, key, "waiting")
        sync(b)
    size = source.stat().st_size
    check(len(responses) == 2 and responses[0][0] == 0 and
          responses[1] == (cutoff, 206, f"bytes {cutoff}-{size-1}/{size}"), "Range resume not honored")
    saved(b, sender, key, source)
    check(not part.exists(), "partial retained after resume")


def transfers(gh, root, a, b, sender, peer):
    with step("3 push text, 5 MiB M4A and PNG, verify draft assets, no tags and envelope-only Git change"):
        before = tree(gh, a.read()["devices"]["pin"])
        sound = audio(root / "clip.m4a", 5 * MIB)
        png = root / "cover.png"
        png.write_bytes(PIXEL)
        item = publish(a, peer, sound, png)
        verify_cloud(gh, a, item, before)
        key, image = item["id"] + "-0", item["id"] + "-1"

    with step("4 B verifies text, scans and saves both files under 文件/Desk with matching hashes and PNG thumb"):
        sync(b)
        received = b.read()["devices"]["messages"][item["id"]]
        check(received["body"] == TEXT and received["files"] == item["files"], "received message mismatch")
        local = saved(b, sender, key, sound)
        saved(b, sender, image, png)
        thumb = bubble(b, sender, image, "saved")["thumb"]
        check(thumb and thumb.startswith("data:image/png;base64,")
              and device_thumbs._valid(base64.b64decode(thumb.split(",", 1)[1])), "missing or invalid thumbnail")

    with step("5 B flags setup.exe as risky and keeps it out of the save folder"):
        exe = root / "setup.exe"
        exe.write_bytes(os.urandom(4096))
        risky = publish(a, peer, exe)["id"] + "-0"
        sync(b)
        view = bubble(b, sender, risky, "risky")
        check(not view["local"] and not any((b.data.parent / "文件").rglob("*.exe"))
              and sha(files.partial(b, risky)) == sha(exe), "executable not held for review")

    with step("6 B local_deleted, B and sender A redownload and verify SHA-256"):
        local.unlink()
        bubble(b, sender, key, "local_deleted")
        bubble(a, peer, key, "sent")
        for store, other in ((b, sender), (a, peer)):
            files.action(CONFIG, store, key, "redownload")
            wait_downloads()
            saved(store, other, key, sound)

    with step("7 interrupt at 10 MiB, resume via HTTP 206 and verify full 20 MiB SHA-256"):
        resume(a, b, sender, peer, root)

    with step("8 A previews and confirms cloud deletion, B sees cloud_deleted with local copy intact"):
        original = local.stat()
        preview = files.delete(CONFIG, a, [key], None, False)
        check(preview["files"][0]["asset"] == item["files"][0]["asset"], "wrong deletion preview")
        check(files.delete(CONFIG, a, [key], preview["preview_hash"], True)["ok"], "delete failed")
        sync(b)
        view = bubble(b, sender, key, "cloud_deleted")
        check(view["local"] and local.stat().st_mtime_ns == original.st_mtime_ns
              and sha(local) == sha(sound), "local file changed after cloud deletion")


def remote_group(root, a, b, peer):
    """Everything real but the AI itself: opener stands for the session that would open."""
    with step("8b remote group: A creates it, B joins, B starts A's message once, the answer comes back to A"):
        folders = [root / name for name in ("desk-project", "laptop-project")]
        for folder in folders:
            folder.mkdir()
        gid = remote_groups.create(a, "Garden", str(folders[0]))["group"]
        sync(a)
        sync(b)
        remote_groups.join(b, gid, str(folders[1]))
        sync(b)
        sync(a)
        remote_groups.send(CONFIG, a, gid, peer, TEXT)
        sync(a)
        sync(b)
        started = []

        def opener(config, store, item, binding):
            started.append((item["body"], binding["folder"]))
            return dict(state="started")

        for _ in range(2):
            remote_groups.run_due(CONFIG, b, opener=opener)
        check(started == [(TEXT, str(folders[1]))], "B did not start the message exactly once in its own folder")
        sync(b)
        sync(a)
        message, = remote_groups.messages(a, gid)["messages"]
        check(message["receipt"]["state"] == "started", "A was not told that B started")
        remote_groups.answer(CONFIG, b, message["id"], "Done")
        sync(b)
        sync(a)
        rows = remote_groups.messages(a, gid)["messages"]
        check([m["body"] for m in rows] == [TEXT, "Done"] and rows[1]["answers"] == message["id"], "no answer")
        check(not remote_groups.run_due(CONFIG, a, opener=opener) and len(started) == 1, "the answer started something")


def handoff(gh, a, b, sender, peer):
    with step("9a create private " + gh.project + " with one commit on feature-x"):
        repo = json.loads(gh.create(gh.project, [
            gh.exe, "api", "user/repos", "--method", "POST", "-f", "name=" + gh.project.split("/")[1],
            "-F", "private=true", "-F", "auto_init=true"]))
        base = "repos/" + gh.project
        initial = gh.api(base + "/commits/" + repo["default_branch"])
        check(not initial["parents"], "expected the initial commit")
        project = dict(repo=gh.project, branch="feature-x", commit=initial["sha"])
        if repo["default_branch"] != project["branch"]:
            gh.api(base + "/git/refs", "--method", "POST", "-f", "ref=refs/heads/feature-x",
                   "-f", "sha=" + initial["sha"])

    body = dict(done=["Created branch"], unfinished=[], next=["Review the feature branch"], notes=[])

    def cli(*args):
        output = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(json.dumps(body))), redirect_stdout(output):
            bridge_cli.main([*args, "--json"], config=CONFIG, store=a)
        return json.loads(output.getvalue())

    def preview(commit):
        return cli("handoff", "--to", peer, "--stdin", "--repo", gh.project,
                   "--branch", project["branch"], "--commit", commit)

    with step("9b handoff rejects an unknown commit before queueing"):
        rejected = preview(secrets.token_hex(20))
        check(not rejected["ok"] and rejected["error"] == device_project.UNPUSHED, "unexpected rejection")
        check(not a.read()["outbox"] and not a.read().get("device_send_preview"), "unexpected queued task")

    with step("9c preview and confirm real commit, B receives the signed card"):
        plan = preview(project["commit"])
        card = dict(project, **body, from_ai="AI")
        check(plan["card"] == card and plan["device"]["id"] == peer, "bad preview")
        result = cli("handoff", "--confirm", plan["preview_hash"])
        check(cli("send-status", result["task_id"])["status"] == "delivered", "card not delivered")
        sync(b)
        item, = [m for m in mail.messages(b, sender)["messages"] if "card" in m]
        check(item["card"] == card and item["card_state"] == "pending", "card mismatch")

    with step("9d B continues (only the handoff folder), checks out exact commit and receives relay instructions"):
        folder = device_project.clone_folder(b, project["repo"])
        with patch.object(mail.handoff, "_open_target") as opened:
            result = change(b, "continue", id=item["id"], target="file", workspace=str(folder))
            opened.assert_called_once()
        check(result["outcome"] == "folder" and not result["queued"], "not continued as a record")
        git = gitio.Git(folder)
        check(git.text("rev-parse", "HEAD") == project["commit"], "wrong checkout")
        check(git.text("branch", "--show-current") == "handoff-" + project["commit"][:7], "wrong branch")
        record = b.read()["handoffs"][b.key("devices", item["id"])][-1]
        note = mail.handoff.note_path(b, record["note"]).read_text(encoding="utf-8")
        check("--continues " + item["id"] in note, "missing relay instructions")
        sync(b)
        check(any(m.get("card_state") == "continued" for m in mail.messages(b, sender)["messages"]), "lost state")

    with step("9e B pushes a commit and relays a --continues card back to A, A sees the chain"):
        content = base64.b64encode(b"relay\n").decode()
        pushed = gh.api(base + "/contents/RELAY.md", "--method", "PUT", "-f", "message=relay",
                        "-f", "content=" + content, "-f", "branch=" + project["branch"])
        commit = pushed["commit"]["sha"]
        relay = dict(done=["Reviewed the feature branch"], unfinished=[], next=["Merge it"], notes=[])
        output = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(json.dumps(relay))), redirect_stdout(output):
            bridge_cli.main(["handoff", "--to", sender, "--stdin", "--from-ai", "Codex",
                             "--continues", item["id"], "--repo", gh.project, "--branch", project["branch"],
                             "--commit", commit, "--json"], config=CONFIG, store=b)
        plan = json.loads(output.getvalue())
        check(plan["ok"] and plan["card"]["continues"] == item["id"], "bad relay preview")
        output = io.StringIO()
        with redirect_stdout(output):
            bridge_cli.main(["handoff", "--confirm", plan["preview_hash"], "--json"], config=CONFIG, store=b)
        sync(a)
        back, = [m for m in mail.messages(a, peer)["messages"] if m.get("card", {}).get("commit") == commit]
        check(back["card_state"] == "pending" and back["card"]["from_ai"] == "Codex", "relay card mismatch")
        check([c["id"] for c in back["chain"]] == [item["id"]] and back["chain"][0]["from_ai"] == "AI",
              "relay chain missing")


def fresh_folder(gh, root, a, b, sender, peer):
    with step("11 brand-new local folder → handoff creates private repo, pushes, B continues, B relays back"):
        folder = root / gh.fresh.split("/")[1]
        folder.mkdir()
        (folder / "note.txt").write_text("first\n")

        def runner(argv):
            if argv[1:3] == ["api", "user/repos"] and "POST" in argv:
                return gh.create(gh.fresh, argv)
            return gh.run(argv)

        def cli(store, *args):
            output = io.StringIO()
            body = dict(done=["Updated note"], unfinished=[], next=["Review note"], notes=[])
            with patch.object(sys, "stdin", io.StringIO(json.dumps(body))), redirect_stdout(output):
                code = bridge_cli.main(["handoff", "--json", *args], config=CONFIG, store=store, gh_runner=runner)
            # The fixture's repo-creation notice shares stdout; the CLI result is the last line.
            text = output.getvalue().strip().splitlines()[-1] if output.getvalue().strip() else ""
            try:
                return json.loads(text)
            except ValueError:
                raise Failure("handoff %s exit=%r output=%r" % (args[:2], code, text[-800:])) from None

        args = ("--path", str(folder), "--to", peer, "--stdin")
        check(cli(a, *args).get("needs_choice") and not (folder / ".git").exists(), "expected choice")
        plan = cli(a, *args, "--repo-mode", "new")
        check(plan["repo"] == gh.fresh and plan["private"], "unexpected target")
        check(cli(a, "--confirm", plan["preview_hash"])["status"] == "delivered", "send failed")
        sync(b)
        item, = [m for m in mail.messages(b, sender)["messages"] if m.get("card", {}).get("repo") == gh.fresh]
        cloned = device_project.suggest(CONFIG, b, device_project.coordinates(item["card"]))
        with patch.object(mail.handoff, "_open_target"):
            change(b, "continue", id=item["id"], target="file", workspace=cloned)
        check((Path(cloned) / "note.txt").read_text() == "first\n", "bad clone")
        (Path(cloned) / "note.txt").write_text("second\n")
        relay = cli(b, "--to", sender, "--stdin", "--path", cloned, "--continues", item["id"])
        check(cli(b, "--confirm", relay["preview_hash"])["status"] == "delivered", "relay failed")
        sync(a)
        check(any(m.get("card", {}).get("continues") == item["id"] for m in mail.messages(a, peer)["messages"]),
              "missing relay card")


def run(root, step11=False):
    require_opt_in()
    safe_parent(root)
    # Tools() is also constructed implicitly by Git. Keep its private HOME,
    # identity, hooks and subprocess working directory inside the disposable root.
    with patch.object(toolrun, "ROOT", root), patch.object(gitio, "HOOKS", root / "empty-hooks"), \
            patch.object(tempfile, "tempdir", str(root)), \
            patch.dict(os.environ, {key: str(root) for key in ("TMP", "TEMP", "TMPDIR", "HOME", "USERPROFILE", "CODEX_HOME", "CLAUDE_CONFIG_DIR")}):
        with step("0 prepare independent stores, check native thumbnail codec, git and logged-in gh"):
            a, b = install(root, "A"), install(root, "B")
            (root / "data").mkdir()
            (root / "data/gitconfig").write_text(
                "[user]\n\tname = Device Fixture\n\temail = device@example.invalid\n", encoding="utf-8")
            gitio.HOOKS.mkdir()
            check(device_thumbs._valid(device_thumbs._decode(PIXEL)), "desktop thumbnail codec unavailable")
            gh = GitHub()
        try:
            # Drain even a failed run's workers before deleting the repos and their local clones.
            with ThreadPoolExecutor(max_workers=2) as pool, patch.object(files, "POOL", pool):
                sender, peer = pair(gh, a, b)
                transfers(gh, root, a, b, sender, peer)
                remote_group(root, a, b, peer)
                handoff(gh, a, b, sender, peer)
                if step11:
                    fresh_folder(gh, root, a, b, sender, peer)
        finally:
            gh.cleanup()


def main():
    require_opt_in()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, default=ROOT.parent / "dot-bridge-live-tmp")
    parser.add_argument("--step11", action="store_true")
    args = parser.parse_args()
    with step("0 validate workdir and allocate a fresh sandbox"):
        parent = safe_parent(args.workdir)
        parent.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=safe_parent(parent), prefix="live-")
    root = Path(temp.name)
    try:
        run(root, args.step11)
    finally:
        with step("10 delete temporary workdir " + str(root)):
            temp.cleanup()


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit(1)
