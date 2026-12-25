"""Tokens of Antigravity (agy), read from the database of its conversation: right, or not counted, but never a guess."""
import contextlib
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from fake_agy import NEON, AgyTalk, proto, usage
from helpers import HOME, PROGRAM, TEMP, Clock, PaneCase, Session, mosaic
import side_by_side

load_tests = side_by_side.load_tests

T = 1_750_000_000
UNKNOWN = {"tokens": None, "models": {}}


def used(*talks, start=T, end=T + 1000):
    return mosaic.session_usage([t if isinstance(t, str) else t.id for t in talks], start, end)


def only(tokens, model=NEON):
    return {"tokens": tokens, "models": {model: tokens}}


class Case(unittest.TestCase):
    def setUp(self):
        """The program looks again for two seconds before it calls something unknown: nobody has to wait for that here."""
        self.clock = mock.patch.object(mosaic, "time", Clock())
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def talk(self, **more):
        talk = AgyTalk(HOME, **more)
        self.addCleanup(talk.close)
        return talk


class Counting(Case):
    def test_new_input_and_output_without_the_cache(self):
        talk = self.talk()
        talk.step(T + 1)                                        # what the user wrote
        for at, new, out, cached in ((2, 12_398, 266, 0), (9, 2563, 513, 12_399), (20, 5009, 916, 14_960)):
            talk.call(T + at, new, out, cached)
        self.assertEqual(used(talk), only(12_664 + 3076 + 5925))
        self.assertEqual(used(talk, start=T + 5, end=T + 15), only(3076))

    def test_the_time_is_that_of_the_earliest_step(self):
        talk = self.talk()
        talk.call(T + 99.8, new=100)                            # its other step comes after the end
        talk.call(T + 100, new=20)
        self.assertEqual(used(talk, end=T + 100), only(100))
        self.assertEqual(used(talk, start=T + 100), only(20))

    def test_the_model_changes_in_the_middle(self):
        talk = self.talk()
        talk.call(T + 1, new=100)
        talk.call(T + 2, new=30, model="gemini-helium")
        talk.call(T + 3, new=4, model=None, title="Gemini Argon (Low)")         # only its title is known
        self.assertEqual(used(talk), {"tokens": 134, "models": {NEON: 100, "gemini-helium": 30, "Gemini Argon (Low)": 4}})

    def test_step_lists_packed_or_not(self):
        talk = self.talk()
        for n in range(200):                                    # numbers of one and of two bytes
            talk.step(T - 1000 + n)
        talk.call(T + 1, new=100, packed=True)
        talk.call(T + 2, new=20, packed=False)
        self.assertEqual(used(talk), only(120))

    def test_rows_that_are_only_in_the_wal(self):
        talk = self.talk()
        talk.call(T + 1, new=100)
        self.assertGreater(os.path.getsize(talk.path + "-wal"), 0)
        self.assertEqual(used(talk), only(100))
        talk.call(T + 2, new=20)
        self.assertEqual(used(talk), only(120))
        talk.close()
        self.assertFalse(os.path.exists(talk.path + "-wal"))
        self.assertEqual(used(talk), only(120))
        self.assertEqual(used(talk), only(120))                 # and not twice

    def test_steps_that_come_later(self):
        talk = self.talk()
        talk.call(T + 1, new=100)
        talk.row(talk.record(usage(20, 0), [talk.steps, talk.steps + 1]))
        self.assertIn(used(talk)["tokens"], (100, None))        # the time of the second call is not known yet
        talk.step(T + 5)
        talk.step(T + 6)
        talk.call(T + 7, new=3)
        self.assertEqual(used(talk), only(123))

    def test_several_conversations(self):
        one, two = self.talk(), self.talk()
        one.call(T + 1, new=100)
        two.call(T + 2, new=20)
        self.assertEqual(used(one, two), only(120))
        self.assertEqual(used(one, one), only(100))

    def test_nothing_happened_in_this_time(self):
        talk = self.talk()
        talk.call(T - 50, new=100)
        self.assertEqual(used(talk)["tokens"], 0)

    def test_mosaic_starts_again(self):
        talk = self.talk()
        talk.call(T + 1, new=100)
        self.assertEqual(used(talk), only(100))
        mosaic.SESSION_LOGS.clear()
        self.assertEqual(used(talk), only(100))

    def test_the_database_starts_again(self):
        talk = self.talk()
        for n in range(3):
            talk.call(T + n, new=100)
        self.assertEqual(used(talk), only(300))
        talk.db.execute("DELETE FROM gen_metadata")
        talk.db.execute("DELETE FROM steps")
        talk.steps = talk.calls = 0
        talk.call(T + 5, new=7)
        self.assertEqual(used(talk), only(7))


    def test_taken_back_and_written_over(self):
        """After a rewind agy may use the numbers of the deleted calls again."""
        talk = self.talk()
        for n in range(10):
            talk.call(T + n, new=100)
        self.assertEqual(used(talk), only(1000))
        talk.db.execute("DELETE FROM gen_metadata WHERE idx >= 5")
        talk.calls = 5
        for n in range(8):
            talk.call(T + 50 + n, new=7)
        self.assertEqual(used(talk), only(556))
        self.assertEqual(used(talk, start=T + 50), only(56))

    def test_many_calls_that_name_no_steps(self):
        """The steps are read once for all of them, not once for each: that took 40 s for 1000 calls."""
        talk, asked, connect = self.talk(), [], sqlite3.connect
        for n in range(300):
            talk.turn = f"turn {n}"
            talk.step(T + n)
            talk.row(talk.record(usage(1, 0), []))

        def watched(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(asked.append)
            return db
        with mock.patch.object(sqlite3, "connect", watched):
            self.assertEqual(used(talk), only(300))
        self.assertLess(len([q for q in asked if "steps" in q]), 5)


class Unreadable(Case):
    """Unknown is None. It is never 0, and it spoils only the attempt it lies in."""

    def between_good_ones(self, data):
        """Calls at 10 | 110, the bad one, 130 | 210."""
        talk = self.talk()
        talk.call(T + 10, new=1)
        talk.call(T + 110, new=20)
        steps = [talk.step(T + 120)]
        talk.row(data(talk, steps))
        talk.call(T + 130, new=300)
        talk.call(T + 210, new=4000)
        self.assertEqual(used(talk, start=T + 100, end=T + 200), UNKNOWN)
        self.assertEqual(used(talk, end=T + 100), only(1))
        self.assertEqual(used(talk, start=T + 200), only(4000))
        self.assertEqual(used(talk), UNKNOWN)

    def test_damaged(self):
        for what, data in {
                "empty": lambda _t, _s: b"",
                "cut off": lambda t, s: t.record(usage(5, 5), s)[:-3],
                "cut off inside": lambda t, s: t.record(usage(5, 5)[:-1], s),
                "text": lambda _t, _s: b"\xff\xff\xffnot protobuf",
                "field 0": lambda t, s: b"\x00\x01" + t.record(usage(5, 5), s),
                "a group": lambda t, s: b"\x0b" + t.record(usage(5, 5), s),
                "an endless number": lambda t, s: b"\x08" + b"\xff" * 11 + b"\x01" + t.record(usage(5, 5), s),
                "no blob": lambda _t, _s: 5, "nothing": lambda _t, _s: None}.items():
            with self.subTest(what):
                self.between_good_ones(data)

    def test_parts_that_do_not_make_the_sum(self):
        for what, wrong in {"too small": proto((2, 50), (3, 10), (9, 6), (10, 3)), "missing": proto((2, 50), (3, 10)),
                            "too large": proto((2, 50), (3, 10), (9, 6), (10, 5))}.items():
            with self.subTest(what):
                self.between_good_ones(lambda t, s, wrong=wrong: t.record(wrong, s))

    def test_a_call_without_a_time(self):
        """It names a step that never came, and later calls are complete."""
        self.between_good_ones(lambda t, _s: t.record(usage(5, 5), [9999]))

    def test_a_call_that_names_no_steps(self):
        """Then the steps of the same turn give the time."""
        talk = self.talk()
        talk.call(T + 10, new=100)
        talk.turn = "another turn"
        talk.step(T + 20)
        talk.row(talk.record(usage(3, 0), []))
        talk.call(T + 30, new=20)
        self.assertEqual(used(talk), only(123))
        self.assertEqual(used(talk, start=T + 15, end=T + 25), only(3))

    def test_the_last_call_is_damaged(self):
        talk = self.talk()
        talk.call(T + 10, new=100)
        talk.step(T + 20)
        talk.row(b"\xff\xff\xff")
        self.assertEqual(used(talk), UNKNOWN)

    def test_a_call_without_use_among_good_ones(self):
        talk = self.talk()
        talk.call(T + 10, new=100)
        talk.unused(T + 20)
        talk.call(T + 30, new=20)
        self.assertEqual(used(talk), only(120))

    def test_all_calls_without_use(self):
        """The layout has probably changed."""
        talk = self.talk()
        talk.call(T - 10, new=100)
        for n in range(3):
            talk.unused(T + 10 + n)
        self.assertEqual(used(talk), UNKNOWN)

    def test_another_layout(self):
        def moved(talk):                                        # the numbers have got other places
            for n in range(3):
                talk.row(proto((1, proto((5, usage(100, 10)), (19, NEON))), (2, [talk.step(T + n)])))

        def renamed(talk):
            talk.call(T + 1, new=100)
            talk.db.execute("ALTER TABLE gen_metadata RENAME COLUMN data TO content")

        def no_times(talk):
            talk.call(T + 1, new=100)
            talk.db.execute("ALTER TABLE steps RENAME COLUMN metadata TO info")
        for change in (moved, renamed, no_times):
            with self.subTest(change.__name__):
                talk = self.talk()
                change(talk)
                self.assertEqual(used(talk), UNKNOWN)

    def test_missing(self):
        for tables in ((), ("steps",), ("gen_metadata",)):
            with self.subTest(tables=tables):
                talk = self.talk(tables=tables)
                if tables == ("gen_metadata",):
                    talk.row(talk.record(usage(100, 10), [0]))
                self.assertEqual(used(talk), UNKNOWN)
        gone = self.talk()
        gone.close()
        os.remove(gone.path)
        self.assertEqual(used(gone), UNKNOWN)
        with open(gone.path, "w") as f:
            f.write("this is no database, but it has the name of one" * 100)
        self.assertEqual(used(gone), UNKNOWN)

    def test_locked(self):
        self.clock.stop()                                       # here the waiting itself is tested
        talk = self.talk()
        talk.call(T + 1, new=100)
        talk.lock()
        talk.call(T + 2, new=7)
        with self.assertRaises(sqlite3.OperationalError), contextlib.closing(sqlite3.connect(f"file:{talk.path}?mode=ro", uri=True, timeout=0)) as db:
            db.execute("SELECT * FROM steps")                   # nobody can read it now
        begin = time.monotonic()
        self.assertEqual(used(talk), UNKNOWN)
        self.assertLess(time.monotonic() - begin, 8 if sys.platform == "darwin" else 3)     # GitHub's Mac sleeps 3 times too long
        talk.close()
        self.assertEqual(used(talk), only(107))


    def test_a_locked_one_holds_up_nobody_else(self):
        """While the program waits for it, other panes can count."""
        talk, other, counted = self.talk(), Session(), []
        other.claude(T + 1, new=50)
        talk.call(T + 1, new=100)
        talk.lock()
        talk.call(T + 2, new=7)

        def sleep(_seconds):
            self.assertFalse(mosaic.LOGS_LOCK.locked(), "it waits and lets nobody count")
            counted.append(mosaic.session_usage([other.id], T, T + 1000)["tokens"])
        with mock.patch.object(mosaic.time, "sleep", sleep):
            self.assertEqual(used(talk), UNKNOWN)
        self.assertEqual(set(counted), {50})


class Untouched(Case):
    """agy's files are read and nothing else."""

    def files(self, talk):
        """Every file beside it with its bytes and time."""
        out = {}
        for path in Path(talk.path).parent.glob(talk.id + "*"):
            out[path.name] = (path.read_bytes(), path.stat().st_mtime_ns)
        return out

    def read_twice(self, talk, names):
        folder = os.listdir(os.path.dirname(talk.path))
        before = self.files(talk)
        self.assertEqual({n[len(talk.id):] for n in before}, set(names))
        for _ in range(2):
            mosaic.SESSION_LOGS.clear()
            self.assertEqual(used(talk), only(100))
            self.assertTrue(self.files(talk) == before, "a file beside the database is new or different")
            self.assertEqual(sorted(os.listdir(os.path.dirname(talk.path))), sorted(folder))

    def test_a_closed_database_gets_no_company(self):
        """mode=ro alone creates -wal and -shm beside it and leaves them there: it takes immutable=1."""
        talk = self.talk()
        talk.call(T + 1, new=100)
        talk.close()
        self.read_twice(talk, [".db"])

    def test_an_open_database(self):
        """Its writer is another process, as in life: with mode=ro alone SQLite signs in as a reader in -shm.
        Then agy is killed, and the new rows still stand in the -wal file only."""
        code = ("import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); from fake_agy import AgyTalk; "
                f"t = AgyTalk(sys.argv[2]); t.call({T + 1}, new=100); print(t.id, t.path, flush=True); sys.stdin.read()")
        agy = subprocess.Popen([sys.executable, "-c", code, os.path.dirname(os.path.abspath(__file__)), HOME],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            talk = types.SimpleNamespace(**dict(zip(("id", "path"), agy.stdout.readline().split())))
            self.read_twice(talk, [".db", ".db-wal", ".db-shm"])
        finally:
            agy.kill()
            agy.communicate()
        self.read_twice(talk, [".db", ".db-wal", ".db-shm"])

    def test_an_empty_wal(self):
        """Left by somebody who opened it with mode=ro alone."""
        talk = self.talk()
        talk.call(T + 1, new=100)
        talk.close()
        with contextlib.closing(sqlite3.connect(f"file:{talk.path}?mode=ro", uri=True)) as db:
            db.execute("SELECT count(*) FROM steps").fetchall()
        self.assertEqual(os.path.getsize(talk.path + "-wal"), 0)
        self.read_twice(talk, [".db", ".db-wal", ".db-shm"])

    def test_new_rows_that_cannot_be_read_without_writing(self):
        """A filled -wal without its -shm: SQLite would make a new one. Not counted, and the old number alone would be wrong."""
        whole, part = self.talk(), self.talk()
        whole.call(T + 1, new=100)
        whole.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        whole.call(T + 2, new=20)
        for end in ("", "-wal"):
            shutil.copy(whole.path + end, part.path + ".new" + end)
        part.close()
        for end in ("", "-wal"):
            os.replace(part.path + ".new" + end, part.path + end)
        before = self.files(part)
        self.assertEqual({n[len(part.id):] for n in before}, {".db", ".db-wal"})
        self.assertEqual(used(part), UNKNOWN)
        self.assertTrue(self.files(part) == before, "a file beside the database is new or different")

    def test_what_is_read(self):
        """Only the numbers and times: never the content of a step, nor any other table."""
        talk = self.talk()
        talk.call(T + 1, new=100)
        talk.unused(T + 2)
        connect, asked, other, opened = sqlite3.connect, set(), set(), []

        def watched(database, *args, **more):
            opened.append(str(database))
            db = connect(database, *args, **more)

            def allow(action, one, two, *_):
                if action == sqlite3.SQLITE_READ:
                    asked.add((one, two))
                elif action not in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE, sqlite3.SQLITE_TRANSACTION):
                    other.add((action, one))
                return sqlite3.SQLITE_OK
            db.set_authorizer(allow)
            return db
        with mock.patch.object(sqlite3, "connect", watched):
            self.assertEqual(used(talk), only(100))
        self.assertTrue(asked, "nothing was seen: does the program read in another way now?")
        self.assertLessEqual({c for t, c in asked if t == "steps"}, {"idx", "metadata", ""})
        self.assertLessEqual({t for t, _c in asked}, {"steps", "gen_metadata", "sqlite_master"})
        self.assertEqual(other, set(), "more than looking")
        for name in opened:
            self.assertRegex(name, r"^file:.*\?.*mode=ro")

    def test_it_is_closed_again(self):
        def handles():
            """The files of this conversation that this process holds open."""
            files = {}
            for folder, _folders, names in os.walk(HOME):
                for name in names:
                    if talk.id in name:
                        found = os.stat(os.path.join(folder, name))
                        files[found.st_dev, found.st_ino] = name
            here = []
            for fd in range(256):
                with contextlib.suppress(OSError):
                    here.append(os.fstat(fd))
            return sorted(files[f.st_dev, f.st_ino] for f in here if (f.st_dev, f.st_ino) in files)
        for spoil in (False, True):
            talk = self.talk()
            talk.call(T + 1, new=100)
            if spoil:
                talk.db.execute("DROP TABLE steps")
            self.assertTrue(handles())                          # the fake agent's own
            talk.close()
            used(talk)
            self.assertEqual(handles(), [])

    def test_odd_letters_in_the_path(self):
        home = os.path.join(TEMP, "a b?mode=rwc#%41")
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        with mock.patch.dict(os.environ, HOME=home):
            for close in (False, True):
                talk = AgyTalk(home)
                self.addCleanup(talk.close)
                talk.call(T + 1, new=100)
                if close:
                    talk.close()
                self.assertEqual(used(talk), only(100))


class Tasks(PaneCase):
    def talk(self):
        talk = AgyTalk(HOME)
        self.addCleanup(talk.close)
        return talk

    def test_counted_like_the_others(self):
        self.one.start("agy", self.talk())
        self.send(1, "a", "Budget: 100k\n" + self.CHECK)
        self.finish(self.one, "a", 3000, good=False)
        self.assertIn("still under way", self.wait(timeout=20))
        self.finish(self.one, "a", 500)
        self.assertIn("CHECK PASSED", self.wait())
        self.assertEqual(self.attempts("a", "tool", "model", "tokens", "result"), [("google", NEON, 3000, "failed"), ("google", NEON, 500, "passed")])
        row = mosaic.cost_summary(mosaic.read_costs(self.root))["google/" + NEON]
        self.assertEqual((row["tasks"], row["passed"], row["first_try"], row["tokens_per_passed"], row["uncounted"]), (1, 1, 0, 3500, 0))
        self.assertRegex(self.client("list"), r"\.tasks/a\.md .* · (4k|3k|3\.5k) of 100k tokens · .*neon")
        self.assertNotIn("not counted", self.client("costs"))

    def test_the_budget_stops_it(self):
        self.one.start("agy", self.talk())
        self.send(1, "a", "Budget: 10k\n" + self.CHECK)
        self.finish(self.one, "a", 12_000, good=False)
        self.assertIn("OVER BUDGET: 12k of 10k new tokens after 1 attempt", self.wait(timeout=20))
        self.assertEqual(len(self.one.typed), 1)
        self.assertEqual((self.state("a")["state"], self.state("a")["over_budget"]), ("failed", True))

    def test_the_window_counts_too(self):
        """The meter in the bottom bar, and the notice while the task still runs. Neither may hold up the window."""
        connect, here = sqlite3.connect, []

        def watched(*args, **more):
            here.append(threading.current_thread() is threading.main_thread())
            return connect(*args, **more)
        talk = self.talk()                                      # its own connection is not the program's
        with mock.patch.object(sqlite3, "connect", watched):
            self.one.start("agy", talk)
            self.later(1)
            self.send(1, "a", "Budget: 10k\n" + self.CHECK)
            self.later(5)
            self.one.spend(8500)
            self.later(10)
        self.assertEqual(self.ask.tokens.used(), 8500)
        self.assertEqual(len([s for s in self.ask.said if "80%" in s]), 1)
        self.assertIn(False, here)
        self.assertNotIn(True, here, "a database was read in the window's thread")

    def test_two_tasks_in_one_conversation(self):
        self.one.start("agy", self.talk())
        for name, tokens in (("a", 1000), ("b", 20)):
            self.send(1, name)
            self.finish(self.one, name, tokens)
        self.wait()
        self.assertEqual([self.attempts(n, "tokens") for n in "ab"], [[(1000,)], [(20,)]])

    def test_another_conversation_in_the_middle(self):
        self.one.start("agy", self.talk())
        self.later(1)
        self.send(1, "a")
        self.later(5)
        self.one.spend(1000)
        self.later(5)
        self.one.start("agy", self.talk())
        self.later(5)
        self.finish(self.one, "a", 20)
        self.wait()
        self.assertEqual(self.attempts("a", "tokens"), [(1020,)])

    def test_an_attempt_without_any_call(self):
        """A report, but agy asked no model: its conversation was not the one that we saw. Unknown, not 0."""
        self.one.start("agy", self.talk())
        self.later(1)
        self.one.spend(1000)
        self.later(5)
        self.send(1, "a")
        self.finish(self.one, "a")
        self.wait()
        self.assertEqual(self.attempts("a", "tool", "tokens"), [("google", None)])

    def test_two_panes(self):
        for pane, name in ((self.one, "a"), (self.two, "b")):
            pane.start("agy", self.talk())
            self.later(1)
            self.send(pane.idx + 1, name)
        self.later(5)
        self.two.spend(400)
        self.finish(self.one, "a", 1000)
        self.finish(self.two, "b", 30)
        self.wait()
        self.assertEqual([self.attempts(n, "tokens") for n in "ab"], [[(1000,)], [(430,)]])

    def test_mosaic_is_restarted(self):
        talk = self.talk()
        self.one.start("agy", talk)
        self.later(1)
        self.send(1, "a", "Budget: 50k\n" + self.CHECK)
        self.later(5)
        self.one.spend(60_000)
        self.wait(timeout=3)
        self.windows.clear()
        mosaic.SESSION_LOGS.clear()
        self.ask = self.new_window()
        one = self.ask.panes[0]
        one.start("agy", talk)
        self.later(5)
        self.finish(one, "a", 500, good=False)
        self.assertIn("OVER BUDGET", self.wait(timeout=20))
        self.assertEqual(self.attempts("a", "tokens"), [(60_500,)])

    def test_claude_and_agy_in_one_attempt(self):
        for name, first, second, tool in (("a", "claude", "agy", "claude"), ("b", "agy", "claude", "google")):
            with self.subTest(f"{first}, then {second}"):
                self.one.start(first, self.talk() if first == "agy" else None)
                self.later(1)
                self.send(1, name)
                self.later(5)
                self.one.spend(1000)
                self.later(5)
                self.one.start(second, self.talk() if second == "agy" else None)
                self.later(5)
                self.finish(self.one, name, 20)
                self.wait()
                self.assertEqual(self.attempts(name, "tool", "tokens"), [(tool, None)])

    def test_locked_at_the_end(self):
        """What was read before is only a part: not counted, and the reason in words."""
        talk = self.talk()
        self.one.start("agy", talk)
        self.later(1)
        self.send(1, "a", "Budget: 100k\n" + self.CHECK)
        self.later(5)
        self.one.spend(1000)
        self.later(5)
        self.one.spend(70)
        self.finish(self.one, "a")
        talk.lock()
        talk.call(self.clock.now - 1, new=5)                    # nobody can see this one
        out = self.wait()
        self.assertEqual(self.attempts("a", "tokens"), [(None,)])
        self.assertIn("could not be read", out)
        self.assertIn("CHECK PASSED", out)

    def test_nobody_says_it_reports_nothing(self):
        texts = [Path(PROGRAM), *(Path(__file__).resolve().parents[1] / "config").glob("*.md")]
        for path in texts:
            text = " ".join(path.read_text().split())
            for old in ("Antigravity reports no tokens", "Antigravity does not report"):
                self.assertNotIn(old, text, path.name)


if __name__ == "__main__":
    unittest.main()
