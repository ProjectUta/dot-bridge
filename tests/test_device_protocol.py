import hashlib
import hmac
import json
import os
import secrets
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from swall import device_mail, device_protocol as p, device_repo
from swall.state import Store


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(tmp.name)
        self.me = p.new_identity(self.store, "Desk")
        self.seed = p.load_seed(self.store, self.me)
        self.first = p.Roster().record(self.seed, self.me["id"], "genesis", self.me)
        self.raw = p.canonical(self.first) + b"\n"

    def test_unknown_markers_and_noncanonical_records(self):
        self.assertTrue(device_repo.marker(json.dumps(device_repo.MARKER).encode()))
        for raw in (b'{"kind":"dot-bridge-devices","version":true}',
                    b'{"kind":"dot-bridge-devices","version":2}',
                    b'{"kind":"dot-bridge-devices","version":1,"version":1}'):
            self.assertFalse(device_repo.marker(raw))
        with self.assertRaises(p.InvalidRoster):
            p.fold(b" " + self.raw)
        with self.assertRaises(p.InvalidRoster):
            p.fold(self.raw.rstrip())

    def test_signed_extra_fields_unknown_sender_and_forged_receipt_are_dropped(self):
        peer = p.new_identity(self.store, "Notebook")
        roster = p.fold(self.raw)
        roster.append(p.canonical(roster.record(self.seed, self.me["id"], "add", dict(peer, request="1"*64))))
        draft = {"from": self.me["id"], "to": peer["id"], "at": p.now(), "seq": 1,
                 "body": "Hello"}
        valid = p.sign(self.seed, "letter", draft)
        message_id = p.digest(p.canonical(valid))
        # A sender cannot acknowledge its own message on behalf of the recipient.
        forged = p.sign(self.seed, "receipt", {"from": peer["id"], "to": self.me["id"],
                                              "at": p.now(), "message": message_id})
        letters = [valid, p.sign(self.seed, "letter", dict(draft, seq=2, extra=True)),
                   p.sign(self.seed, "letter", {**draft, "from": "0"*32, "seq": 3}), dict(draft, seq=4)]
        blobs = {}

        def entry(row):
            raw = p.canonical(row)
            oid = p.digest(raw)
            blobs[oid] = raw
            return b"100644", len(raw), oid

        trees = {device_repo.LETTERS: {device_mail.filename(row): entry(row) for row in letters},
                 device_repo.RECEIPTS: {message_id + ".json": entry(forged)}}
        git = Mock()
        git.blobs.return_value = blobs
        snap = device_repo.Snapshot(git, "revision", b"", roster, status="active", directories=trees)
        data = dict(repo=dict(me=peer["id"], key="Fern/dot-bridge-devices"))
        messages = device_mail.collect(dict(max_letter_bytes=65536), data, snap)
        self.assertEqual(list(messages), [message_id])
        self.assertFalse(messages[message_id]["read"])
        self.assertEqual(set(snap.notices), {device_mail.BAD, "已忽略无法核对的回执"})

    def test_storage(self):
        path = self.store.data / ("device-key-" + self.me["id"]) / "seed"
        self.assertEqual(path.read_bytes(), self.seed)
        if os.name != "nt":
            for target in [path, path.parent]:
                self.assertFalse(target.stat().st_mode & 0o077)
        self.assertNotIn(self.seed.hex(), json.dumps(self.store.read()))

    def test_pair_and_domain(self):
        request = p.sign(self.seed, "request", dict(self.me, at=p.now(), nonce=secrets.token_hex(16)))
        with self.assertRaises(ValueError):
            p.verify(self.me["public"], "log", request)

        nonce, value = "0f" * 16, dict(name="Notebook", n=1)
        key = hashlib.scrypt(b"7K3MQ9TX", salt=bytes.fromhex(nonce), n=32768, r=8, p=1, maxmem=2 ** 26, dklen=32)
        self.assertEqual(p.pairing_key("7K3MQ9TX", nonce), key)
        for purpose in ("pair-new", "pair-old"):
            message = b"dot-bridge-devices/v1/" + purpose.encode() + b'\n{"n":1,"name":"Notebook"}'
            self.assertEqual(p.prove(key, purpose, value), hmac.new(key, message, hashlib.sha256).hexdigest())
            self.assertTrue(p.proves(key, purpose, value, p.prove(key, purpose, value)))
            for bad in (p.prove(key, "pair-", value), p.prove(key, purpose, dict(value, n=2)), "0" * 64, "", None, 1,
                        p.prove(p.pairing_key("7K3MQ9TY", nonce), purpose, value),
                        p.prove(p.pairing_key("7K3MQ9TX", "1f" * 16), purpose, value)):
                self.assertFalse(p.proves(key, purpose, value, bad), bad)

    def test_a_code_as_it_may_be_typed(self):
        self.assertEqual((len(set(p.CODE)), set("ILOU") & set(p.CODE)), (32, set()))
        made = {p.new_code() for _ in range(200)}
        self.assertEqual(len(made), 200)
        self.assertEqual({len(code) for code in made}, {8})
        self.assertGreater(len(set("".join(made))), 28)
        for code in made:
            self.assertEqual(p.typed_code(p.shown_code(code)), code)
        for text in ("70KM 11TX", " 7okm-ilTx", "\uff17\uff2f\uff2b\uff2d\u3000\uff11\uff29\uff34\uff38", "7 0 K M 1 1 T X"):
            self.assertEqual(p.typed_code(text), "70KM11TX", text)
        for text in ("", "7K3M Q9T", "7K3M Q9TXX", "7K3M Q9TU", "7K3M Q9T\u4e00", None, 73739999, ["7K3MQ9TX"],
                     " " * 101 + "7K3MQ9TX"):
            with self.subTest(text), self.assertRaisesRegex(ValueError, p.WRONG_CODE):
                p.typed_code(text)

    def test_cached_signature_is_bound_to_exact_bytes_domain_and_signer(self):
        peer = p.new_identity(self.store, "Notebook")
        signed = p.sign(self.seed, "letter", {"body": "Check"})
        for _ in range(2):
            p.verify(self.me["public"], "letter", signed)
        for public, kind, row in ((peer["public"], "letter", signed), (self.me["public"], "log", signed),
                                  (self.me["public"], "letter", dict(signed, body="Changed")),
                                  (self.me["public"], "letter", dict(signed, sig="0" * 128))):
            with self.assertRaises(ValueError):
                p.verify(public, kind, row)

    def test_ref_probe_checks_only_the_bound_branch(self):
        repo = dict(key="Fern/dot-bridge-devices", branch="shared/notes")
        previous = dict(repo=repo, pin="a"*40)
        result = dict(ref="refs/heads/shared/notes", object=dict(type="commit", sha="a"*40))
        runner = Mock(return_value=json.dumps(result))
        self.assertFalse(device_repo.changed({}, previous, runner))
        runner.assert_called_once_with(["gh", "api", "repos/Fern/dot-bridge-devices/git/ref/heads/shared/notes"])
        result["object"]["sha"] = "b"*40
        runner.return_value = json.dumps(result)
        self.assertTrue(device_repo.changed({}, previous, runner))
        runner.return_value = json.dumps(dict(result, ref="refs/heads/other"))
        with self.assertRaises(ValueError):
            device_repo.changed({}, previous, runner)

    def test_ref_probe_waits_for_a_busy_computer(self):
        # 7 to 18 s were measured for one probe while the computer was busy.
        previous = dict(repo=dict(key="Fern/dot-bridge-devices", branch="main"), pin="a"*40)
        found = json.dumps(dict(ref="refs/heads/main", object=dict(type="commit", sha="b"*40))).encode()

        def run(tools, name, args, *, timeout, **more):
            if timeout < 20:
                raise TimeoutError
            return SimpleNamespace(returncode=0, stdout=found, stderr=b"")

        with patch("swall.toolrun.Tools.run", run), patch("swall.toolrun.Tools.path", return_value="gh"):
            self.assertTrue(device_repo.changed({}, previous))

    def test_prefix_and_rewrite(self):
        roster = p.fold(self.raw)
        fields = dict(id=self.me["id"], name="Room")
        row = roster.record(self.seed, self.me["id"], "rename", fields)
        extended = self.raw + p.canonical(row) + b"\n"
        tail = p.fold(extended, roster.tail).tail
        with self.assertRaises(p.InvalidRoster) as fork:
            p.fold(self.raw, tail)
        self.assertIsNone(fork.exception.prefix)
        for patch in [dict(seq=True), dict(seq=3), dict(prev=""), dict(sig=""), dict(name="")]:
            altered = dict(row, **patch)
            if "sig" not in patch:
                del altered["sig"]
                altered = p.sign(self.seed, "log", altered)
            with self.assertRaises(p.InvalidRoster) as error:
                p.fold(self.raw + p.canonical(altered) + b"\n", roster.tail)
            self.assertEqual(error.exception.prefix.members[self.me["id"]], self.me)
