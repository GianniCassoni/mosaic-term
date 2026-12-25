"""The two bars at the bottom of the window come to rest at every width, and use the room that they have."""
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest

from helpers import PRETEND, PROGRAM, TEMP
from test_window import display, surroundings

import side_by_side

load_tests = side_by_side.load_tests

LAYOUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "layouts", "super.yaml")
CODE = r'''
import json, sys, time
sys.path.insert(0, sys.argv[2])
from in_window import Gtk, every, finish, mosaic, play, window
MORE_TEAMS, FONT = json.loads(sys.argv[5])
arranged, allocated = [], []            # which bar set out its parts anew; which one got a place anew
real_fit, real_apply, busy = mosaic.FitBar.fit, mosaic.FitBar.apply, []
def apply(bar, widget):
    busy.append(bar)
    real_apply(bar, widget)
def fit(bar, *args, **options):         # one round, however many forms it tries
    del busy[:]
    done = real_fit(bar, *args, **options)
    if busy:
        arranged.append(bar)
    return done
mosaic.FitBar.apply, mosaic.FitBar.fit = apply, fit

def steps():
    if FONT != 1:
        settings = Gtk.Settings.get_default()
        settings.props.gtk_xft_dpi = int((settings.props.gtk_xft_dpi if settings.props.gtk_xft_dpi > 0 else 96 * 1024) * FONT)
    app = window()
    yield lambda: app.crewbar.get_mapped()
    for _ in range(MORE_TEAMS):
        app.add_team()
        yield 0.5
    bars = every(app, mosaic.FitBar)
    names = {b: "crew" if b is app.crewbar else "usage" for b in bars}
    assert len(bars) == 2, bars
    for bar in bars:
        bar.row.connect("size-allocate", lambda _w, _a, bar=bar: allocated.append(bar))
    yield 0.5
    # fine steps where it once swung for ever, elsewhere wider ones; there and back, because the way in could matter
    widths = sorted({*range(700, 1501, 20), *(() if MORE_TEAMS or FONT != 1 else range(948, 1033, 4))})
    result = {"swings": [], "rounds": [], "short": [], "seen": 0, "steps": []}
    rows = {}
    app.resize(700, 700)
    yield 0.4
    least = app.get_size()[0]                   # with a larger font the window can't be as narrow
    widths = [w for w in widths if w >= least]
    result["least"] = least
    for width in widths + widths[::-7]:
        del arranged[:], allocated[:]
        app.resize(width, 700)
        yield lambda: app.get_size()[0] == width
        yield 0.06
        rounds = {b: arranged.count(b) for b in bars}
        del allocated[:]
        yield 0.05
        if allocated:                               # only slow, or for ever?
            yield 0.4
            del allocated[:]
            yield 0.2
        result["seen"] += 1
        swings = False
        for bar in bars:
            rows.setdefault(bar, set()).add(bar.step)
            if allocated.count(bar) > 2:
                result["swings"].append([names[bar], width])
                swings = True
            elif rounds[bar] > 2:
                result["rounds"].append([names[bar], width, rounds[bar]])
        if swings:
            continue
        # longer words, then the old ones again, at the same width: as long as before
        bar, before = app.crewbar, app.crewbar.step
        if width % 5 == 0 or 960 <= width <= 1020:
            app.set_board_label(1234567, 12345678)
            yield 0.05
            longer = bar.step
            app.set_board_label(0, 0)
            yield 0.05
            if bar.step > before:                   # only slow, or for good?
                yield 0.4
            if bar.step > before:
                result["short"].append([width, before, longer, bar.step])
    result["steps"] = [sorted(rows[b]) for b in bars]
    print("RESULT", json.dumps(result), flush=True)
    finish(app)
play(steps(), sys.argv[6], lambda: f"{window().get_size()} wide, {MORE_TEAMS, FONT}")
'''


class Bars(unittest.TestCase):
    CASES = {"as it is": (0, 1), "larger font": (0, 1.25), "more teams": (2, 1), "both": (2, 1.25)}
    results = {}

    @classmethod
    def setUpClass(cls):
        if PRETEND:
            raise unittest.SkipTest("the pretended Mac is inside the test's own process; this one starts the program as it is")
        with concurrent.futures.ThreadPoolExecutor(len(cls.CASES)) as pool:
            cls.results = dict(zip(cls.CASES, pool.map(cls.look, cls.CASES.values())))

    @staticmethod
    def look(case):
        ends = []
        here = types.SimpleNamespace(folder=tempfile.mkdtemp(prefix="b-", dir=TEMP), addClassCleanup=lambda *end: ends.append(end))
        try:
            names, env = surroundings(here.folder)
            shown = display(here, env)
            if not shown:
                raise unittest.SkipTest("this needs a virtual display: a Mac has none, elsewhere Xvfb or broadwayd must be installed")
            done = subprocess.run([sys.executable, "-c", CODE, PROGRAM, os.path.dirname(os.path.abspath(__file__)), names["project"], "steps",
                                   json.dumps(case), LAYOUT], env=dict(env, **shown), cwd=names["project"], capture_output=True, text=True, timeout=100)
            found = re.search(r"RESULT (.*)", done.stdout)
            assert found and done.returncode == 0, done.stderr[-3000:]
            return json.loads(found.group(1))
        finally:
            for end, *args in reversed(ends):
                end(*args)

    def test_they_come_to_rest(self):
        """Once a bar changed for ever between two of its forms, at some widths: everything below swung sideways."""
        for name, result in self.results.items():
            with self.subTest(name):
                self.assertEqual(result["swings"], [])
                self.assertEqual(result["rounds"], [], "more than two rounds until it rests")
                self.assertGreater(result["seen"], 20)
                self.assertGreater(max(map(len, result["steps"])), 1, "the widths don't reach several forms of a bar")

    def test_long_again(self):
        """Longer words for a moment, at the same width: afterwards the bar is as long as before."""
        for name, result in self.results.items():
            with self.subTest(name):
                self.assertEqual(result["short"], [])


if __name__ == "__main__":
    unittest.main()
