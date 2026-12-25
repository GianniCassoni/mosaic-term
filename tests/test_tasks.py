"""The life of a task: handed out, checked, sent back, passed or stopped. Task files without a budget behave as they always did."""
import contextlib
import io
import json
import os
import re
import threading
import unittest

from helpers import ProjectCase, mosaic
import side_by_side

load_tests = side_by_side.load_tests

FIRST = ("Read .tasks/a.md and do it. Run mosaic memory first. When finished, write a report of at most 30 lines to .tasks/a.done.md: "
         "Result, Files changed, Checks run, Not verified, Open problems. Then stop.")


class OldTaskFiles(ProjectCase):
    """Texts and states, word for word as before budgets and costs came."""

    def test_handing_out(self):
        path = self.task_file("a", "Files: src/a.py, src/b/*\n**Check:** `pytest -q`\n")
        self.assertEqual(self.client("send", "1", path), ".tasks/a.md: sent to ex 1 (check: pytest -q)\n")
        self.assertEqual(self.ask.typed, [(1, FIRST + " Your work is accepted when this succeeds: pytest -q")])
        expected = {"path": os.path.join(self.root, path), "pane": 1, "who": "ex 1", "cwd": self.root, "files": ["src/a.py", "src/b/*"],
                    "check": "pytest -q", "freeze": [], "after": [], "tries": 0, "sent": self.clock.now, "by": "", "state": "working",
                    "inbox": None, "frozen": {}, "nudged": False}
        state = self.state("a")
        self.assertEqual({k: state.get(k, "missing") for k in expected}, expected)
        self.assertFalse(state.get("budget"))

    def test_only_a_report(self):
        self.client("send", "1", self.task_file("a"))
        self.assertEqual(self.ask.typed, [(1, FIRST)])
        self.report("a", "Result: fine")
        self.assertEqual(self.wait(), "=== .tasks/a.md · ex 1 · REPORTED (no check defined)\nResult: fine\n\n")
        self.assertEqual(self.state("a")["state"], "reported")
        self.assertEqual(self.wait(), "no open tasks\n")
        self.assertEqual(self.wait(".tasks/a.md"), "=== .tasks/a.md · ex 1 · REPORTED (shown before)\nreport: .tasks/a.done.md\n\n")

    def test_passes_at_once(self):
        self.agent(("Result: right", True))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.assertEqual(self.wait(), "=== .tasks/a.md · ex 1 · CHECK PASSED: echo running; exit $(cat good)\nResult: right\n\n")
        self.assertEqual((self.state("a")["state"], self.state("a")["tries"]), ("passed", 0))
        self.assertEqual(len(self.ask.typed), 1)

    def test_fails_then_passes(self):
        self.agent(("Result: wrong", False), ("Result: right", True))
        work, logs = self.ask.on_type, []

        def read_the_log(pane, text):
            """As the agent can, at the moment it is told."""
            for log in re.findall(r"full output: (\S+) ", text):
                with open(log) as f:
                    logs.append((log, f.read()))
            work(pane, text)
        self.ask.on_type = read_the_log
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.assertEqual(self.wait(), "=== .tasks/a.md · ex 1 · CHECK PASSED: echo running; exit $(cat good)\nResult: right\n\n")
        (log, output), = logs
        self.assertEqual(output, "running\n")
        self.assertEqual(self.ask.typed[1:], [(1, "The check failed (exit 1): echo running; exit $(cat good) -- last lines: running "
                                                  f"-- full output: {log} . Fix the cause, then write {self.root}/.tasks/a.done.md again.")])
        self.assertEqual((self.state("a")["state"], self.state("a")["tries"]), ("passed", 1))
        with open(".tasks/a.previous.done.md") as f:
            self.assertEqual(f.read(), "Result: wrong")

    def test_three_attempts_and_never_more(self):
        self.agent(*[(f"Result: try {n}", False) for n in range(1, 9)])
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.assertEqual(self.wait(), "=== .tasks/a.md · ex 1 · CHECK STILL FAILS after 3 attempts (exit 1): echo running; exit $(cat good)\n"
                                      "running\n--- report ---\nResult: try 3\n"
                                      "If you know why: mosaic failures add 'tried … | why … | .tasks/a.done.md'\n\n")
        self.assertEqual((self.state("a")["state"], self.state("a")["tries"]), ("failed", 2))
        for _ in range(3):                                      # nor when somebody waits for it again
            self.wait(".tasks/a.md")
        self.assertEqual([pane for pane, _ in self.ask.typed], [1, 1, 1])
        self.assertEqual({r["cmd"] for r in self.ask.asked} - {"pane", "budget", "prepare", "send", "inbox", "status", "check_ok", "usage"}, set())

    def test_list(self):
        self.agent(("Result: wrong", False), ("Result: right", True))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.wait()
        self.ask.on_type = None
        self.client("send", "2", self.task_file("b"))
        lines = self.client("list").splitlines()
        self.assertTrue(lines[0].startswith("passed    ex 1         .tasks/a.md   [echo running; exit $(cat good), retry 1]"), lines[0])
        self.assertTrue(lines[1].startswith("working   ex 2         .tasks/b.md"), lines[1])

    def test_check_not_allowed(self):
        self.agent(("Result: fine", True))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.ask.check_answer = "ask"                           # the question is still open: wait, run nothing
        self.assertIn("still under way: .tasks/a.md (working)", self.wait(timeout=5))
        self.assertEqual(self.stopped, 2)
        self.ask.check_answer = "no"
        self.assertIn("REPORTED (the user did not allow the check: verify it yourself)\nResult: fine", self.wait())
        self.assertFalse(os.path.exists(mosaic.Task(".tasks/a.md").file("log")))

    def test_frozen_files(self):
        self.write("test_x.py", "assert 1")
        self.client("send", "1", self.task_file("a", "Freeze: test_x.py\n" + self.CHECK))
        self.assertIn("Don't edit the frozen files", self.ask.typed[0][1])
        self.report("a")
        self.write("test_x.py", "pass")
        self.assertIn("REJECTED: FROZEN FILES WERE CHANGED\ntest_x.py\n", self.wait())
        self.assertEqual(self.state("a")["state"], "failed")

    def test_the_total_budget_stops_new_work(self):
        self.ask.over = True
        self.client("send", "1", self.task_file("a"))
        self.assertIn("the token budget is used up", str(self.stopped))
        self.assertEqual(self.ask.typed, [])

    def test_an_old_window(self):
        """A window opened before an update knows fewer commands; the tasks go on."""
        self.ask.unknown = {"budget", "prepare", "usage"}
        self.agent(("Result: wrong", False), ("Result: right", True))
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.assertIn("CHECK PASSED", self.wait())


