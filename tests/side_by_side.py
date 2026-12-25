"""Makes `python3 -m unittest discover -s tests` faster: each test file runs in a process of its own, several at a time.

Every test file has the line `load_tests = side_by_side.load_tests`. The tests, their names and what is reported stay the same: this process only
waits for the results. A single file, a single test (python3 -m unittest test_x.Class.test), or TESTS_AT_ONCE=1 runs as usual, in one process.
TESTS_AT_ONCE=n: so many processes; without it a third of the processors, at most 6.
"""
import atexit
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AT_ONCE = int(os.environ.get("TESTS_AT_ONCE") or min(6, (os.cpu_count() or 1) // 3))
FIRST = ("test_phone_writes", "test_telegram", "test_bars", "test_window", "test_mac", "test_stuck", "test_antigravity")       # the longest, so that none of them is left for the end
LIMIT = 600                                     # seconds for one file
FILES, RUNNING, PROCESSES = {}, {}, []


def each_test(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from each_test(test)
        else:
            yield test


class File(unittest.TestSuite):
    """The tests of one file."""

    def run(self, result, debug=False):
        tests = list(each_test(self))
        if debug or AT_ONCE < 2 or len(FILES) < 2 or not tests:
            return super().run(result, debug)
        if not RUNNING:
            pool = concurrent.futures.ThreadPoolExecutor(AT_ONCE)
            for name in sorted(FILES, key=lambda n: FIRST.index(n) if n in FIRST else len(FIRST)):
                RUNNING[name] = pool.submit(in_a_process, FILES[name])
            pool.shutdown(wait=False)
        found, ended, printed = RUNNING[type(tests[0]).__module__].result()
        for test in tests:
            if result.shouldStop:
                break
            result.startTest(test)
            for kind, text in found.pop(test.id(), None) or [("error", f"this test gave no result ({ended})\n{printed[-4000:]}")]:
                tell(result, test, kind, text)
            result.stopTest(test)
        sys.stderr.write(printed)               # as if it had run here
        for name, outcomes in found.items():    # what belongs to no test: setUpModule, tearDownClass ...
            for kind, text in outcomes:
                if kind != "skip" and not result.shouldStop:
                    tell(result, unittest.suite._ErrorHolder(name), kind, text)
        return result


class Elsewhere(Exception):
    """What went wrong in the other process, with its traceback."""


def tell(result, test, kind, text):
    if kind == "ok":
        result.addSuccess(test)
    elif kind == "skip":
        result.addSkip(test, text)
    else:
        error = (Elsewhere, Elsewhere("\n" + text), None)
        (result.addFailure if kind == "failure" else result.addError)(test, error)


def load_tests(_loader, tests, _pattern):
    suite = File(tests)
    for test in each_test(tests):
        FILES[type(test).__module__] = suite
        break
    return suite


def in_a_process(suite):
    """({test id: [(kind, text)]}, how it ended, what it printed)"""
    ids = [test.id() for test in each_test(suite)]
    fd, path = tempfile.mkstemp(prefix="mosaic-results-")
    with os.fdopen(fd, "r+") as results, tempfile.TemporaryFile("w+") as printed:
        os.remove(path)
        process = subprocess.Popen([sys.executable, *(f"-W{w}" for w in sys.warnoptions), os.path.abspath(__file__), str(results.fileno())],
                                   stdin=subprocess.PIPE, stdout=printed, stderr=printed, text=True, pass_fds=[results.fileno()])
        PROCESSES.append(process)
        try:
            process.communicate("\n".join(ids), timeout=LIMIT)
            ended = f"the process ended with {process.returncode}"
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            ended = f"the file took more than {LIMIT} s"
        results.seek(0)
        printed.seek(0)
        found = {}
        for line in results:
            name, kind, text = json.loads(line)
            found.setdefault(name, []).append((kind, text))
        printed = printed.read()
    for name in [n for n in found if n.startswith("setUp")]:        # it speaks for all tests that did not run because of it
        inside = name.split("(", 1)[-1].rstrip(")") + "."
        missing = [i for i in ids if i not in found and i.startswith(inside)]
        for i in missing:
            found[i] = found[name]
        if missing:
            del found[name]
    return found, ended, printed


@atexit.register
def end():
    for process in PROCESSES:                   # only after Ctrl-C is one of them still running
        if process.poll() is None:
            process.terminate()


# ---------------------------------------------------------------- in the other process
class Report(unittest.TestResult):
    """Writes down every outcome at once, so that a crash loses only what came after it."""

    def __init__(self, out):
        super().__init__()
        self.out = out

    def write(self, test, kind, text=""):
        self.out.write(json.dumps([test.id(), kind, text]) + "\n")
        self.out.flush()

    def addSuccess(self, test):
        self.write(test, "ok")

    def addSkip(self, test, reason):
        self.write(test, "skip", str(reason))

    def addFailure(self, test, err):
        self.write(test, "failure", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        self.write(test, "error", self._exc_info_to_string(err, test))

    def addSubTest(self, test, subtest, err):
        if err:
            self.write(test, "failure" if issubclass(err[0], test.failureException) else "error",
                       f"{subtest._subDescription()}\n{self._exc_info_to_string(err, test)}")


def main():
    sys.dont_write_bytecode = True
    ids = sys.stdin.read().split("\n")
    with os.fdopen(int(sys.argv[1]), "w") as out:
        os.set_inheritable(out.fileno(), False)
        unittest.defaultTestLoader.loadTestsFromNames(ids).run(Report(out))


if __name__ == "__main__":
    main()
