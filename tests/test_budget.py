"""Budget: 200k in a task file. It stops further attempts, never a running agent, and never on numbers nobody has."""
import types
import unittest

from helpers import ProjectCase, mosaic
import side_by_side

load_tests = side_by_side.load_tests


class ParseBudget(unittest.TestCase):
    def test_numbers(self):
        for text, number in (("200k", 200_000), ("200K", 200_000), ("1.5M", 1_500_000), ("2m", 2_000_000), ("80000", 80_000), ("0.5k", 500),
                             (" 200k ", 200_000)):
            self.assertEqual(mosaic.parse_budget(text), number, text)
            self.assertIsInstance(mosaic.parse_budget(text), int)

    def test_unreadable(self):
        for text in ("", "0", "0k", "-5k", "many", "k", "200kb", "200k tokens please", "nan", "inf", "1.2.3M"):
            with self.assertRaises((ValueError, SystemExit), msg=repr(text)):
                mosaic.parse_budget(text)


class Budget(ProjectCase):
    def send(self, budget, *attempts):
        """Hand out a task whose agent needs (does the check pass, tokens) per attempt, and wait for its end."""
        self.agent(*[(f"Result: try {n}", good, tokens) for n, (good, tokens) in enumerate(attempts, 1)])
        self.client("send", "1", self.task_file("a", (f"Budget: {budget}\n" if budget else "") + self.CHECK))
        self.assertIsNone(self.stopped)
        return self.wait()

    def attempts(self):
        return len(self.ask.typed)

    def test_written_in_the_file(self):
        for line in ("Budget: 200k", "**Budget:** 200k", "budget: `200k`", "BUDGET: 200000"):
            self.client("send", "1", self.task_file("a", line + "\n"))
            self.assertIsNone(self.stopped, line)
            self.assertEqual(self.state("a").get("budget"), 200_000, line)

    def test_unreadable_in_the_file(self):
        for text in ("lots", "0", "-3k"):
            self.client("send", "1", self.task_file("a", f"Budget: {text}\n"))
            self.assertIsInstance(self.stopped, str, "no message")
            self.assertIn("budget", self.stopped.lower())
            self.assertEqual(self.ask.typed, [])
            self.assertEqual(self.state("a"), {})

    def test_used_up_between_attempts(self):
        out = self.send("200k", (False, 100_000), (False, 131_000), (True, 1))
        self.assertIn("=== .tasks/a.md · ex 1 · OVER BUDGET: 231k of 200k new tokens after 2 attempts, the check still fails (exit 1): "
                      "echo running; exit $(cat good)\nrunning\n--- report ---\nResult: try 2\n", out)
        state = self.state("a")
        self.assertEqual((state["state"], state["over_budget"], self.attempts()), ("failed", True, 2))
        self.wait(".tasks/a.md")
        self.assertEqual(self.attempts(), 2)

    def test_the_last_token(self):
        self.assertIn("OVER BUDGET", self.send("10k", (False, 10_000), (True, 1)))
        self.assertEqual(self.attempts(), 1)

    def test_one_token_left(self):
        self.assertIn("CHECK PASSED", self.send("10k", (False, 9_999), (True, 1)))
        self.assertEqual(self.attempts(), 2)

    def test_passed_is_passed(self):
        out = self.send("10k", (True, 50_000))
        self.assertIn("CHECK PASSED", out)
        self.assertEqual(self.state("a")["state"], "passed")

    def test_three_attempts_even_with_budget_left(self):
        out = self.send("1M", *[(False, 10)] * 8)
        self.assertIn("CHECK STILL FAILS after 3 attempts", out)
        self.assertEqual(self.attempts(), 3)
        self.assertFalse(self.state("a").get("over_budget"))

    def test_no_budget_no_limit(self):
        self.assertIn("CHECK STILL FAILS after 3 attempts", self.send(None, *[(False, 10**9)] * 8))
        self.assertEqual(self.attempts(), 3)

    def test_not_counted(self):
        """Antigravity, but its database can't be read: go on as without a budget and say so once."""
        self.ask.tool = "google"
        out = self.send("10k", *[(False, 50_000)] * 8)
        self.assertIn("CHECK STILL FAILS after 3 attempts", out)
        self.assertEqual(self.attempts(), 3)
        self.assertRegex(out, r"budget not checked: .*could not be read")
        self.assertEqual(out.count("budget not checked"), 1)
        self.assertEqual([a["tokens"] for a in self.state("a")["attempts"]], [None] * 3)

    def test_an_old_window(self):
        self.ask.unknown = {"usage"}
        self.assertIn("CHECK PASSED", self.send("10k", (False, 50_000), (True, 1)))
        self.assertEqual([a["tokens"] for a in self.state("a")["attempts"]], [None] * 2)

    def test_unknown_and_known_is_unknown(self):
        """One attempt without numbers: the sum is not known, so it must not stop the task."""
        def work(pane, text):
            self.ask.tool = "claude" if len(self.ask.typed) > 1 else "google"
            agent(pane, text)
        self.agent(("Result: 1", False, 5), ("Result: 2", False, 9_000), ("Result: 3", True, 5))
        agent, self.ask.on_type = self.ask.on_type, work
        self.client("send", "1", self.task_file("a", "Budget: 10k\n" + self.CHECK))
        self.assertIn("CHECK PASSED", self.wait())
        self.assertEqual(self.attempts(), 3)

    def test_what_was_used_before_does_not_count(self):
        self.ask.spend(500_000)
        self.clock.now += 100
        self.assertIn("CHECK PASSED", self.send("10k", (False, 100), (True, 100)))

    def test_sent_again_starts_at_zero(self):
        self.send("10k", (False, 20_000))
        self.clock.now += 100
        out = self.send("10k", (False, 100), (True, 100))
        self.assertIn("CHECK PASSED", out)
        self.assertEqual(sum(a["tokens"] for a in self.state("a")["attempts"]), 200)
        self.assertFalse(self.state("a").get("over_budget"))


