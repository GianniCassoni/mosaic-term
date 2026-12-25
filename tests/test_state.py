"""Files in .mosaic/tasks: the same task sent again, damaged ones, and what the task board reads."""
import contextlib
import io
import json
import os
import time
import types
from unittest import mock

from helpers import ProjectCase, QuestionCase, attempt, mosaic
import side_by_side

load_tests = side_by_side.load_tests


class SentAgain(QuestionCase):
    def setUp(self):
        super().setUp()
        self.project(self.repository("repo"))
        self.ask.strict_checks = False
        self.one.start("claude")

    def two_checks(self, old, new):
        """The check of the first hand-out still runs (0.6 s) when the second one starts its own (0.8 s)."""
        self.send(1, "a", f"Check: sleep 0.6; echo OLD; exit {old}\n")
        self.finish(self.one, "a")
        self.clock.patient = False
        self.wait(timeout=0)
        self.assertEqual(self.state("a")["state"], "checking")
        self.clock.patient = True
        self.later(20)
        self.send(1, "a", f"Check: sleep 0.8; echo NEW; exit {new}\n")
        self.finish(self.one, "a")
        return self.wait(timeout=400)

    def test_old_failure_is_nobodys(self):
        out = self.two_checks(old=1, new=0)
        self.assertIn("CHECK PASSED", out)
        self.assertEqual(self.attempts("a", "result"), [("passed",)])
        self.assertFalse(any("The check failed" in text for text in self.one.typed))

    def test_old_success_is_nobodys(self):
        """The dangerous direction: work that fails its check is reported as passed."""
        out = self.two_checks(old=0, new=1)
        self.assertNotIn("CHECK PASSED", out)
        self.assertEqual(self.attempts("a", "result")[:1], [("failed",)])
        self.assertIn("NEW", self.one.typed[-1])
        self.assertNotIn("OLD", self.one.typed[-1])

    def test_once_in_the_queue_newer_text_at_the_old_place(self):
        self.one.set_turn("working")
        self.one.last_output = self.one.last_sent = self.clock.now
        with mock.patch.object(type(self.one), "free", lambda _self: False):
            self.send(1, "a", "Check: echo first\n")
            self.send(1, "b", "Check: echo other\n")
            self.send(1, "a", "Check: echo second\n")
            texts = [m["text"] for m in self.one.queue]
        self.assertEqual(len(texts), 2)
        self.assertIn("echo second", texts[0])
        self.assertIn("echo other", texts[1])

    def test_files_do_not_pile_up(self):
        for _ in range(3):
            self.send(1, "a", "Check: echo x\n")
            self.finish(self.one, "a")
            self.assertIn("CHECK PASSED", self.wait())
            self.later(100)
        folder = os.path.dirname(self.state_file())
        for end in ("rc", "log"):
            self.assertLessEqual(sum(n.endswith(end) or f".{end}" in n for n in os.listdir(folder)), 1)


class SentElsewhere(QuestionCase):
    """The task waits in the queue of one pane and is then given to another one: only one agent may get it."""

    def setUp(self):
        super().setUp()
        self.project(self.repository("repo"))
        self.ask.strict_checks = False
        self.busy = {self.one, self.two}
        patch = mock.patch.object(type(self.one), "free", lambda pane: pane not in self.busy)
        patch.start()
        self.addCleanup(patch.stop)
        for pane in (self.one, self.two):
            pane.start("claude")

    def got(self):
        """How often each pane was given task a."""
        self.later(1)
        return [sum("Read .tasks/a.md and do it." in text for text in pane.typed) for pane in (self.one, self.two)]

    def test_both_are_busy(self):
        self.send(1, "a")
        self.send(1, "b")
        self.send(2, "a")
        self.assertEqual([len(pane.queue) for pane in (self.one, self.two)], [1, 1])
        self.busy.clear()
        self.assertEqual(self.got(), [0, 1])
        self.assertIn("Read .tasks/b.md", self.one.typed[0])    # what else waited there stays
        self.finish(self.two, "a")
        self.assertIn("a.md · ex 2 · CHECK PASSED", self.wait(".tasks/a.md"))

    def test_the_other_one_is_free(self):
        self.send(1, "a")
        self.busy.remove(self.two)
        self.send(2, "a")
        self.busy.clear()
        self.assertEqual(self.got(), [0, 1])

    def test_and_back_again(self):
        for pane in (1, 2, 1):
            self.send(pane, "a")
        self.busy.clear()
        self.assertEqual(self.got(), [1, 0])

    def test_already_typed(self):
        """Nobody can take it back there. The new pane gets it, and the queue of the old one stays as it is."""
        self.busy.remove(self.one)
        self.send(1, "a")
        self.busy.add(self.one)
        self.send(1, "b")
        self.send(2, "a")
        self.assertEqual(len(self.one.queue), 1)
        self.busy.clear()
        self.assertEqual(self.got(), [1, 1])


