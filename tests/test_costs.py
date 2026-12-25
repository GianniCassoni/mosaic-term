"""Tokens counted from session files by time, and what a finished task costs per model."""
import json
import os
import threading
import unittest
import uuid

from helpers import HOME, ProjectCase, QuestionCase, Session, T, attempt, entry, mosaic
import side_by_side

load_tests = side_by_side.load_tests

def usage(sessions, start=T, end=T + 1000):
    return mosaic.session_usage([s.id if isinstance(s, Session) else s for s in sessions], start, end)


class Claude(unittest.TestCase):
    def test_new_tokens_without_cached_ones(self):
        s = Session()
        s.claude(T + 10, new=100, created=20, out=3, cached=900_000)
        s.claude(T + 20, new=1000)
        self.assertEqual(usage([s]), {"tokens": 1123, "models": {"claude-opus-4-5": 1123}})

    def test_a_repeated_message_counts_once_with_its_last_numbers(self):
        s = Session()
        for out in (1, 50, 400):
            s.claude(T + 10 + out / 100, new=1000, out=out, id="msg_1")
        self.assertEqual(usage([s])["tokens"], 1400)

    def test_a_message_belongs_to_the_moment_it_began(self):
        s = Session()
        s.claude(T + 99, new=1000, out=1, id="msg_1")
        s.claude(T + 103, new=1000, out=500, id="msg_1")
        self.assertEqual(usage([s], T, T + 100)["tokens"], 1500)
        self.assertEqual(usage([s], T + 100, T + 200)["tokens"], 0)

    def test_two_tasks_after_each_other(self):
        s = Session()
        for at, n in ((-50, 1), (10, 10), (90, 100), (110, 1000), (190, 10_000), (300, 100_000)):
            s.claude(T + at, new=n)
        self.assertEqual(usage([s], T, T + 100)["tokens"], 110)
        self.assertEqual(usage([s], T + 100, T + 200)["tokens"], 11_000)

    def test_a_resumed_conversation(self):
        s = Session()
        s.claude(T - 90_000, new=5_000_000)
        self.assertEqual(usage([s])["tokens"], 0)
        s.claude(T + 5, new=7)
        self.assertEqual(usage([s])["tokens"], 7)

    def test_subagents(self):
        s = Session()
        s.claude(T + 1, new=100)
        helper = Session(subagent_of=s)
        helper.claude(T + 2, new=20, model="claude-haiku-4-5")
        self.assertEqual(usage([s]), {"tokens": 120, "models": {"claude-opus-4-5": 100, "claude-haiku-4-5": 20}})

    def test_the_model_changes_in_the_middle(self):
        s = Session()
        s.claude(T + 1, new=100)
        s.claude(T + 2, new=30, model="claude-sonnet-4-5")
        s.claude(T + 3, new=4, model="claude-sonnet-4-5")
        self.assertEqual(usage([s]), {"tokens": 134, "models": {"claude-opus-4-5": 100, "claude-sonnet-4-5": 34}})
        s.claude(T + 4, new=1, model="<synthetic>")             # written by the tool itself: no model
        self.assertEqual(usage([s])["models"], {"claude-opus-4-5": 100, "claude-sonnet-4-5": 34})

    def test_several_sessions(self):
        a, b = Session(), Session()
        a.claude(T + 1, new=100)
        b.claude(T + 2, new=10)
        self.assertEqual(usage([a, b])["tokens"], 110)
        self.assertEqual(usage([a, a])["tokens"], 100)

    def test_a_conversation_that_goes_on_in_a_new_file(self):
        """The new file repeats the old messages; they are not used twice."""
        a, b = Session(), Session()
        for s in (a, b):
            s.claude(T + 1, new=100, id="msg_" + a.id)
        b.claude(T + 2, new=10)
        self.assertEqual(usage([a, b])["tokens"], 110)

    def test_a_file_that_grows(self):
        s = Session()
        s.claude(T + 1, new=100, id="msg_1")
        self.assertEqual(usage([s])["tokens"], 100)
        s.claude(T + 2, new=100, out=50, id="msg_1")
        s.claude(T + 3, new=1000)
        self.assertEqual(usage([s])["tokens"], 1150)
        self.assertEqual(usage([s], T + 2.5, T + 10)["tokens"], 1000)
        self.assertEqual(usage([s])["tokens"], 1150)

    def test_half_a_line(self):
        s = Session()
        s.claude(T + 1, new=100)
        whole = json.dumps({"type": "assistant", "timestamp": "2099-01-01T00:00:00Z", "message": {"id": "m", "usage": {"input_tokens": 5}}})
        s.raw(whole[:60])
        self.assertEqual(usage([s])["tokens"], 100)
        s.raw(whole[60:] + "\n")
        self.assertEqual(usage([s], T, 5_000_000_000)["tokens"], 105)

    def test_damaged_lines(self):
        s = Session()
        s.raw('{"usage" broken\n[1, 2, "usage"]\n"usage"\n{"message": {"usage": null}, "timestamp": 5}\n{"message": "usage"}\n')
        s.line(T + 1, type="assistant", message={"id": "m", "usage": {"input_tokens": None, "output_tokens": 4}})
        s.claude(T + 2, new=100)
        self.assertEqual(usage([s])["tokens"], 104)

    def test_same_sum_as_the_meter(self):
        s = Session()
        for n in range(5):
            s.claude(T + 1 + n, new=100 + n, created=7, cached=10_000, out=n, id=f"msg_{n // 2}")
        Session(subagent_of=s).claude(T + 3, new=11)
        meter = mosaic.TokenMeter()
        meter.started = T - 100
        meter.scan([s.id])
        self.assertGreater(meter.used(), 0)
        self.assertEqual(usage([s])["tokens"], meter.used())

    def test_many_threads(self):
        s = Session()
        for n in range(300):
            s.claude(T + 1 + n, new=1)
        found = []
        threads = [threading.Thread(target=lambda: found.append(usage([s])["tokens"])) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(found, [300] * 8)


class Codex(unittest.TestCase):
    def test_running_total(self):
        s = Session("codex")
        s.codex_model(T - 60, "gpt-5-codex")
        s.codex(T - 50, 1000, cached=5_000)
        s.codex(T + 10, 1500, cached=90_000)
        s.codex(T + 20, 4000, cached=95_000)
        self.assertEqual(usage([s]), {"tokens": 3000, "models": {"gpt-5-codex": 3000}})

    def test_two_tasks_after_each_other(self):
        s = Session("codex")
        for at, total in ((10, 100), (90, 300), (110, 1000), (190, 5000), (300, 9000)):
            s.codex(T + at, total)
        self.assertEqual(usage([s], T, T + 100)["tokens"], 300)
        self.assertEqual(usage([s], T + 100, T + 200)["tokens"], 4700)
        self.assertEqual(usage([s], T + 200, T + 250)["tokens"], 0)

    def test_the_total_starts_again(self):
        """How much it really was, nobody knows: unknown for the attempt that holds the drop, right again after it."""
        s = Session("codex")
        for at, total in ((10, 100), (20, 200), (30, 50), (50, 80)):
            s.codex(T + at, total)
        self.assertIsNone(usage([s])["tokens"])
        self.assertIsNone(usage([s], T + 25, T + 40)["tokens"])
        self.assertEqual(usage([s], T, T + 25)["tokens"], 200)
        self.assertEqual(usage([s], T + 40, T + 60)["tokens"], 30)

    def test_the_model_changes_in_the_middle(self):
        s = Session("codex")
        s.codex_model(T + 1, "gpt-5-codex")
        s.codex(T + 10, 1000)
        s.codex_model(T + 11, "gpt-5-mini")
        s.codex(T + 20, 1500)
        self.assertEqual(usage([s]), {"tokens": 1500, "models": {"gpt-5-codex": 1000, "gpt-5-mini": 500}})


class NoNumbers(unittest.TestCase):
    def test_no_file(self):
        for sessions in ([], [str(uuid.uuid4())], ["../../etc"], [None]):
            self.assertIsNone(usage(sessions)["tokens"], sessions)


class Counters(QuestionCase):
    def used(self, session, start=T, end=T + 1000):
        return mosaic.session_usage([session.id], start, end)["tokens"]

    def bad_codex(self, at, **numbers):
        s = Session("codex")
        s.line(at, type="event_msg", payload={"type": "token_count", "info": {"total_token_usage": numbers}})
        return s

    def test_a_total_that_drops(self):
        s = Session("codex")
        for at, total in ((1, 100_000), (2, 80_000), (20, 85_000)):
            s.codex(T + at, total)
        self.assertIsNone(self.used(s, end=T + 10))
        self.assertEqual(self.used(s, start=T + 10), 5000, "later attempts count on from the new total")

    def test_no_false_over_budget(self):
        self.project(self.repository("repo"))
        self.ask.strict_checks = False
        s = self.one.start("codex")
        self.send(1, "a", "Budget: 150k\n" + self.CHECK)
        for total in (100_000, 80_000):
            self.later(5)
            s.codex(self.clock.now, total)
        self.finish(self.one, "a", good=False)
        self.assertNotIn("OVER BUDGET", self.wait(timeout=80))
        self.assertEqual(self.attempts("a", "tokens")[:1], [(None,)])

    def test_bad_numbers_are_unknown(self):
        for name, numbers in (("more cached than input", dict(input_tokens=10, cached_input_tokens=500, output_tokens=1)),
                              ("negative cached", dict(input_tokens=10, cached_input_tokens=-500, output_tokens=1)),
                              ("negative output", dict(input_tokens=10, output_tokens=-3)), ("words", dict(input_tokens="10"))):
            with self.subTest(name):
                self.assertIsNone(self.used(self.bad_codex(T + 1, **numbers)))
        for name, usage in (("negative", {"input_tokens": -5, "output_tokens": 1}), ("words", {"input_tokens": "5"})):
            with self.subTest("claude, " + name):
                s = Session()
                s.claude(T + 1, new=100)
                s.line(T + 2, type="assistant", message={"id": "bad", "model": "m", "usage": usage})
                self.assertIsNone(self.used(s))
                self.assertEqual(self.used(s, end=T + 1.5), 100, "only the attempt that holds it")

    def test_the_meter_goes_on(self):
        """The bottom bar adds up every conversation: an unknown use must not stop it or take tokens away."""
        s = Session("codex")
        meter = mosaic.TokenMeter()
        meter.started = 0
        for at, total in ((1, 100_000), (2, 80_000), (3, 85_000)):
            s.codex(T + at, total)
        meter.scan([s.id])
        self.assertEqual(meter.used(), 105_000)

    def test_an_attempt_does_not_vanish(self):
        self.project(self.repository("repo"))
        self.one.start("claude")
        for tokens in (-489, "many", 1e999):
            with self.subTest(str(tokens)):
                self.send(1, "a")
                with open(self.state_file()) as f:
                    d = json.load(f)
                with open(self.state_file(), "w") as f:
                    json.dump(dict(d, attempts=[attempt(tokens, "failed"), attempt(5, "passed")]), f)
                d = self.state("a")
                self.assertEqual(len(d["attempts"]), 2)
                self.assertIsNone(mosaic.spent(d)[0])

    def test_no_valid_record(self):
        for name, text in (("empty", ""), ("no usage", '{"type":"user","timestamp":"2026-01-02T03:04:05Z"}\n'), ("damaged", '{"usage": oops\n\0\0\n'),
                           ("cut off", '{"type":"assistant","message":{"id":"a","usage":{"input_tokens":5')):
            for tool in ("claude", "codex"):
                with self.subTest(f"{tool}, {name}"):
                    s = Session(tool)
                    s.raw(text)
                    self.assertIsNone(self.used(s))

    def test_nothing_in_the_time(self):
        for tool in ("claude", "codex"):
            s = Session(tool)
            s.claude(T - 100, new=5) if tool == "claude" else s.codex(T - 100, 500)
            self.assertEqual(self.used(s), 0)


# ---------------------------------------------------------------- the table

class Summary(unittest.TestCase):
    def expect(self, row, **numbers):
        for name, number in numbers.items():
            if number is None:
                self.assertIsNone(row[name], name)
            else:
                self.assertAlmostEqual(row[name], number, delta=1 if name == "seconds" else 0, msg=name)

    def test_by_hand(self):
        entries = [entry(attempt(40_000, "passed", 100)),
                   entry(attempt(30_000, "failed", 50), attempt(50_000, "passed", 70)),
                   entry(attempt(10_000, "failed", 60), attempt(20_000, "failed", 60), attempt(30_000, "failed", 60)),
                   entry(attempt(5_000, "failed", 30, "gpt-5-codex", "codex"))]
        # opus: (40 + 80 + 60)k for 2 passed tasks; (100 + 120 + 180) s for 3 tasks
        rows = mosaic.cost_summary(entries)
        self.expect(rows["claude/claude-opus-4-5"], tasks=3, passed=2, first_try=1, tokens_per_passed=90_000, seconds=400 / 3, uncounted=0)
        self.expect(rows["codex/gpt-5-codex"], tasks=1, passed=0, first_try=0, tokens_per_passed=None, seconds=30, uncounted=0)

    def test_uncounted_tasks_are_left_out_not_zero(self):
        entries = [entry(attempt(40_000, "passed")), entry(attempt(None, "passed")),
                   entry(attempt(90_000, "failed"), attempt(None, "passed"))]
        self.expect(mosaic.cost_summary(entries)["claude/claude-opus-4-5"], tasks=3, passed=3, first_try=2, tokens_per_passed=40_000, uncounted=2)

    def test_nothing_counted(self):
        rows = mosaic.cost_summary([entry(attempt(None, "passed", model="", tool="google"))])
        self.assertEqual(list(rows), ["google/-"])
        self.expect(rows["google/-"], tasks=1, passed=1, tokens_per_passed=None, uncounted=1)

    def test_tasks_without_a_check(self):
        """Nobody knows whether they are right: their tokens are in neither number, but they count as tasks and take time."""
        opus = "claude/claude-opus-4-5"
        entries = [entry(attempt(1000, "no check", 40))]
        self.expect(mosaic.cost_summary(entries)[opus], tasks=1, passed=0, first_try=0, tokens_per_passed=None, seconds=40)
        entries += [entry(attempt(9000, "no check", 60)), entry(attempt(30_000, "passed", 200))]
        self.expect(mosaic.cost_summary(entries)[opus], tasks=3, passed=1, first_try=1, tokens_per_passed=30_000, seconds=100)
        self.assertIn("2 of 3 tasks had no check", mosaic.costs_text(entries))

    def test_every_failure_is_paid_by_the_passed_ones(self):
        entries = [entry(attempt(10_000, "passed")), entry(attempt(2_000, "failed")), entry(attempt(300, "frozen"), result="failed"),
                   entry(attempt(40_000, "failed"), over_budget=True, budget=20_000)]
        self.expect(mosaic.cost_summary(entries)["claude/claude-opus-4-5"], tasks=4, passed=1, first_try=1, tokens_per_passed=52_300)

    def test_names(self):
        """Raw in the summary, short in the table, unless two would look alike."""
        first, second = "claude-opus-4-5-20250929", "claude-opus-4-5-20251101"
        one = [entry(attempt(1000, "passed", model=first))]
        both = one + [entry(attempt(1000, "passed", model=second))]
        self.assertEqual(set(mosaic.cost_summary(both)), {f"claude/{first}", f"claude/{second}"})
        self.assertNotIn(first, mosaic.costs_text(one))
        for name in (first, second):
            self.assertIn(name, mosaic.costs_text(both))

    def test_empty(self):
        self.assertEqual(mosaic.cost_summary([]), {})
        self.assertIsInstance(mosaic.costs_text([]), str)

    def test_text(self):
        entries = [entry(attempt(40_000, "passed"), task=f".tasks/t{n}.md", time=T + n) for n in range(40)]
        entries += [entry(attempt(None, "passed", model="", tool="google"), task=".tasks/last.md", time=T + 99)]
        text = mosaic.costs_text(entries)
        self.assertIn("New input + output tokens, without cached re-reads. Not money.", text)
        self.assertIn("1 of 41 tasks not counted", text)
        self.assertIn(".tasks/last.md", text)
        self.assertEqual([f".tasks/t{n}.md" in text for n in (0, 10, 11, 39)], [False, False, True, True])      # the newest 30
        self.assertIn("40k", text)
        for sign in "$€":
            self.assertNotIn(sign, text)


class OneGroup(ProjectCase):
    """A task belongs as a whole to one row, so nothing is charged to one model and counted for another."""
    def costs(self, *lines):
        os.makedirs(".mosaic", exist_ok=True)
        with open(".mosaic/costs.jsonl", "w") as f:
            f.writelines((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines)
        return self.client("costs")

    MIXED = entry(attempt(100_000, "failed", model="x", tool="codex"), attempt(50_000, "passed", model="y"))

    def test_the_whole_task(self):
        rows = mosaic.cost_summary([self.MIXED, entry(attempt(10_000, "passed", model="x", tool="codex"))])
        self.assertEqual({name: (r["tasks"], r["passed"], r["tokens_per_passed"]) for name, r in rows.items()},
                         {"codex/x -> claude/y": (1, 1, 150_000), "codex/x": (1, 1, 10_000)})

    def test_without_repeats(self):
        first, second = attempt(1, "failed", 10, "x", "codex"), attempt(2, "failed", 10, "x", "codex")
        rows = mosaic.cost_summary([entry(first, second, attempt(3, "passed", 10, "y"))])
        self.assertEqual(list(rows), ["codex/x -> claude/y"])
        self.assertEqual(rows["codex/x -> claude/y"]["seconds"], 30)

    def test_printed(self):
        self.assertIn(" -> ", self.costs(self.MIXED).split("\n\n")[1])

    def test_sums_do_not_overflow(self):
        good = entry(attempt(7000, "passed"), task=".tasks/good.md")
        for name, bad in (("seconds", entry(attempt(1, "passed", 1e308))), ("tokens", entry(attempt(1e308, "passed")))):
            with self.subTest(name):
                out = self.costs(bad, bad, good)
                self.assertIn(".tasks/good.md", out)
                self.assertNotIn(".tasks/a.md", out)

    def test_uncounted_in_every_row(self):
        out = self.costs(entry(attempt(None, "passed", model=None, tool="google")), entry(attempt(5, "passed")))
        self.assertIn("uncounted", out.split("\n\n")[1].splitlines()[0])


class History(ProjectCase):
    FILE = ".mosaic/costs.jsonl"

    def lines(self):
        with open(self.FILE) as f:
            return f.read().splitlines()

    def test_one_line_per_task_and_nothing_private(self):
        self.agent(("REPORTWORD", False, 3000), ("REPORTWORD", True, 2000))
        self.client("send", "1", self.task_file("a", "PROMPTWORD\nBudget: 1M\n" + self.CHECK.replace("running", "OUTPUTWORD")))
        self.wait()
        self.wait(".tasks/a.md")                                # shown again, not counted again
        line, = self.lines()
        found = json.loads(line)
        self.assertEqual({k: found[k] for k in ("task", "who", "result", "budget")},
                         {"task": ".tasks/a.md", "who": "ex 1", "result": "passed", "budget": 1_000_000})
        self.assertFalse(found["over_budget"])
        self.assertEqual([(a["tokens"], a["result"]) for a in found["attempts"]], [(3000, "failed"), (2000, "passed")])
        for word in ("PROMPTWORD", "REPORTWORD", "OUTPUTWORD", self.root, HOME):
            self.assertNotIn(word, line)

    def test_every_end_is_written(self):
        self.agent(*[("Result: wrong", False, 10)] * 3)
        self.client("send", "1", self.task_file("a", self.CHECK))
        self.wait()
        self.agent(("Result: fine", True, 10), name="b")
        self.client("send", "1", self.task_file("b"))
        self.wait()
        self.agent(("Result: wrong", False, 5000), name="c")
        self.client("send", "1", self.task_file("c", "Budget: 1k\n" + self.CHECK))
        self.wait()
        found = [json.loads(line) for line in self.lines()]
        self.assertEqual([(e["task"], e["result"], bool(e["over_budget"]), len(e["attempts"])) for e in found],
                         [(".tasks/a.md", "failed", False, 3), (".tasks/b.md", "reported", False, 1), (".tasks/c.md", "failed", True, 1)])

    def test_a_task_from_outside_the_project(self):
        """Its folder is nobody's business: no path outside the project in the history."""
        outside = os.path.join(HOME, "elsewhere")
        path = self.write(os.path.join(outside, "x.md"), "# x\n")
        self.client("send", "1", path)
        self.clock.now += 5
        self.write(os.path.join(outside, "x.done.md"), "Result: fine")
        self.wait(path)
        for folder in (self.root, outside):
            file = os.path.join(folder, self.FILE)
            if os.path.exists(file):
                with open(file) as f:
                    self.assertNotIn(HOME, f.read())

    def test_broken_lines(self):
        good = entry(attempt(1000, "passed"))
        self.write(self.FILE, "\n".join(["{half", json.dumps(good), "", "[]", "7", "null", '"text"', json.dumps(good)]) + '\n{"time": 1')
        self.assertEqual(mosaic.read_costs(self.root), [good, good])

    def test_foreign_entries_do_not_stop_the_table(self):
        lines = [{}, {"task": 5, "attempts": None}, {"attempts": [{}]}, entry(attempt(1000, "passed"))]
        self.write(self.FILE, "\n".join(map(json.dumps, lines)) + "\n")
        self.assertIn(".tasks/a.md", self.client("costs"))
        self.assertIsNone(self.stopped)

    def test_no_history(self):
        self.assertEqual(mosaic.read_costs(self.root), [])
        self.client("costs")
        self.assertNotIsInstance(self.stopped, int)

    def test_costs_and_list(self):
        self.agent(("Result: fine", True, 48_000))
        self.client("send", "1", self.task_file("a", "Budget: 200k\n" + self.CHECK))
        self.wait()
        self.assertRegex(self.client("costs"), r"(?s)48k.*\.tasks/a\.md.*Not money\.")
        self.assertIn("48k of 200k", self.client("list"))
        self.ask.tool = "google"
        self.agent(("Result: fine", True, 1), name="b")
        self.client("send", "1", self.task_file("b"))
        self.wait()
        line = [ln for ln in self.client("list").splitlines() if ".tasks/b.md" in ln][0]
        self.assertIn("not counted", line)
        self.assertNotIn("0 tokens", line)


if __name__ == "__main__":
    unittest.main()
