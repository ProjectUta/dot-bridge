"""Where a message to a remote group is, when several computers have their say at once: each in turn, some off, some
gone for good, what they push late or lost. By whatever way it goes: it is never begun twice, nobody goes on saying the
same, and one that nobody will do is shown to who wrote it."""
import os
import random
import traceback
import unittest

from swall import device_protocol as p, remote_groups as groups, send
from tests.remote_world import World

WALKS = int(os.environ.get("REMOTE_WALKS") or 8)   # so many, from REMOTE_WALK on


class Walk:
    """Three computers with two sessions each, and what a user might do with them, drawn from one number."""

    def __init__(self, test, number):
        self.test, self.draw, self.world = test, random.Random(number), World(test, "ABC")
        self.world.together()
        self.listed, self.off, self.paused, self.within = set("ABC"), set(), set(), False
        self.open, self.said, self.did = {}, {}, []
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
        what = draw.choices(("turn", "say", "order", "take", "session", "off", "pause", "again", "remove"),
                            (50, 9, 13, 8, 5, 6, 3, 2, 1))[0]
        who = self.user()
        self.did.append((what, who))
        if what == "turn":
            world.step(draw.choice(self.on() or ["A"]))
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

    def say(self, who, to):
        try:
            self.said[self.world.say(who, to)] = who, to
        except ValueError:
            pass   # that computer is not in the group

    def take(self, who):
        for (name, title), there in self.open.items():
            if there and name == who and self.world.binding(who):
                self.world.take(who, title)

    def check_once(self):
        for message, (_, to) in self.said.items():
            self.test.assertLessEqual(self.world.times(message), len(to), "begun twice")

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
        first = int(os.environ.get("REMOTE_WALK") or 1)
        for number in range(first, first + WALKS):
            with self.subTest(number=number):
                walk = Walk(self, number)
                try:
                    walk.go(70)
                except Exception:
                    print("walk", number, walk.did[-30:], traceback.format_exc()[-1500:])
                    raise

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
        world, _, b, c = self.world()
        message = world.say("A", [b])
        world.step(*"AABB")
        world.order("A", message, b, "move", c)               # A does not know yet
        world.remove("C", "B")
        world.step(*"AACCAA")
        self.assertEqual((world.states("A", message), world.times(message)), ([("B", "started", "", None, False)], 1))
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
        # Its own check says no: it is not said again and again, nor taken as said.
        message = world.say("A", [b])
        world.sync(*"AB")
        name = groups.path(world.gid, "receipts", f"{message}-{b}")
        row = dict(group=world.gid, message=message, states={b: ["withdrawn", ""]}, **{"from": b, "at": p.now()})
        world.hub.commit({name: p.canonical(p.sign(world.box["B"].seed, "remote-receipt", row))})
        world.step(*"B")
        with world.box["B"].store.edit() as state:
            state["devices"]["remote"]["messages"][message]["receipts"].clear()
        world.step(*"BBBB")
        self.assertEqual(world.rounds(3, *"AB"), 0)

    def test_what_is_there_already_is_not_pushed_again(self):
        world, _, b, _ = self.world()
        world.say("A", [b])
        world.step(*"AABBA")
        store = world.box["B"].store
        for _ in range(3):
            with store.edit() as state:   # as if it had never heard of its own receipt
                for item in state["devices"]["remote"]["messages"].values():
                    item["receipts"].clear()
            before = world.hub.count
            groups.run_due(world.config, store)
            self.assertTrue(store.read()["outbox"])
            world.step("B")
            self.assertEqual((world.hub.count, store.read()["outbox"]), (before, {}))

    def test_what_waits_for_a_closed_session_ends_when_its_computer_leaves(self):
        for do in ("", "open"):
            with self.subTest(do):
                world, _, b, _ = self.world()
                target = world.session("B", "First")
                world.close("B", "First")
                message = world.say("A", [target])
                world.step(*"AABBA")
                self.assertEqual(world.states("A", message), [("B/First", "closed", "", None, False)])
                if do:
                    world.order("A", message, target, do)
                world.change("B", "state", group=world.gid, state="left")
                world.change("B", "join", group=world.gid)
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
