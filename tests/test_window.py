"""The real window on a display nobody sees, with FAKE agents: four tasks from hand-out to history.

It needs Xvfb, or broadwayd (which comes with GTK 3), else it is skipped. HOME, the runtime folder and PATH are temporary:
`claude`, `codex` and `agy` are the small script below, and your own Mosaic window is out of reach.
"""
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from fake_agy import NEON
from helpers import PRETEND, PROGRAM, TEMP
import side_by_side

load_tests = side_by_side.load_tests

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
OPUS, CODEX = "claude-opus-4-5-20250929", "gpt-5-codex"
# what the fake agents do: [tokens, does the check pass] for each time they get the task. One more than they may ever need.
PLAN = {"retry": [[1000, False], [2000, True], [9, True]],
        "never": [[100, False], [200, False], [400, False], [9, True]],
        "dear": [[12_000, False], [9, True]],
        "gem": [[3000, True], [9, True]]}

AGENT = r'''
import json, os, re, subprocess, sys, time, uuid
tool, home, sid, total = os.path.basename(sys.argv[0]), os.environ["HOME"], str(uuid.uuid4()), 0
settings = " ".join(sys.argv[1:])
if tool == "claude":
    os.makedirs(home + "/.claude/projects/x", exist_ok=True)
    log = open(f"{home}/.claude/projects/x/{sid}.jsonl", "a")
elif tool == "agy":
    if len(sys.argv) > 1:                       # Mosaic also asks it for its limits and models
        sys.exit(1)
    sys.path.insert(0, "TESTS")
    from fake_agy import AgyTalk
    talk = AgyTalk(home)                        # stays open, as long as this runs
else:
    os.makedirs(home + "/.codex/sessions/2026/01/02", exist_ok=True)
    log = open(f"{home}/.codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{sid}.jsonl", "a")

def tell(event):
    """What the real ones do with the hooks that Mosaic gives them on their command line."""
    if tool == "claude":
        with open(os.path.expanduser(sys.argv[sys.argv.index("--settings") + 1])) as f:
            for group in json.load(f)["hooks"][event]:
                for hook in group["hooks"]:
                    subprocess.run(hook["command"], shell=True, input=json.dumps({"session_id": sid, "hook_event_name": event}), text=True)
    elif tool == "codex" and event == "Stop":
        notify = json.loads(re.search(r"notify=(\[.*?\])", settings).group(1))
        subprocess.run(notify + [json.dumps({"type": "agent-turn-complete", "thread-id": sid})])

def write(**line):
    now = time.time()
    line["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now % 1 * 1000):03d}Z"
    log.write(json.dumps(line) + "\n")
    log.flush()

def use(tokens):
    global total
    if tool == "claude":
        answer = uuid.uuid4().hex
        for new in (1, tokens):                 # an answer is written several times while it grows
            write(type="assistant", message={"id": answer, "model": "OPUS", "usage": {
                "input_tokens": new, "cache_read_input_tokens": 10**6, "output_tokens": 0}})
    elif tool == "agy":
        talk.call(time.time(), new=tokens - 100, out=100, cached=10**6)
    else:
        total += tokens
        write(type="turn_context", payload={"model": "CODEX"})
        write(type="event_msg", payload={"type": "token_count", "info": {"total_token_usage": {
            "input_tokens": total + 5000, "cached_input_tokens": 5000, "output_tokens": 0}}})

tell("SessionStart")
print("ready >", flush=True)
for text in sys.stdin:
    text = re.sub(r"\x1b\[20[01]~", "", text).strip()
    if not text:
        continue
    tell("UserPromptSubmit")
    with open(home + "/texts.jsonl", "a") as f:
        f.write(json.dumps([os.environ["MOSAIC_PANE"], tool, text]) + "\n")
    found = re.search(r"([\w-]+)\.done\.md", text)
    if found:
        name = found.group(1)
        with open(home + "/texts.jsonl") as f:
            times = sum(name + ".done.md" in line for line in f)
        with open(home + "/plan.json") as f:
            tokens, good = json.load(f)[name][times - 1]
        time.sleep(0.1)
        use(tokens)
        with open(name + ".result", "w") as f:
            f.write("0" if good else "1")
        with open(f".tasks/{name}.done.md", "w") as f:
            f.write(f"Result: {name}, attempt {times}\n")
    tell("Stop")
    print("done >", flush=True)
'''.replace("OPUS", OPUS).replace("CODEX", CODEX).replace("TESTS", os.path.dirname(os.path.abspath(__file__)))


