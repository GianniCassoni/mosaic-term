"""The parts behind writing from the phone, one by one: what a screen shows, what may be typed, files in and out, the last answer."""
import contextlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import side_by_side
from fake_telegram import OTHER_TOKEN, TOKEN
from helpers import HOME, PROGRAM, TEMP, ProjectCase, mosaic

load_tests = side_by_side.load_tests
RULE = "─" * 60


def screens():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "phone_screens.json")) as f:
        return json.load(f)


class Composer(unittest.TestCase):
    """Is the agent's own input line there, and is it empty? "Don't know" is always the safe answer."""

    def test_every_screen(self):
        for n, s in enumerate(screens()):
            with self.subTest(n, tool=s["tool"], state=s["state"]):
                self.assertEqual(mosaic.composer(s["tool"], s["lines"], s["cursor"]), s["expect"], "\n".join(s["lines"]))

    def test_never_empty(self):
        """Whatever else is on the screen: a prompt, a menu, the question about trust, or nothing."""
        for n, s in enumerate(screens()):
            if s["state"] in ("permission", "menu", "trust"):
                for tail in ([], [""] * 5):
                    with self.subTest(n):
                        self.assertNotEqual(mosaic.composer(s["tool"], s["lines"] + tail, s["cursor"]), "empty")
                        self.assertNotEqual(mosaic.composer(s["tool"], ["● Done.", ""] + s["lines"], None), "empty")
        for tool in ("claude", "codex", "agy", "", None):
            for lines in ([], [""], ["$ "], ["❯ "], ["› "], ["user@host:~$ "], [RULE], [RULE, RULE]):
                with self.subTest(tool=tool, lines=lines):
                    self.assertNotEqual(mosaic.composer(tool, lines, [0, 2]), "empty")

    def test_a_drawing_of_it(self):
        """An answer can quote an empty input line: the real one is the last."""
        box = [RULE, "❯\xa0", RULE]
        prompt = next(s for s in screens() if s["tool"] == "claude" and s["state"] == "permission")["lines"]
        self.assertNotEqual(mosaic.composer("claude", [*box, "", *prompt], None), "empty")
        self.assertNotEqual(mosaic.composer("claude", [*box, "", RULE, "❯\xa0half a li", RULE], None), "empty")
        for below in (["  Save the changes?", "❯ Yes", "  No"], ["  Save the changes?", " ❯ Yes", "   No", "", " Enter to confirm"]):     # no numbers
            self.assertNotEqual(mosaic.composer("claude", [*box, "", *below], None), "empty")
        for below in (["  Save the changes?", "> Yes", "  No"], ["> Yes", "  No"], ["  Really go on?"]):           # and without an arrow
            self.assertNotEqual(mosaic.composer("claude", [*box, "", *below], None), "empty", below)
        self.assertEqual(mosaic.composer("claude", ["● Done.", "", *box, "  ? for shortcuts"], None), "empty")
        self.assertNotEqual(mosaic.composer("codex", ["› Ask Codex to do anything", "", "› half", ""], [2, 6]), "empty")

    def test_at_work(self):
        """What stands right above the input line of Claude; further up is old output."""
        box = [RULE, "❯\xa0", RULE, "  ? for shortcuts"]
        for lines, works in ((["✶ Gesticulating… (12s)", ""], True), (["● Done.", "", "* Thinking… (3s)", "  one more line", ""], True),
                             (["  12s · esc to interrupt", ""], True), (["● Done.", ""], False), (["- Introduction…", "- Summary…", ""], False),
                             (["● Reading…", "one", "two", "", "three", ""], False), (["✶ Gesticulating…", "a", "b", "c"], False), ([], False)):
            with self.subTest(lines):
                self.assertIs(bool(mosaic.at_work([*lines, *box])), works)

    def test_choice_open(self):
        """A numbered choice of the agent, and no input line below it."""
        for n, s in enumerate(screens()):
            sign = {"claude": "❯", "codex": "›"}[s["tool"]]
            numbered = any(re.match(rf"\s*{sign}\s*\d+\.", line) for line in s["lines"])
            with self.subTest(n, tool=s["tool"], state=s["state"]):
                if s["state"] in ("permission", "menu", "trust") and numbered:
                    self.assertTrue(mosaic.choice_open(s["tool"], s["lines"], s["cursor"]), "\n".join(s["lines"]))
                elif s["state"] not in ("permission", "menu", "trust"):
                    self.assertFalse(mosaic.choice_open(s["tool"], s["lines"], s["cursor"]), "\n".join(s["lines"]))
                    if s["expect"]:             # an old message above it, that begins like a choice
                        old = [f"{sign} 1. do this", "  2. and that", "", "● Done.", ""]
                        cursor = s["cursor"] and [s["cursor"][0] + len(old), s["cursor"][1]]
                        self.assertFalse(mosaic.choice_open(s["tool"], old + s["lines"], cursor), "\n".join(old + s["lines"]))
        for tool in ("claude", "codex"):
            for lines in ([], ["$ "], ["● Done.", "  1. a", "  2. b"]):
                self.assertFalse(mosaic.choice_open(tool, lines, [0, 0]))

    def test_layouts(self):
        """Every form of a choice that we know of, for all three tools, and what only looks like one."""
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "choice_layouts.json")) as f:
            rows = json.load(f)
        self.assertGreater(len(rows), 50)
        for row in rows:
            with self.subTest(row["name"], tool=row["tool"], open=row["open"]):
                self.assertIs(bool(mosaic.choice_open(row["tool"], row["lines"], row["cursor"], row.get("own") or "")), row["open"], "\n".join(row["lines"]))

    def test_long_folder(self):
        """One long folder is shown once."""
        with mock.patch.dict(os.environ, {"HOME": "/srv/toy"}):
            name = "a" * 120
            for path in (f"/srv/toy/{name}", f"/{name}"):
                shown = mosaic.shown_folder(path)
                self.assertLessEqual(len(shown), 101)
                self.assertEqual(shown.count("/"), 1, shown)
                self.assertRegex(shown, "a…|…a")
            shown = mosaic.shown_folder(f"/srv/toy/first/{name}/last")
            self.assertTrue(shown.startswith("~/first/") and shown.endswith("/last"), shown)

    def test_choice_open_and_our_own_text(self):
        """A text that begins like a choice, in the input line itself."""
        r = "─" * 60
        for own in ("1. first\n\n2. second", "1. first\n2. second"):
            box = own.split("\n")
            field = ["› " + box[0], *("  " + b if b else "" for b in box[1:])]
            with self.subTest(own=own, tool="codex"):
                self.assertFalse(mosaic.choice_open("codex", ["", *field, "", "  ? for shortcuts"], [len(field), 11], own))
            field[0] = "❯\xa0" + box[0]
            with self.subTest(own=own, tool="claude"):
                self.assertFalse(mosaic.choice_open("claude", ["● Done.", "", r, *field, r, "  ? for shortcuts"], [2 + len(field), 11], own))
        self.assertTrue(mosaic.choice_open("codex", ["", "› 1. Yes, proceed (y)", "  2. No (esc)", "", "  Press enter to confirm or esc to cancel"], [1, 0],
                                           "1. first\n\n2. second"))
        with self.subTest("a suggestion"):
            self.assertFalse(mosaic.choice_open("claude", ["● Done.", "", r, "❯\xa01. write the tests", r, "  ? for shortcuts", *[""] * 20], [3, 2]))

    def test_choice_open_of_antigravity(self):
        r = "─" * 40
        for lines, is_open in (
                (["  Old text.", "─" * 24, "> 1. make a file", "● Create(~/toy/a.py)", "", "Create file", r, "", "~/toy/a.py  +1", "  1  + x = 1", "",
                  "Allow creation of this file?", "> 1. Yes, allow creation", "  2. No, deny creation", "", "  ↑/↓ Navigate · tab Amend · f full diff",
                  "esc to cancel      Toy Model"], True),
                (["Accept this file edit?", "  1. Yes, accept this change", "> 2. No, reject this change", "", "esc to cancel      Toy Model"], True),
                ([r, ">", r, "Action required (1 left)", "› □ new toy_plan.md   open  approve reject", "     > 1. **Toy**: blue or red?", "",
                  "Keyboard: ↑/↓ Navigate  y/n Approve/reject  shift+a Approve all", "      plan · Toy Model"], True),
                (["  Done.", r, "> Auto mode: edits & safe commands auto-approved (shift+tab to cycle)", r, "? for shortcuts      auto · Toy Model"], False),
                (["─" * 24, "> 1. Yes, do it", "  2. and that", "  Done.", r, ">", r, "? for shortcuts      Toy Model"], False),
                (["  Done.", r, "> 1. first", "  2. second", r, "? for shortcuts      Toy Model"], True)):       # a draft: can't be told apart, so it waits
            with self.subTest(lines[0], open=is_open):
                self.assertIs(bool(mosaic.choice_open("agy", lines, [0, 0])), is_open)

    def test_other_tools(self):
        for s in screens():
            self.assertIsNone(mosaic.composer("agy", s["lines"], s["cursor"]))


