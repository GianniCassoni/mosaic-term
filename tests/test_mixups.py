"""Whose tokens are these? Panes whose agent changes, exits or gets a second task, conversations that move, and two windows.

The answers come from the program's own window code (helpers.Window). Only the processes in the panes are invented.
"""
import contextlib
import json
import os
import re
import subprocess
import threading
import unittest
import uuid
from unittest import mock

from helpers import HOME, AgentPane, AgyTalk, PaneCase, Session, mosaic
import side_by_side

load_tests = side_by_side.load_tests

OPUS = "claude-opus-4-5"


class Control(PaneCase):
    """Nothing special happens: if these are red, the others say nothing."""

    def test_claude(self):
        self.one.start("claude")
        self.send(1, "a")
        self.finish(self.one, "a", 50_000, good=False)
        self.assertIn("still under way", self.wait(timeout=20))
        self.finish(self.one, "a", 700)
        self.assertIn("CHECK PASSED", self.wait())
        self.assertEqual(self.attempts("a", "tool", "model", "tokens", "result"), [("claude", OPUS, 50_000, "failed"), ("claude", OPUS, 700, "passed")])
        self.assertEqual(len(self.one.typed), 2)

    def test_antigravity_without_a_database(self):
        self.one.start("agy")
        self.send(1, "a")
        self.finish(self.one, "a")
        self.wait()
        self.assertEqual(self.attempts("a", "tool", "tokens"), [("google", None)])


class AnotherTool(PaneCase):
    """1: the tool that got the task counts, not the one that runs there when somebody looks."""

    def test_antigravity_then_claude(self):
        self.one.start("agy")
        self.send(1, "a", "Budget: 10k\n" + self.CHECK)
        self.finish(self.one, "a")
        self.later(100)
        self.one.start("claude")
        self.later(10)
        self.one.spend(5)
        out = self.wait()
        self.assertEqual(self.attempts("a", "tool", "tokens"), [("google", None)])
        self.assertIn("budget not checked", out)
        self.assertNotIn("Claude", self.client("costs"))

    def test_claude_then_something_else(self):
        for name, tool in (("a", "agy"), ("b", "vim")):
            with self.subTest(tool):
                self.one.start("claude")
                self.send(1, name)
                self.finish(self.one, name, 50_000)
                self.later(100)
                self.one.start(tool)
                self.later(10)
                self.wait()
                self.assertEqual(self.attempts(name, "tool", "model", "tokens"), [("claude", OPUS, 50_000)])

    def test_the_budget_still_holds(self):
        self.one.start("claude")
        self.send(1, "a", "Budget: 10k\n" + self.CHECK)
        self.finish(self.one, "a", 50_000, good=False)
        self.later(100)
        self.one.start("agy")
        self.later(10)
        self.assertIn("OVER BUDGET: 50k of 10k", self.wait(timeout=20))
        self.assertEqual(len(self.one.typed), 1)

    def test_changed_in_the_middle(self):
        """Half of it belongs to another agent, so nothing is said about it."""
        for name, first, then, tool in (("a", "agy", "claude", "google"), ("b", "claude", "agy", "claude")):
            with self.subTest(f"{first}, then {then}"):
                self.one.start(first)
                self.send(1, name)
                for running in (first, then):
                    if running != first:
                        self.one.start(running)
                    self.later(50)
                    if running == "claude":
                        self.one.spend(2000)
                    self.later(50)
                self.finish(self.one, name)
                self.wait()
                self.assertEqual(self.attempts(name, "tool", "tokens"), [(tool, None)])


    def test_a_program_that_is_no_agent_changes_nothing(self):
        """git or an editor in between: what Claude used is known all the same, and the budget still stops the task."""
        for name, between in (("a", "git"), ("b", "vim")):
            with self.subTest(between):
                out = self.interrupted(name, between)
                self.assertEqual(self.attempts(name, "tool", "tokens"), [("claude", 90_010)])
                self.assertIn("OVER BUDGET: 90k of 50k", out)
                self.assertEqual(len(self.typed_for(name)), 1)

    def test_another_agent_in_between_is_not_counted(self):
        out = self.interrupted("a", "agy")
        self.assertEqual(self.attempts("a", "tool", "tokens"), [("claude", None)])
        self.assertNotIn("OVER BUDGET", out)

    def interrupted(self, name, between):
        """Claude works, leaves, something else runs for a moment, and the same conversation goes on. The check fails."""
        talk = self.one.start("claude")
        self.send(1, name, "Budget: 50k\n" + self.CHECK)
        self.later(5)
        self.one.spend(90_000)
        self.later(5)
        self.one.start(between)
        self.later(3)
        self.one.start("claude", talk)
        self.finish(self.one, name, 10, good=False)
        return self.wait(f".tasks/{name}.md", timeout=20)

    def typed_for(self, name):
        return [text for text in self.one.typed if f".tasks/{name}." in text]


