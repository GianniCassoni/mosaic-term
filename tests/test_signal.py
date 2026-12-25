"""mosaic-signal: what each hook of Claude Code and Codex' notify report, and that the little program never disturbs the agent."""
import errno
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from helpers import TEMP
import side_by_side

load_tests = side_by_side.load_tests

SIGNAL = os.path.join(os.path.dirname(os.path.abspath(os.environ.get("MOSAIC_PROGRAM") or Path(__file__).resolve().parents[1] / "bin" / "x")),
                      "mosaic-signal")


class Listener:
    """A pretended Mosaic: keeps the lines it gets. answers=False: it accepts, but never says a word."""
    def __init__(self, path, answers=True):
        self.lines, self.answers, self.held = [], answers, []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen(8)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.server.accept()
            except OSError:
                return
            with c.makefile("rb") as f:
                self.lines.append(json.loads(f.readline()))
            if self.answers:
                c.sendall(b'{"ok": true}\n')
                c.close()
            else:
                self.held.append(c)

    def close(self):
        self.server.close()
        for c in self.held:
            c.close()


class Signals(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="s-", dir=TEMP)
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.path = os.path.join(self.folder, "sock")

    def listen(self, **how):
        self.mosaic = Listener(self.path, **how)
        self.addCleanup(self.mosaic.close)

    def run_it(self, data=b"", *words, env=(), stdin=None):
        """Every call, whatever it gets: nothing printed, exit 0, under 3 seconds."""
        given = {"PATH": "/usr/bin:/bin", "HOME": self.folder, "PYTHONDONTWRITEBYTECODE": "1", "MOSAIC_SOCKET": self.path, "MOSAIC_PANE": "3", **dict(env)}
        given = {k: v for k, v in given.items() if v is not None}
        since = time.monotonic()
        how = {"stdin": stdin} if stdin is not None else {"input": data}
        done = subprocess.run([sys.executable, SIGNAL, *words], env=given, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, **how)
        took = time.monotonic() - since
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))
        self.assertLess(took, 3)
        return took

    def hook(self, name, *words, **more):
        before = len(self.mosaic.lines)
        self.run_it(json.dumps({"session_id": "abc-1", "hook_event_name": name, **more}).encode(), *words)
        new = self.mosaic.lines[before:]
        self.assertLessEqual(len(new), 1)
        return new[0] if new else None

    def test_each_hook(self):
        self.listen()
        for name, more, event in (
                ("SessionStart", {"source": "startup"}, "start"), ("SessionStart", {"source": "resume"}, "start"),
                ("SessionStart", {"source": "compact"}, None),
                ("UserPromptSubmit", {"prompt": "x"}, "prompt"),
                ("Stop", {}, "stop"), ("Stop", {"background_tasks": []}, "stop"),
                ("Stop", {"background_tasks": [{"type": "subagent"}]}, "prompt"),
                ("Notification", {"notification_type": "permission_prompt"}, "approval"),
                ("PermissionRequest", {"tool_name": "Bash", "tool_input": {"command": "ls"}}, "approval"),
                ("PermissionRequest", {"agent_id": "a1", "tool_name": "Edit"}, "approval"),
                ("StopFailure", {"error": "rate_limit"}, "halt"), ("StopFailure", {"error": "unknown", "background_tasks": [{}]}, "halt"),
                ("Interrupt", {"source": "user", "reason": "stop"}, "halt"),
                ("PreToolUse", {}, None), ("SomethingNew", {}, None), (None, {}, None)):
            with self.subTest(name, **more):
                want = event and {"cmd": "signal", "from": 3, "event": event, "session": "abc-1", "hooks": 2}
                self.assertEqual(self.hook(name, "hooks2", **more), want)

    def test_an_agent_from_before_the_update(self):
        """The same file, called by the old command line: it must not claim hooks that this agent doesn't have."""
        self.listen()
        for words in ((), ("hooks3",), ("something",)):
            with self.subTest(words):
                self.assertEqual(self.hook("Stop", *words), {"cmd": "signal", "from": 3, "event": "stop", "session": "abc-1"})

    def test_codex(self):
        self.listen()
        done = json.dumps({"type": "agent-turn-complete", "thread-id": "t-9", "last-assistant-message": "ready"})
        self.run_it(b"", "codex", done)
        self.assertEqual(self.mosaic.lines, [{"cmd": "signal", "from": 3, "event": "stop", "session": "t-9", "hooks": 2}])
        for words in (("codex", json.dumps({"type": "other"})), ("codex", "{"), ("codex",), ("other", done), ("hooks2", done), (done,)):
            with self.subTest(words):
                self.run_it(b"", *words)
        self.assertEqual(len(self.mosaic.lines), 1)         # only the word "codex" makes the last argument count

    def test_broken_input(self):
        self.listen()
        for data in (b"", b"{", b"null", b"[1]", b'"Stop"', b"7", b"\xff\xfe\x00", b"[" * 200000, b'{"hook_event_name": ["Stop"]}', b'{"hook_event_name": {}}'):
            with self.subTest(data[:20]):
                self.run_it(data, "hooks2")
        self.assertEqual(self.mosaic.lines, [])
        self.run_it(b'{"hook_event_name": "PermissionRequest", "tool_input": "\xff"}', "hooks2")
        self.assertEqual([m["event"] for m in self.mosaic.lines], ["approval"])      # a bad letter in a command hides no question

    def test_huge_input(self):
        self.listen()
        self.assertEqual(self.hook("PermissionRequest", "hooks2", tool_input={"content": "long line\n" * 2_000_000})["event"], "approval")

    def test_input_that_never_ends(self):
        self.listen()
        end, keep = os.pipe()
        self.addCleanup(os.close, keep)
        os.write(keep, b'{"hook_event_name": "Stop"')
        with os.fdopen(end, "rb") as stdin:
            self.assertGreater(self.run_it(None, "hooks2", stdin=stdin), 1)
        self.assertEqual(self.mosaic.lines, [])

    def test_mosaic_does_not_answer(self):
        self.listen(answers=False)
        self.assertEqual(self.hook("PermissionRequest", "hooks2")["event"], "approval")

    def test_mosaic_does_not_even_accept(self):
        """The queue of the socket is full. On Linux the next one hangs while it connects, on macOS it is refused at once. (There listen(0)
        means the most that is allowed, 128: xnu, bsd/kern/uipc_socket.c, solisten.)"""
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(self.path)
        server.listen(1)
        for _ in range(300):
            c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(c.close)
            c.setblocking(False)
            full = c.connect_ex(self.path)
            if full:
                break
        else:
            self.fail("300 connections to listen(1) and its queue is still not full")
        self.assertIn(full, (errno.EAGAIN, errno.ECONNREFUSED), os.strerror(full))
        self.run_it(b'{"hook_event_name": "Stop"}', "hooks2")

    def test_mosaic_refuses(self):
        """What a full queue is on macOS, here on every system: a socket on which nobody listens."""
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(self.path)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            self.assertEqual(c.connect_ex(self.path), errno.ECONNREFUSED)
        self.run_it(b'{"hook_event_name": "Stop"}', "hooks2")

    def test_mosaic_is_gone(self):
        stop = b'{"hook_event_name": "Stop"}'
        self.run_it(stop, "hooks2")                                      # no such file
        with open(self.path, "w"):
            pass
        self.run_it(stop, "hooks2")                                      # not a socket
        for env in ({"MOSAIC_SOCKET": None}, {"MOSAIC_PANE": None}, {"MOSAIC_PANE": "x"}, {"MOSAIC_SOCKET": "/" + "x" * 300}):
            with self.subTest(env):
                self.run_it(stop, "hooks2", env=env)

    def test_closed_by_the_agent(self):
        """No input at all and nobody who listens to the output."""
        self.listen()
        script = 'exec "$0" "$1" hooks2 <&- >&- 2>&-'
        env = {"PATH": "/usr/bin:/bin", "MOSAIC_SOCKET": self.path, "MOSAIC_PANE": "3"}
        self.assertEqual(subprocess.run(["/bin/sh", "-c", script, sys.executable, SIGNAL], env=env, timeout=20).returncode, 0)


if __name__ == "__main__":
    unittest.main()
