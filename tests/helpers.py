"""What the tests share: the program as a module, a fake window, a fake clock, fake session files.

Nothing here opens a window, starts an agent or touches your own files: HOME and all runtime folders are temporary,
and they are set before the program is loaded, because it fixes its paths while it loads.
MOSAIC_PROGRAM=/some/copy tests another copy of the program.
"""
import ast
import atexit
import contextlib
import functools
import importlib.machinery
import importlib.util
import inspect
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
import warnings
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

PROGRAM = os.path.abspath(os.environ.get("MOSAIC_PROGRAM") or Path(__file__).resolve().parents[1] / "bin" / "mosaic-term")

# ---------------------------------------------------------------- leave no __pycache__ behind
# Python has already stored this file and the first test file, before a line of them ran: take those two away again.
sys.dont_write_bytecode = True
for _module in list(sys.modules.values()):
    if os.path.dirname(os.path.abspath(getattr(_module, "__file__", None) or "/")) == os.path.dirname(os.path.abspath(__file__)):
        with contextlib.suppress(OSError, TypeError, AttributeError):       # Python 3.15 has no __cached__
            os.remove(getattr(_module, "__cached__", None) or importlib.util.cache_from_source(_module.__file__))
with contextlib.suppress(OSError):
    os.rmdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "__pycache__"))       # only when it is empty now

from fake_agy import AgyTalk  # noqa: E402

# ---------------------------------------------------------------- clean environment
TEMP = os.path.realpath(tempfile.mkdtemp(prefix="mosaic-tests-"))
atexit.register(shutil.rmtree, TEMP, ignore_errors=True)
HOME = os.path.join(TEMP, "home")
for _name in [n for n in os.environ if n.startswith(("MOSAIC", "GIT_")) and n != "MOSAIC_PROGRAM"]:
    del os.environ[_name]
for _name, _folder in (("HOME", HOME), ("XDG_CONFIG_HOME", HOME + "/.config"), ("XDG_CACHE_HOME", HOME + "/.cache"),
                       ("XDG_DATA_HOME", HOME + "/.local/share"), ("XDG_RUNTIME_DIR", os.path.join(TEMP, "run"))):
    os.makedirs(_folder, mode=0o700, exist_ok=True)
    os.environ[_name] = _folder
os.environ.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", NO_AT_BRIDGE="1")


def load_program():
    try:
        import gi
        for name, version in (("Gtk", "3.0"), ("Gdk", "3.0"), ("Vte", "2.91"), ("GdkPixbuf", "2.0")):
            gi.require_version(name, version)
    except (ImportError, ValueError) as e:
        raise unittest.SkipTest(f"mosaic-term needs GTK 3 and VTE for Python, which are missing here: {e}")
    loader = importlib.machinery.SourceFileLoader("mosaic_term", PROGRAM)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("mosaic_term", loader))
    loader.exec_module(module)
    for path in (module.RUNTIME_DIR, module.SESSION_DIR, module.LAYOUT_DIR):
        assert os.path.realpath(path).startswith(TEMP + os.sep), f"{path} is not in the temporary folder"
    return module


mosaic = load_program()


# ---------------------------------------------------------------- time
class Clock:
    """Stands in for the time module inside the program: sleeping only moves the hands."""

    def __init__(self):
        self.now = time.time()

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds
        time.sleep(0.005)                       # real checks run in real time: let them

    def __getattr__(self, name):
        return getattr(time, name)