class Waiting(PaneCase):
    def test_the_work_before_is_not_on_its_bill(self):
        self.one.start("claude")
        self.one.set_turn("working")                            # on something else
        self.assertIn("queued behind", self.send(1, "b", "Budget: 100k\n" + self.CHECK))
        self.later(10)
        self.one.spend(150_000)
        self.later(10)
        self.one.exit()
        self.later(10)
        self.assertIn("ITS AGENT HAS EXITED", self.wait())
        self.assertEqual(self.one.typed, [])
        self.assertEqual(self.attempts("b", "tokens", "result"), [], "an attempt that never began")
        self.one.start("claude")
        self.later(1)
        self.assertEqual(len(self.one.typed), 1)
        self.finish(self.one, "b", 10_000, good=False)
        self.assertNotIn("OVER BUDGET", self.wait(timeout=20))
        self.assertEqual(self.attempts("b", "tokens", "result"), [(10_000, "failed")])
        self.assertEqual(len(self.one.typed), 2, "it was not sent back")

    def test_the_agent_exits_while_the_check_runs(self):
        talk = self.one.start("claude")
        self.send(1, "a", "Check: sleep 0.3; exit $(cat good)\n")
        self.finish(self.one, "a", 1000, good=False)
        self.clock.patient = False
        self.wait(timeout=0)
        self.assertEqual(self.state("a")["state"], "checking")
        self.clock.patient = True
        self.one.exit()
        self.wait(timeout=120)                                  # what it says is not our concern here
        self.later(30)
        self.wait(timeout=5)
        self.assertEqual(self.attempts("a", "tokens", "result"), [(1000, "failed")], "an attempt that never was")
        self.one.start("claude", talk)
        self.later(1)
        self.wait(timeout=5)
        self.assertEqual(len(self.one.typed), 2, "the retry was lost, or typed twice")
        self.assertIn("The check failed", self.one.typed[1])
        self.finish(self.one, "a", 200)
        self.assertIn("CHECK PASSED", self.wait())
        self.assertEqual(self.attempts("a", "tokens", "result"), [(1000, "failed"), (200, "passed")])
        self.assertEqual((self.state("a")["tries"], len(self.history())), (1, 1))

    def test_the_window_was_restarted(self):
        """Nobody knows any more when the text was typed. The report still says when the work was over."""
        talk = self.one.start("claude")
        self.one.set_turn("working")
        self.send(1, "a")
        self.wait(timeout=3)
        self.one.set_turn("done")
        self.later(1)
        self.assertEqual(len(self.one.typed), 1)
        self.windows.clear()
        self.ask = self.new_window()
        one = self.ask.panes[0]
        one.start("claude", talk)
        self.finish(one, "a", 1000)
        self.later(5 * 3600)
        one.spend(700_000)
        self.later(100)
        self.wait()
        (tokens, seconds), = self.attempts("a", "tokens", "seconds")
        self.assertIn(tokens, (1000, None))                     # "not counted" is honest too, 701 000 or 0 is not
        self.assertLessEqual(seconds, 90)

    def test_a_window_from_before_the_update(self):
        """It says neither when a text was typed nor what was used."""
        new = self.ask

        def old(req):
            if req["cmd"] == "usage":
                raise SystemExit("mosaic: unknown command 'usage'")
            answer = new(req)
            for info in answer.get("panes", []) + [answer.get("info", {}), answer]:
                for key in ("tasks", "sessions", "tools", "typed"):
                    info.pop(key, None)
            return answer
        self.ask = old
        self.one.start("claude")
        self.send(1, "a")
        self.finish(self.one, "a", 1000)
        self.later(5 * 3600)
        self.wait()
        (tokens, seconds), = self.attempts("a", "tokens", "seconds")
        self.assertIsNone(tokens)
        self.assertLessEqual(seconds, 90)

    def test_the_pane_is_closed_before_the_first_look(self):
        self.one.start("claude")
        self.send(1, "a")
        self.finish(self.one, "a", 1000)
        self.ask.panes.remove(self.one)
        self.wait()
        self.assertEqual(self.attempts("a", "tool", "tokens"), [("claude", 1000)])
        self.assertNotIn("unknown", self.client("costs"))


