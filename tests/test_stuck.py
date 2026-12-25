"""STUCK?: an agent that repeats itself. A false alarm is worse than a missed one, so most of this is about work that only looks like it."""
import gc
import json
import pickle
import uuid

from helpers import Board, PaneCase, Session, mosaic
import side_by_side

load_tests = side_by_side.load_tests

TOOLS = ("claude", "codex")
SAME = "E   assert 3 == 4\n1 failed"


CODE = 'const r = await tools.exec_command({cmd: "pytest -q", yield_time_ms: 1000});\ntext(r.output);'     # to await is not to wait


class Work:
    """What an agent in a pane does, written into its session file as Claude or Codex writes it."""

    def __init__(self, case, tool, pane=None, session=None):
        self.case, self.tool, self.pane = case, tool, pane or case.one
        self.session = session or self.pane.start(tool)
        self.pane.set_turn("working")
        case.later(1)                                           # the window sees the new conversation

    @property
    def now(self):
        return self.case.clock.now

    def begin(self, name, call):
        """A tool call without its result. Codex names a command's tool in its own way, but that makes no difference here."""
        key = "call_" + uuid.uuid4().hex
        if self.tool == "claude":
            self.session.line(self.now, type="assistant", message={"id": "msg_" + key, "role": "assistant", "model": "m", "content": [
                {"type": "tool_use", "id": key, "name": name, "input": call if isinstance(call, dict) else {"command": call}}],
                "usage": {"input_tokens": 1, "output_tokens": 1}})
        elif isinstance(call, dict) or name in ("Bash", "write_stdin", "wait_agent"):
            arguments = json.dumps(call if isinstance(call, dict) else {"command": call})
            self.session.line(self.now, type="response_item", payload={"type": "function_call", "call_id": key, "name": name, "arguments": arguments})
        else:
            self.session.line(self.now, type="response_item", payload={"type": "custom_tool_call", "call_id": key, "name": name, "input": call})
        return key, isinstance(call, dict) or name in ("Bash", "write_stdin", "wait_agent")

    def end(self, begun, result):
        key, function = begun
        if self.tool == "claude":
            self.session.line(self.now, type="user", message={"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": key, "content": result}]})
        else:
            self.session.line(self.now, type="response_item", payload={
                "type": "function_call_output" if function else "custom_tool_call_output", "call_id": key, "output": result})

    def call(self, call, result=SAME, name="Bash", seconds=5):
        """One finished call; then the window looks. Gives back whether it says STUCK? now."""
        begun = self.begin(name, call)
        self.case.later(seconds)
        self.end(begun, result)
        self.case.later(1)
        return self.stuck

    def user(self, text):
        if self.tool == "claude":
            self.session.line(self.now, type="user", message={"role": "user", "content": text})
        else:
            self.session.line(self.now, type="event_msg", payload={"type": "user_message", "message": text})
        self.case.later(1)

    @property
    def info(self):
        return self.case.ask({"cmd": "status"})["panes"][self.pane.idx]

    @property
    def stuck(self):
        return bool(self.info["stuck"])


class StuckCase(PaneCase):
    def start(self, tool):
        """A new conversation in the first pane."""
        self.ask.said.clear()
        return Work(self, tool)

    def alarms(self):
        return [text for text in self.ask.said if "stuck" in text.lower()]


