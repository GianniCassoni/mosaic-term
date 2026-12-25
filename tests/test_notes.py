"""The task board without a window: the NOTES row, tasks of a folder without git, and reminders that are out of date."""
import os

from helpers import Board, PaneCase, QuestionCase, git, mosaic
import side_by_side

load_tests = side_by_side.load_tests


class NotesCase(PaneCase):
    def setUp(self):
        super().setUp()
        self.board = Board(self.ask)

    def notes(self, name, n, size=20):
        self.write(f".mosaic/{name}.md", f"# {name}\n" + "".join(f"- {i:04} {'x' * size}\n" for i in range(n)))
        self.clock.now += 1

    def handoffs(self, *names):
        for name in names:
            self.write(f".tasks/handoff-{name}.md", "# Goal\n")
            self.clock.now += 1

    def counts(self):
        """{"MEMORY": 3, ...} as the three buttons show it."""
        self.board.look()
        return {name: int(self.board.button(name).words().split()[-1]) for name in ("MEMORY", "FAILURES", "HANDOFFS")}


class Notes(NotesCase):
    def test_counts(self):
        self.notes("memory", 16)
        self.notes("failures", 3)
        self.handoffs("ex-1-20260102-030405", "ex-2-20260102-030406")
        self.assertEqual(self.counts(), {"MEMORY": 16, "FAILURES": 3, "HANDOFFS": 2})
        shown = self.board.words()
        self.assertLess(shown.index("NOTES"), shown.index("TASKS"))

    def test_they_follow_the_files(self):
        self.assertEqual(self.counts(), {"MEMORY": 0, "FAILURES": 0, "HANDOFFS": 0})
        self.notes("memory", 2)
        self.assertEqual(self.counts()["MEMORY"], 2)
        self.ask({"cmd": "failures", "args": ["add", "a coarse grid | the peak was missed"], "cwd": self.root})
        self.assertEqual(self.counts()["FAILURES"], 1)
        self.handoffs("a")
        self.assertEqual(self.counts()["HANDOFFS"], 1)
        os.remove(".tasks/handoff-a.md")
        os.remove(".mosaic/memory.md")
        self.assertEqual(self.counts(), {"MEMORY": 0, "FAILURES": 1, "HANDOFFS": 0})

    def test_drawn_only_when_something_changes(self):
        self.notes("memory", 2)
        self.board.look()
        drawn = self.board.drawn
        for _ in range(5):
            self.clock.now += 1
            self.board.look()
        self.assertEqual(self.board.drawn, drawn)
        self.notes("memory", 3)
        self.board.look()
        self.assertEqual(self.board.drawn, drawn + 1)

    def test_a_click_opens_the_viewer(self):
        self.notes("memory", 2)
        self.notes("failures", 1)
        self.handoffs("only")
        self.board.look()
        for name, path in (("MEMORY", ".mosaic/memory.md"), ("FAILURES", ".mosaic/failures.md"), ("HANDOFFS", ".tasks/handoff-only.md")):
            self.board.button(name).click()
            self.assertEqual(self.ask.viewed.pop(), os.path.join(self.root, path))
        self.assertEqual(self.ask.viewed, [])

    def test_several_handoffs(self):
        """A small list, the newest first, at most 15."""
        self.handoffs(*(f"ex-1-20260102-0304{i:02}" for i in range(20)))
        self.board.look()
        self.board.button("HANDOFFS").click()
        self.assertEqual(self.ask.viewed, [])
        shown = [w.words() for w in self.ask.popover.every() if w.clicked]
        self.assertEqual(len(shown), 15)
        self.assertIn("030419", shown[0])
        self.assertIn("030405", shown[-1])
        self.ask.popover.button("030418").click()
        self.assertEqual(self.ask.viewed, [os.path.join(self.root, ".tasks", "handoff-ex-1-20260102-030418.md")])

    def test_missing_files(self):
        """A click says how to add an entry, and creates nothing."""
        self.board.look()
        for name, hint in (("MEMORY", "mosaic memory add"), ("FAILURES", "mosaic failures add"), ("HANDOFFS", "mosaic handoff")):
            self.ask.said.clear()
            self.ask.popover = None
            self.board.button(name).click()
            said = " ".join(self.ask.said) + (self.ask.popover.words() if self.ask.popover else "") + self.board.look()
            self.assertIn(hint, said)
        self.assertEqual(self.ask.viewed, [])
        self.assertFalse(os.path.exists(".mosaic") or os.path.exists(".tasks"))

    def test_how_full_it_is(self):
        """In the tooltip, and above 90 % the number has another color."""
        colors = []
        for n in (10, 185):                                     # 21 characters more in each: 0.3k and 3.9k of 4k
            self.notes("memory", n, size=13)
            self.board.look()
            button = self.board.button("MEMORY")
            tips = " ".join(w.tooltip for w in button.every() if w.tooltip)
            self.assertRegex(tips, r"[\d.]+k? of 4k characters")
            colors.append([getattr(w, "markup", "").split(str(n))[0] for w in button.every() if w.text] + sorted(button.classes))
        self.assertNotEqual(colors[0], colors[1])
        self.notes("memory", 100, size=13)
        self.board.look()
        button = self.board.button("MEMORY")
        self.assertEqual([getattr(w, "markup", "").split("100")[0] for w in button.every() if w.text] + sorted(button.classes), colors[0])

    def test_links_in_the_folder(self):
        os.makedirs(".tasks")
        os.symlink("/no/such/file", ".tasks/handoff-gone.md")
        self.handoffs("a")
        self.assertIn(self.counts()["HANDOFFS"], (1, 2))