class TwoWindows(PaneCase):
    """3: pane 1 of one window is not pane 1 of the other."""

    def setUp(self):
        super().setUp()
        self.other = self.new_window()
        self.one.start("claude")
        self.other.panes[0].start("claude")
        self.later(1)

    def test_a_task_there_ends_nothing_here(self):
        here = self.ask
        self.send(1, "a")
        self.later(5)
        self.one.spend(1000)
        self.later(5)
        self.ask = self.other
        self.send(1, "b")
        self.ask = here
        self.later(60)
        self.finish(self.one, "a", 90_000)
        self.wait(".tasks/a.md")
        (tokens, seconds), = self.attempts("a", "tokens", "seconds")
        self.assertEqual(tokens, 91_000)
        self.assertGreaterEqual(seconds, 70)

    def test_collected_from_the_other_window(self):
        self.send(1, "a", "Budget: 50k\n" + self.CHECK)
        self.later(2)
        self.other.panes[0].spend(400_000)
        self.finish(self.one, "a", 1000, good=False)
        self.ask = self.other
        out = self.wait(".tasks/a.md", timeout=400)
        self.assertNotIn("OVER BUDGET", out)
        self.assertEqual(self.attempts("a", "tokens")[0], (1000,))


    def test_a_failed_task_is_only_sent_back_in_its_own_window(self):
        here, there = self.ask, self.other.panes[0]
        self.send(1, "a")
        self.finish(self.one, "a", 1000, good=False)
        self.ask = self.other
        for _ in range(2):
            out = self.wait(".tasks/a.md", timeout=20)
            self.assertEqual(there.typed, [], "a stranger got the text")
            self.assertEqual(self.state("a")["tries"], 0, "a try is used up")
            self.assertRegex(out, r"(?i)=== \.tasks/a\.md .*\n?.*window")
        self.ask = here
        self.later(5)
        self.assertIn("still under way", self.wait(".tasks/a.md", timeout=5))
        self.assertEqual(len(self.one.typed), 2)
        self.assertIn("The check failed (exit 1)", self.one.typed[1])
        self.assertEqual(self.state("a")["tries"], 1)
        self.finish(self.one, "a", 200)
        self.assertIn("CHECK PASSED", self.wait(".tasks/a.md"))
        self.assertEqual(self.attempts("a", "tokens", "result"), [(1000, "failed"), (200, "passed")])
        self.assertEqual((len(self.one.typed), there.typed, len(self.history())), (2, [], 1))