class Gate(unittest.TestCase):
    def test_the_agent_ends_while_it_is_asked(self):
        """It can end between any two looks at it: the gate always has an answer, else the message would be lost without a word."""
        for tool in ("claude", "codex"):
            agent, rule = (tool, 7), "─" * 60
            lines = ["● Done.", "", rule, "❯", rule, "  ? for shortcuts"] if tool == "claude" else ["● Done.", "", "› Ask Codex", "", "  ? for shortcuts"]
            for looks in range(6):
                left = [agent] * looks
                pane = types.SimpleNamespace(agent_now=lambda: left.pop() if left else None, sign=("stop", 0, agent), hooks_of=agent, turn="done", stops={"x": 1},
                                             entered=0, typing=False, posting=False, left=None, queue=[], by_hand=-1e9, by_mosaic=-1e9,
                                             page=lambda: (lines + [""] * 20, [3, 2]), unseen=lambda: "", term=types.SimpleNamespace(get_column_count=lambda: 80))
                phone = object.__new__(mosaic.Phone)
                phone.conversation = lambda _pane: "x"
                for entry in (None, {"agent": agent, "line": "hello"}):
                    left[:] = [agent] * looks
                    with self.subTest(tool=tool, looks=looks, entry=bool(entry)):
                        verdict = phone.gate(pane, entry)
                        if looks == 0:
                            self.assertEqual(verdict[0], "refuse")
                        self.assertTrue(verdict == "" or verdict[0] in ("wait", "refuse") and verdict[1], verdict)