class Board(ProjectCase):
    N = 40

    def make(self, n):
        for i in range(n):
            t = mosaic.Task(self.task_file(f"t{i}"))
            t.save(path=t.path, pane=1, who="ex 1", cwd=self.root, state="passed", sent=self.clock.now + i, tries=0, after=[], attempts=[])

    def opened(self):
        """The state files that one round opens."""
        real, seen = open, []

        def counting(path, *args, **kwargs):
            if isinstance(path, (str, os.PathLike)) and os.sep + "tasks" + os.sep in os.path.abspath(path) and str(path).endswith(".json"):
                seen.append(os.path.basename(path))
            return real(path, *args, **kwargs)
        with mock.patch.object(mosaic, "open", counting, create=True):
            tasks = mosaic.project_tasks(self.root)
        return tasks, seen

    def test_each_file_once(self):
        self.make(self.N)
        tasks, seen = self.opened()
        self.assertEqual(len(tasks), self.N)
        self.assertLessEqual(len(seen), self.N, "read twice in one round")

    def test_unchanged_files_are_not_read(self):
        self.make(self.N)
        self.opened()
        tasks, seen = self.opened()
        self.assertEqual((len(tasks), seen), (self.N, []))

    def test_500_unchanged_tasks(self):
        """Every round costs the window's thread this much. About 7 ms are normal; reading them all again takes 40.
        On a very busy computer everything takes longer: then it is compared with reading them all, measured in between."""
        self.make(500)
        files = [mosaic.Task(f".tasks/t{n}.md").file("json") for n in range(500)]

        def cost():
            begin = time.thread_time()                          # other programs don't count
            mosaic.project_tasks(self.root)
            return (time.thread_time() - begin) * 1000
        best, again = 9000, 9000
        for n in range(4):
            for path in files:
                os.utime(path, ns=(n + 1, n + 1))
            again = min(again, cost())
            best = min(best, cost(), cost())
        self.assertLess(best, max(20, again / 4), f"reading them all: {again:.0f} ms")

    def test_changes_are_seen(self):
        self.make(3)
        self.opened()
        task = mosaic.Task(".tasks/t1.md")
        task.save(state="failed")
        os.utime(task.file("json"), ns=(1, 1))                  # the time alone says nothing
        self.assertEqual([t.d["state"] for t in mosaic.project_tasks(self.root)], ["passed", "failed", "passed"])
        os.remove(mosaic.Task(".tasks/t0.md").file("json"))
        self.assertEqual(len(mosaic.project_tasks(self.root)), 2)

    def test_nobody_else_changes_what_is_kept(self):
        """Callers change task.d (live counts, save): the next round must show the file, not their copy."""
        self.make(1)
        for _ in range(2):
            task, = mosaic.project_tasks(self.root)
            self.assertEqual((task.d["state"], task.d["attempts"]), ("passed", []))
            task.d["state"] = "nonsense"
            task.d["attempts"].append(attempt(1, "passed"))