# ---------------------------------------------------------------- the window
class FakeWindow:
    """Answers like the window. `asked` holds every request, `typed` every text that reached a pane, as (pane, text)."""

    def __init__(self, clock, folder, panes=2):
        self.clock, self.asked, self.typed = clock, [], []
        self.over = False                       # the total budget
        self.check_answer = "yes"
        self.unknown = set()                    # commands that this (old) window doesn't know
        self.tool, self.spent = "claude", []    # (moment, tokens, model) of the agents; with the tool "google" nothing can be read
        self.busy = {}                          # pane -> the texts that wait until its agent is free
        self.on_type = None                     # called with (pane, text): the fake agent
        self.panes = {n: {"pane": n, "name": f"ex {n}", "label": f"ex {n}", "role": "exec", "team": None, "state": "running",
                          "command": "claude", "cwd": folder, "turn": "working", "turn_at": clock.now, "asking": False, "queued": 0,
                          "quiet_seconds": 0, "team_quiet": 0, "detached": False, "tasks": {}, "sessions": []} for n in range(1, panes + 1)}
        self.lock = threading.Lock()

    def __call__(self, req):
        with self.lock:
            self.asked.append(dict(req))
        cmd = req["cmd"]
        if cmd in self.unknown or not hasattr(self, "do_" + cmd):
            sys.exit(f"mosaic: unknown command {cmd!r}")
        return dict(getattr(self, "do_" + cmd)(req), ok=True)

    def find(self, ref):
        for p in self.panes.values():
            if str(ref) in (str(p["pane"]), p["name"]):
                return p
        sys.exit(f"mosaic: no pane {ref!r}")

    def do_pane(self, req):
        return {"info": dict(self.find(req["pane"]))}

    def do_status(self, _req):
        return {"panes": [dict(p) for p in self.panes.values()]}

    def do_send(self, req):
        pane = self.find(req["pane"])
        if pane["pane"] in self.busy:
            self.busy[pane["pane"]].append(req)
            return {"pane": pane["pane"], "queued": True}
        answer = {"pane": pane["pane"], "typed": self.clock.now, "sessions": list(pane["sessions"])}
        self.type(pane, req)
        return answer if req.get("task") else {"pane": pane["pane"]}

    def type(self, pane, req):
        self.typed.append((pane["pane"], req["text"]))
        if req.get("task"):
            pane["tasks"][req["task"]] = self.clock.now
        if self.on_type:
            self.on_type(pane["pane"], req["text"])

    def free(self, number):
        """The agent in this pane is done with its other work: it gets the texts that waited."""
        for req in self.busy.pop(number):
            self.type(self.panes[number], req)

    def do_budget(self, _req):
        return {"over": self.over}

    def do_prepare(self, _req):
        return {"notes": [], "copy": None, "root": None, "left_out": False}

    def do_check_ok(self, _req):
        return {"answer": self.check_answer}

    def do_inbox(self, _req):
        return {"mail": []}

    def spend(self, tokens, model="claude-opus-4-5"):
        self.spent.append((self.clock.now, tokens, model))

    def do_usage(self, req):
        if self.tool not in ("claude", "codex"):
            return {"tool": self.tool, "sessions": [], "tokens": None, "models": {}}
        start, end = req.get("start") or 0, req.get("end") or self.clock.now
        models = {}
        for moment, tokens, model in self.spent:
            if start <= moment <= end:
                models[model] = models.get(model, 0) + tokens
        return {"tool": self.tool, "sessions": ["11111111-2222-3333-4444-555555555555"], "tokens": sum(models.values()), "models": models}

    def sent(self, cmd):
        return [r for r in self.asked if r["cmd"] == cmd]


# ---------------------------------------------------------------- the program's own window code, without a window
@functools.lru_cache(None)
def program_tree():
    with open(PROGRAM) as f:
        return ast.parse(f.read())