class SendText(unittest.TestCase):
    def test_the_agent_ends_after_the_paste(self):
        """Then a shell is in front, and an Enter would run the text there."""
        for looks in range(1, 5):
            left, typed, waiting = [("claude", 7)] * looks, [], []
            pane = object.__new__(mosaic.Pane)
            vars(pane).update(typing=False, left=None, posting=False, turn="", queue=[], by_hand=-1e9, term=types.SimpleNamespace(
                paste_text=lambda text: typed.append(text), feed_child=lambda data: typed.append(data)))
            pane.agent_now = lambda: left.pop() if left else None
            pane.look_first = lambda do, *_more, **_named: do("")
            pane.app = types.SimpleNamespace(panes=[pane])
            pane.update_title = lambda: None
            with self.subTest(looks=looks), mock.patch.object(mosaic.GLib, "timeout_add", lambda _ms, do, *args: waiting.append((do, args))):
                pane.send_text("rm something")
                while waiting:
                    do, args = waiting.pop(0)
                    do(*args)
                self.assertEqual(typed[:1], ["rm something"])
                if looks < 3:                   # it has ended before the last look: whoever is there now gets no Enter
                    self.assertEqual(typed[1:], [])


class Words(unittest.TestCase):
    def test_clean(self):
        for text, clean in (("hello", "hello"), ("a\nb", "a / b"), ("a\r\nb", "a / b"), ("a\tb", "a b"), ("  a  ", "a"), ("é 🙂 日本", "é 🙂 日本"),
                            ("a\u200b\u202e\ufeffb", "ab"), ("a\x1b[31mb", "a[31mb"), ("a\x00\x07\x7f\x9bb", "ab")):
            with self.subTest(text):
                self.assertEqual(mosaic.clean_message(text), (clean, ""))

    def test_refused(self):
        for text in ("/model", "!ls", "#x", "@x", "\\x", "  /model", "\n/model", "\u200b/model", "\u2066!ls", "\x1b/x", "", " \n ", "\u200b"):
            with self.subTest(text):
                _text, why = mosaic.clean_message(text)
                self.assertGreater(len(why), 10)

    def test_the_line(self):
        line = mosaic.typed_line("look at @file")
        self.assertEqual(line, "[from the user's phone] look at @file [end]")
        self.assertEqual(mosaic.LINE_LIMITS, {"claude": 700, "codex": 900})