class Attempts(ProjectCase):
    def test_what_is_kept(self):
        self.agent(("Result: wrong", False, 3000), ("Result: right", True, 2000))
        begin = self.clock.now
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.wait()
        first, second = self.state("a")["attempts"]
        self.assertEqual([first["result"], second["result"]], ["failed", "passed"])
        self.assertEqual([first["tokens"], second["tokens"]], [3000, 2000])
        self.assertEqual([first["models"], second["models"]], [{"claude-opus-4-5": 3000}, {"claude-opus-4-5": 2000}])
        for a in (first, second):
            self.assertEqual(a["tool"], "claude")
            self.assertGreaterEqual(a["end"], a["start"])
            self.assertAlmostEqual(a["seconds"], a["end"] - a["start"], delta=1)
        self.assertGreaterEqual(first["start"], begin)
        self.assertGreaterEqual(second["start"], first["end"] - 60)

    def test_a_late_wait_is_not_working_time(self):
        """The report came after ten seconds, somebody looked an hour later: that hour, and its tokens, are not the task's."""
        self.agent(("Result: fine", True, 1000))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.clock.now += 3600
        self.ask.spend(70_000)
        self.wait()
        attempt, = self.state("a")["attempts"]
        self.assertEqual(attempt["tokens"], 1000)
        self.assertLessEqual(attempt["seconds"], 75)

    def test_waiting_in_the_queue_is_not_working_time(self):
        self.ask.busy[1] = []
        self.agent(("Result: fine", True, 1000))
        out = self.client("send", "1", self.task_file("a", self.CHECK))
        self.assertIn("queued behind current work of ex 1", out)
        self.ask.spend(70_000)                                  # still for the work before
        self.assertIn("still under way", self.wait(timeout=5))
        self.clock.now += 1000
        begin = self.clock.now
        self.ask.free(1)
        self.wait()
        attempt, = self.state("a")["attempts"]
        self.assertEqual((attempt["start"], attempt["tokens"]), (begin, 1000))
        self.assertLessEqual(attempt["seconds"], 75)

    def test_the_next_task_in_the_pane_ends_this_one(self):
        self.agent(("Result: fine", True, 1000))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.clock.now += 5
        self.agent(("Result: fine", True, 200), name="b")
        self.client("send", "1", self.task_file("b", self.CHECK))
        self.wait()
        self.assertEqual([self.state(n)["attempts"][0]["tokens"] for n in "ab"], [1000, 200])

    def test_the_model_changes_within_an_attempt(self):
        self.agent(("Result: fine", True, 1000))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.ask.spend(500, "claude-haiku-4-5")
        self.wait()
        attempt, = self.state("a")["attempts"]
        self.assertEqual((attempt["model"], attempt["tokens"]), ("claude-haiku-4-5 + claude-opus-4-5", 1500))

    def test_the_agent_is_gone(self):
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.ask.spend(700)
        self.clock.now += 10
        self.ask.panes[1]["state"] = "idle"
        for _ in range(2):                                      # looked at twice, written once
            self.assertIn("ITS AGENT HAS EXITED", self.wait(".tasks/a.md"))
        self.assertEqual([(a["result"], a["tokens"]) for a in self.state("a")["attempts"]], [("gone", 700)])

    def test_results(self):
        self.agent(("Result: fine", True, 1))
        self.client("send", "1", self.task_file("a"))
        self.wait()
        self.assertEqual([a["result"] for a in self.state("a")["attempts"]], ["no check"])


class Warnings(ProjectCase):
    """The window says it at 80% and when the budget is used up, once each per hand-out."""

    def setUp(self):
        super().setUp()
        self.said = []
        self.window = types.SimpleNamespace(attention=self.said.append, task_warned={})

    def used(self, tokens):
        task = mosaic.Task(".tasks/a.md")
        mosaic.Mosaic.warn_task(self.window, task, {"start": self.clock.now, "tokens": tokens})

    def test_twice_at_most(self):
        self.client("send", "1", self.task_file("a", "Budget: 10k\n"))
        for tokens, said in ((0, 0), (7_999, 0), (8_000, 1), (9_999, 1), (10_000, 2), (90_000, 2)):
            self.used(tokens)
            self.assertEqual(len(self.said), said, tokens)
        self.assertEqual([p for p, _ in self.ask.typed], [1])   # nobody stops or disturbs the agent
        self.assertEqual(self.state("a")["state"], "working")

    def test_again_after_a_new_hand_out(self):
        for said in (1, 2):
            self.client("send", "1", self.task_file("a", "Budget: 10k\n"))
            self.used(20_000)
            self.used(20_000)
            self.assertEqual(len(self.said), said)
            self.clock.now += 100

    def test_nothing_to_say(self):
        self.client("send", "1", self.task_file("a", "Budget: 10k\n"))
        self.used(None)
        self.client("send", "1", self.task_file("a"))
        self.used(10**9)
        self.assertEqual(self.said, [])

    def test_earlier_attempts_count(self):
        self.agent(("Result: wrong", False, 6_000))
        self.client("send", "1", self.task_file("a", "Budget: 10k\n" + self.CHECK))
        self.assertIn("still under way", self.wait(timeout=20))
        self.used(1_000)
        self.assertEqual(self.said, [])
        self.used(2_000)
        self.assertEqual(len(self.said), 1)


if __name__ == "__main__":
    unittest.main()