class Numbers(PaneCase):
    """A running pane keeps its number, but the number of a closed one goes to the next that is opened."""

    def test_the_pane_is_built_again(self):
        """As when a saved layout is loaded again: a new pane, the same number, the same conversation."""
        talk = self.one.start("claude")
        self.send(1, "a", "Budget: 50k\n" + self.CHECK)
        self.later(5)
        self.one.spend(90_000)
        self.later(5)
        self.ask.close(self.one)
        again = self.ask.open()
        self.assertEqual(again.idx, 0)
        again.start("claude", talk)
        self.later(5)
        self.finish(again, "a", 500, good=False)
        out = self.wait(timeout=20)
        self.assertEqual(self.attempts("a", "tokens"), [(90_500,)])
        self.assertIn("OVER BUDGET", out)
        self.assertEqual(again.typed, [])

    def test_the_neighbour_is_replaced_while_a_task_runs(self):
        self.one.start("claude")
        self.two.start("claude")
        self.later(1)
        self.send(2, "b")
        self.later(5)
        self.one.spend(7000)
        self.two.spend(1000)
        self.ask.close(self.one)
        self.later(5)
        new = self.ask.open()
        self.assertEqual([p.idx + 1 for p in self.ask.panes], [2, 1])
        new.start("claude")
        self.later(5)
        self.send(1, "a")
        self.later(1)
        new.spend(400_000)
        self.finish(self.two, "b", 30, good=False)
        self.assertIn("still under way", self.wait(".tasks/b.md", timeout=5))
        self.assertEqual((len(self.two.typed), len(new.typed)), (2, 1))
        self.finish(self.two, "b", 5)
        self.wait(".tasks/b.md")
        self.finish(new, "a", 60)
        self.wait(".tasks/a.md")
        self.assertEqual([self.attempts("b", "tokens"), self.attempts("a", "tokens")], [[(1030,), (5,)], [(400_060,)]])

    def test_a_stranger_gets_the_number_of_the_closed_pane(self):
        """What the new one used before is not on the bill of the task. (In one window the number decides who gets the retry.)"""
        self.one.start("claude")
        self.send(1, "a", "Budget: 50k\n" + self.CHECK)
        self.finish(self.one, "a", 1000, good=False)
        self.ask.close(self.one)
        new = self.ask.open()
        self.assertEqual(new.idx, 0)
        new.start("claude")
        self.later(5)
        new.spend(400_000)
        self.later(5)
        out = self.wait(timeout=20)
        self.assertNotIn("OVER BUDGET", out)
        self.assertEqual(self.attempts("a", "tokens"), [(1000,)])


class Moved(PaneCase):
    def test_its_old_conversation_gets_a_task_elsewhere(self):
        """A began in this conversation and went on in a new one. What pane 2 does with the old one doesn't end A."""
        talk = self.one.start("claude")
        self.later(1)
        self.send(1, "a", "Budget: 50k\n" + self.CHECK)
        self.later(5)
        self.one.spend(100)
        self.later(5)
        self.one.start("claude")
        self.later(5)
        self.two.start("claude", talk)
        self.later(1)
        self.send(2, "b")
        self.later(5)
        self.two.spend(7000)
        self.later(30)
        self.finish(self.one, "a", 90_000, good=False)
        out = self.wait(".tasks/a.md", timeout=20)
        (tokens, seconds), = self.attempts("a", "tokens", "seconds")
        self.assertEqual(tokens, 90_100)
        self.assertGreaterEqual(seconds, 50)
        self.assertIn("OVER BUDGET: 90k of 50k", out)

    def test_a_conversation_goes_on_in_another_pane(self):
        talk = self.one.start("claude")
        self.later(10)
        self.one.exit()
        self.two.start("claude", talk)
        self.one.start("claude")
        self.later(10)
        self.send(1, "a")
        self.send(2, "b")
        self.later(5)
        self.two.spend(50_000)
        self.finish(self.one, "a", 100)
        self.finish(self.two, "b")
        self.wait()
        self.assertEqual([self.attempts("a", "tokens"), self.attempts("b", "tokens")], [[(100,)], [(50_000,)]])


class HandedOutAgain(PaneCase):
    def test_the_lost_attempt_is_paid_too(self):
        self.one.start("claude")
        self.send(1, "a")
        self.later(5)
        self.one.spend(200_000)
        self.later(5)
        self.one.exit()
        self.later(10)
        self.assertIn("ITS AGENT HAS EXITED", self.wait())
        self.one.start("claude")
        self.later(10)
        self.send(1, "a")
        self.finish(self.one, "a", 1000)
        self.wait()
        self.assertEqual([(e["result"], [a["tokens"] for a in e["attempts"]]) for e in self.history()], [("gone", [200_000]), ("passed", [1000])])
        row = mosaic.cost_summary(mosaic.read_costs(self.root))["claude/" + OPUS]
        self.assertEqual((row["tasks"], row["passed"], row["tokens_per_passed"]), (2, 1, 201_000))

    def test_a_finished_one_is_not_written_twice(self):
        self.one.start("claude")
        for tokens in (300, 40):
            self.send(1, "a")
            self.finish(self.one, "a", tokens)
            self.wait()
            self.later(100)
        self.assertEqual([[a["tokens"] for a in e["attempts"]] for e in self.history()], [[300], [40]])