class Inbox(ProjectCase):
    def save(self, name="a.txt", data=b"data", **more):
        return mosaic.inbox_save(self.root, name, data, **more)

    def test_names(self):
        folder = os.path.join(os.path.realpath(self.root), ".mosaic", "inbox")
        for name in ("a.txt", "../../etc/passwd", "/etc/passwd", "..", ".", "", ".bashrc", "a\nb", "a b;rm -rf x", "\u202egnp.exe", "é.txt", "x" * 500 + ".txt",
                     "a/../../b", "a\0b", "-rf", "CON", None):
            with self.subTest(name):
                path = self.save(name)
                self.assertEqual(os.path.dirname(path), folder)
                self.assertRegex(os.path.basename(path), r"\A\d{8}-\d{6}-[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}\Z")
                self.assertNotIn("..", os.path.basename(path))
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual([n for n in os.listdir(folder) if n.startswith(".")], [])

    def test_nothing_is_overwritten(self):
        paths = {self.save(data=str(n).encode(), stamp="20260102-030405") for n in range(3)}
        self.assertEqual(len(paths), 3)
        found = set()
        for path in paths:
            with open(path, "rb") as f:
                found.add(f.read())
        self.assertEqual(found, {b"0", b"1", b"2"})

    def test_links(self):
        for where in (".mosaic", ".mosaic/inbox"):
            with self.subTest(where):
                root, victim = os.path.join(self.root, where.replace("/", "-")), os.path.join(HOME, "victim" + where.replace("/", "-"))
                os.makedirs(victim + "/inbox")
                os.makedirs(os.path.dirname(os.path.join(root, where)), exist_ok=True)
                os.symlink(victim, os.path.join(root, where))
                with self.assertRaises(ValueError):
                    mosaic.inbox_save(root, "a.txt", b"x")
                self.assertEqual([f for _, _, fs in os.walk(victim) for f in fs], [])

    def test_a_file_in_its_place(self):
        os.makedirs(self.root + "/.mosaic", exist_ok=True)
        with open(self.root + "/.mosaic/inbox", "w") as f:
            f.write("mine")
        with self.assertRaises(ValueError):
            self.save()

    def test_others_may_write_there(self):
        """With umask 002, usual on Ubuntu, folders are open for your own group: that must work. For everybody: no."""
        old = os.umask(0o002)
        self.addCleanup(os.umask, old)
        root = os.path.join(self.root, "with-002")
        os.makedirs(root + "/.mosaic")
        self.assertEqual(stat.S_IMODE(os.stat(root + "/.mosaic").st_mode), 0o775)
        for mode in (None, 0o775, 0o777):       # new, or left from before
            with self.subTest(mode):
                if mode:
                    os.chmod(root + "/.mosaic/inbox", mode)
                path = mosaic.inbox_save(root, "a.txt", b"x")
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(os.stat(root + "/.mosaic/inbox").st_mode) & 0o022, 0, "others can put files there")
        os.chmod(root + "/.mosaic", 0o777)
        with self.assertRaises(ValueError):
            mosaic.inbox_save(root, "b.txt", b"x")

    def test_full(self):
        self.save()
        with mock.patch.object(mosaic, "INBOX_FILES", 1), self.assertRaisesRegex(ValueError, "(?i)inbox is full"):
            self.save()
        with mock.patch.object(mosaic, "INBOX_BYTES", 6), self.assertRaisesRegex(ValueError, "(?i)inbox is full"):
            self.save()
        self.assertEqual(len(os.listdir(self.root + "/.mosaic/inbox")), 1)