class QuietPanes(ProjectCase):
    """No report comes."""

    def setUp(self):
        super().setUp()
        self.client("send", "1", self.task_file("a"))
        self.pane = self.ask.panes[1]

    def test_reminded_once(self):
        self.pane.update(turn="done", team_quiet=60)
        self.clock.now += 30
        out = self.wait()
        self.assertEqual(len(self.ask.typed), 2)
        self.assertIn("You stopped, but", self.ask.typed[1][1])
        self.assertIn("NO REPORT, PANE IS QUIET", out)
        self.assertEqual(self.state("a")["state"], "working")

    def test_agent_has_exited(self):
        self.pane["state"] = "idle"
        self.clock.now += 6
        self.assertIn("ITS AGENT HAS EXITED", self.wait())

    def test_pane_is_gone(self):
        del self.ask.panes[1]
        self.assertIn("ITS PANE IS GONE", self.wait())

    def test_waits_for_approval(self):
        self.pane.update(turn="approval", turn_at=self.clock.now)
        self.assertIn("still under way", self.wait(timeout=20))
        self.assertIn("WAITS FOR THE USER'S APPROVAL", self.wait())


class Order(ProjectCase):
    """Files: and After:."""

    def test_the_same_files(self):
        self.client("send", "1", self.task_file("a", "Files: src/\n"))
        b = self.task_file("b", "Files: src/x.py\n")
        self.client("send", "2", b)
        self.assertIn("src/x.py already belongs to .tasks/a.md (ex 1)", str(self.stopped))
        self.assertEqual(self.state("b"), {})
        self.client("send", "2", b, "--force")
        self.assertIsNone(self.stopped)
        self.client("send", "2", self.task_file("c", "Files: other.py\n"))
        self.assertIsNone(self.stopped)

    def test_after_a_finished_task(self):
        self.client("send", "1", self.task_file("a", "Files: src/\n"))
        out = self.client("send", "2", self.task_file("b", "After: a.md\nFiles: src/\n"))
        self.assertEqual(out, ".tasks/b.md: will go to ex 2 after a.md (run mosaic task wait)\n")
        self.assertEqual(len(self.ask.typed), 1)
        self.report("a")
        self.wait(".tasks/a.md")
        self.assertIn("still under way", self.wait(timeout=3))
        self.assertEqual([pane for pane, _ in self.ask.typed], [1, 2])
        self.assertIn("It builds on the results in .tasks/a.done.md.", self.ask.typed[1][1])

    def after_a_failure(self):
        self.client("send", "2", self.task_file("b", "After: a.md\n"))
        self.wait(".tasks/a.md")
        self.assertEqual(self.state("a")["state"], "failed")
        out = self.wait(".tasks/b.md")
        self.assertIn("=== .tasks/b.md · ex 2 · NOT STARTED\nit waits for .tasks/a.md, which failed.", out)
        self.assertEqual({pane for pane, _ in self.ask.typed}, {1})

    def test_after_a_failed_task(self):
        self.agent(*[("Result: wrong", False)] * 3)
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.after_a_failure()

    def test_after_a_task_over_its_budget(self):
        self.agent(*[("Result: wrong", False, 2000)] * 3)
        self.client("send", "1", self.task_file("a", "Budget: 1k\n" + self.CHECK))
        self.after_a_failure()
        self.assertEqual(len(self.ask.typed), 1)

    def test_after_an_unknown_task(self):
        self.client("send", "1", self.task_file("b", "After: a.md\n"))
        self.assertIn("After: a.md was not handed out yet", str(self.stopped))