class CodexInANewFile(unittest.TestCase):
    """7: a first total that is larger than its own turn was partly used in an older file."""
    T = 1_750_000_000

    def used(self, *totals):
        talk = Session("codex")
        for n, (total, last) in enumerate(totals, 1):
            talk.codex(self.T + n, total, cached=5000, last=last)
        return mosaic.session_usage([talk.id], self.T, self.T + 100)["tokens"]

    def test_the_old_total_is_not_new(self):
        self.assertEqual(self.used((92_000, 1000), (93_000, 1000)), 2000)

    def test_a_new_conversation_counts_from_zero(self):
        self.assertEqual(self.used((1000, 1000), (3000, 2000)), 3000)
        self.assertEqual(self.used((1000, None), (3000, None)), 3000)

    def test_only_the_first_total_is_treated_so(self):
        self.assertEqual(self.used((1000, 1000), (9000, 2000)), 9000)


class KnownPart(PaneCase):
    def test_the_known_attempts_alone_are_over(self):
        talk = self.one.start("claude")
        os.remove(talk.path)                                    # no file yet: the first attempt can't be counted
        self.send(1, "a", "Budget: 100k\n" + self.CHECK)
        self.finish(self.one, "a", good=False)
        self.assertIn("still under way", self.wait(timeout=20))
        self.finish(self.one, "a", 300_000, good=False)
        out = self.wait(timeout=20)
        self.assertEqual(self.attempts("a", "tokens"), [(None,), (300_000,)])
        self.assertIn("OVER BUDGET: at least 300k of 100k new tokens after 2 attempts", out)
        self.assertEqual(len(self.one.typed), 2)
        row, = mosaic.cost_summary(mosaic.read_costs(self.root)).values()
        self.assertEqual(row["uncounted"], 1)                   # for the costs, half known stays unknown


class OddData(PaneCase):
    """10: one damaged thing must not stop a command for all the others."""

    def finished(self, name):
        self.one.start("claude")
        self.send(1, name)
        self.finish(self.one, name, 1000)
        self.wait()

    def test_a_huge_number_in_the_history(self):
        self.finished("a")
        with open(".mosaic/costs.jsonl") as f:
            line = f.read()
        with open(".mosaic/costs.jsonl", "a") as f:
            f.write(re.sub(r'"seconds": [\d.]+', '"seconds": ' + "9" * 400, line).replace("a.md", "odd.md"))
        self.assertIn(".tasks/a.md", self.client("costs"))

    def test_damaged_attempts_in_a_state(self):
        for attempts, now in ((None, "passed"), ([None], "passed"), (7, "passed"), ({"start": 1}, "passed"), ([{"tokens": 5}], "working")):
            with self.subTest(attempts=attempts):
                self.finished("a")
                self.finished("b")
                path = mosaic.Task(".tasks/b.md").file("json")
                with open(path) as f:
                    state = json.load(f)
                with open(path, "w") as f:
                    json.dump(dict(state, attempts=attempts, state=now), f)
                self.assertIn(".tasks/a.md", self.client("list"))

    def test_words_instead_of_numbers(self):
        for odd in ("many", [1], {"n": 1}):
            with self.subTest(odd=odd):
                talk = Session()
                talk.claude(1_750_000_001, new=100)
                talk.claude(1_750_000_002, new=odd)
                talk.claude(1_750_000_003, new=20)
                for start, end, tokens in ((0, 100, None), (0, 1.5, 100), (2.5, 100, 20)):
                    self.assertEqual(mosaic.session_usage([talk.id], 1_750_000_000 + start, 1_750_000_000 + end)["tokens"], tokens)

    def test_a_link_instead_of_the_lock(self):
        victim = self.write("victim.txt", "precious\n")
        self.one.start("claude")
        path = self.task_file("a")
        lock = mosaic.Task(path).file("lock")
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        os.symlink(victim, lock)
        with contextlib.suppress(OSError):                      # it may refuse to work with such a file
            self.client("send", "1", path)
        with open(victim) as f:
            self.assertEqual(f.read(), "precious\n")


