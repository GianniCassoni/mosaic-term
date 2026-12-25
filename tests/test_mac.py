"""The macOS half of the program, tested on Linux with a pretended Mac (fake_mac.py); OnRealMac at the end needs a real one."""
import ast
import contextlib
import io
import os
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
import uuid
from datetime import datetime
from unittest import mock

import fake_mac
import test_safety
from fake_mac import procargs
from helpers import MAC, PRETEND, PROGRAM, TEMP, Clock, PaneCase, ProjectCase, QuestionCase, Session, Widget, Window, mosaic, program_tree
import side_by_side

load_tests = side_by_side.load_tests

HIDDEN = ("API_KEY=HIDDEN-VALUE", "HOME=/Users/somebody", "PATH=/usr/bin", "x=\n", "TOKEN=HIDDEN-VALUE two")
ODD = ("claude", "--resume", "two words", 'a "quoted" one', "it's", "line\nbreak\n", "", "--text=", "$(touch PWNED)", "\u00e4\u4e2d", "")
SID = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"


class MacCase(unittest.TestCase):
    """self.mac: the pretended one. On a real Mac the same tests ask the real system, unless they play something."""
    PLAYED = False                              # it needs the pretended one

    def setUp(self):
        self.mac = None
        if MAC and self.PLAYED:
            self.skipTest("plays answers of the system: this runs on Linux")
        if PRETEND:
            self.mac = fake_mac._present
            before = dict(vars(self.mac))
            self.addCleanup(lambda: (vars(self.mac).clear(), vars(self.mac).update(before)))
            for seen in (self.mac.launched, self.mac.commands, self.mac.missed, self.mac.lsof_asked):
                seen.clear()
        elif not MAC:
            self.mac = fake_mac.Mac(mosaic)
            self.mac.__enter__()
            self.addCleanup(self.mac.__exit__)
        super().setUp()

    def child(self, *args, code="import sys; print(flush=True); sys.stdin.read()", **options):
        """A program that waits until its input ends."""
        child = subprocess.Popen([sys.executable, "-c", code, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, start_new_session=True, **options)
        self.addCleanup(child.communicate)
        child.stdout.readline()
        return child


# ---------------------------------------------------------------- processes
class Arguments(unittest.TestCase):
    def test_every_argument_as_it_is(self):
        for path in ("/bin/x", "/opt/tool/claude", "/Applications/My Tool.app/Contents/MacOS/tool", *("/" + "p" * n for n in range(1, 10))):
            with self.subTest(path):
                self.assertEqual(mosaic.parse_procargs(procargs(path, ODD, HIDDEN)), list(ODD))

    def test_an_empty_first_argument(self):
        """The path is filled up to 8 bytes with NULs; the arguments start right after that, also with an empty one."""
        for n in range(1, 17):
            with self.subTest(n):
                self.assertEqual(mosaic.parse_procargs(procargs("/" + "p" * n, ("", "a"), HIDDEN)), ["", "a"])

    def test_without_an_environment(self):
        """Protected programs: the kernel leaves it out."""
        self.assertEqual(mosaic.parse_procargs(procargs("/usr/bin/tool", ("tool", "-x"))), ["tool", "-x"])

    def test_no_arguments(self):
        self.assertEqual(mosaic.parse_procargs(procargs("/usr/bin/tool", (), HIDDEN)), [])

    def test_letters_that_are_no_text(self):
        data = procargs("/bin/x", ("x", "A", "last"), HIDDEN).replace(b"\0A\0", b"\0\xff\xfe\0")
        found = mosaic.parse_procargs(data)
        self.assertEqual((len(found), found[0], found[2]), (3, "x", "last"))

    def test_broken(self):
        """No crash, and never a word of the environment."""
        whole = procargs("/usr/bin/tool", ODD, HIDDEN)
        broken = [b"", b"\0", b"\0" * 4, b"\0" * 100, b"\xff" * 100, struct.pack("=i", 2), struct.pack("=i", 1) + b"/no/end"]
        broken += [struct.pack("=i", n) + whole[4:] for n in (-1, -2**31, 0)]
        broken += [whole[:n] for n in range(len(whole))]
        for data in broken:
            found = mosaic.parse_procargs(data)
            self.assertIsInstance(found, list)
            self.assertNotIn("HIDDEN", str(found), data)
            self.assertNotIn("PATH=", str(found), data)
        for n in (2**31 - 1, 10**6):                            # more arguments than there are: nothing is better than half the environment
            self.assertEqual(mosaic.parse_procargs(struct.pack("=i", n) + whole[4:]), [])

    CODEX = (("codex", "-c", 'model_reasoning_effort="high"', "--config", "sandbox_mode=x"),
             ("node", "/opt/tool/bin/codex", "-c", "model_reasoning_effort=high"), ("codex", "--model", "x", "--full-auto"), ("codex", "-c", "a=b", "-x"))

    def test_a_program_that_wrote_over_its_arguments(self):
        """One long title instead of many words: fewer strings than the number says, and nothing marks where the environment starts."""
        first = ("API_KEY=HIDDEN-VALUE", "http_proxy=http://user:HIDDEN@example.invalid", "_x.y=HIDDEN", "BASH_FUNC_f%%()=() { HIDDEN; }",
                 "npm_config_//registry.example.invalid/:_authToken=HIDDEN", "MY-KEY=HIDDEN", "1x=HIDDEN", "\u00e4=HIDDEN")
        for args in (("claude",), ("claude", "--continue"), ("claude", "-c"), ("claude", "-r", "x"), ("node", "server"), ("agy", "--config"), *self.CODEX):
            for env in first:
                for more in (1, 3):
                    with self.subTest(args, env=env, more=more):
                        data = procargs("/usr/bin/tool", args, (env, *HIDDEN))
                        found = mosaic.parse_procargs(struct.pack("=i", len(args) + more) + data[4:])
                        self.assertEqual(found, [])

    def test_arguments_that_look_like_the_environment(self):
        for args in self.CODEX:
            self.assertEqual(mosaic.parse_procargs(procargs("/usr/bin/tool", args, HIDDEN)), list(args))
        for args in (("make", "CC=gcc"), ("dd", "if=a", "of=b"), ("make", "-c", "x=y"), ("claude", "-c", "x=y"), ("codex", "--model", "x=y"), ("codex", "x=y"), ("x", "2=3"),
                     ("x", "./x=y")):
            with self.subTest(args):                            # not remembered: better than half a command, or a key
                self.assertEqual(mosaic.parse_procargs(procargs("/usr/bin/tool", args, HIDDEN)), [])
        for args in (("claude", "--text=a=b", "is a=b?", "=", "-x=y"), ("tool", ""), ("claude", "https://example.invalid/?a=b")):
            self.assertEqual(mosaic.parse_procargs(procargs("/usr/bin/tool", args, HIDDEN)), list(args))


class Lsof(unittest.TestCase):
    """The output of lsof -F n."""
    TEXT = ("p4242\nfcwd\nn/Users/me/My Project\nftxt\nn/opt/tool/codex\nf0\nn/dev/ttys003\nf3\nn->0x7f8811223344\nf4\nn127.0.0.1:51234->127.0.0.1:443\n"
            f"f5\nn/Users/me/a b/.codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{SID}.jsonl\nf6\nn/Users/me/notes  two spaces .md\nf7\nnkqueue\n"
            "f8\nncount=0, state=0x8\nf9\nn/Users/me/\u00e4 \u4e2d.md\n")

    def test_names(self):
        found = mosaic.parse_lsof(self.TEXT)
        for name in ("/Users/me/notes  two spaces .md", "/Users/me/\u00e4 \u4e2d.md", "/opt/tool/codex",
                     f"/Users/me/a b/.codex/sessions/2026/01/02/rollout-2026-01-02T03-04-05-{SID}.jsonl"):
            self.assertIn(name, found)
        self.assertEqual([name for name in found if name[0] in "npf"], [])
        self.assertNotIn("4242", found)

    def test_broken(self):
        for text in ("", "\n\n", "p", "n", "f3\n", "n\nn\n", "garbage", "p1\nf3\nn", "lsof: WARNING: can't stat()\n", "\0"):
            with self.subTest(text):
                self.assertEqual([name for name in mosaic.parse_lsof(text) if name.startswith("/")], [])
        self.assertIn("/a/b", mosaic.parse_lsof("p1\nf3\nn/a/b"))


class Processes(MacCase):
    """Real processes of this computer, asked in the Mac's way."""

    def test_arguments(self):
        child = self.child(*ODD, env=dict(os.environ, API_KEY="HIDDEN-VALUE"))
        found = mosaic.proc_argv(child.pid)
        self.assertEqual(found[3:], [a for a in ODD if a])      # without the empty ones, as on Linux
        self.assertNotIn("HIDDEN", str(found))

    def test_a_title_followed_by_nothing(self):
        """A program that wrote a shorter title over its arguments leaves empty ones."""
        if not self.mac:
            self.skipTest("plays an answer of the system: this runs on Linux")
        self.mac.procargs = lambda pid: procargs("/usr/bin/tool", ("my tool", "", ""), HIDDEN)
        self.assertEqual(mosaic.proc_argv(7), ["my tool"])
        self.mac.procargs = lambda pid: struct.pack("=i", 3) + procargs("/usr/bin/tool", ("my tool", ""), HIDDEN)[4:]
        self.assertEqual(mosaic.proc_argv(7), [])               # looked at before the empty ones are dropped

    def test_a_long_environment(self):
        child = self.child("one", "two", env=dict(os.environ, **{f"V{n}": "HIDDEN-VALUE" * 1000 for n in range(20)}))
        self.assertEqual(mosaic.proc_argv(child.pid)[-2:], ["one", "two"])

    def test_group(self):
        child = self.child(code="import subprocess, sys; p = subprocess.Popen(['sleep', '20']); print(p.pid, flush=True); sys.stdin.read(); p.kill()")
        found = mosaic.group_pids(child.pid)
        self.assertEqual((found[0], len(found), len(set(found))), (child.pid, 2, 2))
        self.assertNotIn(os.getpid(), found)

    def test_start(self):
        before = time.time()
        child = self.child()
        self.assertAlmostEqual(mosaic.process_start(child.pid), before, delta=2)
        ticks = mosaic.start_ticks(child.pid)
        self.assertIsInstance(ticks, int)
        self.assertEqual(ticks, mosaic.start_ticks(child.pid))
        self.assertNotEqual(ticks, mosaic.start_ticks(os.getpid()))
        self.assertTrue(str(ticks).isdigit())                   # it is part of the window's name, which is split at spaces

    def test_current_folder(self):
        folder = os.path.join(tempfile.mkdtemp(dir=TEMP), "two  words \u00e4")
        os.mkdir(folder)
        self.addCleanup(shutil.rmtree, os.path.dirname(folder), ignore_errors=True)
        self.assertEqual(mosaic.proc_cwd(self.child(cwd=folder).pid), folder)

    def test_open_files_and_sessions(self):
        folder = os.path.join(tempfile.mkdtemp(dir=TEMP), "two  words", "antigravity-cli", "conversations")
        os.makedirs(folder)
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        rollout, talk = os.path.join(folder, f"rollout-2026-01-02T03-04-05-{SID}.jsonl"), os.path.join(folder, SID + ".db")
        code = "import sys; f = [open(name, 'w') for name in sys.argv[1:]]; print(flush=True); sys.stdin.read()"
        child = self.child(rollout, talk, code=code)
        found = list(mosaic.open_files(child.pid))
        self.assertIn(rollout, found)
        self.assertIn(talk, found)
        self.assertEqual(mosaic.codex_session(child.pid), SID)
        self.assertEqual(mosaic.agy_session([child.pid]), SID)
        self.assertEqual(mosaic.find_session("codex", child.pid), (child.pid, SID))
        self.assertIsNone(mosaic.codex_session(os.getpid()))

    def test_a_process_that_is_gone(self):
        child = self.child()
        child.communicate()
        for pid in (child.pid, 99_999_999, 0, -1):
            with self.subTest(pid):
                self.assertEqual(mosaic.proc_argv(pid), [])
                self.assertEqual(mosaic.find_session("codex", pid), (None, None))
                self.assertFalse(mosaic.start_ticks(pid) or mosaic.process_start(pid) or mosaic.proc_cwd(pid) or mosaic.codex_session(pid))
                self.assertEqual(mosaic.group_pids(pid)[:1], [pid])


class OddAnswers(MacCase):
    PLAYED = True

    def test_results_of_another_size(self):
        """Another macOS with another struct: unknown, not a wrong number."""
        pid = os.getpid()
        for size in (0, 4, 120, 135):
            with self.subTest(size):
                self.mac.bsdinfo = lambda pid, size=size: fake_mac.bsdinfo(pid, 1, 1000.0, size)
                self.assertFalse(mosaic.start_ticks(pid) or mosaic.process_start(pid))
        for size in (0, 152, 1176, 2351):
            with self.subTest(size):
                self.mac.vnodepathinfo = lambda pid, size=size: fake_mac.vnodepathinfo("/some/where", size)
                self.assertFalse(mosaic.proc_cwd(pid))

    def test_the_numbers_are_read_at_the_right_place(self):
        self.mac.bsdinfo = lambda pid: fake_mac.bsdinfo(pid, 1, 1_750_000_000.25)
        self.assertAlmostEqual(mosaic.process_start(7), 1_750_000_000.25, places=3)
        first = mosaic.start_ticks(7)
        self.mac.bsdinfo = lambda pid: fake_mac.bsdinfo(pid, 1, 1_750_000_000.5)
        self.assertNotEqual(first, mosaic.start_ticks(7))       # two processes with the same number in one second
        self.mac.vnodepathinfo = lambda pid: fake_mac.vnodepathinfo("/some/where else")
        self.assertEqual(mosaic.proc_cwd(7), "/some/where else")

    def test_arguments_that_grew(self):
        """Longer than a moment ago: the kernel then gives the end of the data, which is the environment."""
        self.mac.procargs = lambda pid: procargs("/usr/bin/tool", ("tool", "a"), HIDDEN)
        for grown in (0, 1, 20, 60, 90):
            with self.subTest(grown):
                self.mac.grown = grown
                found = mosaic.proc_argv(7)
                self.assertNotIn("HIDDEN", str(found))
                self.assertIn(found, ([], ["tool", "a"]))
        # by more than any reserve, and without a "=" that would betray it
        self.mac.procargs = lambda pid: procargs("/usr/bin/tool", ("tool", "a"), ["HIDDEN-VALUE"] * 5000)
        for grown in range(60_000, 60_013):                     # the cut falls on every letter once
            self.mac.grown = grown
            self.assertEqual(mosaic.proc_argv(7), [])

    def test_unknown_arguments(self):
        """[] reaches everything that wants to know what runs in a pane."""
        self.mac.procargs = lambda pid: procargs("/usr/bin/make", ("make", "CC=gcc"), HIDDEN)
        self.assertFalse(mosaic.agent_name([]) or mosaic.tool_name([]))
        self.assertFalse(mosaic.restore_command(os.getpgid(0), [])[0])
        pane = types.SimpleNamespace(pid=1, term=types.SimpleNamespace(get_pty=lambda: types.SimpleNamespace(get_fd=lambda: 0)))
        with mock.patch.object(os, "tcgetpgrp", lambda _fd: 4242):
            self.assertEqual(mosaic.Pane.foreground(pane), (4242, []))

    def test_a_pane_whose_program_is_unknown(self):
        """The window goes on: status, tokens, tasks."""
        window = Window(Clock(), TEMP)
        window.panes[0].start("make")
        window.panes[0].argv = []
        with mock.patch.object(mosaic, "time", window.clock):
            window.count_tokens()
            self.assertEqual(len(window({"cmd": "status"})["panes"]), 2)

    def test_a_group_in_any_order(self):
        for pids in ([9, 7, 8], [7], [], list(range(1000, 1900))):
            self.mac.group = lambda _group, pids=pids: pids
            found = mosaic.group_pids(7)
            self.assertEqual((found[0], sorted(found)), (7, sorted({7, *pids})))

    def test_lsof_is_asked_for_one_process_and_not_for_long(self):
        self.mac.lsof_text = Lsof.TEXT
        self.assertEqual(mosaic.codex_session(4242), SID)
        command = self.mac.lsof_asked[-1][0]
        self.assertEqual(command, ["/usr/sbin/lsof", "-nP", "-w", "-F", "n", "-p", "4242"])

        def slow(command, **options):
            self.assertLessEqual(options["timeout"], 5)
            raise subprocess.TimeoutExpired(command, options["timeout"])
        for error in (slow, mock.Mock(side_effect=FileNotFoundError)):
            with mock.patch.object(subprocess, "run", error):
                self.assertEqual((mosaic.codex_session(1), mosaic.agy_session([1])), (None, None))


# ---------------------------------------------------------------- the folder of a check
class SwappedOnAMac(MacCase, test_safety.Swapped):
    """Those tests again, in the Mac's way."""


class Moments(QuestionCase):
    """The folder of the check becomes another one, at every moment and in every way. This class: as on this computer."""

    def ways(self):
        """name -> what somebody does with `work`. The folder that then stands there would betray itself with PWNED in it."""
        work, old, evil = self.work, self.work + ".old", self.evil

        def link():
            os.rename(work, old)
            os.symlink(evil, work)

        def another():
            os.rename(work, old)
            os.rename(evil, work)

        def moved():
            os.rename(work, old)

        def deleted():
            shutil.rmtree(work)

        def deleted_and_another():
            shutil.rmtree(work)
            os.rename(evil, work)
        return {f.__name__: f for f in (link, another, moved, deleted, deleted_and_another)}

    def runs(self, moment, way):
        """Swap it at this moment. Gives back the output, and the names of the folders in which the check ran."""
        repo = self.repository(uuid.uuid4().hex)
        self.work, self.evil = os.path.join(repo, "work"), self.folder(uuid.uuid4().hex)
        self.write(os.path.join(self.evil, "is-evil"), "")
        self.write(os.path.join(self.work, "is-good"), "")
        self.project(repo)
        self.allow("saved", repo)
        self.hand_out(self.work, "touch PWNED && ls >&2")
        self.rules({repo: ["touch PWNED && ls >&2"]})
        swap, window, popen = self.ways()[way], self.ask, subprocess.Popen

        def ask(req):
            if req["cmd"] == "check_ok" and done and moment != "before the question":
                return {"ok": True, "answer": "ask"}            # it asks again after the swap: that would be another question
            if req["cmd"] == "check_ok" and moment == "during the question":
                once()
            answer = window(req)
            if req["cmd"] == "check_ok" and moment == "after the answer":
                once()
            return answer

        def start(*args, **options):
            check = "touch PWNED" in str((args, options.get("args")))
            if check and moment == "before the start":
                once()
            process = popen(*args, **options)
            started.append(process)
            if check and moment == "after the start":
                once()
            return process
        done, started = [], []

        def once():
            if not done:
                done.append(swap())
        if moment == "before the question":
            once()
        self.ask = ask
        with mock.patch.object(subprocess, "Popen", start):
            out = self.wait(timeout=5)
        self.ask = window
        for process in started:
            process.wait(10)
        self.assertTrue(done, "the swap did not happen")
        ran = []
        for folder, _folders, names in os.walk(self.base):
            if "PWNED" in names:
                ran += ["evil" if "is-evil" in names else "good" if "is-good" in names else "?"]
                os.remove(os.path.join(folder, "PWNED"))
        return out, ran

    def test_all(self):
        for moment in ("before the question", "during the question", "after the answer", "before the start", "after the start"):
            for way in ("link", "another", "moved", "deleted", "deleted_and_another"):
                with self.subTest(moment=moment, way=way):
                    out, ran = self.runs(moment, way)
                    if moment == "before the question" and "another" in way:
                        self.assertIn(ran, (["evil"], []))      # simply the folder that has this name when it is asked: allowed
                    else:
                        self.assertIn(ran, (["good"], []), out)
                    if moment in ("during the question", "after the answer"):
                        self.assertEqual(ran, [], out)          # it is seen in time

    def test_nothing_is_swapped(self):
        with mock.patch.object(type(self), "ways", lambda _self: {"nothing": lambda: None}):
            out, ran = self.runs("before the question", "nothing")
            out += self.wait()
        self.assertEqual(ran, ["good"])
        self.assertIn("CHECK PASSED", out)


class MomentsOnAMac(MacCase, Moments):
    pass


def folder_path_is_true(case, base, say=lambda _line: None):
    """Whatever happens to an open folder: folder_path gives the path it has now, or OSError."""
    def nothing():
        return work

    def rename():
        os.rename(work, moved)
        return moved

    def delete():
        os.rmdir(work)

    def and_then(first, make):
        def both():
            now = first()
            make()
            return now
        both.__name__ = f"{first.__name__}, then {make.__name__}"
        return both

    def another_folder():
        os.mkdir(work)

    def a_link():
        os.symlink(moved if os.path.exists(moved) else base, work)

    def rename_above():
        os.rename(above, above + ".old")
        return above + ".old/work"

    def link_above():
        os.symlink(above + ".old", above)

    def twice():
        os.rename(work, work + ".x")
        os.rename(work + ".x", moved)
        return moved
    ways = [nothing, rename, delete, twice, rename_above, and_then(rename_above, link_above)]
    ways += [and_then(first, make) for first in (rename, delete) for make in (another_folder, a_link)]
    for n, way in enumerate(ways):
        above = os.path.join(base, f"above {n}")
        work, moved = above + "/work", above + "/moved"
        os.makedirs(work)
        fd = mosaic.open_folder(work)
        try:
            now = way()
            try:
                answer = mosaic.folder_path(fd)
            except OSError as e:
                answer = None
                say(f"folder_path after {way.__name__}: {type(e).__name__}: {e}")
            else:
                say(f"folder_path after {way.__name__}: {answer!r}")
        finally:
            os.close(fd)
        with case.subTest(way.__name__):
            case.assertIn(answer, (now, None))
            if not n:
                case.assertEqual(answer, work)                  # when nothing happened it must know


class FolderPath(MacCase):
    """F_GETPATH may give an old name: whether it still leads to the same folder is looked up."""

    def setUp(self):
        super().setUp()
        self.base = tempfile.mkdtemp(dir=TEMP)
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.work = os.path.join(self.base, "the  work \u00e4")
        os.mkdir(self.work)
        self.fd = mosaic.open_folder(self.work)
        self.addCleanup(os.close, self.fd)

    def test_the_path(self):
        self.assertEqual(mosaic.folder_path(self.fd), self.work)
        self.assertFalse(os.get_inheritable(self.fd))

    def test_only_folders(self):
        with open(self.work + ".txt", "w"), self.assertRaises(OSError):
            mosaic.open_folder(self.work + ".txt")
        with self.assertRaises(OSError):
            mosaic.open_folder(self.work + "/missing")

    def test_deleted(self):
        os.rmdir(self.work)
        with self.assertRaises(OSError):
            mosaic.folder_path(self.fd)
        os.mkdir(self.work)                                     # another one with this name
        with self.assertRaises(OSError):
            mosaic.folder_path(self.fd)

    def test_an_old_name(self):
        if not self.mac:
            self.skipTest("plays an answer of the system: this runs on Linux")
        os.rename(self.work, self.work + ".old")
        self.mac.path_of = lambda _fd: self.work
        for make in (lambda: None, lambda: os.mkdir(self.work), lambda: os.rmdir(self.work) or os.symlink(self.work + ".old", self.work)):
            make()
            with self.assertRaises(OSError):
                mosaic.folder_path(self.fd)

    def test_an_old_name_further_up(self):
        """The folder above was moved, and a link to it stands in its place: the old name still leads to the same folder."""
        if not self.mac:
            self.skipTest("plays an answer of the system: this runs on Linux")
        inner = os.path.join(self.work, "a", "inner")
        os.makedirs(inner)
        fd = mosaic.open_folder(inner)
        self.addCleanup(os.close, fd)
        self.mac.path_of = lambda _fd: inner
        self.assertEqual(mosaic.folder_path(fd), inner)
        os.rename(self.work, self.work + ".old")
        os.symlink(self.work + ".old", self.work)
        with self.assertRaises(OSError):
            mosaic.folder_path(fd)

    def test_the_present_path_or_none(self):
        folder_path_is_true(self, self.base)

    def test_the_system_does_not_say(self):
        if not self.mac:
            self.skipTest("plays an answer of the system: this runs on Linux")
        for answer in ("", "relative", OSError(9, "bad")):
            self.mac.path_of = mock.Mock(side_effect=[answer])
            with self.subTest(str(answer)), self.assertRaises(OSError):
                mosaic.folder_path(self.fd)


class OldNames(MacCase, QuestionCase):
    PLAYED = True

    def test_the_check_does_not_run(self):
        """The folder was moved, evil stands in its place, and the system still gives the old name, before and after the answer."""
        for when in ("before", "after"):
            with self.subTest(when):
                repo, evil = self.repository(when), self.folder("evil " + when)
                work = self.folder(when, "work")
                self.project(repo)
                self.allow("saved", repo)
                self.hand_out(work)
                window = self.ask

                def swap(work=work, evil=evil):
                    os.rename(work, work + ".old")
                    os.rename(evil, work)
                    self.mac.path_of = lambda _fd: work

                def ask(req, window=window, swap=swap):
                    answer = window(req)
                    if req["cmd"] == "check_ok" and not os.path.exists(work + ".old"):
                        swap()
                    return answer
                if when == "before":
                    opened = mosaic.open_folder

                    def open_folder(path, opened=opened, swap=swap):
                        fd = opened(path)
                        if not os.path.exists(work + ".old"):
                            swap()
                        return fd
                    with mock.patch.object(mosaic, "open_folder", open_folder):
                        self.wait(timeout=3)
                else:
                    self.ask = ask
                    self.wait(timeout=3)
                    self.ask = window
                del self.mac.path_of
                self.settle(0.05)
                self.assertFalse(os.path.exists(work + "/PWNED") or os.path.exists(work + ".old/PWNED"))

    def test_the_old_name_is_a_link_to_the_folder(self):
        """The opened folder was moved out of the project. Its old name, which the system gives, still leads to it: over a link."""
        for when in ("before", "after"):
            for what in ("sub/work", "sub"):                    # the folder itself, or one further up
                with self.subTest(when, moved=what):
                    repo = self.repository(uuid.uuid4().hex)
                    work, there, away = os.path.join(repo, "sub/work"), os.path.join(repo, what), os.path.join(self.base, uuid.uuid4().hex)
                    os.makedirs(work)
                    self.project(repo)
                    self.allow("saved", repo)
                    self.hand_out(work)
                    window, opened = self.ask, mosaic.open_folder

                    def swap(there=there, away=away, work=work):
                        if not os.path.islink(there):
                            os.rename(there, away)
                            os.symlink(away, there)
                            self.mac.path_of = lambda _fd: work

                    def open_folder(path, opened=opened, swap=swap, when=when):
                        fd = opened(path)
                        if when == "before":
                            swap()
                        return fd

                    def ask(req, window=window, swap=swap):
                        answer = window(req)
                        if req["cmd"] == "check_ok":
                            swap()
                        return answer
                    self.mac.commands.clear()
                    self.ask = ask
                    with mock.patch.object(mosaic, "open_folder", open_folder):
                        self.wait(timeout=3)
                    self.ask = window
                    self.assertTrue(os.path.islink(there))
                    del self.mac.path_of
                    self.assertEqual([c for c, _options in self.mac.commands if self.TOUCH in str(c)], [])


class Saved(MacCase, PaneCase):
    """What a saved session starts again: a thread finds the conversation, some seconds after the agent has started."""
    PLAYED = True

    def command(self):
        with mock.patch.multiple(mosaic, group_pids=lambda pid: [pid], proc_argv=lambda _pid: self.one.argv):
            return self.one.snapshot()["command"]

    def test_never_the_conversation_of_the_one_before(self):
        for tool in ("codex", "agy"):
            with self.subTest(tool):
                old, new = (types.SimpleNamespace(id=str(uuid.uuid4())) if tool == "agy" else Session(tool) for _ in range(2))
                self.one.start(tool, old)
                for _ in range(3):
                    self.later(10)
                self.assertIn(old.id, self.command())
                self.one.exit()
                self.one.start(tool, new)                       # and Mosaic is closed at once
                self.assertNotIn(old.id, self.command())
                for _ in range(3):
                    self.later(10)
                self.assertIn(new.id, self.command())


# ---------------------------------------------------------------- the helper that runs a check
class Helper(unittest.TestCase):
    """CHECK_HELPER for real, on every system."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(dir=TEMP)
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.log, self.rc = (os.path.join(self.folder, "it's a \"file\"." + ext) for ext in ("log", "rc"))

    def start(self, check, fd=None, passed=True, limit=None, **options):
        helper = mosaic.CHECK_HELPER
        if limit is not None:                                   # seconds until TERM; KILL then comes after 0.5 s
            self.assertEqual((helper.count(".wait(900)"), helper.count(".wait(5)")), (1, 1))
            helper = helper.replace(".wait(900)", f".wait({limit})").replace(".wait(5)", ".wait(0.5)")
        own = os.open(self.folder, os.O_RDONLY) if fd is None else fd
        process = subprocess.Popen([sys.executable, "-I", "-c", helper, str(own), check, self.log, self.rc], pass_fds=(own,) if passed else (),
                                   start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
        if passed:
            os.close(own)
        return process

    def result(self):
        with open(self.rc) as rc, open(self.log, errors="replace") as log:
            return rc.read(), log.read()

    def run_it(self, check, **options):
        self.start(check, **options).wait(60)
        self.assertEqual(sorted(n for n in os.listdir(self.folder) if n.endswith(".tmp")), [])
        return self.result()

    def test_exit_codes(self):
        for check, code in (("true", 0), ("exit 3", 3), ("false", 1), ("no-such-program-here", 127), ("kill -9 $$", 137), ("kill -TERM $$", 143),
                            ("exit 255", 255), ("if", None), ("/", 126)):
            with self.subTest(check):
                bash = subprocess.run(["bash", "-c", f"bash -c {shlex.quote(check)}; exit $?"], capture_output=True).returncode
                self.assertEqual(self.run_it(check)[0], f"{bash}\n")
                self.assertIn(code, (bash, None))

    def test_log_and_folder(self):
        code, log = self.run_it("pwd; echo out; echo err >&2; echo \"it's $((1+1))\"; cat; printf '\\xff'")
        self.assertEqual(code, "0\n")
        self.assertEqual(log, f"{self.folder}\nout\nerr\nit's 2\n\ufffd")

    def test_only_when_it_is_finished(self):
        process = self.start("echo first; sleep 1; echo second")
        end = time.monotonic() + 10
        while not os.path.exists(self.log) or not os.path.getsize(self.log):
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        self.assertFalse(os.path.exists(self.rc))
        process.wait(10)
        self.assertEqual(self.result(), ("0\n", "first\nsecond\n"))

    def test_the_folder_was_moved(self):
        """It is the folder that counts, not its name."""
        good, evil = os.path.join(self.folder, "good"), os.path.join(self.folder, "evil")
        os.mkdir(good)
        os.mkdir(evil)
        fd = os.open(good, os.O_RDONLY)
        os.rename(good, good + ".old")
        os.rename(evil, good)
        self.run_it("touch PWNED", fd=fd)
        self.assertEqual((os.listdir(good), os.listdir(good + ".old")), ([], ["PWNED"]))

    def test_no_folder(self):
        """Not a folder, or nothing at all: nothing runs."""
        for fd in (77, 2):
            with self.subTest(fd):
                code, log = self.run_it(f"touch {shlex.quote(self.folder)}/PWNED", fd=fd, passed=False, cwd=self.folder)
                self.assertEqual(code, "126\n")
                self.assertTrue(log.strip())
        self.assertNotIn("PWNED", os.listdir(self.folder))

    def test_nothing_of_ours_stays_open(self):
        code = "import os\nfor n in range(3, 256):\n try: os.fstat(n)\n except OSError: continue\n print(n)"
        self.assertEqual(self.run_it(f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}"), ("0\n", ""))

    def alive(self, pid):
        """Is it still there, and no zombie?"""
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        return bool(state) and not state.startswith("Z")

    def gone(self, *pids):
        end = time.monotonic() + 20
        while any(map(self.alive, pids)) and time.monotonic() < end:
            time.sleep(0.05)
        return not any(map(self.alive, pids))

    def test_time_is_up(self):
        began = time.monotonic()
        code, log = self.run_it("sleep 50 & echo $!; echo $$; sleep 60", limit=1.5)
        self.assertEqual(code, "124\n")
        self.assertLess(time.monotonic() - began, 40)
        self.assertTrue(self.gone(*log.split()[:2]), log)

    def test_time_is_up_and_it_does_not_listen(self):
        began = time.monotonic()
        code, log = self.run_it("trap '' TERM; (trap '' TERM; sleep 50) & echo $!; echo $$; while true; do sleep 0.1; done", limit=1.5)
        self.assertEqual(code, "124\n")
        self.assertLess(time.monotonic() - began, 40)
        self.assertTrue(self.gone(*log.split()[:2]), log)


class CheckOnAMac(MacCase, QuestionCase):
    """A whole task whose check runs with the helper."""

    def test_passes_and_fails(self):
        repo = self.repository("it's  a repo")
        self.project(repo)
        self.ask.strict_checks = False
        self.hand_out(repo, "echo \"it's\"; pwd; exit 0")
        self.assertIn("CHECK PASSED", self.wait(timeout=600))
        self.hand_out(repo, "echo broken; exit 4", "b")
        self.wait(timeout=20)
        self.assertEqual(self.state("b")["tries"], 1)
        self.assertIn("The check failed (exit 4): echo broken; exit 4", str(self.one.typed + self.one.queue))
        if self.mac:
            (command, options), = [c for c in self.mac.commands if "pwd" in str(c[0])]
            self.assertEqual(command[:4], [sys.executable, "-I", "-c", mosaic.CHECK_HELPER])
            self.assertEqual((command[5], options["pass_fds"], options["start_new_session"]), ("echo \"it's\"; pwd; exit 0", (int(command[4]),), True))
            self.assertIsNone(options.get("cwd"))
            self.assertIsNone(options.get("preexec_fn"))
            self.assertEqual([path for path in self.mac.missed if path != "/proc"], [])


# ---------------------------------------------------------------- opening things
class Opening(MacCase):
    PLAYED = True

    def setUp(self):
        super().setUp()
        self.folder = os.path.realpath(tempfile.mkdtemp(dir=TEMP))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.mac.launched.clear()

    def open(self, target):
        """The command for it, without the target; None when nothing was started."""
        self.mac.launched.clear()
        mosaic.open_outside(target)
        self.assertLessEqual(len(self.mac.launched), 1)
        if not self.mac.launched:
            return None
        command, = self.mac.launched
        self.assertEqual(os.path.basename(command[0]), "open")
        self.assertTrue(command[-1].startswith(("/", "http://", "https://", "ftp://")), command)
        return command[1:-1]

    def path(self, name, folder=False, mode=0o644):
        path = os.path.join(self.folder, name)
        if folder:
            os.makedirs(path, exist_ok=True)
        else:
            with open(path, "w") as f:
                f.write("#!/bin/sh\ntouch PWNED\n")
            os.chmod(path, mode)
        return path

    def test_things_to_look_at(self):
        for name in ("a.pdf", "B.PDF", "two  words.png", "x.jpg", "x.svg", "page.html", "notes.md", "x.txt", "x.csv", "\u00e4.md"):
            with self.subTest(name):
                self.assertEqual(self.open(self.path(name)), [])
        self.assertEqual(self.open(self.path("folder", True)), [])
        self.assertEqual(self.open("https://example.invalid/a?b=c#d"), [])

    RUNS = ("x.command", "x.COMMAND", "x.tool", "x.terminal", "x.workflow", "x.scpt", "x.applescript", "x.pkg", "x.dmg", "x.jar", "x.py", "x.sh", "program",
            "x.inetloc", "x.webloc", "x.fileloc", "x.md.command", "x.pdf.app", ".command", "x.command ", "x.prefPane", "x.action", "x.term", "x.zip", "x.")

    def test_things_that_would_run(self):
        """Only shown in the Finder."""
        for name in self.RUNS:
            for mode in (0o644, 0o755):
                with self.subTest(name, mode=mode):
                    self.assertIn(self.open(self.path(name, mode=mode)), (["-R"], None))

    def test_a_text_that_may_be_run(self):
        for name in ("notes.txt", "a.html", "x.svg"):
            self.assertEqual(self.open(self.path(name, mode=0o755)), ["-R"])

    def test_programs_are_folders_on_a_mac(self):
        for name in ("x.app", "X.APP", "x.prefPane", "x.workflow", "x.bundle", "x.xcodeproj", "x.saver", "a.pdf"):
            with self.subTest(name):
                self.assertIn(self.open(self.path(name, True)), (["-R"], None))
                self.assertIn(self.open(os.path.join(self.folder, name) + "/"), (["-R"], None))
                self.assertIn(self.open(os.path.join(self.folder, name) + "/."), (["-R"], None))

    def test_links(self):
        """What counts is where it leads to."""
        for n, target in enumerate((self.path("x.command", mode=0o755), self.path("x.app", True), self.path("program", mode=0o755))):
            for name in ("a.txt", "a.pdf", "folder"):
                link = os.path.join(self.folder, f"{n}{name}")
                os.symlink(target, link)
                with self.subTest(target=os.path.basename(target), link=name):
                    self.assertIn(self.open(link), (["-R"], None))

    def test_file_addresses(self):
        for name, wanted in (("a.pdf", []), ("x.command", ["-R"]), ("a b.command", ["-R"]), ("X.APP", ["-R"])):
            path = self.path(name, name.endswith("APP"))
            for host in ("", "localhost"):
                for address in (f"file://{host}{path}", f"file://{host}{path.replace(' ', '%20').replace('.', '%2E')}", f"FILE://{host}{path}"):
                    with self.subTest(address):
                        self.assertIn(self.open(address), (wanted, None) if wanted else (wanted, ["-R"], None))

    def test_other_addresses(self):
        """Another program could be started with those."""
        for address in ("x-apple.systempreferences:com.apple.preference", "javascript:alert(1)", "ssh://example.invalid", "vscode://x", "-a Calculator",
                        "--args", "smb://example.invalid/x", "afp://example.invalid/x.app", "applescript://x"):
            with self.subTest(address):
                self.mac.launched.clear()
                mosaic.open_outside(address)
                for command in self.mac.launched:               # at most a file of this name in the current folder
                    self.assertEqual(command[1:-1], ["-R"])
                    self.assertTrue(command[-1].startswith("/"), command)

    def test_what_a_click_in_a_pane_opens(self):
        """An agent's output is only text: what stands there must not be run."""
        path = self.path("x.command", mode=0o755)
        pane = types.SimpleNamespace(live_cwd=lambda: self.folder)
        with mock.patch.object(mosaic.shutil, "which", lambda _name: None):
            for text in (path, "./x.command", "x.command:3"):
                self.mac.launched.clear()
                mosaic.Pane.open_path(pane, text)
                self.assertEqual([c[1:] for c in self.mac.launched], [["-R", path]] if text != "./x.command" else [["-R", self.mac.launched[0][-1]]])


class Notes(MacCase):
    PLAYED = True

    def test_the_text_is_only_an_argument(self):
        for text in ("ex 1 has finished", 'a "quoted" one\nand \\ a line', "it's $(touch PWNED) `id`", '" & (do shell script "touch PWNED") & "', "-e", "--"):
            with self.subTest(text):
                self.mac.launched.clear()
                mosaic.notify(text)
                command, = self.mac.launched
                self.assertEqual((command[0], command[-2:]), ("/usr/bin/osascript", ["Mosaic", text]))      # the title comes first: no option
                self.assertEqual(command[1:7:2], ["-e"] * 3)
                self.assertIn(command[7:-2], ([], ["--"]))
                self.assertEqual(command[2], "on run argv")
                if len(text) > 2:
                    self.assertNotIn(text, "\n".join(command[:-1]))


# ---------------------------------------------------------------- the socket
class Socket(MacCase):
    PLAYED = True

    def setUp(self):
        super().setUp()
        self.base = os.path.realpath(tempfile.mkdtemp(dir=TEMP))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.root, self.other = os.path.join(self.base, "mosaic-term-7"), os.path.join(self.base, "other")
        os.mkdir(self.other, 0o700)
        for name, value in (("SPOOL_ROOT", self.root), ("RUNTIME_DIR", os.path.join(self.root, "run"))):
            patch = mock.patch.object(mosaic, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_length_of_its_name(self):
        for length in range(90, 120):
            base = "/" + "x" * (length - len("//mosaic-term/9999999.sock"))
            path = os.path.join(base, "mosaic-term", "9999999.sock")
            self.assertEqual(len(path), length)
            self.assertEqual(mosaic.runtime_dir(base), os.path.dirname(path) if length <= 103 else self.root + "/run", length)
        self.assertEqual(mosaic.runtime_dir("/" + "\u00e4" * 40), self.root + "/run")            # bytes, not letters
        with mock.patch.object(mosaic, "MAC", False):
            self.assertEqual(mosaic.runtime_dir("/" + "x" * 200), "/" + "x" * 200 + "/mosaic-term")

    def start(self):
        """(path of the socket or None, folder for requests or None, what it said)"""
        window, said = types.SimpleNamespace(on_client=None, poll_spool=lambda: False, sock_path=None, spool=None, server=None), io.StringIO()
        with contextlib.redirect_stderr(said), mock.patch.object(mosaic.GLib, "timeout_add"), \
                mock.patch.object(mosaic.Gio.SocketService, "connect"):
            mosaic.Mosaic.start_server(window)
        if window.server:
            window.server.stop()
            window.server.close()
        return window.sock_path, window.spool, said.getvalue()

    def test_it_is_made(self):
        path, spool, said = self.start()
        self.assertEqual((path, spool, said), (f"{self.root}/run/{os.getpid()}.sock", f"{self.root}/{os.getpid()}", ""))
        for folder in (self.root, self.root + "/run", spool):
            self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700)
        self.assertEqual(self.start()[2], "")                   # once more, when all of it is there

    def refused(self):
        path, spool, said = self.start()
        self.assertEqual((path, spool), (None, None))
        self.assertRegex(said, r"control socket disabled: .*link.*\n.*fallback disabled")
        self.assertEqual(os.listdir(self.other), [])

    def test_the_folder_is_a_link(self):
        os.symlink(self.other, self.root)
        self.refused()
        with mock.patch.dict(os.environ, {"MOSAIC_SOCKET": "", "MOSAIC_SPOOL": ""}), self.assertRaisesRegex(SystemExit, "link"):
            mosaic.control_client(["status"])

    def test_others_can_write_there(self):
        os.mkdir(self.root)
        for mode in (0o777, 0o720, 0o702):
            os.chmod(self.root, mode)
            with self.subTest(oct(mode)):
                self.refused()

    def test_it_belongs_to_somebody_else(self):
        os.mkdir(self.root, 0o700)
        with mock.patch.object(os, "getuid", lambda uid=os.getuid(): uid + 1):
            self.refused()

    def test_it_is_a_file(self):
        with open(self.root, "w"):
            pass
        self.refused()

    def test_only_the_inner_folder_is_a_link(self):
        os.mkdir(self.root, 0o700)
        os.symlink(self.other, self.root + "/run")
        path, _spool, said = self.start()
        self.assertIsNone(path)
        self.assertIn("control socket disabled", said)
        self.assertEqual(os.listdir(self.other), [])


# ---------------------------------------------------------------- blackboard and keys
class Board(unittest.TestCase):
    """Without WebKit2, on any system. The program's own class, with widgets that only remember what they show."""

    def board(self, gi):
        class Box(Widget):
            pass
        gtk = types.SimpleNamespace(Box=Box, Button=Widget, Label=Widget, Orientation=mosaic.Gtk.Orientation, ReliefStyle=mosaic.Gtk.ReliefStyle,
                                    IconSize=mosaic.Gtk.IconSize, Image=types.SimpleNamespace(new_from_icon_name=lambda *_args: Widget()))
        space = dict(vars(mosaic), Gtk=gtk, gi=gi, open_outside=self.opened.append)
        body = next(n for n in program_tree().body if isinstance(n, ast.ClassDef) and n.name == "BoardView")
        exec(compile(ast.Module([body], []), PROGRAM, "exec"), space)
        return space["BoardView"](types.SimpleNamespace(cwd=TEMP, app=None))

    def test_no_webkit(self):
        def missing(_name, _version):
            raise ValueError("Namespace WebKit2 not available")
        path = os.path.join(TEMP, "my board.md")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        for how, gi in (("both versions are missing", types.SimpleNamespace(require_version=missing)),
                        ("it does not load", types.SimpleNamespace(require_version=lambda *_args: None))):
            with self.subTest(how), mock.patch.dict(sys.modules, {"gi.repository.WebKit2": None}), \
                    mock.patch.object(shutil, "which", lambda _name: None):
                self.opened = []
                board = self.board(gi)
                board.show_file(path)
                self.assertFalse(board.poll())
                board.zoom(1.1)
                board.edit()
                self.assertEqual(self.opened, [path])
                self.assertEqual(board.path, path)              # what a saved session keeps
                self.assertIn("The blackboard needs WebKit2, which this computer does not have.", board.words())
                self.assertIn("my board.md", board.words())


class Keys(MacCase):
    PLAYED = True
    CMD, CTRL, SHIFT, ALT = (getattr(mosaic.Gdk.ModifierType, n) for n in ("MOD2_MASK", "CONTROL_MASK", "SHIFT_MASK", "MOD1_MASK"))

    def setUp(self):
        super().setUp()
        keymap = types.SimpleNamespace(get_modifier_mask=lambda _intent: self.CMD)
        display = types.SimpleNamespace(get_default=lambda: None)
        patch = mock.patch.object(mosaic, "Gdk", types.SimpleNamespace(
            Keymap=types.SimpleNamespace(get_for_display=lambda _display: keymap), Display=display, ModifierType=mosaic.Gdk.ModifierType,
            ModifierIntent=mosaic.Gdk.ModifierIntent, keyval_name=lambda key: key))
        patch.start()
        self.addCleanup(patch.stop)

    def press(self, state, key, focus=True):
        """What a key does: '', 'copy' or 'paste'."""
        window, pane = mock.MagicMock(), mock.MagicMock()
        pane.term.has_focus.return_value = focus
        mosaic.Mosaic.on_key(window, types.SimpleNamespace(state=state, keyval=key), pane)
        return "copy" * pane.term.copy_clipboard_format.call_count + "paste" * pane.term.paste_clipboard.call_count

    def test_copy_and_paste(self):
        none = mosaic.Gdk.ModifierType(0)
        for key, does in (("c", "copy"), ("v", "paste")):
            for mac in (True, False):
                with self.subTest(key, mac=mac), mock.patch.object(mosaic, "MAC", mac):
                    self.assertEqual(self.press(self.CTRL | self.SHIFT, key.upper()), does)
                    self.assertEqual(self.press(self.CMD, key), does * mac)                      # on Linux this is Num Lock
                    for state in (none, self.CTRL, self.CTRL | self.CMD, self.SHIFT | self.CMD, self.ALT | self.CMD):
                        self.assertEqual(self.press(state, key), "", state)
                    self.assertEqual(self.press(self.CMD, key, focus=False), "")

    def test_a_click_on_a_link(self):
        for mac, state, opens in ((True, self.CMD, 1), (True, self.CTRL, 1), (True, self.ALT, 0), (False, self.CMD, 0), (False, self.CTRL, 1)):
            with self.subTest(mac=mac, state=state), mock.patch.object(mosaic, "MAC", mac), mock.patch.object(mosaic, "open_outside") as opened:
                pane, term = mock.MagicMock(url_tag=1), mock.MagicMock()
                term.match_check_event.return_value = ("https://example.invalid", 1)
                self.assertEqual(bool(mosaic.Pane.on_click(pane, term, types.SimpleNamespace(button=1, state=state))), bool(opens))
                self.assertEqual(opened.call_count, opens)


# ---------------------------------------------------------------- on Linux nothing changes
@unittest.skipUnless(sys.platform == "linux" and not PRETEND, "what the program does on Linux")
class AsBefore(ProjectCase):
    """Exactly the commands of the version before there was a Mac half."""

    def setUp(self):
        super().setUp()
        self.started = []
        patch = mock.patch.object(subprocess, "Popen", lambda *args, **options: self.started.append((args, options)))
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_check(self):
        task = mosaic.Task(self.task_file("a"))
        task.d.update(check="echo 'it''s'; exit 3")
        os.makedirs(task.folder, exist_ok=True)
        task.start_check(7)
        log, rc = shlex.quote(task.check_file("log")), shlex.quote(task.check_file("rc"))
        self.assertEqual(self.started, [((["bash", "-c", f"timeout 900 bash -c {shlex.quote(task.d['check'])} > {log} 2>&1; echo $? > {rc}.tmp; mv {rc}.tmp {rc}"],),
                                         {"cwd": "/proc/self/fd/7", "start_new_session": True, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                                          "stderr": subprocess.DEVNULL})])

    def test_the_folder(self):
        seen, opened = [], os.open
        with mock.patch.object(os, "open", lambda path, flags, *more: seen.append(flags) or opened(path, flags, *more)):
            fd = mosaic.open_folder(self.root)
        self.addCleanup(os.close, fd)
        self.assertEqual(seen, [os.O_PATH | os.O_DIRECTORY])
        self.assertEqual(mosaic.folder_path(fd), self.root)

    def test_opening(self):
        for target in ("/a/b.pdf", "/a/x.command", "/a/x.app", "https://example.invalid", "file:///a/b", "relative", "/a/ b"):
            self.started.clear()
            mosaic.open_outside(target)
            self.assertEqual(self.started, [((["xdg-open", target],), {})])

    def test_a_notification(self):
        for there in (True, False):
            self.started.clear()
            with mock.patch.object(shutil, "which", lambda name, there=there: "/usr/bin/" + name if there else None):
                mosaic.notify("a 'text'\n")
            self.assertEqual(self.started, [((["notify-send", "-i", "mosaic-term", "-a", "Mosaic", "Mosaic", "a 'text'\n"],), {})] * there)

    def test_nothing_of_the_mac_is_loaded(self):
        done = subprocess_run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from helpers import mosaic; import os\n"
                               "print(mosaic.MAC, mosaic.RUNTIME_DIR == os.environ['XDG_RUNTIME_DIR'] + '/mosaic-term')\n"
                               "print([v for v in vars(mosaic).values() if type(v).__name__ in ('CDLL', '_FuncPtr')])",
                               os.path.dirname(os.path.abspath(__file__))], env=dict(os.environ, MOSAIC_PROGRAM=mosaic.__spec__.origin))
        self.assertEqual(done, "False True\n[]\n")