class TwoWaiters(ProjectCase):
    """An orchestrator and its user may run `mosaic task wait` at the same time."""

    def both(self):
        """Two threads wait for the same task. The first that sees a failed check is held there until the other one went round twice."""
        together, moved = threading.Barrier(2, timeout=10), threading.Condition()
        rounds, held, threads, stopped = {}, [], [], []

        def ask(req):
            me = threading.current_thread()
            if req["cmd"] == "inbox" and me not in rounds:
                rounds[me] = 0
                together.wait()                 # both have read the state by now
            with moved:
                if req["cmd"] == "status":
                    rounds[me] += 1
                    moved.notify_all()
                elif req["cmd"] == "usage" and not held:
                    held.append(me)
                    other = next(t for t in rounds if t is not me)
                    goal = rounds[other] + 3
                    moved.wait_for(lambda: rounds[other] >= goal or not other.is_alive(), 5)
            return self.ask(req)

        def run():
            try:
                mosaic.task_client(ask, ["wait", ".tasks/a.md", "--timeout", "600"])
            except SystemExit as e:
                stopped.append(e.code)
        for _ in range(2):
            threads.append(threading.Thread(target=run, daemon=True))
            threads[-1].start()
        for thread in threads:
            thread.join(20)
            self.assertFalse(thread.is_alive(), "a wait hangs")
        self.assertEqual(stopped, [])
        self.assertTrue(held, "no attempt was counted")

    def test_one_retry(self):
        self.agent(("Result: wrong", False), ("Result: right", True), ("Result: too much", True))
        self.client("send", "1", self.task_file("a", self.CHECK))
        with contextlib.redirect_stdout(io.StringIO()):
            self.both()
        self.assertEqual(len(self.ask.typed), 2, "the text for the retry was typed more than once")
        self.assertEqual((self.state("a")["state"], self.state("a")["tries"]), ("passed", 1))
        history = os.path.join(self.root, ".mosaic", "costs.jsonl")
        with open(history) as f:
            self.assertEqual(len([json.loads(ln) for ln in f]), 1, "the task is in the history twice")

    def test_three_attempts(self):
        self.agent(*[(f"Result: try {n}", False) for n in range(1, 9)])
        self.client("send", "1", self.task_file("a", self.CHECK))
        with contextlib.redirect_stdout(io.StringIO()):
            self.both()
        self.assertEqual(len(self.ask.typed), 3)
        self.assertEqual(self.state("a")["state"], "failed")


if __name__ == "__main__":
    unittest.main()
