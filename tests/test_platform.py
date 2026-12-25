"""Older and newer systems: what the program does when a library has less, or more, than the one it was written with."""
import json
import os
import shutil
import types
import unittest
from unittest import mock

from helpers import TEMP, mosaic
import side_by_side

load_tests = side_by_side.load_tests


class LastLines(unittest.TestCase):
    """`mosaic read`: newer terminals (VTE 0.72) have another function, and there the old one gives Python nothing."""
    LINES = ["one  ", "two", "", "four   "]

    def read(self, terminal, n):
        return mosaic.Pane.read_lines(types.SimpleNamespace(term=terminal), n)

    def text(self, first, last):
        return "\n".join(self.LINES[first:last + 1]) + "\n"

    def terminal(self, **functions):
        return types.SimpleNamespace(get_cursor_position=lambda: (0, len(self.LINES) - 1), get_column_count=lambda: 80, **functions)

    def test_newer(self):
        def new(_format, first, _column, last, _last_column):
            return self.text(first, last), 99

        def old(*_args):
            self.fail("the old function was asked")
        for functions in ({"get_text_range_format": new}, {"get_text_range_format": new, "get_text_range": old}):
            self.assertEqual(self.read(self.terminal(**functions), 40), "one\ntwo\n\nfour")
            self.assertEqual(self.read(self.terminal(**functions), 3), "two\n\nfour")

    def test_older(self):
        def old(first, _column, last, _last_column, _attributes):
            return self.text(first, last), []
        self.assertEqual(self.read(self.terminal(get_text_range=old), 40), "one\ntwo\n\nfour")
        self.assertEqual(self.read(self.terminal(get_text_range=lambda *args: old(*args)[0]), 3), "two\n\nfour")

    def test_nothing_there(self):
        self.assertEqual(self.read(self.terminal(get_text_range_format=lambda *_args: (None, 0)), 40), "")


class FirstStart(unittest.TestCase):
    def test_hooks_without_a_config_folder(self):
        """Started without the installer: nobody has made ~/.config/mosaic-term yet."""
        path = os.path.join(TEMP, "new", "config", "mosaic-term", "claude-hooks.json")
        self.addCleanup(shutil.rmtree, os.path.join(TEMP, "new"), ignore_errors=True)
        with mock.patch.object(mosaic, "HOOKS_FILE", path):
            for _ in range(2):
                mosaic.write_hooks()
        with open(path) as f:
            self.assertIn("Stop", json.load(f)["hooks"])
        self.assertEqual(os.listdir(os.path.dirname(path)), ["claude-hooks.json"])


class Icons(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(mosaic, "_icon_cache", {})
        patch.start()
        self.addCleanup(patch.stop)

    def test_without_svg_support(self):
        """An empty picture of the right size, no crash."""
        def no_svg(_kind):
            raise mosaic.GLib.Error("Couldn't recognize the image file format")
        pixbuf = types.SimpleNamespace(PixbufLoader=types.SimpleNamespace(new_with_type=no_svg), Pixbuf=mosaic.GdkPixbuf.Pixbuf,
                                       Colorspace=mosaic.GdkPixbuf.Colorspace)
        with mock.patch.object(mosaic, "GdkPixbuf", pixbuf):
            for size in (16, 24):
                icon = mosaic.icon_pixbuf("claude", size)
                self.assertEqual((icon.get_width(), icon.get_height()), (size, size))
                self.assertEqual(set(icon.get_pixels()), {0})
                self.assertIs(mosaic.icon_pixbuf("claude", size), icon)


if __name__ == "__main__":
    unittest.main()
