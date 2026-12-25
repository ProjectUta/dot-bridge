"""Where a message to a remote group is, when several computers have their say at once: each in turn, some off, some
gone for good, what they push late or lost. By whatever way it goes: it is never begun twice, nobody goes on saying the
same, and one that nobody will do is shown to who wrote it."""
import contextlib
import os
import random
import time
import traceback
import unittest
from unittest.mock import patch

from swall import device_protocol as p, devices, remote_groups as groups, send
from tests.remote_world import World

WALKS = int(os.environ.get("REMOTE_WALKS") or 8)   # so many, from REMOTE_WALK on


class Walk:
    """Three computers with two sessions each, and what a user might do with them, drawn from one number."""

    def __init__(self, test, number):
        self.test, self.draw, self.world = test, random.Random(number), World(test, "ABC")
        self.world.together()
        self.listed, self.off, self.paused, self.within = set("ABC"), set(), set(), False
        self.open, self.said, self.did, self.races = {}, {}, [], 0
        self.places = [self.world.box[name].id for name in "ABC"]
        for name in "ABC":
            self.places += [self.world.session(name, name + title) for title in "12"]
            self.open.update({(name, name + title): True for title in "12"})
        self.world.fail, self.world.lost = self.trouble, lambda: self.within and self.draw.random() < 0.07

    def trouble(self, store):
        """What may happen to a push: another computer comes first, no network, or GitHub says no."""
        if not self.within:
            return
        what = self.draw.random()
        if what < 0.1:
            others = [name for name in self.on() if self.world.box[name].store is not store]
            if others:
                self.within = False
                self.world.step(self.draw.choice(others))
                self.within = True
        elif what < 0.2:
            raise RuntimeError("no network")
        elif what < 0.23:
            raise ValueError("no")

    def on(self):
        return sorted(set("ABC") - self.off)

    def user(self):
        return self.draw.choice(sorted(self.listed))

    def once(self):
        """One thing somebody does."""
        world, draw = self.world, self.draw
        what = draw.choices(("turn", "begin", "exchange", "race", "say", "order", "take", "session", "off", "pause",
                             "again", "remove"), (22, 14, 14, 6, 9, 13, 8, 5, 6, 3, 2, 1))[0]
        who = self.user()
        self.did.append((what, who))
        if what in ("turn", "begin", "exchange"):
            dict(turn=world.step, begin=world.begin, exchange=world.exchange)[what](draw.choice(self.on() or ["A"]))
        elif what == "race":
            self.race()
        elif what == "say" and world.binding(who):
            to = draw.sample(self.places, draw.choice((1, 1, 1, 2)))
            if len({target[:32] for target in to}) == len(to):
                self.say(who, to)
        elif what == "order" and world.binding(who):
            rows = [(message, to["id"]) for message in world.shown(who) for to in message["to"]]
            if rows:
                message, target = draw.choice(rows[-6:])
                do = draw.choice(("move", "move", "move", "withdraw", "open"))
                self.did.append((do, world.name(target)))
                world.order(who, message["id"], target, do, draw.choice(self.places) if do == "move" else "")
        elif what == "take":
            self.take(who)
        elif what == "session" and world.binding(who):
            title = who + draw.choice("12")
            self.open[who, title] = not self.open[who, title]
            world.session(who, title) if self.open[who, title] else world.close(who, title)
        elif what == "off":
            self.off ^= {who}
        elif what == "pause" and world.binding(who):
            self.paused ^= {who}
            world.change(who, "state", group=world.gid, state="paused" if who in self.paused else "on")
        elif what == "again" and world.binding(who):
            world.change(who, "state", group=world.gid, state="left")
            self.paused.discard(who)
            if draw.random() < 0.7:
                self.join(who)
        elif what == "again":
            self.join(who)
        elif what == "remove" and len(self.listed) > 1:
            gone = draw.choice(sorted(self.listed - {who}))
            world.remove(who, gone)
            self.listed.discard(gone)

    def join(self, who):
        world = self.world
        world.change(who, "join", group=world.gid)
        for title in "12":
            if self.open[who, who + title]:
                world.session(who, who + title)

    def race(self):
        """A message is given to another just when one has begun it and nobody knows."""
        world, draw = self.world, self.draw
        on = [name for name in self.on() if name in self.listed and world.binding(name)]
        if len(on) < 2:
            return
        there, giver = draw.sample(on, 2)
        target = draw.choice([one for one in self.places if world.name(one)[0] == there])
        message = self.say(giver, [target])
        if message is None:
            return
        world.exchange(giver)
        world.exchange(there)
        world.begin(there)
        self.take(there)
        self.races += bool(world.times(message))
        other = draw.choice([one for one in self.places if one != target])
        world.order(giver, message, target, "move", other)
        world.exchange(giver)
        if world.name(other)[0] in on:
            world.step(world.name(other)[0])
            self.take(world.name(other)[0])

    def say(self, who, to):
        try:
            message = self.world.say(who, to)
        except ValueError:
            return None   # that computer is not in the group
        self.said[message] = who, to
        return message

    def take(self, who):
        for (name, title), there in self.open.items():
            if there and name == who and self.world.binding(who):
                self.world.take(who, title)

    def check_once(self):
        for message, (_, to) in self.said.items():
            if self.world.times(message) > len(to):
                self.test.assertLessEqual(self.world.times(message), len(to) + self.unsaid(message),
                                          ("begun twice", self.did[-5:], self.world.begun[-5:]))

    def unsaid(self, message):
        """How often it was begun by a computer that was taken off the list before it could say so. Then the user may
        have it done by another: they could wait for ever for one that is gone."""
        world, count = self.world, 0
        for id, name, _ in world.begun:
            if id == message[:24] and name not in self.listed:
                raw = world.hub.trees[world.hub.head].get(
                    groups.path(world.gid, "receipts", f"{message}-{world.box[name].id}"))
                said = p.parse(raw)["states"].values() if raw else ()
                count += not any(state in ("started", "taken", "unsure") for state, *_ in said)
        return count

    def settle(self, names):
        """Nobody does anything more but these computers and the sessions there, and in the end they are quiet."""
        self.within, world = False, self.world
        for _ in range(12):
            for name in names:
                world.step(name)
                self.take(name)
            world.ahead += 40
        self.test.assertEqual(world.rounds(3, *names), 0, "commits though nobody does anything")

    def end(self, names):
        """What those who are on see of the messages they wrote, once they all have had their turns."""
        world, seen = self.world, {name: set(self.world.news(name)) for name in names}
        for name in names:
            self.test.assertNotIn(groups.BAD, world.warned(name))
        for message, (who, _) in self.said.items():
            shown = {one["id"]: one for one in world.shown(who)} if who in names else {}
            if message not in shown or shown[message]["delivery"] == "failed":
                continue   # its writer cannot see, or has been told that it did not go out
            begun = False
            for to in shown[message]["to"]:
                name, state = world.name(to["id"])[0], to["state"]
                begun = begun or state in ("started", "taken")
                if state in ("started", "taken", "withdrawn", "moved"):
                    continue
                # One that failed, and that the user has given to another since, goes there once its computer is on.
                if (to["lost"] or state == "unsure" or state == "failed" and to["order"] != "move"
                        or state == "closed" and not to["order"]):
                    self.test.assertTrue(any(key.startswith(message + "/" + to["id"]) for key in seen[who]),
                                         ("not said to its writer", world.states(who, message)))
                else:   # it still waits: only for one that is off or paused
                    self.test.assertIn(name, self.off | self.paused, world.states(who, message))
                    self.test.assertIn(name, self.listed)
            told = {name for id, name, _ in world.begun if id == message[:24]}
            if told and not begun:   # done, and the writer cannot know: only of a computer that is off or removed
                self.test.assertTrue(told & (self.off | (set("ABC") - self.listed)), world.states(who, message))

    def go(self, steps):
        self.within = True
        for number in range(steps):
            self.world.ahead += self.draw.choice((0, 5, 40))
            self.once()
            self.check_once()
            if number % 20 == 19 and self.draw.random() < 0.4:
                self.settle([name for name in self.on()])
                self.check_once()
                self.within = True
        for names in ([name for name in self.on() if name in self.listed], sorted(self.listed)):
            if set(names) == self.listed:
                self.off -= self.listed
            self.settle(names)
            self.check_once()
            self.end(names)