class OneBadFile(PaneCase):
    """A conversation that can't be read is unknown. The other panes, and with them the total budget, go on counting."""

    def goes_on(self, spoil):
        """The first pane's conversation gets spoiled; the second pane, a Claude, must be counted before and after."""
        self.two.start("claude")
        self.two.spend(1000)
        for _ in range(3):                                      # the first look only finds the conversation of agy
            self.later(1)
        self.assertIn(self.one.talk.path, self.ask.tokens.files)
        before = self.ask.tokens.used()
        self.ask.budget = before + 1200
        self.assertFalse(self.ask.over_budget())
        spoil()
        for n in range(1, 4):                                   # not only the first look at it
            self.two.spend(500)
            self.later(10)
            self.assertGreaterEqual(self.ask.tokens.used() - before, 500 * n - 100, f"look {n}: the count stands still")
        self.assertTrue(self.ask.over_budget(), "the total budget no longer stops new tasks")

    def agy(self):
        talk = AgyTalk(HOME)
        self.addCleanup(talk.close)
        self.one.start("agy", talk)
        talk.call(self.clock.now, new=100)
        return talk

    def test_the_only_call_loses_its_time(self):
        for how in ("DELETE FROM steps", "UPDATE steps SET metadata = NULL"):
            with self.subTest(how):
                talk = self.agy()
                self.goes_on(lambda talk=talk, how=how: talk.db.execute(how))
                talk.call(self.clock.now, new=7)                # and when it has new calls
                before = self.ask.tokens.used()
                self.two.spend(9000)
                self.later(10)
                self.assertGreaterEqual(self.ask.tokens.used() - before, 8900)
                self.assertIsNone(mosaic.session_usage([talk.id], 0, self.clock.now + 1)["tokens"])

    def test_deep_brackets_in_a_session_file(self):
        talk = self.one.start("claude")
        self.one.spend(100)
        self.goes_on(lambda: talk.raw('{"usage": ' + "[" * 100_000 + "\n"))

    def test_any_error(self):
        """Whatever goes wrong in one file: here an error that nobody has thought of."""
        for tool, reader in (("claude", mosaic.SessionLog), ("agy", mosaic.AgyLog)):
            with self.subTest(tool):
                talk = self.agy() if tool == "agy" else self.one.start(tool)
                real = reader.read

                def read(log, path, real=real, talk=talk):
                    if path == talk.path:
                        raise ZeroDivisionError("nobody has thought of this")
                    return real(log, path)
                patch = mock.patch.object(reader, "read", read)
                self.addCleanup(patch.stop)
                self.goes_on(patch.start)
                self.assertIsNone(mosaic.session_usage([talk.id], 0, self.clock.now + 1)["tokens"])
                patch.stop()


class Freeze(PaneCase):
    def test_no_look_at_all_processes_in_the_windows_thread(self):
        """A Codex or agy whose session file is not there yet: finding it may take long, and meanwhile nothing could be drawn."""
        for tool in ("codex", "agy"):
            with self.subTest(tool):
                self.look_around(tool)

    def look_around(self, tool):
        self.one.start(tool)
        AgentPane.codex.pop(self.one.pid, None)
        found, looked = {n: getattr(os, n) for n in ("listdir", "scandir")}, []

        def spy(name):
            def look(path="."):
                if str(path).rstrip("/") == "/proc":
                    looked.append(threading.current_thread() is threading.main_thread())
                return found[name](path)
            return look
        slow, run = [], subprocess.run

        def ask_the_system(*args, **options):                   # on a Mac, where lsof takes up to seconds
            if "lsof" in str((*args, options.get("args"))):
                slow.append(threading.current_thread() is threading.main_thread())
            return run(*args, **options)
        with mock.patch.multiple(os, listdir=spy("listdir"), scandir=spy("scandir")), mock.patch.object(subprocess, "run", ask_the_system):
            self.send(1, "a")
            for _ in range(3):
                self.later(10)
            self.ask({"cmd": "status"})
            self.ask({"cmd": "usage", "pane": "1", "start": self.clock.now - 10, "end": self.clock.now, "sessions": [str(uuid.uuid4())]})
        self.assertEqual(looked.count(True), 0, "times that the window's thread read all of /proc")
        self.assertEqual(slow.count(True), 0, "times that the window's thread waited for lsof")


if __name__ == "__main__":
    unittest.main()
