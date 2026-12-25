"""What a session is told when a letter it was given goes to another one, or comes to it again (handoff.tell_moved,
handoff._again). Fictional groups, members and sessions only."""
import contextlib
import io
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import install_snapshot
from swall import handoff, session_inbox
from tests.test_outbox import A, B
from tests.test_session_inbox import _On, event


class MovedTests(_On):
    """The bench of 2026-12-25 with real sessions: a letter explained in one session, moved to another and done there;
    told "go on" in the first, it ran the change once more and said it had done it."""

    def setUp(self):
        super().setUp()
        for name in ("first", "second", "third"):
            self.open_session(name)

    def key_of(self, session_id):
        return session_inbox.session_key(session_id)

    def open_session(self, session_id):
        session_inbox.register(self.store.data, self.work, session_id)

    def prompt(self, session_id):
        """The next prompt there. What it took in is settled at once, as the window does."""
        said = super().prompt(session_id)
        handoff.settle_sessions(self.store, self.config)
        return said

    def say(self, session_id, text):
        """A prompt in that session: what its hook prints."""
        out = io.StringIO()
        self.assertEqual(session_inbox.run(["handoff-inbox", "--repo", str(self.work)], self.store.data, stdout=out,
                                           stdin=io.TextIOWrapper(io.BytesIO(event(session_id, prompt=text)), "utf-8")), 0)
        return out.getvalue()

    def to(self, session_id, *names):
        self.running(*names, session=self.key_of(session_id))

    def moved(self, text):
        return "又转给了" in text

    def test_the_one_that_had_it_is_told_at_its_next_prompt_once_and_nobody_is_woken(self):
        self.to("first")
        self.assertFalse(self.moved(self.prompt("first")))
        self.to("second")
        self.assertEqual(session_inbox.wake(self.store.data, self.work, "first"), [])
        self.assertFalse(self.moved(self.prompt("second")))
        said = self.prompt("first")
        self.assertTrue(self.moved(said))
        self.assertIn("“second”", said)   # the start of its ID, as it has no title
        self.assertIn(str(handoff.note_path(self.store, self.records()[0]["note"])), said)
        self.assertEqual(self.prompt("first") + self.prompt("third"), "")

    def test_its_name_is_the_sessions_title(self):
        session_inbox.register(self.store.data, self.work, "second", title="测试\n提速" + "x" * 90)
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.assertIn("“测试 提速" + "x" * 54 + "…”", self.prompt("first"))
        self.prompt("second")
        self.to("third")   # and the handoff file says who had it last
        note = handoff.note_path(self.store, self.records()[-1]["note"]).read_text("utf-8")
        self.assertIn("会话“测试 提速x", note.split("\n\n")[0])

    def test_the_same_session_again_is_told_it_had_it(self):
        self.to("first")
        self.assertNotIn("就交给过你", self.prompt("first"))
        self.to("first")
        said = self.prompt("first")
        self.assertIn("就交给过你", said)
        self.assertFalse(self.moved(said))
        self.assertEqual(len(said.splitlines()), 1)

    def test_there_and_back_the_first_has_it_again_and_only_the_second_is_told(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.prompt("second")
        self.to("first")   # which has not said anything meanwhile: that it went away is not news any more
        said = self.prompt("first")
        self.assertFalse(self.moved(said))
        self.assertIn("就交给过你", said)
        self.assertIn("“first”", self.prompt("second"))

    def test_to_a_new_session(self):
        self.to("first")
        self.prompt("first")
        self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        said = self.prompt("first")
        self.assertIn("一个新开的 Claude Code CLI 会话", said)

    def test_a_session_opened_with_it_or_given_it_by_hand_is_told_too(self):
        self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        self.open_session("opened")
        self.assertEqual(self.say("opened", self.calls["launcher"].call_args.args[0][-1]), "")
        self.say("third", "看看 " + str(handoff.note_path(self.store, self.records()[0]["note"])).replace("\\", "/") + " 吧")
        time.sleep(0.02)
        self.to("second")
        self.assertTrue(self.moved(self.prompt("opened")))
        self.assertTrue(self.moved(self.prompt("third")))
        self.assertEqual(self.prompt("first"), "")
        self.prompt("second")
        # The one opened for it now names the same file as it starts: it is not told that it went elsewhere.
        real = handoff.tell_moved
        def late(*args, **kwargs):
            self.open_session("new one")
            self.say("new one", self.calls["launcher"].call_args.args[0][-1])
            return real(*args, **kwargs)
        with patch.object(handoff, "tell_moved", side_effect=late):
            self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        self.assertEqual(self.prompt("new one"), "")
        self.assertTrue(self.moved(self.prompt("second")))

    def test_it_is_remembered_when_the_session_is_recorded_again(self):
        self.to("first")
        self.prompt("first")
        self.open_session("first")   # /compact, or resumed
        self.assertEqual(len(session_inbox.given_notes(session_inbox.read(session_inbox._row(self.store.data, "first")))), 1)
        session_inbox.forget(self.store.data, "first")   # closed, and resumed later: the records know
        self.open_session("first")
        self.to("second")
        self.assertTrue(self.moved(self.prompt("first")))

    def test_where_nobody_knows_who_gets_it_nobody_is_told(self):
        self.to("first")
        self.prompt("first")
        self.api.handoff_confirm(self.preview(A)["token"], "clipboard")
        self.api.handoff_confirm(self.preview(A)["token"], "file")
        self.running(A)
        self.assertEqual(self.files(session_inbox.inbox_dir), [self.records()[-1]["delivery"]])

    def test_what_waits_to_be_told_stays_when_the_letter_only_goes_to_a_folder_or_to_whoever_speaks_next(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.prompt("second")
        self.assertTrue(self.api.handoff_confirm(self.preview(A)["token"], "file")["ok"])
        self.running(A)
        self.assertFalse(self.moved(self.prompt("third")))   # it has it now
        self.assertIn("“second”", self.prompt("first"))

    def test_the_next_to_speak_is_the_one_that_was_to_be_told(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.prompt("second")
        self.running(A)
        said = self.prompt("first")   # it has it again: not also that it went to the second
        self.assertFalse(self.moved(said))
        self.assertIn("交接单", said)

    def test_one_that_took_it_in_while_the_new_one_was_being_opened_is_told(self):
        session_inbox.register(self.store.data, self.work, "first", started=time.time() - 60)
        self.to("first")
        real = handoff.hold
        def late(*args, **kwargs):
            self.assertFalse(self.moved(super(MovedTests, self).prompt("first")))   # not settled yet
            time.sleep(0.02)
            return real(*args, **kwargs)
        with patch.object(handoff, "hold", side_effect=late):
            self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")
        self.assertIn("一个新开的 Claude Code CLI 会话", self.prompt("first"))

    def name_it(self, session_id):
        """The session is opened with the letter's handoff file, or the user pastes where it is."""
        self.say(session_id, str(handoff.note_path(self.store, handoff.note_name(self.store, self.store.handoff_path(
            next(i for i in self.store.pending() if i["filename"] == A))))))

    def test_one_nobody_watches_is_not_told(self):
        self.name_it("third")
        session_inbox.register(self.store.data, self.work, "third", opened="x", mode="bypassPermissions")
        self.to("second")
        self.assertEqual(self.files(session_inbox.inbox_dir), [self.records()[-1]["delivery"]])

    def test_one_that_was_closed_knows_of_it_once_it_is_resumed(self):
        for order in ("closed, moved, resumed", "closed, resumed, moved"):
            with self.subTest(order=order):
                self.name_it("first")
                session_inbox.forget(self.store.data, "first")
                self.assertNotIn(self.key_of("first"), session_inbox.recorded(self.store.data))
                self.assertNotIn(self.key_of("first"), [r["id"] for r in handoff.open_sessions(self.store, self.work)])
                if order.endswith("moved"):
                    self.open_session("first")
                self.to("second")
                handoff.settle_sessions(self.store, self.config)   # it is closed: this waits all the same
                self.assertFalse(self.moved(self.prompt("second")))
                self.open_session("first")
                self.assertEqual(session_inbox.ended(self.store.data), {})
                self.assertIn("“second”", self.prompt("first"))
        session_inbox.forget(self.store.data, "third")   # given nothing: nothing is kept
        self.assertEqual(session_inbox.ended(self.store.data), {})
        session_inbox.forget(self.store.data, "first")
        self.assertEqual(list(session_inbox.ended(self.store.data)), [self.key_of("first")])
        self.assertEqual(handoff.sweep(self.store, time.time() + 6 * 86400), [])
        self.assertTrue(session_inbox.ended(self.store.data))
        self.assertEqual(handoff.sweep(self.store, time.time() + 8 * 86400), [])
        self.assertEqual(session_inbox.ended(self.store.data), {})

    def test_what_it_was_given_is_written_though_the_app_has_its_record_open(self):
        real, tries = session_inbox.os.replace, []
        def busy(source, target):
            if str(target) == session_inbox._row(self.store.data, "first") and len(tries) < 2:
                tries.append(target)
                raise PermissionError(13, "open")
            return real(source, target)
        with patch.object(session_inbox.os, "replace", side_effect=busy):
            self.name_it("first")
        self.assertEqual(len(tries), 2)
        self.assertEqual(len(session_inbox.given_notes(session_inbox.recorded(self.store.data)[self.key_of("first")])), 1)

    def test_a_letter_left_for_the_session_anew_still_says_it_had_it(self):
        self.queue(B)
        self.to("first", A, B)
        self.prompt("first")
        self.to("first", A, B)
        self.to("second", B)   # A waits for the first again, in a file of its own
        self.assertIn("就交给过你", self.prompt("first"))

    def test_one_of_several_letters(self):
        self.queue(B)
        self.to("first", A, B)
        batch = handoff.note_path(self.store, self.records()[0]["note"])
        self.prompt("first")
        self.to("second", B)
        said = self.prompt("first")
        self.assertIn(f"交接单 {batch} 里的一部分信", said)
        own = handoff.note_path(self.store, self.records(B)[-1]["note"])
        self.assertIn(f"（{own}）", said)
        self.prompt("second")
        self.to("third", A, B)   # all of them: the first has both to hear of, the second one
        self.assertIn(f"交接单 {batch}）又转给了", self.prompt("first"))
        self.assertIn(f"交接单 {own}）又转给了", self.prompt("second"))

    def test_a_try_that_failed_leaves_what_was_to_be_told(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.prompt("second")
        self.calls["launcher"].side_effect = OSError("no")
        self.assertFalse(self.api.handoff_confirm(self.preview(A)["token"], "claude-cli", "new")["ok"])
        self.assertIn("“second”", self.prompt("first"))
        self.assertEqual(self.prompt("second"), "")

    def test_it_waits_for_the_next_prompt_however_long_but_not_for_ever(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.prompt("second")
        name, = self.files(session_inbox.inbox_dir)
        notices = len(self.handoff_notices())
        with patch.object(handoff, "_session_ended", return_value=False):
            handoff.settle_sessions(self.store, self.config, time.time() + 3 * 86400)
            self.assertEqual(self.files(session_inbox.inbox_dir), [name])
            handoff.settle_sessions(self.store, self.config, time.time() + 8 * 86400)
        self.assertEqual((self.files(session_inbox.inbox_dir), len(self.handoff_notices())), ([], notices))

    def test_uninstalling_takes_it_back_too_and_counts_handoffs_only(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.assertEqual(len(self.files(session_inbox.inbox_dir)), 2)   # the second's, and what the first is to be told
        out = io.StringIO()
        with patch.object(install_snapshot, "_locations") as places, contextlib.redirect_stdout(out):
            places.return_value.data_dir.return_value = self.store.data
            install_snapshot._withdraw_deliveries(self.root)
        self.assertEqual(self.files(session_inbox.inbox_dir), [])
        self.assertEqual([word for word in out.getvalue().split() if word.isdigit()], ["1"], out.getvalue())

    def test_leaving_the_group_takes_it_back(self):
        self.to("first")
        self.prompt("first")
        self.to("second")
        self.prompt("second")
        folder = Path(self.records()[0]["note"]).parent.as_posix()
        self.assertTrue(session_inbox.withdraw_folder(self.store.data, self.work, notes="handoff/" + folder))
        self.assertEqual(self.prompt("first"), "")


class NoteNameTests(unittest.TestCase):
    def test_a_prompt_names_a_handoff_file(self):
        note = "g-0123456789abcdef/" + "a1" * 12 + ".md"
        for text in (f"C:\\x y\\data\\handoff\\{note}".replace("/", "\\") + "，向用户", f"/x/data/handoff/{note} then",
                     f"看看 handoff/{note}的内容", f"Read /x/handoff/{note}."):
            self.assertEqual(session_inbox._notes({"prompt": text}, []), {note})
        for text in ("handoff/words.md", f"myhandoff/{note}", f"handoff/{note}x", f"handoff/{note}.bak", f"handoff/{'a' * 23}.md", None, 3):
            self.assertEqual(session_inbox._notes({"prompt": text}, []), set())
        self.assertEqual(session_inbox._notes({}, [{"note_in_data": "handoff/" + note}, {"note_in_data": None}, {}]), {note})


if __name__ == "__main__":
    unittest.main()
