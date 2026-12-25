"""Links, pipes and devices in the place of Mosaic's own notes must not lead out of the project or block the window."""
import os
import shutil
import tempfile
import time
from unittest import mock

from helpers import PaneCase, git, mosaic
import side_by_side

load_tests = side_by_side.load_tests


class Links(PaneCase):
    def setUp(self):
        super().setUp()
        self.notes = os.path.join(self.root, ".mosaic")
        self.outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.outside)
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

    def drafts(self, root=None):
        return [os.path.basename(f) for f in mosaic.note_counts(root or self.root)["handoffs"]]

    def test_handoffs_behind_a_linked_folder(self):
        with open(os.path.join(self.outside, "handoff-ex-1-20260102-030405.md"), "w") as f:
            f.write("secret words\n")
        os.symlink(self.outside, os.path.join(self.root, ".tasks"))
        self.assertEqual(self.drafts(), [])

    def test_only_ordinary_drafts_are_listed(self):
        real = self.write(".tasks/handoff-real.md", "a draft\n")
        for name, target in (("outside", self.victim), ("inside", real), ("nowhere", "/no/such/file")):
            os.symlink(target, os.path.join(self.root, ".tasks", f"handoff-{name}.md"))
        os.mkfifo(os.path.join(self.root, ".tasks", "handoff-x.md"))
        os.mkdir(os.path.join(self.root, ".tasks", "handoff-folder.md"))
        start = time.monotonic()
        self.assertEqual(self.drafts(), ["handoff-real.md"])
        self.assertLess(time.monotonic() - start, 1)            # the pipe was not opened

    def test_a_project_behind_a_link_has_its_drafts(self):
        self.write(".tasks/handoff-a.md", "a draft\n")
        self.write(".tasks/b.md", "secret plan of our own\n")
        link = os.path.join(self.outside, "project")
        os.symlink(self.root, link)
        self.assertEqual(self.drafts(link), ["handoff-a.md"])
        self.assertIn("our own", mosaic.recall(link, ["secret"]))

    def viewer(self, path):
        """What the built-in viewer shows for this file."""
        with mock.patch.object(mosaic, "Gtk") as gtk:
            mosaic.Mosaic.view_file(self.ask, path)
        (text,), _options = gtk.TextView.return_value.get_buffer.return_value.set_text.call_args
        return text

    def test_the_viewer_stays_in_the_project(self):
        for name in (".tasks/a.done.md", ".tasks/deep/er/b.done.md", ".mosaic/memory.md"):
            path = self.write(name, "our own words\n")
            self.assertEqual(self.viewer(path), "our own words\n")
        for folder in (".tasks", ".mosaic"):                    # the board was drawn before that
            os.rename(folder, folder + ".old")
            os.symlink(self.outside, folder)
            with self.subTest(folder):
                text = self.viewer(os.path.join(self.root, folder, "victim.md"))
                self.assertNotIn("secret", text)
                self.assertIn("Could not read", text)
        self.assertNotIn("secret", self.viewer(self.victim))

    def test_the_viewer_in_a_project_behind_a_link(self):
        self.write(".tasks/deep/a.done.md", "our own words\n")
        link = os.path.join(self.outside, "project")
        os.symlink(self.root, link)
        for folder in (link, self.root):
            self.ask.folder = folder
            for root in (link, self.root):
                self.assertEqual(self.viewer(os.path.join(root, ".tasks/deep/a.done.md")), "our own words\n")

    def worktree(self, repo, name):
        """A real worktree outside the main folder, with a report in it."""
        tree = os.path.join(self.outside, name)
        git(repo, "init", "-q")
        git(repo, "commit", "-q", "--allow-empty", "-m", "start")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        self.write(os.path.join(tree, ".tasks/deep/a.done.md"), "our own words\n")
        return tree

    def test_the_viewer_opens_a_report_in_a_worktree(self):
        tree = self.worktree(self.root, "tree")
        self.write(".tasks/b.done.md", "of the main folder\n")
        link = os.path.join(self.outside, "link-to-tree")
        os.symlink(tree, link)
        for folder in (self.root, tree):                        # where the window works
            self.ask.folder = folder
            for path in (tree, link):
                self.assertEqual(self.viewer(os.path.join(path, ".tasks/deep/a.done.md")), "our own words\n")
            self.assertEqual(self.viewer(os.path.join(self.root, ".tasks/b.done.md")), "of the main folder\n")
        self.ask.folder = self.root
        os.rename(tree + "/.tasks", tree + "/.tasks.old")       # links out of the worktree are links out of the project
        os.symlink(self.outside, tree + "/.tasks")
        os.symlink(self.victim, tree + "/a.md")
        for name in (".tasks/victim.md", "a.md"):
            self.assertIn("Could not read", self.viewer(os.path.join(tree, name)))

    def test_the_viewer_refuses_a_faked_worktree(self):
        tree = self.worktree(self.root, "tree")
        with open(tree + "/.git") as f:
            real = f.read()
        for name, text in (("copied", real), ("unknown", f"gitdir: {self.root}/.git/worktrees/other\n"), ("main", f"gitdir: {self.root}/.git\n"),
                           ("empty", ""), ("linked", None)):
            fake = os.path.join(self.outside, name)
            path = self.write(os.path.join(fake, ".tasks/a.done.md"), "secret words\n")
            if text is None:
                os.symlink(tree + "/.git", fake + "/.git")
            else:
                self.write(fake + "/.git", text)
            with self.subTest(name):
                shown = self.viewer(path)
                self.assertNotIn("secret", shown)
                self.assertIn("Could not read", shown)
        other = os.path.join(self.outside, "other")
        os.mkdir(other)
        with self.subTest("a real worktree of another project"):
            self.assertIn("Could not read", self.viewer(os.path.join(self.worktree(other, "tree of the other"), ".tasks/deep/a.done.md")))