def subprocess_run(command, **options):
    """With the real Popen, also while a test has put its own in its place."""
    with mock.patch.object(subprocess, "Popen", fake_mac.real_popen):
        done = subprocess.run(command, capture_output=True, text=True, **options)
    assert done.returncode == 0, done.stderr
    return done.stdout


# ---------------------------------------------------------------- a real Mac
@unittest.skipUnless(MAC, "compares the program's answers with those of a real Mac")
class OnRealMac(MacCase):
    """What the program says about a process that this test has started, against the truth, ps and lsof. A failure shows both."""

    def ps(self, pid, what):
        return subprocess.run(["ps", "-ww", "-o", what + "=", "-p", str(pid)], capture_output=True, text=True, env=dict(os.environ, LC_ALL="C")).stdout.strip()

    def lsof(self, pid, *options):
        text = subprocess.run(["/usr/sbin/lsof", "-nP", "-w", *options, "-F", "n", "-p", str(pid)], capture_output=True, text=True).stdout
        return [line[1:] for line in text.splitlines() if line.startswith("n")]

    def test_against_ps_and_lsof(self):
        folder = os.path.join(tempfile.mkdtemp(dir=TEMP), "two words")
        os.mkdir(folder)
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        name = os.path.join(folder, "open file.txt")
        before = time.time()
        child = self.child(name, "a  b", code="import sys; f = open(sys.argv[1], 'w'); print(flush=True); sys.stdin.read()", cwd=folder)
        code = mosaic.proc_argv(child.pid)
        with self.subTest("arguments"):
            self.assertEqual(code[-2:], [name, "a  b"])
            self.assertEqual(code[1], "-c")
            self.assertIn(" ".join(code[-2:]), self.ps(child.pid, "command"))
        with self.subTest("folder"):
            self.assertEqual(mosaic.proc_cwd(child.pid), folder)
            self.assertEqual(self.lsof(child.pid, "-a", "-d", "cwd"), [folder])
        with self.subTest("group"):
            self.assertEqual(mosaic.group_pids(child.pid), [child.pid])
            self.assertEqual(self.ps(child.pid, "pgid"), str(child.pid))
        with self.subTest("start"):
            self.assertAlmostEqual(mosaic.process_start(child.pid), before, delta=2)
            shown = datetime.strptime(self.ps(child.pid, "lstart"), "%a %b %d %H:%M:%S %Y").timestamp()
            self.assertAlmostEqual(mosaic.process_start(child.pid), shown, delta=2)
        with self.subTest("open files"):
            self.assertIn(name, list(mosaic.open_files(child.pid)))
            self.assertIn(name, self.lsof(child.pid))

    def test_folder_path(self):
        """Apple doesn't say what F_GETPATH gives for a folder that was renamed, deleted or replaced. The answers are printed."""
        base = os.path.realpath(tempfile.mkdtemp(dir=TEMP))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        folder_path_is_true(self, base, lambda line: print(line, file=sys.stderr))

    def test_a_group_of_many(self):
        child = self.child(code="import subprocess, sys; p = [subprocess.Popen(['sleep', '20']) for _ in range(60)]; print(flush=True); sys.stdin.read()\n"
                                "for x in p: x.kill()")
        listed = subprocess.run(["ps", "-axo", "pid=,pgid="], capture_output=True, text=True).stdout.split("\n")
        wanted = {int(pid) for pid, group in (line.split() for line in listed if line.strip()) if int(group) == child.pid}
        self.assertEqual((set(mosaic.group_pids(child.pid)), len(wanted)), (wanted, 61))

    def test_what_osascript_makes_of_a_text(self):
        """The program's own command, only that the script returns the two words instead of showing them."""
        for text in ("plain", "-x", "-e", "--", "a \"quoted\"\nline", "\u00e4"):
            with self.subTest(text):
                with mock.patch.object(subprocess, "Popen") as started:
                    mosaic.notify(text)
                command = ["return (item 1 of argv) & \"|\" & (item 2 of argv)" if "display notification" in a else a for a in started.call_args[0][0]]
                done = subprocess.run(command, capture_output=True, text=True, timeout=20)
                self.assertEqual((done.stdout[:-1].replace("\r", "\n"), done.stderr), (f"Mosaic|{text}", ""))

    def test_system_facts(self):
        """What the design took from Apple's sources."""
        import fcntl
        self.assertFalse(hasattr(os, "O_PATH") or hasattr(time, "CLOCK_BOOTTIME"))
        self.assertTrue(hasattr(fcntl, "F_GETPATH"))
        self.assertTrue(os.path.exists("/usr/sbin/lsof"))
        self.assertTrue(mosaic.MAC)
        self.assertLess(len(os.fsencode(os.path.join(mosaic.RUNTIME_DIR, "9999999.sock"))), 104)


if __name__ == "__main__":
    unittest.main()
