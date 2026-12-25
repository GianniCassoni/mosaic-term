"""Which checks run without asking: only exactly what the user allowed, in exactly that project."""
import json
import os
import types
import unittest
from unittest import mock

from helpers import HOME, ProjectCase, mosaic
import side_by_side

load_tests = side_by_side.load_tests

COMMAND = "pytest -q tests/test_auth.py"
FILE = os.path.join(HOME, ".config", "mosaic-term", "allowed-checks.json")


class AlwaysAllow(ProjectCase):
    def setUp(self):
        super().setUp()
        self.windows = []                       # questions the user would see
        test = self

        class Dialog:
            def __init__(self, *_args, **_kwargs):
                test.windows.append(self)

            def connect(self, _signal, answer):
                self.answer = answer

            def __getattr__(self, _name):
                return lambda *_args: None

        gtk = types.SimpleNamespace(MessageDialog=Dialog, MessageType=mosaic.Gtk.MessageType, ResponseType=mosaic.Gtk.ResponseType)
        patch = mock.patch.object(mosaic, "Gtk", gtk)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(lambda: os.path.exists(FILE) and os.remove(FILE))
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        self.window = self.new_window()

    @staticmethod
    def new_window(strict=True):
        return types.SimpleNamespace(
            strict_checks=strict, once_allowed=set(), refused=set(), asking=set(), check_windows=[],
            _load_allowed_checks=mosaic.Mosaic._load_allowed_checks, _save_allowed_checks=mosaic.Mosaic._save_allowed_checks,
            set_urgency_hint=lambda _on: None, refresh_allow_ui=lambda: None, attention=lambda _text: None)

    def allowed(self, command=COMMAND, folder=None, window=None):
        return mosaic.Mosaic.check_allowed(window or self.window, command, folder or self.root)

    def save(self, content):
        with open(FILE, "w") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def test_saved(self):
        self.save({self.root: [COMMAND]})
        inside = os.path.join(self.root, "src")
        os.mkdir(inside)
        self.assertEqual(self.allowed(folder=inside), "yes")
        self.assertEqual(self.windows, [])

    def test_another_project_asks(self):
        self.save({self.root: [COMMAND]})
        other = os.path.join(self.root, "other")
        os.makedirs(os.path.join(other, ".git"))
        self.assertEqual(self.allowed(folder=other), "ask")
        self.assertEqual(len(self.windows), 1)

    def test_a_similar_command_asks(self):
        self.save({self.root: [COMMAND]})
        for command in (COMMAND + " --maxfail=1", "pytest -q", COMMAND + " && true", " " + COMMAND, COMMAND.upper()):
            self.assertEqual(self.allowed(command, window=self.new_window()), "ask", command)

    def test_refused_wins(self):
        self.save({self.root: [COMMAND]})
        for strict in (True, False):
            window = self.new_window(strict)
            window.refused.add((self.root, COMMAND))
            self.assertEqual(self.allowed(window=window), "no")

    def test_auto_allow_never_asks(self):
        self.assertEqual(self.allowed("echo unsaved", window=self.new_window(strict=False)), "yes")
        self.assertEqual(self.windows, [])

    def test_a_broken_file_asks(self):
        for content in ("{no json", [COMMAND], {self.root: COMMAND}, {self.root: {COMMAND: 1}}):
            self.save(content)
            self.assertEqual(self.allowed(window=self.new_window()), "ask", content)
        self.save({self.root: COMMAND})         # text instead of a list: a part of it must not count
        self.assertEqual(self.allowed("pytest", window=self.new_window()), "ask")
        os.remove(FILE)
        self.assertEqual(self.allowed(window=self.new_window()), "ask")

    def answer(self, response):
        self.assertEqual(self.allowed(), "ask")
        self.assertEqual(self.allowed(), "ask")         # asked again while the window is open: no second one
        self.assertEqual(len(self.windows), 1)
        self.windows[0].answer(self.windows[0], response)

    def test_allow_once(self):
        self.answer(mosaic.Gtk.ResponseType.OK)
        self.assertEqual([self.allowed(), self.allowed()], ["yes", "ask"])

    def test_always_allow_is_kept(self):
        self.answer(mosaic.Gtk.ResponseType.ACCEPT)
        self.assertEqual(self.allowed(window=self.new_window()), "yes")

    def test_refuse(self):
        self.answer(mosaic.Gtk.ResponseType.REJECT)
        self.assertEqual([self.allowed(), self.allowed()], ["no", "no"])


if __name__ == "__main__":
    unittest.main()