class Offers(ProjectCase):
    def setUp(self):
        super().setUp()
        self.root = os.path.realpath(self.root)

    def put(self, name, data=b"x"):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def no(self, path):
        with self.assertRaises(ValueError) as e:
            f, _name = mosaic.open_offer(self.root, path)
            f.close()
        self.assertGreater(len(str(e.exception)), 10)
        self.assertNotIn(TOKEN, str(e.exception))

    def test_allowed(self):
        for name in ("a.txt", "out/deep/table.csv", ".tasks/a.done.md", "keyboard.txt", "monkey.png", "monkeys.txt", "keyboard.md", "turkeys.csv",
                     "environment.txt", "accounting.csv", "cookie-recipe.md"):
            with self.subTest(name):
                f, inside = mosaic.open_offer(self.root, self.put(name, b"content"))
                with f:
                    self.assertEqual((f.read(), inside), (b"content", name))

    def test_names(self):
        for name in (".env", "a/.env", ".git/config", ".hidden/x", "a/.b/x", ".tasks/.x", "x/.tasks/y", "server.pem", "id_rsa", "id_ecdsa", "id_ecdsa.pub",
                     "my_api_key.txt", "MyApiKey.txt", "private-key.txt", "x.ppk", "x.gpg", "x.asc", "x.jks", "x.keystore", "service-key.json",
                     "service_account.json", "credentials.json", "telegram.json", "allowed-checks.json", "a\u202eb.txt", "a\nb.txt", "secrets/x.txt",
                     "id_dsa", "id_dsa.pub", "api-key.txt", "My API key.txt", "keys.txt", "my-keys.txt", "prod.env", "service_account.yaml",
                     "service-account.txt", "kubeconfig", "kubeconfig.yaml", "terraform.tfstate", "terraform.tfstate.backup", "cookies.sqlite"):
            with self.subTest(name):
                self.no(self.put(name))

    def test_kinds(self):
        self.no(self.put("empty.txt", b""))
        self.no(self.root)
        self.no(self.root + "/nothing.txt")
        self.no("/etc/hostname")
        os.mkfifo(self.root + "/pipe.txt")
        self.no(self.root + "/pipe.txt")
        with socket.socket(socket.AF_UNIX) as s:
            old = os.getcwd()
            os.chdir(self.root)
            try:
                s.bind("sock.txt")
            finally:
                os.chdir(old)
            self.no(self.root + "/sock.txt")
        with open(self.root + "/large.bin", "wb") as f:
            f.truncate(mosaic.OFFER_LIMIT + 1)
        self.no(self.root + "/large.bin")
        self.no("/dev/zero")

    def test_links(self):
        outside = os.path.join(HOME, "outside-offer")
        os.makedirs(outside, exist_ok=True)
        with open(outside + "/x.txt", "w") as f:
            f.write("x")
        os.symlink(outside + "/x.txt", self.root + "/link.txt")
        os.symlink(outside, self.root + "/folder")
        os.link(outside + "/x.txt", self.root + "/hard.txt")
        inside = self.put("real.txt")
        os.symlink(inside, self.root + "/inner.txt")
        for path in ("link.txt", "folder/x.txt", "hard.txt", "inner.txt", "../" + os.path.basename(self.root) + "/../x"):
            with self.subTest(path):
                self.no(self.root + "/" + path)

    def test_the_real_ones_under_another_name(self):
        """telegram.json by a hard link, and a project that is Mosaic's own folder."""
        folder = os.path.join(HOME, ".config", "mosaic-term")
        os.makedirs(folder, exist_ok=True)
        with open(folder + "/telegram.json", "w") as f:
            json.dump({"token": TOKEN}, f)
        self.addCleanup(os.remove, folder + "/telegram.json")
        os.link(folder + "/telegram.json", self.root + "/notes.txt")
        self.no(self.root + "/notes.txt")
        os.rename(self.root + "/notes.txt", self.root + "/notes2.txt")
        self.root = os.path.realpath(folder)
        self.no(self.root + "/telegram.json")