# the program as a command. `task wait` looks once a second whether something has happened; here five times, for a shorter test
COMMAND = """
import runpy, sys, time
sleep = time.sleep
time.sleep = lambda seconds: sleep(min(seconds, 0.2))
sys.argv[0] = "PROGRAM"
runpy.run_path("PROGRAM", run_name="__main__")
""".replace("PROGRAM", PROGRAM)


def display(case, env):
    """Start a display of our own; the variables for the window, or None when this machine has none to offer."""
    if sys.platform == "darwin":                # GTK draws on the real screen there, and Xvfb would not be asked
        return None
    def start(*command, **options):
        process = subprocess.Popen(command, env=env, stderr=subprocess.DEVNULL, **options)
        case.addClassCleanup(stop, process)
        return process
    if shutil.which("Xvfb"):
        process = start("Xvfb", "-displayfd", "1", "-screen", "0", "1400x900x24", "-nolisten", "tcp", stdout=subprocess.PIPE, text=True)
        with process.stdout as answer:          # it picks a free number itself and says which
            number = answer.readline().strip()
        assert number.isdigit(), "Xvfb did not start"
        return {"GDK_BACKEND": "x11", "DISPLAY": f":{number}"}
    if shutil.which("broadwayd"):               # its sockets are named after our folders, so any number is free
        process = start("broadwayd", "--unixsocket", os.path.join(case.folder, "web.sock"), ":7", stdout=subprocess.DEVNULL)

        def listens():
            with open("/proc/net/unix") as f:
                return env["XDG_RUNTIME_DIR"] + "/broadway" in f.read()
        until(listens, 40, "the display", process)
        return {"GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": ":7"}
    return None