class NoFalseAlarm(StuckCase):
    """After every single call the window looks, and never says anything."""

    def quiet(self, work, *steps):
        for n, step in enumerate(steps, 1):
            self.assertFalse(work.call(*step) if isinstance(step, tuple) else work.call(step), f"after call {n}: {step}")
        self.assertEqual(self.alarms(), [])

    def test_test_edit_test(self):
        """The same failure each time, but something new was tried in between."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for n in range(8):
                    self.quiet(work, "pytest -q", ({"file": "a.py", "new": f"try {n}"}, "ok", "Edit"))

    def test_three_times(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, "pytest -q", "pytest -q", "pytest -q", "ls", "pytest -q", "pytest -q", "pytest -q")

    def test_waiting(self):
        for command in ("mosaic task wait", "mosaic task wait --timeout 100", "cd /tmp/project && mosaic status", "sleep 30",
                        "sleep 30; tail -5 log.txt", "wait", "watch -n 5 ls", "tail -f log.txt", "inotifywait -e modify log.txt",
                        "until test -f done; do sleep 1; done",
                        "timeout 60 tail -f log.txt"):
            for tool in TOOLS:
                with self.subTest(tool):
                    work = self.start(tool)
                    with self.subTest(command):
                        self.quiet(work, *[(command, "still running")] * (10 if command == "mosaic task wait" else 5))

    def test_tools_that_look_after_a_background_job(self):
        for name in ("BashOutput", "TaskOutput", "Monitor"):
            with self.subTest(name):
                self.quiet(Work(self, "claude"), *[({"bash_id": "1"}, "(no new output)", name)] * 10)
        for name, call in (("write_stdin", {"session_id": 1, "chars": ""}), ("wait_agent", {"ids": ["1"]})):
            with self.subTest(name):
                self.quiet(Work(self, "codex"), *[(call, "", name)] * 10)

    def test_code_that_waits(self):
        """Codex often gives its tool a piece of code instead of a command; what waits is somewhere inside."""
        for code in ('const r = await tools.write_stdin({session_id: 7, chars: "", yield_time_ms: 10000});\ntext(r.output);',
                     'text(await tools.wait_agent({ids: ["a1"], timeout_ms: 5000}));',
                     'await tools.exec_command({cmd: "sleep 20; tail -3 log.txt"});',
                     'const r = await tools.exec_command({cmd: "mosaic task wait"});\ntext(r.output);',
                     'text((await tools.exec_command({cmd: "tail -f log.txt"})).output);'):
            with self.subTest(code):
                work = self.start("codex")
                self.quiet(work, *[(code, "(no new output)", "exec")] * 6)
                run = (CODE, SAME, "exec")
                self.quiet(work, run, run, run, (code, "(no new output)", "exec"), run, run, run)

    def test_polling_with_changing_results(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[("cat progress.txt", f"{n} of 300 steps") for n in range(12)])

    def test_sleep_and_poll(self):
        """The status stays the same for a long time: a call that waits begins a new row."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[("cat status.txt", "in progress"), ("sleep 20", "")] * 8)
                self.quiet(work, *[("cat status.txt", "in progress"), ("cat log.txt", "nothing new"), ("sleep 20", "")] * 6)

    def test_the_same_call_with_results_that_go_back_and_forth(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[("curl -s localhost/health", "up"), ("curl -s localhost/health", "down")] * 6)

    def test_other_calls_with_the_same_result(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[({"path": f"src/{n}.py"}, "file not found", "Read") for n in range(10)])

    def test_the_input_differs_a_little(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[f"python3 run.py --seed {n}" for n in range(10)])

    def test_the_result_differs_a_little(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[("pytest -q", f"1 failed in 0.{n}s") for n in range(10)])

    def test_two_alternating_calls_with_news(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *[step for n in range(8) for step in (("git status", "clean"), ("cat out.txt", f"line {n}"))])

    def test_three_rounds_of_two(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *["make", ("cat log.txt", "error")] * 3, "make")

    def test_a_round_of_three(self):
        """Edit nothing, but look at three things in turn: unusual, not surely stuck."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, *["make", ("cat log.txt", "error"), ("ls", "a b")] * 5)

    def test_parallel_calls(self):
        """Many at once, and their results come in another order."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for _ in range(3):
                    begun = [work.begin("Bash", f"wc -l {n}.txt") for n in range(6)]
                    self.later(2)
                    for call in reversed(begun):
                        work.end(call, "10")
                    self.later(1)
                    self.assertFalse(work.stuck)
                self.assertEqual(self.alarms(), [])

    def test_the_same_call_several_times_at_once(self):
        """That is one try, not five."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                begun = [work.begin("Bash", "pytest -q") for _ in range(5)]
                self.later(2)
                for call in begun:
                    work.end(call, SAME)
                self.later(1)
                self.assertFalse(work.stuck)
                self.assertEqual(self.alarms(), [])

    def test_calls_without_a_result(self):
        """A long build is still running, or the results were never written."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for _ in range(8):
                    work.begin("Bash", "make all")
                    self.later(3)
                self.assertFalse(work.stuck)
                self.later(170)
                self.assertFalse(work.stuck)

    def test_a_long_pause(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, "make", "make")
                self.later(1200)
                self.quiet(work, "make", "make")

    def test_far_apart(self):
        """The same check every four minutes, as somebody does who works on something else in between."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for _ in range(8):
                    self.quiet(work, "pytest -q")
                    self.later(240)

    def test_the_user_says_again(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for _ in range(8):
                    work.user("again")
                    self.quiet(work, "pytest -q")
                self.quiet(work, "pytest -q", "pytest -q")
                work.user("once more please")
                self.quiet(work, "pytest -q", "pytest -q", "pytest -q")

    def test_old_repeats_in_a_resumed_conversation(self):
        for tool in ("claude", "codex"):
            with self.subTest(tool):
                session, now = Session(tool), self.clock.now
                self.clock.now -= 7200
                work = Work(self, tool, session=session)
                for _ in range(6):
                    work.end(work.begin("Bash", "pytest -q"), SAME)
                self.clock.now = now
                self.one.start(tool, session)
                self.one.set_turn("working")
                self.later(1)
                self.assertFalse(work.stuck)
                self.quiet(work, "pytest -q")
                self.assertEqual(self.alarms(), [])

    def test_a_new_conversation(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.quiet(work, "pytest -q", "pytest -q", "pytest -q")
                self.quiet(Work(self, work.tool), "pytest -q", "pytest -q", "pytest -q")

    def test_several_subagents(self):
        """Each of them looks at the same file once."""
        work = Work(self, "claude")
        for _ in range(6):
            helper = Work(self, "claude", session=Session(subagent_of=work.session))
            self.assertFalse(helper.call("cat README.md", "text"))
        self.assertEqual(self.alarms(), [])

    def test_two_panes(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                other = Work(self, work.tool, self.two)
                for _ in range(3):
                    self.quiet(work, "pytest -q")
                    self.quiet(other, "pytest -q")

    def test_it_has_finished_or_waits_for_you(self):
        for turn in ("done", "approval"):
            for tool in TOOLS:
                with self.subTest(tool):
                    work = self.start(tool)
                    with self.subTest(turn):
                        self.quiet(work, "pytest -q", "pytest -q", "pytest -q")
                        work.end(work.begin("Bash", "pytest -q"), SAME)
                        self.one.set_turn(turn)
                        self.later(1)
                        self.assertFalse(work.stuck)
                        self.assertEqual(self.alarms(), [])

    def test_antigravity_and_others(self):
        """Nothing is known about their calls, so nothing is said."""
        for tool in ("agy", "vim"):
            self.one.start(tool)
            self.one.set_turn("working")
            for _ in range(5):
                self.later(10)
            self.assertFalse(self.ask({"cmd": "status"})["panes"][0]["stuck"])

    def test_damaged_lines(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for text in ('{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "x"\n', "\0\0\n", "[1]\n", "null\n",
                             '{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":["x"],"content":5}]}}\n',
                             '{"type":"assistant","message":{"content":[{"type":"tool_use","id":null,"name":7,"input":null}]}}\n',
                             '{"type":"response_item","payload":{"type":"function_call","call_id":{},"name":[],"arguments":7}}\n',
                             '{"type":"response_item","payload":{"type":"function_call_output","call_id":"unknown","output":"x"}}\n') * 5:
                    work.session.raw(text)
                self.later(1)
                self.assertFalse(work.stuck)
                work.session.claude(self.clock.now, new=700) if work.tool == "claude" else work.session.codex(self.clock.now, 700)
                self.later(1)
                self.assertGreaterEqual(mosaic.session_usage([work.session.id], 0, self.clock.now + 1)["tokens"], 700)      # still counted


class Real(StuckCase):
    def test_code_that_does_not_wait(self):
        for code in (CODE, 'text(await tools.apply_patch("*** Begin Patch"));', 'const waiting = 1; text(await tools.view({path: "a.py"}));'):
            with self.subTest(code):
                work = self.start("codex")
                self.assertEqual([work.call(code, SAME, "exec") for _ in range(4)], [False, False, False, True])
                self.assertEqual(len(self.alarms()), 1)

    def repeat(self, work, *steps, times=4):
        """Not before the last call."""
        for n in range(times):
            for step in steps:
                self.assertFalse(work.stuck, f"too early, round {n + 1}")
                work.call(*step) if isinstance(step, tuple) else work.call(step)
        self.assertTrue(work.stuck)
        self.assertEqual(len(self.alarms()), 1)

    def test_four_times_the_same(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.repeat(work, "pytest -q")

    def test_other_tools(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.repeat(work, ({"path": "a.py", "limit": 5}, "file not found", "Read"))
        self.repeat(self.start("codex"), ("*** Begin Patch\n*** End Patch", "patch does not apply", "apply_patch"))

    def test_two_in_turn(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.repeat(work, "make", ("cat log.txt", "error in line 3"))

    def test_after_other_work_and_waiting(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                work.call("ls", "a b")
                work.call("sleep 5", "")
                self.repeat(work, "pytest -q")

    def test_a_result_in_parts(self):
        """Claude may write a result as a list."""
        self.repeat(Work(self, "claude"), ("pytest -q", [{"type": "text", "text": SAME}]))

    def test_a_subagent(self):
        work = Work(self, "claude")
        helper = Work(self, "claude", session=Session(subagent_of=work.session))
        self.repeat(helper, "pytest -q")

    def test_all_in_one_look(self):
        """Ten seconds are long: all four may be new at once, and between damaged lines."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for _ in range(4):
                    work.end(work.begin("Bash", "pytest -q"), SAME)
                    work.session.raw("{broken\n")
                self.later(1)
                self.assertTrue(work.stuck)

    def test_its_pane_only(self):
        work = Work(self, "claude")
        other = Work(self, "claude", self.two)
        self.repeat(work, "pytest -q")
        self.assertFalse(other.stuck)

    def test_something_new_ends_it(self):
        news = {"another call": lambda work: work.call("ls", "a b"), "another result": lambda work: work.call("pytest -q", "1 passed"),
                "waiting": lambda work: work.call("sleep 5", ""), "the user": lambda work: work.user("stop that"),
                "time": lambda work: self.later(200)}
        for what, happens in news.items():
            for tool in TOOLS:
                with self.subTest(tool):
                    work = self.start(tool)
                    with self.subTest(what):
                        self.repeat(work, "pytest -q")
                        happens(work)
                        self.assertFalse(work.stuck)

    def test_one_alarm_per_episode(self):
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.repeat(work, "pytest -q")
                for _ in range(6):
                    self.assertTrue(work.call("pytest -q"))
                self.assertEqual(len(self.alarms()), 1)
                work.call("ls", "a b")
                for _ in range(4):
                    work.call("pytest -q")
                self.assertTrue(work.stuck)
                self.assertEqual(len(self.alarms()), 2)

    def test_it_only_warns(self):
        """Nothing is typed, stopped or started."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                pid = self.one.pid
                self.repeat(work, "pytest -q")
                self.later(30)
                self.assertEqual((self.one.typed, self.one.queue, self.one.pid, self.one.turn), ([], [], pid, "working"))

    def test_the_board_and_dismiss(self):
        board = Board(self.ask)
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                self.assertNotIn("stuck", board.look())
                self.repeat(work, "pytest -q")
                shown = board.look()
                self.assertIn("NEEDS YOU", shown)
                self.assertIn("ex 1 may be stuck", shown)
                self.assertRegex(shown, r"4 times the same call and result: pytest -q")
                board.button("GO").click()
                self.assertEqual(self.ask.focused.pop(), self.one)
                board.button("DISMISS").click()
                self.assertNotIn("stuck", board.look())
                for _ in range(3):                                  # it stays dismissed while the same goes on
                    self.assertFalse(work.call("pytest -q"))
                self.assertNotIn("stuck", board.look())
                work.call("ls", "a b")
                for _ in range(4):
                    work.call("pytest -q")
                self.assertIn("ex 1 may be stuck", board.look())    # a new episode
                work.call("ls", "a b")

    def test_no_secrets_on_the_screen(self):
        board = Board(self.ask)
        for command in ("API_KEY=hunter2 ./run", "TOKEN=hunter2 ./run", "export DB_PASSWORD=hunter2; ./run", "./run --password hunter2",
                        "MY_SECRET='hunter2 x' ./run"):
            with self.subTest(command):
                self.ask.said.clear()
                work = Work(self, "claude")
                self.repeat(work, (command, "failed"))
                self.assertNotIn("hunter2", board.look() + json.dumps(work.info) + " ".join(self.ask.said))
                work.call("ls", "a b")

    def test_a_long_command_is_shortened(self):
        work = Work(self, "claude")
        self.repeat(work, ("echo " + "x" * 5000, "same"))
        self.assertLess(max(map(len, Board(self.ask).look().splitlines())), 250)
        self.assertLess(len(json.dumps(work.info)), 2000)

    def test_little_is_kept(self):
        """Hashes and a short name of a few calls, however long the conversation is."""
        for tool in TOOLS:
            with self.subTest(tool):
                work = self.start(tool)
                for n in range(150):
                    work.end(work.begin("Bash", f"echo {n} " + "PRIVATE" * 50), f"{n} " + "RESULT" * 500)
                    work.begin("Bash", f"never answered {n} " + "x" * 90)
                self.later(1)
                kept = [pickle.dumps(vars(x) if hasattr(x, "__dict__") else {n: getattr(x, n) for n in x.__slots__})
                        for x in gc.get_objects() if type(x) is mosaic.Repeats]
                self.assertTrue(kept)
                self.assertLess(max(map(len, kept)), 13_000)
                self.assertFalse(any(b"RESULT" in k for k in kept))

    def test_no_pane_is_forgotten(self):
        """The one that is built for a second conversation in the same pane also works."""
        work = Work(self, "claude")
        self.repeat(work, "pytest -q")
        again = Work(self, "claude")
        self.assertFalse(again.stuck)
        self.ask.said.clear()
        self.repeat(again, "pytest -q")