class NotesWithoutGit(Notes):
    GIT = False


class FromACopy(QuestionCase):
    def test_the_projects_files(self):
        repo = self.project(self.repository("repo"))
        self.write(".mosaic/memory.md", "# Team memory\n- one\n- two\n")
        copy = os.path.join(repo, ".mosaic", "copies", "ex-1")
        git(repo, "worktree", "add", "-q", "--detach", copy)
        self.write(os.path.join(copy, ".mosaic", "memory.md"), "# Team memory\n- another\n")
        self.ask.folder = copy                                  # the first pane is in the copy
        board = Board(self.ask)
        board.look()
        self.assertIn("2", board.button("MEMORY").words())
        board.button("MEMORY").click()
        self.assertEqual(self.ask.viewed, [os.path.join(repo, ".mosaic", "memory.md")])


class TasksOnTheBoard(NotesCase):
    def tasks(self):
        self.one.start("claude")
        self.two.start("claude")
        self.send(1, "a")
        self.finish(self.one, "a", 1000)
        self.wait()
        self.send(2, "b")
        self.later(5)

    def test_tasks_and_their_number(self):
        self.tasks()
        shown = self.board.look()
        for part in ("a.md", "check passed", "b.md", "working"):
            self.assertIn(part, shown)
        self.assertEqual(self.ask.board_label, (1, 2))

    def test_from_a_folder_of_tasks(self):
        """Without git, and the window was opened deep inside: the project is the folder that holds .tasks."""
        self.tasks()
        self.notes("memory", 4)
        self.ask.folder = os.path.join(self.root, ".tasks")
        shown = self.board.look()
        self.assertIn("a.md", shown)
        self.assertEqual(self.ask.board_label, (1, 2))
        self.assertEqual(self.counts()["MEMORY"], 4)


class TasksWithoutGit(TasksOnTheBoard):
    GIT = False


class OldReminders(PaneCase):
    """`You stopped, but ... does not exist` waits in a pane's queue, and meanwhile the task is handed out again."""

    def setUp(self):
        super().setUp()
        for pane in (self.one, self.two):
            pane.start("claude")
        self.send(1, "a")
        self.one.set_turn("done")
        self.later(60)
        self.one.free = lambda: False                           # it is busy with something else, so the reminder has to wait
        self.wait(timeout=3)
        self.assertEqual(self.reminders(), [1, 0])

    def reminders(self):
        return [sum("You stopped" in text for text in [m["text"] for m in pane.queue] + pane.typed) for pane in (self.one, self.two)]

    def test_sent_again(self):
        self.send(1, "a")
        self.assertEqual(self.reminders(), [0, 0])
        self.assertEqual(len(self.one.queue), 1)

    def test_sent_to_another_pane(self):
        self.one.queue.append({"text": "something else"})
        self.send(2, "a")
        self.assertEqual(self.reminders(), [0, 0])
        self.assertEqual([m["text"] for m in self.one.queue], ["something else"])

    def test_only_of_this_task(self):
        self.send(1, "b")
        self.assertEqual(self.reminders(), [1, 0])


class MovedBeforeItStarted(PaneCase):
    def test_the_old_pane_forgets_it(self):
        """A task that waits for another one was meant for pane 2, and now for pane 1."""
        for pane in (self.one, self.two):
            pane.start("claude")
        self.send(1, "a")
        for pane in (2, 1):
            self.send(pane, "b", "After: a.md\n" + self.CHECK)
        key = mosaic.Task(".tasks/b.md").key
        self.assertEqual([key in pane.promised for pane in (self.one, self.two)], [True, False])
        self.finish(self.one, "a")
        self.wait(timeout=5)
        self.assertEqual([sum(".tasks/b.md" in text for text in pane.typed) for pane in (self.one, self.two)], [1, 0])

    def test_an_agent_that_was_started_again_gets_the_retry(self):
        """What must stay: the pane still knows its task when a new program runs in it."""
        self.one.start("claude")
        self.send(1, "a")
        self.finish(self.one, "a", good=False)
        self.one.exit()
        self.one.start("codex")
        self.wait(timeout=60)
        self.assertEqual(sum("The check failed" in text for text in self.one.typed), 1)