def until(test, seconds, what, process=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = test()
        if found:
            return found
        if process and process.poll() is not None:
            break
        time.sleep(0.1)
    raise AssertionError(f"{what} did not come within {seconds} s")


def stop(process):
    process.send_signal(signal.SIGTERM)
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def script(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


def surroundings(folder):
    """Home, project and commands for a window of its own: (names, environment). No agent and no real desktop can be reached."""
    names = {n: os.path.join(folder, n) for n in ("home", "run", "bin", "project")}
    for path in (*names.values(), names["home"] + "/.config/mosaic-term"):
        os.makedirs(path, mode=0o700, exist_ok=True)
    for tool in ("claude", "codex", "agy", "notify-send", "xdg-open", "code"):
        script(f"{names['bin']}/{tool}", "#!/bin/sh\nexit 1\n")
    with open(names["home"] + "/.bashrc", "w") as f:
        f.write("PS1='$ '\nunset HISTFILE\n")
    return names, {"HOME": names["home"], "XDG_RUNTIME_DIR": names["run"], "XDG_CONFIG_HOME": names["home"] + "/.config",
                   "XDG_CACHE_HOME": names["home"] + "/.cache", "XDG_DATA_HOME": names["home"] + "/.local/share",
                   "PATH": f"{names['bin']}:/usr/bin:/bin", "SHELL": "/bin/bash", "TERM": "xterm-256color", "LANG": "C.UTF-8", "NO_AT_BRIDGE": "1",
                   "GSETTINGS_BACKEND": "memory", "DBUS_SESSION_BUS_ADDRESS": f"unix:path={folder}/no-bus", "PYTHONDONTWRITEBYTECODE": "1"}


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PRETEND:
            raise unittest.SkipTest("the pretended Mac is inside the test's own process; this one starts the program as it is")
        cls.folder = os.path.realpath(tempfile.mkdtemp(prefix="w-", dir=TEMP))
        cls.addClassCleanup(shutil.rmtree, cls.folder, ignore_errors=True)
        cls.home, cls.run_dir, bin_, cls.project = (os.path.join(cls.folder, n) for n in ("home", "run", "bin", "project"))
        for folder in (cls.home + "/.config/mosaic-term/layouts", cls.home + "/.local/bin", bin_, cls.project + "/.tasks"):
            os.makedirs(folder)
        os.mkdir(cls.run_dir, 0o700)
        for tool in ("claude", "codex", "agy"):
            script(f"{bin_}/{tool}", f"#!{sys.executable}\n{AGENT}")
        for tool in ("notify-send", "xdg-open", "code", "gnome-open"):       # nothing may reach the real desktop
            script(f"{bin_}/{tool}", "#!/bin/sh\nexit 1\n")
        script(bin_ + "/mosaic", f"#!{sys.executable}\n{COMMAND}")
        shutil.copy(BIN + "/mosaic-signal", cls.home + "/.local/bin/mosaic-signal")
        with open(cls.home + "/.bashrc", "w") as f:
            f.write("PS1='$ '\nunset HISTFILE\n")
        # nothing of our own environment: no MOSAIC_*, no DISPLAY, no session bus
        cls.env = {"HOME": cls.home, "XDG_RUNTIME_DIR": cls.run_dir, "XDG_CONFIG_HOME": cls.home + "/.config",
                   "XDG_CACHE_HOME": cls.home + "/.cache", "XDG_DATA_HOME": cls.home + "/.local/share", "PATH": f"{bin_}:/usr/bin:/bin",
                   "SHELL": "/bin/bash", "TERM": "xterm-256color", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "NO_AT_BRIDGE": "1",
                   "GSETTINGS_BACKEND": "memory", "DBUS_SESSION_BUS_ADDRESS": f"unix:path={cls.folder}/no-bus"}
        shown = display(cls, cls.env)
        if not shown:
            raise unittest.SkipTest("the window test needs a virtual display: a Mac has none, elsewhere Xvfb or broadwayd must be installed")
        cls.write_project()
        cls.start_window(shown)

    @classmethod
    def write_project(cls):
        checks = []
        for name in PLAN:
            checks.append(f"echo checking {name}; exit $(cat {name}.result)")
            with open(f"{cls.project}/.tasks/{name}.md", "w") as f:
                f.write(f"# {name}\n" + ("Budget: 10k\n" if name == "dear" else "") + f"Check: {checks[-1]}\n")
        with open(cls.home + "/plan.json", "w") as f:
            json.dump(PLAN, f)
        with open(cls.home + "/.config/mosaic-term/allowed-checks.json", "w") as f:         # as after "Always allow"
            json.dump({cls.project: checks}, f)
        panes = [{"name": "lead", "role": "lead", "team": 1}]                               # only a shell: we type there
        panes += [{"name": f"executor {n}", "role": "exec", "team": 1, "command": tool} for n, tool in enumerate(("claude", "claude", "codex", "agy"), 1)]
        with open(cls.home + "/.config/mosaic-term/layouts/test.json", "w") as f:
            json.dump({"name": "Test", "theme": "orchestrator", "layout": {"split": "columns", "panes": panes}}, f)

    @classmethod
    def start_window(cls, variables):
        cls.log = os.path.join(cls.folder, "window.log")
        with open(cls.log, "w") as log:
            cls.window = subprocess.Popen([sys.executable, PROGRAM, "test", cls.project], env=dict(cls.env, **variables), cwd=cls.project,
                                          stdout=log, stderr=log)
        # the one folder it makes outside: /tmp/mosaic-term-<user>/<its process id>
        cls.addClassCleanup(shutil.rmtree, f"/tmp/mosaic-term-{os.getuid()}/{cls.window.pid}", ignore_errors=True)
        cls.addClassCleanup(stop, cls.window)
        try:
            cls.socket, = until(lambda: glob.glob(cls.run_dir + "/mosaic-term/*.sock"), 60, "the window's socket", cls.window)
            assert cls.socket == f"{cls.run_dir}/mosaic-term/{cls.window.pid}.sock" and cls.socket.startswith(TEMP + os.sep), cls.socket
            until(lambda: cls.mosaic("status").count(" idle ") == 1, 60, "the fake agents", cls.window)
        except AssertionError as e:
            seen = "\n".join(cls.mosaic(*words) for words in [("status",)] + [("read", str(n)) for n in range(1, 6)]) if hasattr(cls, "socket") else ""
            with open(cls.log) as log:
                raise AssertionError(f"{e}\n{seen}\n{log.read()[-3000:]}") from None

    @classmethod
    def mosaic(cls, *words):
        """The command line from outside, aimed at our own socket."""
        done = subprocess.run([sys.executable, PROGRAM, *words], env=dict(cls.env, MOSAIC_SOCKET=cls.socket), cwd=cls.project,
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def in_the_lead_pane(self, command, seconds=60):
        """Type a command into the shell of pane 1 and give back what it printed."""
        out, code = self.folder + "/out", self.folder + "/code"
        for path in (out, code):
            if os.path.exists(path):
                os.remove(path)
        self.mosaic("send", "1", f"{command} > {out} 2>&1; echo $? > {code}.tmp; mv {code}.tmp {code}")
        until(lambda: os.path.exists(code), seconds, command, self.window)
        with open(out) as f, open(code) as c:
            text = f.read()
            self.assertEqual(c.read().strip(), "0", f"{command}\n{text}")
        return text

    def texts(self, name):
        with open(self.home + "/texts.jsonl") as f:
            return [(pane, tool, text) for pane, tool, text in map(json.loads, f) if f"{name}.done.md" in text]

    def test_four_tasks(self):
        pane = dict(line.split("=", 1) for line in self.in_the_lead_pane("env | grep ^MOSAIC_").splitlines())
        self.assertEqual((pane["MOSAIC_PANE"], pane["MOSAIC_SOCKET"]), ("1", self.socket))

        sent = self.in_the_lead_pane("(" + " && ".join(f"mosaic task send 'ex {n}' .tasks/{name}.md" for n, name in enumerate(PLAN, 1)) + ")")
        for name in PLAN:
            self.assertIn(f".tasks/{name}.md: ", sent)
        shown = self.in_the_lead_pane("mosaic task wait --timeout 100", 120)

        with self.subTest("fails, is sent back, passes"):
            self.assertIn("=== .tasks/retry.md · ex 1 · CHECK PASSED: echo checking retry; exit $(cat retry.result)\nResult: retry, attempt 2\n", shown)
            first, second = self.texts("retry")
            self.assertEqual((first[:2], second[:2]), (("2", "claude"), ("2", "claude")))
            self.assertIn("The check failed (exit 1): echo checking retry", second[2])
        with self.subTest("fails three times and stops"):
            self.assertIn("=== .tasks/never.md · ex 2 · CHECK STILL FAILS after 3 attempts (exit 1): ", shown)
            self.assertEqual([t[:2] for t in self.texts("never")], [("3", "claude")] * 3)
        with self.subTest("the budget is used up"):
            self.assertIn("=== .tasks/dear.md · ex 3 · OVER BUDGET: 12k of 10k new tokens after 1 attempt, the check still fails (exit 1): ", shown)
            self.assertEqual([t[:2] for t in self.texts("dear")], [("4", "codex")])

        with self.subTest("Antigravity, from the database that it holds open"):
            self.assertIn("=== .tasks/gem.md · ex 4 · CHECK PASSED: ", shown)
            self.assertEqual([t[:2] for t in self.texts("gem")], [("5", "agy")])

        with self.subTest("the history"):
            with open(self.project + "/.mosaic/costs.jsonl") as f:
                text = f.read()
            found = {e["task"]: e for e in map(json.loads, text.splitlines())}
            self.assertEqual(len(text.splitlines()), 4)
            self.assertNotIn(self.folder, text)
            self.assertEqual({t: (e["result"], bool(e["over_budget"]), [(a["model"], a["tokens"]) for a in e["attempts"]]) for t, e in found.items()},
                             {".tasks/retry.md": ("passed", False, [(OPUS, 1000), (OPUS, 2000)]),
                              ".tasks/never.md": ("failed", False, [(OPUS, 100), (OPUS, 200), (OPUS, 400)]),
                              ".tasks/dear.md": ("failed", True, [(CODEX, 12_000)]),
                              ".tasks/gem.md": ("passed", False, [(NEON, 3000)])})
        with self.subTest("list and costs"):
            shown, costs = self.in_the_lead_pane("(mosaic task list && echo ===== && mosaic task costs)").split("=====\n")
            shown = shown.splitlines()
            lines = {name: next(ln for ln in shown if f".tasks/{name}.md" in ln) for name in PLAN}
            self.assertRegex(lines["retry"], r"^passed .* · 3k tokens · opus-4\.5$")
            self.assertRegex(lines["never"], r"^failed .* · 700 tokens · opus-4\.5$")
            self.assertRegex(lines["dear"], r"^failed .* · 12k of 10k tokens · gpt-5-codex$")
            self.assertRegex(lines["gem"], r"^passed .* · 3k tokens · .*neon")
            self.assertRegex(costs, r"(?m)^ *2 +1 +0 +4k .*opus-4\.5$")           # 3700 tokens for the one that passed
            self.assertRegex(costs, r"(?m)^ *1 +0 +0 +- .*gpt-5-codex$")
            self.assertRegex(costs, r"(?m)^ *1 +1 +1 +3k .*neon")
            self.assertIn("Not money.", costs)
        with self.subTest("the window is well"):
            self.assertIsNone(self.window.poll())
            with open(self.log) as f:
                self.assertNotIn("Traceback", f.read())


if __name__ == "__main__":
    unittest.main()