def plain_values(cls):
    """What __init__ of this class of the program sets to plain values, like {} or None: the state the methods below start with."""
    body = next(n for n in program_tree().body if isinstance(n, ast.ClassDef) and n.name == cls.__name__).body
    init = next(n for n in body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
    found = {}
    for line in ast.walk(init):
        for target in line.targets if isinstance(line, ast.Assign) else []:
            both = zip(target.elts, line.value.elts) if isinstance(target, ast.Tuple) and isinstance(line.value, ast.Tuple) else [(target, line.value)]
            for name, value in both:
                if isinstance(name, ast.Attribute) and getattr(name.value, "id", "") == "self":
                    with contextlib.suppress(ValueError):
                        found[name.attr] = set() if ast.unparse(value) == "set()" else ast.literal_eval(value)
    return found


class AgentPane(mosaic.Pane):
    """A pane of the program whose terminal is missing: which agent runs there, and what it reads, is up to the test."""
    pids = itertools.count(10**8)               # no real process has such a number
    codex, agy = {}, {}                         # pid -> session id: the real ones hold their file open

    def __init__(self, window, number):         # not the program's: that one builds the terminal
        vars(self).update(plain_values(mosaic.Pane))
        self.app, self.idx, self.name, self.callsign = window, number - 1, f"executor {number}", f"ex {number}"
        self.role, self.team, self.copy, self.view, self.window, self.queue = "exec", 1, None, "term", None, []
        self.last_output, self.pid, self.argv, self.talk, self.typed = window.clock.now, 1, None, None, []

    def start(self, tool, talk=None):
        """An agent starts here; Claude and Codex with a new conversation, or `talk` again; agy only with a given one."""
        self.pid, self.argv, self.talk = next(self.pids), [tool], None
        if tool in ("claude", "codex"):
            self.talk = talk or Session(tool)
            if tool == "codex":
                self.codex[self.pid] = self.talk.id
            else:
                os.makedirs(HOME + "/.claude/sessions", exist_ok=True)
                with open(f"{HOME}/.claude/sessions/{self.pid}.json", "w") as f:
                    json.dump({"sessionId": self.talk.id}, f)
        if tool == "agy" and talk:
            self.talk, self.agy[self.pid] = talk, talk.id
        self.set_turn("done")
        return self.talk

    def exit(self):
        self.argv = self.talk = None
        self.set_turn(None)

    def spend(self, tokens):
        write = self.talk.call if isinstance(self.talk, AgyTalk) else self.talk.claude
        write(self.app.clock.now, new=tokens)

    def foreground(self):
        return (self.pid, self.argv) if self.argv else None

    def is_idle(self):
        return not self.argv

    def live_cwd(self):
        return self.app.folder

    def update_title(self):
        pass

    def send_text(self, text, enter=True):
        self.last_sent = self.app.clock.now
        self.set_turn("working")
        self.typed.append(text)


class Window:
    """One window with real answers: every method that is not here is the program's own."""

    def __init__(self, clock, folder, panes=2):
        vars(self).update(plain_values(mosaic.Mosaic))
        self.clock, self.folder, self.said = clock, folder, []
        self.tokens, self.layout_theme, self.strict_checks = mosaic.TokenMeter(), None, False       # every check is allowed
        self.panes = [AgentPane(self, n) for n in range(1, panes + 1)]

    def __getattr__(self, name):
        inspect.getattr_static(mosaic.Mosaic, name)                     # AttributeError when the program has no such thing
        return getattr(mosaic.Mosaic, name).__get__(self) if inspect.isfunction(inspect.getattr_static(mosaic.Mosaic, name)) \
            else getattr(mosaic.Mosaic, name)

    def __call__(self, req):
        """As over the socket."""
        self.deliver()
        answers = []
        self.answer(json.loads(json.dumps(req)), lambda resp: answers.append(json.loads(json.dumps(resp))))
        if not answers[0].get("ok"):
            sys.exit("mosaic: " + answers[0].get("error", "error"))
        return answers[0]

    def close(self, pane):
        """The other panes keep their numbers."""
        pane.exit()
        self.panes.remove(pane)

    def open(self):
        """A new pane, with the lowest number that is free, as the program numbers them."""
        used = {p.idx + 1 for p in self.panes}
        self.panes.append(AgentPane(self, next(n for n in itertools.count(1) if n not in used)))
        return self.panes[-1]

    def deliver(self):
        """Part of what the window does every second: a free agent gets the next text that waits."""
        for p in self.panes:
            if p.queue and p.free() and not p.is_idle():
                p.type_entry(p.queue.pop(0))

    def in_thread(self, fn, done):
        """Another thread, as in the program, but we wait for it."""
        out = [None, None]

        def work():
            try:
                out[1] = fn()
            except Exception as e:  # noqa: BLE001
                out[0] = str(e) or type(e).__name__
        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        done(*out)

    job = in_thread

    def boss_folder(self):
        return self.folder

    def refresh_controls(self):
        pass

    def attention(self, text):
        self.said.append(text)


# ---------------------------------------------------------------- a project with tasks
def git(folder, *args):
    done = subprocess.run(["git", "-C", folder, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


class ProjectCase(unittest.TestCase):
    """A temporary project folder as the current folder, a fake window in `ask`, and a clock that nobody waits for."""
    GIT = True

    def setUp(self):
        warnings.filterwarnings("ignore", "subprocess .* is still running", ResourceWarning)     # checks outlive `task wait` on purpose
        self.root = os.path.realpath(tempfile.mkdtemp(dir=TEMP))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        if self.GIT:
            os.mkdir(os.path.join(self.root, ".git"))
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.clock = Clock()
        patch = mock.patch.object(mosaic, "time", self.clock)
        patch.start()
        self.addCleanup(patch.stop)
        self.ask = FakeWindow(self.clock, self.root)

    def write(self, path, text):
        path = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        os.utime(path, (self.clock.now, self.clock.now))
        return path

    def task_file(self, name, body="Do it.\n"):
        self.write(f".tasks/{name}.md", f"# {name}\n{body}")
        return f".tasks/{name}.md"

    def report(self, name, text="Result: done."):
        """The agent writes its report, a moment after it got the task."""
        self.clock.now += 5
        return self.write(f".tasks/{name}.done.md", text)

    def client(self, *words):
        """`mosaic task ...`: what it printed. A stop with a message or code is kept in self.stopped."""
        out, self.stopped = io.StringIO(), None
        with contextlib.redirect_stdout(out):
            try:
                mosaic.task_client(self.ask, list(words))
            except SystemExit as e:
                self.stopped = e.code
        return out.getvalue()

    def wait(self, *files, timeout=600):
        return self.client("wait", *files, "--timeout", str(timeout))

    def state(self, name):
        return mosaic.Task(f".tasks/{name}.md").d

    def agent(self, *reports, name="a"):
        """A fake agent. For each text it gets it does the next of these: (report, does the check pass, tokens it needs)."""
        todo = list(reports)

        def work(_pane, _text):
            if todo:
                text, good, tokens = (*todo.pop(0), 0)[:3]
                self.clock.now += 5
                self.ask.spend(tokens)
                self.clock.now += 5
                self.write("good", "0" if good else "1")
                self.write(f".tasks/{name}.done.md", text)
        self.ask.on_type = work

    CHECK = "Check: echo running; exit $(cat good)\n"             # succeeds if the file `good` holds a 0


class PaneCase(ProjectCase):
    """Tasks in panes of the program's own window code (Window). one, two: the panes of the first window."""

    def setUp(self):
        super().setUp()
        real = mosaic.codex_session, mosaic.agy_session

        def agy_session(pids):
            return next((AgentPane.agy[pid] for pid in pids if pid in AgentPane.agy), None) or real[1](pids)
        patch = mock.patch.multiple(mosaic, codex_session=lambda pid: AgentPane.codex.get(pid) or real[0](pid), agy_session=agy_session)
        patch.start()
        self.addCleanup(patch.stop)
        self.windows = []
        self.ask = self.new_window()
        self.one, self.two = self.ask.panes

    def new_window(self):
        self.windows.append(Window(self.clock, self.root))
        return self.windows[-1]

    def later(self, seconds):
        """Time goes by; every window looks at its panes, as it does every ten seconds."""
        self.clock.now += seconds
        for window in self.windows:
            window.deliver()
            window.count_tokens()

    def send(self, pane, name, body=None):
        out = self.client("send", str(pane), self.task_file(name, self.CHECK if body is None else body))
        self.assertIsNone(self.stopped)
        return out

    def finish(self, pane, name, tokens=0, good=True):
        """The agent works a little, writes its report and ends its turn."""
        self.later(5)
        if tokens:
            pane.spend(tokens)
        self.write("good", "0" if good else "1")
        self.report(name)
        pane.set_turn("done")
        self.later(1)

    def attempts(self, name, *keys):
        return [tuple(a[k] for k in keys) for a in self.state(name).get("attempts") or []]

    def history(self):
        with open(".mosaic/costs.jsonl") as f:
            return [json.loads(line) for line in f]


class QuestionCase(PaneCase):
    """The window asks before a check runs; the questions are kept in self.questions. Projects are made in self.base."""
    GIT = False

    def setUp(self):
        self.questions = []
        test = self

        class Dialog:
            def __init__(self, *_args, **_kwargs):
                self.text = ""
                test.questions.append(self)

            def format_secondary_text(self, text):
                self.text = text

            def connect(self, _signal, answer):
                self.answer = answer

            def __getattr__(self, _name):
                return lambda *_args: None
        gtk = types.SimpleNamespace(MessageDialog=Dialog, MessageType=mosaic.Gtk.MessageType, ResponseType=mosaic.Gtk.ResponseType)
        patch = mock.patch.object(mosaic, "Gtk", gtk)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()
        self.base = self.root
        self.rules_file = rules = os.path.join(HOME, ".config", "mosaic-term", "allowed-checks.json")
        os.makedirs(os.path.dirname(rules), exist_ok=True)
        self.addCleanup(lambda: os.path.exists(rules) and os.remove(rules))

    def new_window(self):
        window = super().new_window()
        vars(window).update(strict_checks=True, once_allowed=set(), refused=set(), asking=set(), check_windows=[],
                            set_urgency_hint=lambda _on: None, refresh_allow_ui=lambda: None)
        return window

    def folder(self, *parts):
        path = os.path.join(self.base, *parts)
        os.makedirs(path, exist_ok=True)
        return path

    def repository(self, name):
        path = self.folder(name)
        git(path, "init", "-q")
        git(path, "commit", "-q", "--allow-empty", "-m", "start")
        return path

    def project(self, path):
        """From now on the task files are here, and the panes too."""
        self.root = path
        os.chdir(path)
        for window in self.windows:
            window.folder = path
        return path

    def rules(self, data=None):
        if data is not None:
            with open(self.rules_file, "w") as f:
                f.write(data if isinstance(data, str) else json.dumps(data))
        with open(self.rules_file) as f:
            return json.load(f)

    def allowed(self, command, folder):
        return self.ask({"cmd": "check_ok", "check": command, "cwd": folder})["answer"]

    TOUCH = "touch PWNED"

    def allow(self, how, folder, command=TOUCH):
        """The user allows the command in this folder: 'saved' (always) or 'once'."""
        n = len(self.questions)
        self.assertEqual(self.allowed(command, folder), "ask")
        kinds = mosaic.Gtk.ResponseType
        self.questions[n].answer(self.questions[n], kinds.ACCEPT if how == "saved" else kinds.OK)
        del self.questions[n:]

    def settle(self, seconds=0.15):
        """Real time, for a check that should not have been started."""
        time.sleep(seconds)

    def hand_out(self, cwd, check=TOUCH, name="a"):
        self.one.live_cwd = lambda: cwd
        self.one.start("claude")
        self.send(1, name, f"Check: {check}\n")
        self.later(1)
        self.report(name)

    def state_file(self, name="a"):
        return mosaic.Task(f".tasks/{name}.md").file("json")


# ---------------------------------------------------------------- lines of the history
T = 1_750_000_000                               # some moment; session files and history are relative to it


def attempt(tokens, result, seconds=100, model="claude-opus-4-5", tool="claude"):
    return {"start": T, "end": T + seconds, "tool": tool, "model": model, "tokens": tokens,
            "models": {model: tokens} if tokens is not None else {}, "seconds": seconds, "result": result}


def entry(*attempts, task=".tasks/a.md", **more):
    result = {"no check": "reported"}.get(attempts[-1]["result"], attempts[-1]["result"])
    return dict({"time": T, "task": task, "who": "ex 1", "result": result, "over_budget": False, "budget": None, "attempts": list(attempts)}, **more)


# ---------------------------------------------------------------- session files
def stamp(moment):
    return datetime.fromtimestamp(moment, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Session:
    """A session file as Claude or Codex writes it, in the temporary home."""

    def __init__(self, tool="claude", subagent_of=None):
        self.id = str(uuid.uuid4())
        if tool == "codex":
            self.path = f"{HOME}/.codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{self.id}.jsonl"
        elif subagent_of:
            self.path = f"{subagent_of.path[:-6]}/subagents/agent-{self.id[:8]}.jsonl"
        else:
            self.path = f"{HOME}/.claude/projects/-tmp-project/{self.id}.jsonl"
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        open(self.path, "a").close()

    def raw(self, text):
        with open(self.path, "a") as f:
            f.write(text)

    def line(self, at, **fields):
        self.raw(json.dumps(dict(fields, timestamp=stamp(at))) + "\n")

    def claude(self, at, new=0, out=0, cached=0, created=0, id=None, model="claude-opus-4-5"):
        """One line of an answer. new + created + out count, cached does not."""
        self.line(at, type="assistant", message={"id": id or "msg_" + uuid.uuid4().hex, "role": "assistant", "model": model, "usage": {
            "input_tokens": new, "cache_creation_input_tokens": created, "cache_read_input_tokens": cached, "output_tokens": out}})

    def codex_model(self, at, model):
        self.line(at, type="turn_context", payload={"model": model, "cwd": "/tmp/project"})

    def codex(self, at, total, cached=0, last=None):
        """The running total after a turn: `total` new tokens, a tenth of them output. last: how many of them this turn needed."""
        def numbers(new):
            out = new // 10
            return {"input_tokens": new - out + cached, "cached_input_tokens": cached, "output_tokens": out, "total_tokens": new + cached}
        info = {"total_token_usage": numbers(total)}
        if last is not None:
            info["last_token_usage"] = numbers(last)
        self.line(at, type="event_msg", payload={"type": "token_count", "info": info})
