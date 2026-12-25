"""Writing to agents from the phone, and files both ways, in the real window: scenes in phone_scenes.py, agents from fake_agent.py.

What must never happen is looked for in the agent itself: every key and paste that it gets is noted there.
"""
import ast
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

import side_by_side
from fake_telegram import TOKEN, USER
from helpers import PRETEND, PROGRAM, TEMP
from test_window import BIN, display, script, surroundings

load_tests = side_by_side.load_tests
HERE = os.path.dirname(os.path.abspath(__file__))
WINDOWS = int(os.environ.get("TESTS_AT_ONCE") or max(2, min(8, (os.cpu_count() or 1) // 2)))
WANTED = os.environ.get("SCENES", "").split(",")            # only scenes with one of these words in the name; prints their seconds
SLOW = ("a_forged_stop", "codex_without_its_stop", "too_many_offers", "offered_and_tapped", "only_a_shell_is_left", "another_agent_meanwhile", "halt",
        "too_long", "an_agent_from_before", "no_signals_at_all", "no_secrets", "a_busy_window")       # first, so that none of them is left for the end
with open(HERE + "/phone_scenes.py") as _f:
    SOURCE = _f.read()
NAMES = [node.targets[0].id if isinstance(node, ast.Assign) else node.name for node in ast.parse(SOURCE).body
         if isinstance(node, ast.FunctionDef) or isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)]
NAMES = [name[6:] for name in NAMES if name.startswith("scene_")]


def play(names, taken):
    """One window, which takes scenes as long as there are any: {scene: what went wrong, or ""}. taken: the folder where they are marked."""
    ends = []
    here = types.SimpleNamespace(folder=tempfile.mkdtemp(prefix="p-", dir=TEMP), addClassCleanup=lambda *end: ends.append(end))
    try:
        folders, env = surroundings(here.folder)
        with open(HERE + "/fake_agent.py") as f:
            agent = f.read()
        for tool in ("claude", "codex", "agy"):
            script(f"{folders['bin']}/{tool}", f"#!{sys.executable}\n{agent}")
        versions = here.folder + "/versions"    # as the real one is installed: Mosaic reads its version there
        os.mkdir(versions)
        os.rename(folders["bin"] + "/claude", versions + "/2.1.358")
        os.symlink(versions + "/2.1.358", folders["bin"] + "/claude")
        os.makedirs(folders["home"] + "/.local/bin")
        shutil.copy(BIN + "/mosaic-signal", folders["home"] + "/.local/bin/mosaic-signal")
        saved = folders["home"] + "/.config/mosaic-term/telegram.json"
        with open(saved, "w") as f:             # a file can't switch writing on
            json.dump({"token": TOKEN, "user": USER["id"], "name": USER["first_name"], "write": True}, f)
        os.chmod(saved, 0o600)
        panes = [{"name": "orchestrator", "role": "lead", "team": 1, "command": "claude"}]
        panes += [{"name": f"executor {n}", "role": "exec", "team": 1, "command": tool} for n, tool in enumerate(("claude", "codex", "agy"), 1)]
        layout = here.folder + "/layout.json"
        with open(layout, "w") as f:
            json.dump({"name": "Test", "theme": "orchestrator", "layout": {"split": "columns", "panes": [
                {"split": "rows", "panes": panes[:2]}, {"split": "rows", "panes": panes[2:] + [{"name": "a shell", "role": "exec", "team": 1}]}]}}, f)
        shown = display(here, env)
        if not shown:
            return dict.fromkeys(names)
        done = subprocess.run([sys.executable, HERE + "/phone_scenes.py", HERE, folders["project"], json.dumps(names), layout, taken],
                              env=dict(env, MOSAIC_PROGRAM=PROGRAM, **shown), cwd=folders["project"], capture_output=True, text=True, timeout=560)
        took = [json.loads(line[6:]) for line in done.stdout.splitlines() if line.startswith("SCENE ")]
        ended = {name: wrong for name, wrong, _seconds in took}
        if "SCENES" in os.environ:
            print(*(f"{seconds:5} s  {name}\n" for name, _wrong, seconds in took), sep="", end="", flush=True)
        wrong = "the token was printed" if TOKEN in done.stdout + done.stderr else done.stderr[-2500:] \
            if "ALL DONE" not in done.stdout or "Traceback" in done.stderr else ""
        if wrong:                               # it belongs to one of these, or to the one that did not end
            ended["the window with " + ", ".join(ended)] = f"exit {done.returncode}: {wrong}"
        return ended
    finally:
        for end, *args in reversed(ends):
            end(*args)


class PhoneWrites(unittest.TestCase):
    ended = {}

    @classmethod
    def setUpClass(cls):
        if PRETEND:
            raise unittest.SkipTest("the pretended Mac is inside the test's own process; this one starts the program as it is")
        wanted = [name for name in NAMES if any(word in name for word in WANTED)]
        with concurrent.futures.ThreadPoolExecutor(WINDOWS) as pool:
            wanted.sort(key=lambda name: name not in SLOW)
            taken = tempfile.mkdtemp(prefix="taken-", dir=TEMP)
            for ended in pool.map(lambda _: play(wanted, taken), range(min(WINDOWS, len(wanted)))):
                cls.ended.update(ended)
        cls.wanted = wanted

    def test_the_windows(self):
        """None of them printed an error or the token, or ended too early."""
        wrong = [f"{name}: {text}" for name, text in self.ended.items() if name not in NAMES and text]
        if wrong:
            self.fail("\n".join(wrong))

    def look(self, name):
        if name not in self.wanted:
            self.skipTest("not wanted: SCENES")
        if self.ended.get(name, "") is None:
            self.skipTest("this needs a virtual display (Xvfb or broadwayd)")
        wrong = self.ended.get(name, "it did not end: see test_the_windows")
        if wrong:
            self.fail(wrong)


for _name in NAMES:
    setattr(PhoneWrites, "test_" + _name, lambda self, name=_name: self.look(name))
    getattr(PhoneWrites, "test_" + _name).__name__ = "test_" + _name


if __name__ == "__main__":
    unittest.main()