class NewPanes(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(dir=TEMP)
        self.addCleanup(shutil.rmtree, self.folder)

    def suggestions(self):
        """What a new Claude pane is told about them, when somebody has opened the Telegram window."""
        started = []
        app = types.SimpleNamespace(sock_path="", spool=None, phone=types.SimpleNamespace(link=object()))
        pane = types.SimpleNamespace(watch=None, pid=None, idx=0, app=app, pending_command="claude", llm=("claude", ""), cwd=self.folder, on_spawned=None,
                                     term=types.SimpleNamespace(spawn_async=lambda *words: started.append(words)))
        with mock.patch.object(mosaic, "TELEGRAM_FOLDER", self.folder), mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION", None)
            mosaic.Pane.spawn(pane)
        return [v.split("=")[1] for v in started[0][3] if v.startswith("CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION=")]

    def test_suggestions(self):
        """Looking at the Telegram window changes nothing: only a saved setup does."""
        self.assertEqual(self.suggestions(), [])
        with open(self.folder + "/telegram.json", "w"):
            pass
        self.assertEqual(self.suggestions(), ["false"])

    def test_the_version_without_a_path(self):
        """Started from the desktop, PATH may lack ~/.local/bin."""
        os.makedirs(self.folder + "/.local/bin")
        os.mkdir(self.folder + "/versions")
        with open(self.folder + "/versions/2.1.358", "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(self.folder + "/versions/2.1.358", 0o755)
        with mock.patch.dict(os.environ, HOME=self.folder, PATH=self.folder + "/nothing"):
            self.assertEqual(mosaic.claude_version(), ())
            os.symlink(self.folder + "/versions/2.1.358", self.folder + "/.local/bin/claude")
            self.assertEqual(mosaic.claude_version(), (2, 1, 358))


# mosaic-signal as it was before writing from the phone, in short: it takes any word behind its name for the JSON of Codex
OLD_SIGNAL = """
import json, os, socket, sys
try:
    if len(sys.argv) > 1:
        d = json.loads(sys.argv[-1])
        event, session = "stop" if d.get("type") == "agent-turn-complete" else "", d.get("thread-id")
    else:
        d = json.load(sys.stdin)
        session = d.get("session_id")
        event = {"UserPromptSubmit": "prompt", "Notification": "approval", "Stop": "stop", "SessionStart": "start"}.get(d.get("hook_event_name"), "")
    if event:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(2)
            c.connect(os.environ["MOSAIC_SOCKET"])
            c.sendall((json.dumps({"cmd": "signal", "from": 1, "event": event, "session": session}) + "\\n").encode())
            c.recv(100)
except Exception:
    pass
"""


class OldSignal(unittest.TestCase):
    """The program is new and mosaic-signal still the old one, or the other way round: turns and approvals are reported all the same."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(dir=TEMP)
        self.addCleanup(shutil.rmtree, self.folder)
        self.signal, self.hooks = self.folder + "/mosaic-signal", self.folder + "/hooks.json"
        patch = mock.patch.multiple(mosaic, SIGNAL=self.signal, HOOKS_FILE=self.hooks, claude_version=lambda: (2, 1, 358))
        patch.start()
        self.addCleanup(patch.stop)

    def install(self, text):
        with open(self.signal, "w") as f:
            f.write(f"#!{sys.executable}\n{text}")
        os.chmod(self.signal, 0o755)
        mosaic.write_hooks()
        with open(self.hooks) as f:
            return json.load(f)["hooks"]

    def reported(self, commands, data="", word=()):
        """What arrives at Mosaic when these registered commands run."""
        got = []
        with socket.socket(socket.AF_UNIX) as server:
            path = self.folder + "/s"
            if os.path.exists(path):
                os.remove(path)
            server.bind(path)
            server.listen(4)
            server.settimeout(0.2)
            env = {"PATH": "/usr/bin:/bin", "HOME": self.folder, "MOSAIC_SOCKET": path, "MOSAIC_PANE": "1"}
            for command in commands:
                process = subprocess.Popen(command, shell=isinstance(command, str), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                process.stdin.write(data.encode())
                process.stdin.close()
                while process.poll() is None:
                    with contextlib.suppress(OSError):
                        c, _ = server.accept()
                        with c, c.makefile("rb") as f:
                            got.append(json.loads(f.readline()))
                            c.sendall(b"{}\n")
                self.assertEqual((process.wait(), process.stdout.read()), (0, b""))
                process.stdout.close()
        return got

    def events(self, hooks):
        found = {}
        for name in ("SessionStart", "UserPromptSubmit", "Stop", "Notification", "PermissionRequest"):
            commands = [h["command"] for group in hooks.get(name, []) for h in group["hooks"]]
            found[name] = [(m["event"], m.get("hooks")) for m in self.reported(commands, json.dumps({"session_id": "a", "hook_event_name": name}))]
        return found

    def test_the_old_script(self):
        found = self.events(self.install(OLD_SIGNAL))
        self.assertEqual(found, {"SessionStart": [("start", None)], "UserPromptSubmit": [("prompt", None)], "Stop": [("stop", None)],
                                 "Notification": [("approval", None)], "PermissionRequest": []})

    def test_todays_script(self):
        with open(os.path.join(os.path.dirname(PROGRAM), "mosaic-signal")) as f:
            found = self.events(self.install(f.read().split("\n", 1)[1]))
        self.assertEqual([found[n] for n in ("SessionStart", "UserPromptSubmit", "Stop", "PermissionRequest")],
                         [[("start", 2)], [("prompt", 2)], [("stop", 2)], [("approval", 2)]])

    def test_codex(self):
        """The word `codex` in its notify never disturbed the old script."""
        self.install(OLD_SIGNAL)
        with mock.patch.dict(os.environ, HOME=self.folder):
            notify = json.loads(mosaic.with_signals("codex").split("notify=", 1)[1].rsplit("'", 1)[0])
        self.assertEqual([m["event"] for m in self.reported([[*notify, json.dumps({"type": "agent-turn-complete", "thread-id": "t"})]])], ["stop"])


class LastAnswer(unittest.TestCase):
    def talk(self, tool, lines):
        sid = "%08x-1111-4222-8333-%012x" % (id(self) % 2**32, time.monotonic_ns() % 2**48)
        path = f"{HOME}/.claude/projects/p/{sid}.jsonl" if tool == "claude" else f"{HOME}/.codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{sid}.jsonl"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            for line in lines:
                f.write((line if isinstance(line, str) else json.dumps(line)) + "\n")
        self.addCleanup(os.remove, path)
        return sid

    @staticmethod
    def stamp(at):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".500Z"

    def claude(self, at, text, reason="end_turn", id="m1", kind="text", **more):
        return {"type": "assistant", "isSidechain": False, "timestamp": self.stamp(at), "message": {
            "id": id, "role": "assistant", "stop_reason": reason, "content": [{"type": kind, kind: text}]}, **more}

    def test_claude(self):
        now = time.time()
        good = [self.claude(now, "First part.\nSecond line."), self.claude(now, "Second part.")]
        noise = [self.claude(now, "between", "tool_use", "m2"), self.claude(now, "thinking", id="m3", kind="thinking"),
                 self.claude(now, "of a helper", id="m4", isSidechain=True), self.claude(now, "an error", id="m5", isApiErrorMessage=True),
                 self.claude(now, "meta", id="m6", isMeta=True), dict(self.claude(now, "a copy", id="m7"), type="api-request-blob"),
                 {"type": "user", "isSidechain": False, "timestamp": self.stamp(now), "message": {"role": "user", "content": [
                     {"type": "tool_result", "content": "result"}]}}, "{broken", "[]", "7", ""]
        text = mosaic.last_answer("claude", self.talk("claude", [*good, *noise]), now - 5)
        self.assertIn("First part.\nSecond line.", text)
        self.assertTrue(text.rstrip().endswith("Second part."), text)
        self.assertNotRegex(text, "between|thinking|helper|error|meta|copy|result")

    def test_codex(self):
        now = time.time()
        lines = [{"timestamp": self.stamp(now), "type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "commentary",
                  "content": [{"type": "output_text", "text": "between"}]}},
                 {"timestamp": self.stamp(now), "type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "The end."}}]
        self.assertEqual(mosaic.last_answer("codex", self.talk("codex", lines), now - 5), "The end.")
        lines[1]["payload"]["last_agent_message"] = None
        self.assertFalse(mosaic.last_answer("codex", self.talk("codex", lines), now - 5))

    def test_only_a_new_one(self):
        now = time.time()
        for tool, line in (("claude", self.claude(now - 60, "old")), ("codex", {
                "timestamp": self.stamp(now - 60), "type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "old"}})):
            self.assertIsNone(mosaic.last_answer(tool, self.talk(tool, [line]), now))

    def test_a_long_file(self):
        """Only its end is read."""
        now = time.time()
        sid = self.talk("claude", ["x" * 1000] * 3000 + [self.claude(now, "The end.")])
        start = time.monotonic()
        self.assertEqual(mosaic.last_answer("claude", sid, now - 5), "The end.")
        self.assertLess(time.monotonic() - start, 0.5)

    def test_no_file(self):
        for sid in (None, "", "../../x", "0" * 8, OTHER_TOKEN):
            self.assertIsNone(mosaic.last_answer("claude", sid, 0))
            self.assertIsNone(mosaic.last_answer("codex", sid, 0))


if __name__ == "__main__":
    unittest.main()
