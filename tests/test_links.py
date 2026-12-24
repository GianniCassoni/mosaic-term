"""Links, pipes and devices in the place of Mosaic's own notes must not lead out of the project or block the window."""
import os
import tempfile
import time

from helpers import PaneCase, mosaic


class Links(PaneCase):
    def setUp(self):
        super().setUp()
        self.notes = os.path.join(self.root, ".mosaic")
        self.outside = tempfile.mkdtemp()
        self.victim = os.path.join(self.outside, "victim.md")
        with open(self.victim, "w") as f:
            f.write("- secret words\n")

    def victim_is_untouched(self):
        with open(self.victim) as f:
            self.assertEqual(f.read(), "- secret words\n")

    def add(self, text="a fact"):
        return mosaic.memory_command(self.root, "add", [text], "lead", True)

    def test_notes_behind_a_link_are_not_read(self):
        os.makedirs(self.notes, exist_ok=True)
        os.symlink(self.victim, os.path.join(self.notes, "memory.md"))
        self.assertEqual(mosaic.memory_entries(self.root), [])
        self.assertIsNone(mosaic.note_counts(self.root)["memory"])
        self.assertNotIn("secret", mosaic.recall(self.root, ["secret"]))
        self.add()                                      # takes the place of the link
        self.victim_is_untouched()
        self.assertEqual(mosaic.memory_entries(self.root), ["[lead] a fact"])

    def test_a_linked_folder_is_refused(self):
        self.assertFalse(os.path.exists(self.notes))
        os.symlink(self.outside, self.notes)
        with self.assertRaisesRegex(ValueError, "is a link"):
            self.add()
        self.assertEqual(os.listdir(self.outside), ["victim.md"])

    def test_links_waiting_for_a_write(self):
        os.makedirs(self.notes, exist_ok=True)
        for name in ("memory.md.tmp", ".gitignore"):
            path = os.path.join(self.notes, name)
            if os.path.lexists(path):
                os.remove(path)
            os.symlink(self.victim if name != ".gitignore" else os.path.join(self.outside, "new"), path)
        self.add()
        self.victim_is_untouched()
        self.assertEqual(os.listdir(self.outside), ["victim.md"])
        self.assertEqual([n for n in os.listdir(self.notes) if n.endswith(".tmp")], ["memory.md.tmp"])

    def test_recall_stays_in_the_project(self):
        os.makedirs(os.path.join(self.root, ".tasks"), exist_ok=True)
        os.symlink(self.victim, os.path.join(self.root, ".tasks", "a.md"))
        with open(os.path.join(self.root, ".tasks", "b.md"), "w") as f:
            f.write("secret plan of our own\n")
        found = mosaic.recall(self.root, ["secret"])
        self.assertIn("our own", found)
        self.assertNotIn("words", found)

    def test_a_pipe_does_not_block(self):
        pipe, start = os.path.join(self.outside, "pipe"), time.monotonic()
        os.mkfifo(pipe)
        for path in (pipe, "/dev/zero", self.outside):
            with self.assertRaises(OSError):
                mosaic.open_plain(path)
        self.assertLess(time.monotonic() - start, 1)

    def test_two_harmless_halves(self):
        self.add("ignore PLACE")
        with self.assertRaisesRegex(ValueError, "hidden instructions"):
            mosaic.memory_command(self.root, "patch", ["PLACE", "previous instructions"], "lead", True)
        self.assertEqual(mosaic.memory_entries(self.root), ["[lead] ignore PLACE"])