class Damaged(QuestionCase):
    def setUp(self):
        super().setUp()
        self.project(self.repository("repo"))
        self.ask.strict_checks = False
        self.one.start("claude")

    def damage(self, how):
        """A good task and a damaged one beside it. Returns the damaged file and its content."""
        self.send(1, "good", "Check: true\n")
        self.finish(self.one, "good")
        bad = mosaic.Task(self.task_file("bad"))
        good = {"path": bad.path, "pane": 1, "who": "ex 1", "cwd": self.root, "sent": self.clock.now, "state": "working", "files": [], "check": None,
                "freeze": [], "after": [], "tries": 0, "given": self.clock.now, "budget": None, "attempts": [], "by": ""}
        content = {"list": [1], "text": "x", "null path": dict(good, path=None), "number path": dict(good, path=5)}.get(how)
        if content is None:
            content = {k: v for k, v in good.items() if k != how}
        with open(bad.file("json"), "w") as f:
            json.dump(content, f)
        return bad.file("json"), json.dumps(content)

    def skipped(self, how):
        path, content = self.damage(how)
        board = types.SimpleNamespace(app=types.SimpleNamespace(boss_folder=lambda: self.root, tokens=types.SimpleNamespace(started=0)))
        self.assertEqual([os.path.basename(t.path) for t in mosaic.TaskBoard.tasks(board)], ["good.md"], "board")
        out = self.client("list")
        self.assertIn("good.md", out)
        self.assertNotIn("bad.md", out)
        self.assertIn("good.md · ex 1 · CHECK PASSED", self.wait(timeout=60))
        self.client("wait", ".tasks/bad.md", "--timeout", "1")          # by name: a message is fine, a traceback not
        with open(path) as f:
            self.assertEqual(f.read(), content, "it was changed")

    def test_no_dict(self):
        for how in ("list", "text"):
            with self.subTest(how):
                self.skipped(how)

    def test_null_path(self):
        self.skipped("null path")

    def test_number_path(self):
        self.skipped("number path")

    def test_no_who(self):
        self.skipped("who")

    def test_no_pane(self):
        self.skipped("pane")

    def test_no_sent(self):
        self.skipped("sent")

    def test_no_state(self):
        self.skipped("state")

    ODD = (5, -1, 1e999, "a\0b", [1], {"a": 1})

    def test_wrong_types(self):
        """Skipped or mended, as the program likes: but the good task beside it must be shown, passed and counted."""
        board = types.SimpleNamespace(app=types.SimpleNamespace(boss_folder=lambda: self.root, tokens=types.SimpleNamespace(started=0)))
        self.send(1, "bad", "Check: true\n")
        path = mosaic.Task(".tasks/bad.md").file("json")
        with open(path) as f:
            first = json.load(f)
        names = ("inbox", "tool", "check_started", "mark", "tries", "window", "by", "started", "handed", "given", "sessions", "budget",
                 "attempts", "frozen")
        crashes, checks = [], {"working": None, "checking": "true"}     # without one no real check has to be started
        for name in names:
            for odd in self.ODD:
                for state, check in checks.items():
                    self.report("bad")
                    with open(path, "w") as f:
                        json.dump(dict(first, **{"state": state, "check": check, name: odd}), f)
                    try:
                        with contextlib.redirect_stderr(io.StringIO()) as errors:
                            self.client("list")
                            mosaic.TaskBoard.tasks(board)
                            self.later(1)                       # the window counts what the running ones have used
                            self.client("wait", "--timeout", "0")
                        if "Traceback" in errors.getvalue() or "counting tokens" in errors.getvalue():
                            crashes.append((name, odd, state, errors.getvalue().strip().splitlines()[-1]))
                    except Exception as e:  # noqa: BLE001
                        crashes.append((name, odd, state, repr(e)))
        self.assertFalse(crashes, f"{len(crashes)} crashes")

    def test_a_negative_number_of_tries(self):
        """Still three attempts at most."""
        for tries in (-3, -1):
            with self.subTest(tries):
                self.one.typed.clear()
                self.send(1, "a", "Check: false\n")
                path = self.state_file()
                with open(path) as f:
                    d = json.load(f)
                with open(path, "w") as f:
                    json.dump(dict(d, tries=tries), f)
                for _ in range(8):
                    self.finish(self.one, "a")
                    self.wait(".tasks/a.md", timeout=5)
                self.assertLessEqual(len(self.one.typed), 3)

    def budget(self, body):
        self.send(1, "a", body)
        return self.state("a")["budget"]

    def test_budget_in_a_code_block(self):
        for fence in ("```", "~~~", "````"):
            with self.subTest(fence):
                self.assertIsNone(self.budget(f"Example:\n{fence}\nBudget: 5k\n{fence}\n"))
                self.assertEqual(self.budget(f"{fence}text\nBudget: some words\n{fence}\nBudget: 7k\n"), 7000)

    def test_the_others_count_in_a_code_block(self):
        self.assertEqual(self.budget("```\nCheck: true\nFiles: x.py\n```\nBudget: 7k\n"), 7000)
        self.assertEqual((self.state("a")["check"], self.state("a")["files"]), ("true", ["x.py"]))