class RemoteCourseTests(unittest.TestCase):
    def test_whatever_happens(self):
        first, races = int(os.environ.get("REMOTE_WALK") or 1), 0
        for number in range(first, first + WALKS):
            with self.subTest(number=number):
                walk = Walk(self, number)
                try:
                    walk.go(70)
                except Exception:
                    print("walk", number, walk.did[-30:], traceback.format_exc()[-1500:])
                    raise
                finally:
                    races += walk.races
        self.assertGreater(races, WALKS // 2, "a message is hardly ever given away just when it has been begun")

    # ---- One by one

    def world(self, **options):
        world = World(self, "ABC")
        world.together(**options)
        return world, *(world.box[name].id for name in "ABC")

    def test_given_to_another_session_of_the_same_computer(self):
        world, _, b, _ = self.world()
        first, second = world.session("B", "First"), world.session("B", "Second")
        world.close("B", "First")
        message = world.say("A", [first])
        world.step(*"AABBAA")
        self.assertEqual(world.states("A", message), [("B/First", "closed", "", None, False)])
        self.assertIsNone(world.order("A", message, first, "move", second))
        world.step(*"AABBBB")
        world.take("B", "Second")
        world.step(*"BBAACC")
        self.assertEqual(world.rounds(4, *"ABC"), 0)
        self.assertEqual(world.states("A", message), [("B/First", "moved", "B/Second", "move", False),
                                                      ("B/Second", "taken", "", None, False)])
        self.assertEqual((world.times(message), world.warned("A"), world.warned("B")), (1, [], []))

    def test_the_computer_that_had_let_go_is_taken_off_the_list(self):
        world, _, b, c = self.world()
        done = world.say("A", [b])
        self.assertIsNone(world.order("A", done, b, "move", c))
        world.step(*"AABBCC")
        world.change("C", "state", group=world.gid, state="paused")
        waits = world.say("A", [b])
        self.assertIsNone(world.order("A", waits, b, "move", c))
        world.step(*"AABBCCA")
        world.ahead += groups.STARTING
        world.remove("A", "B")
        world.step(*"CCAA")
        self.assertEqual(world.states("A", waits), [("C", None, "", None, False)])
        world.change("C", "state", group=world.gid, state="on")
        world.step(*"CCAA")
        for message in (done, waits):
            self.assertEqual((world.states("A", message), world.times(message)),
                             ([("C", "started", "", None, False)], 1))
        self.assertEqual((world.rounds(4, *"AC"), world.warned("A"), world.warned("C")), (0, [], []))

    def test_the_computer_it_waits_at_never_comes_on_again(self):
        world, _, b, c = self.world()
        message = world.say("A", [b])
        world.order("A", message, b, "move", c)
        world.step(*"AACC")
        self.assertEqual((world.times(message), world.news("A")), (0, []))
        world.remove("A", "B")
        world.step(*"CCAA")
        self.assertEqual((world.states("A", message), world.times(message)), ([("C", "started", "", None, False)], 1))
        self.assertEqual(world.rounds(4, *"AC"), 0)

    def test_one_that_had_begun_keeps_it_though_it_is_taken_off_the_list(self):
        for order in ("does not go out", "is there before anybody knows"):
            with self.subTest(order):
                world, _, b, c = self.world()
                message = world.say("A", [b])
                world.exchange("A")
                world.exchange("B")
                world.begin("B")
                if order == "does not go out":
                    world.exchange("B")
                self.assertIsNone(world.order("A", message, b, "move", c))   # A does not know yet
                world.exchange("A")
                world.exchange("B")
                world.remove("C", "B")
                world.step(*"AACCAA")
                self.assertEqual(([row[:3] for row in world.states("A", message)], world.times(message)),
                                 ([("B", "started", "")], 1))
                self.assertEqual(world.order("A", message, b, "move", c), groups.BEGUN)

    def test_the_computer_it_is_given_to_is_gone(self):
        for how in ("off the list first", "off the list after", "left first", "sent straight there"):
            with self.subTest(how):
                world, a, b, c = self.world()
                message = world.say("A", [c if how == "sent straight there" else b])
                target = c if how in ("sent straight there", "off the list after") else b
                if how != "sent straight there":
                    world.order("A", message, b, "move", c)
                world.step(*"AA")
                if how == "off the list after":
                    world.step(*"BBAA")
                if how == "left first":
                    world.change("C", "state", group=world.gid, state="left")
                    world.step(*"CC")
                else:
                    world.remove("A", "C")
                world.step(*"AA")
                self.assertTrue(world.shown("A", message)["to"][-1]["lost"])   # before B says anything
                world.step(*"BBBBAA")
                self.assertTrue(world.shown("A", message)["to"][-1]["lost"])
                self.assertEqual((world.times(message), len(world.news("A"))), (0, 1))
                world.change("A", "read", group=world.gid)
                self.assertEqual(world.news("A"), [])
                self.assertIsNone(world.order("A", message, target, "move", a))
                world.step(*"AABBBBAAAA")
                self.assertEqual((world.times(message), world.begun[-1][1]), (1, "A"))
                self.assertEqual(world.rounds(4, *"AB"), 0)

    def test_nobody_does_it_and_the_user_lets_it_be(self):
        world, _, b, c = self.world()
        message = world.say("A", [c])
        world.remove("A", "C")
        world.step(*"AABB")
        self.assertEqual(len(world.news("A")), 1)
        world.order("A", message, c, "withdraw")
        world.step(*"AABB")
        self.assertEqual((world.states("A", message), world.news("A")),
                         ([("C", "withdrawn", "", "withdraw", False)], []))
        # It has only left the group, and has not said yet that it was taken back.
        world, _, b, c = self.world()
        message = world.say("A", [c])
        world.change("C", "state", group=world.gid, state="left")
        world.exchange("C")
        world.step(*"AABB")
        self.assertEqual((world.states("A", message), len(world.news("A"))), ([("C", None, "", None, True)], 1))
        world.order("A", message, c, "withdraw")
        world.step(*"AABB")
        self.assertEqual((world.states("A", message), world.news("A")), ([("C", None, "", "withdraw", False)], []))

    def test_taken_back_wherever_it_has_gone_meanwhile(self):
        world, _, b, c = self.world()
        world.change("C", "state", group=world.gid, state="paused")
        message = world.say("A", [b])
        world.order("A", message, b, "move", c)
        world.step(*"AA")
        world.step(*"BB")                                     # it has let go, and A has not seen that
        world.order("A", message, b, "withdraw")
        world.step(*"AACC")
        world.change("C", "state", group=world.gid, state="on")
        world.step(*"CCAA")
        self.assertEqual((world.states("A", message)[-1][:3], world.times(message)), (("C", "withdrawn", ""), 0))

    def test_taken_back_where_it_has_been_given_away(self):
        world, _, b, c = self.world()
        message = world.say("A", [b])
        self.assertIsNone(world.order("A", message, b, "move", c))
        world.exchange("A")
        world.remove("C", "B")
        world.step(*"CCC")                                    # C has it done, and A has not heard of any of that
        self.assertIsNone(world.order("A", message, b, "withdraw"))
        world.step(*"AACCAA")
        for name in "AC":                                     # begun is begun
            self.assertEqual(world.states(name, message), [("C", "started", "", "withdraw", False)])
        self.assertEqual((world.times(message), world.rounds(3, *"AC")), (1, 0))

    def test_given_again_to_one_that_has_joined_again(self):
        world, _, b, _ = self.world()
        first = world.session("B", "First")
        world.close("B", "First")
        message = world.say("A", [first])
        world.step(*"AABBA")
        self.assertIsNone(world.order("A", message, first, "move", b))
        world.exchange("A")
        world.change("B", "state", group=world.gid, state="left")
        world.change("B", "join", group=world.gid)
        world.step(*"BBAA")
        self.assertEqual(world.states("A", message), [("B/First", "failed", "gone", None, True)])
        self.assertIsNone(world.order("A", message, first, "move", b))
        world.step(*"AABBBBAA")
        self.assertEqual((world.times(message), world.states("A", message)[-1][:2]), (1, ("B", "started")))

    def test_what_waits_goes_back_when_who_sent_it_is_taken_off_the_list(self):
        for to in ("the session", "whichever is open"):
            with self.subTest(to):
                world, _, b, _ = self.world()
                first = world.session("B", "First")
                message = world.say("C", [first if to == "the session" else b])
                kept = world.say("A", [first if to == "the session" else b])
                world.step(*"CCAABB")
                world.remove("A", "C")
                busy = patch.object(groups.handoff, "delivery_state", return_value="busy")   # it has heard the bell
                with busy if to != "the session" else contextlib.nullcontext():
                    world.step(*"BB")
                world.take("B", "First")
                self.assertEqual((world.times(message), world.times(kept)), (0, 1))

    def test_what_waits_stays_when_a_preview_finds_a_newer_list(self):
        world, _, b, c = self.world()
        world.session("B", "First")
        message = world.say("A", [b])
        world.step(*"AAB")
        world.rename("A", "C", "Laptop")
        store = world.box["B"].store
        with patch.object(groups.handoff, "delivery_state", return_value="busy"):   # it has heard the bell
            devices.change(world.config, store, "rename", dict(id=c, name="Other"))   # its preview, closed again
            self.assertEqual(list(store.read()["devices"]["remote"]["messages"]), [message])
            world.step(*"BB")
        world.take("B", "First")
        self.assertEqual(world.begun, [(message[:24], "B", "First")])

    def test_two_computers_send_it_two_ways_at_once(self):
        world, a, b, c = self.world()
        message = world.say("A", [b])
        world.sync(*"AC")
        self.assertIsNone(world.order("A", message, b, "move", a))
        self.assertIsNone(world.order("C", message, b, "move", c))
        world.step(*"CCAA")                                   # C's is there first
        world.remove("A", "B")
        world.step(*"ACACAC")
        self.assertEqual((world.times(message), world.begun[-1][1]), (1, "C"))
        self.assertEqual(world.states("A", message), world.states("C", message))

    def at(self, seconds):
        """The time is so much later."""
        return patch.object(p, "now", lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + seconds)))

    def test_the_way_that_is_there_first_counts_whatever_the_clocks_say(self):
        world, a, b, c = self.world()
        message = world.say("A", [b])
        world.sync(*"AC")
        with self.at(-60):
            self.assertIsNone(world.order("A", message, b, "move", a))
        self.assertIsNone(world.order("C", message, b, "move", c))
        world.exchange("C")
        world.remove("A", "B")
        world.step(*"CC")
        self.assertEqual(world.begun[-1][1], "C")
        world.step(*"AAACCAA")
        self.assertEqual((world.times(message), world.rounds(3, *"AC")), (1, 0))
        self.assertEqual(world.states("A", message), world.states("C", message))

    def test_two_ways_that_are_both_there_are_read_the_same_by_all(self):
        world, a, b, c = self.world()
        messages = {name: world.say("A", [b]) for name in "AC"}   # by who is to do it
        for earlier, message in messages.items():
            for name, to in (("A", a), ("C", c)):
                with self.at(-60 if name == earlier else 0):
                    row = dict(group=world.gid, seq=900 + ord(earlier), do="move", message=message, target=b, to=to,
                               joined=world.binding(name)["joined"], **{"from": to, "at": p.now()})
                world.hub.commit({groups.path(world.gid, "orders", f"{to}-{row['seq']}"):
                                  p.canonical(p.sign(world.box[name].seed, "remote-order", row))})
        world.remove("A", "B")
        world.step(*"ACACAC")
        for name, message in messages.items():
            self.assertEqual([who for id, who, _ in world.begun if id == message[:24]], [name])
            self.assertEqual(world.states("A", message), world.states("C", message))

    def test_the_one_who_gave_it_away_is_taken_off_the_list(self):
        for first in ("C lets go", "B lets go"):
            with self.subTest(first):
                world, a, b, c = self.world()
                message = world.say("A", [b])
                world.sync(*"AC")
                self.assertIsNone(world.order("C", message, b, "move", a))
                world.step(*"CC")
                if first == "B lets go":
                    world.step(*"BB")
                world.remove("A", "C")
                world.step(*"BABABA")
                self.assertEqual(world.times(message), 1)
                self.assertEqual(world.begun[-1][1], "A" if first == "B lets go" else "B")
                self.assertEqual((world.rounds(4, *"AB"), world.warned("A")), (0, []))

    def test_a_removed_computer_says_nothing_new(self):
        world, a, b, c = self.world()
        message = world.say("A", [b])
        world.remove("A", "C")

        def put(kind, name, **row):
            row = p.sign(world.box["C"].seed, kind, dict(row, **{"group": world.gid, "from": c, "at": p.now()}))
            world.hub.commit({groups.path(world.gid, *name): p.canonical(row)})
        put("remote-order", ("orders", c + "-900"), seq=900, do="withdraw", message=message, target=b)
        put("remote-order", ("orders", c + "-901"), seq=901, do="move", message=message, target=b, to=a,
            joined=world.binding("A")["joined"])
        world.step(*"AABBAA")
        self.assertEqual((world.states("A", message), world.begun[-1][1]), ([("B", "started", "", None, False)], "B"))

    def test_a_receipt_that_is_refused_is_said_again(self):
        world, _, b, _ = self.world()
        message = world.say("A", [b])
        world.sync(*"AB")

        def refused(store):
            raise ValueError("no")
        world.step("B")
        world.fail = refused
        world.step(*"BB")
        world.fail = lambda store: None
        world.step(*"BBA")
        self.assertEqual(world.states("A", message), [("B", "started", "", None, False)])
        self.assertEqual(world.rounds(3, *"AB"), 0)

    def test_a_receipt_that_its_own_check_refuses_is_not_taken_as_said(self):
        world, _, b, _ = self.world()
        message = world.say("A", [b])
        world.sync(*"AB")
        name = groups.path(world.gid, "receipts", f"{message}-{b}")
        row = dict(group=world.gid, message=message, states={b: ["withdrawn", ""]}, **{"from": b, "at": p.now()})
        world.hub.commit({name: p.canonical(p.sign(world.box["B"].seed, "remote-receipt", row))})
        world.step("B")
        store = world.box["B"].store
        for _ in range(2):   # as if it had not seen that, and later once more: nor is it said again and again
            with store.edit() as state:
                state["devices"]["remote"]["messages"][message]["receipts"].clear()
            world.step(*"BBBB")
            task, = store.read()["outbox"].values()
            self.assertEqual((task["status"], task["envelope"]["states"]), ("failed", {b: ["started", ""]}))
        self.assertEqual(world.rounds(3, *"AB"), 0)
        with store.edit() as state:
            state["devices"]["remote"]["messages"][message]["receipts"] = {b: dict(state="withdrawn", code="")}
        for name in "AB":
            self.assertEqual(world.states(name, message), [("B", "withdrawn", "", None, False)])

    def test_what_is_there_already_is_not_pushed_again(self):
        world, _, b, _ = self.world()
        message = world.say("A", [b])
        world.step(*"AABBA")
        store = world.box["B"].store

        def again(seconds):
            """The commits it makes when it says so once more, as if it had never heard of its own receipt."""
            with store.edit() as state:
                for item in state["devices"]["remote"]["messages"].values():
                    item["receipts"].clear()
            before = world.hub.count
            with self.at(seconds):
                groups.run_due(world.config, store)
            self.assertTrue(store.read()["outbox"])
            world.step("B")
            self.assertEqual(store.read()["outbox"], {})
            return world.hub.count - before
        self.assertEqual([again(seconds) for seconds in (0, 60, 120)], [0, 0, 0])
        # The same words, but not signed by it: nobody believes them.
        name = groups.path(world.gid, "receipts", f"{message}-{b}")
        there = world.hub.trees[world.hub.head][name]
        world.hub.commit({name: p.canonical(dict(p.parse(there), sig="0" * 128))})
        self.assertEqual((again(60), again(120)), (1, 0))
        world.step("A")
        self.assertEqual(world.states("A", message), [("B", "started", "", None, False)])

    def test_what_waits_for_a_closed_session_ends_when_its_computer_leaves(self):
        for do, then in (("", "opened again"), ("open", "opened again"), ("", "joined again"), ("", "left")):
            with self.subTest(do=do, then=then):
                world, _, b, _ = self.world()
                target = world.session("B", "First")
                world.close("B", "First")
                message = world.say("A", [target])
                world.step(*"AABBA")
                self.assertEqual(world.states("A", message), [("B/First", "closed", "", None, False)])
                if do:
                    world.order("A", message, target, do)
                world.change("B", "state", group=world.gid, state="left")
                if then != "left":
                    world.change("B", "join", group=world.gid)
                if then == "opened again":
                    world.session("B", "First")
                world.step(*"AABBBBAA")
                self.assertEqual((world.states("A", message), len(world.news("A"))),
                                 ([("B/First", "failed", "left", do or None, True)], 1))
                self.assertEqual((world.times(message), world.rounds(3, *"AB")), (0, 0))

    # ---- What the user has set since

    def test_what_waits_goes_by_the_setting_there_is_when_it_is_taken(self):
        world, _, b, _ = self.world(permissions="bypassPermissions")
        world.session("B", "First")
        folder = world.binding("B")["folder"]
        for again in ("", "bypassPermissions"):
            message = world.say("A", [b])
            world.step(*"AABB")
            world.change("B", "join", group=world.gid, folder=folder, permissions=again)
            world.step("B")
            given, = groups.session_inbox.claim(world.box["B"].store.data, folder, "First")
            self.assertEqual((message[:24] in str(given), given["passes"]), (True, bool(again)))

    def test_a_session_that_asks_nothing_gets_nothing_once_the_group_asks(self):
        world, _, b, _ = self.world(permissions="bypassPermissions")
        mine = world.session("B", "First", opened="x.md", mode="bypassPermissions")
        folder = world.binding("B")["folder"]
        world.say("A", [b])
        world.step(*"AABB")
        world.take("B", "First")
        self.assertEqual(len(world.begun), 1)
        world.change("B", "join", group=world.gid, folder=folder, permissions="")
        world.say("A", [b])
        world.step(*"AABB")
        world.take("B", "First")
        self.assertEqual([title for *_, title in world.begun], ["First", ""])   # a new one, as the user has it set
        world.say("A", [mine])                                # by name it is the user's own word
        world.step(*"AABB")
        world.take("B", "First")
        self.assertEqual([title for *_, title in world.begun], ["First", "", "First"])


if __name__ == "__main__":
    unittest.main()
