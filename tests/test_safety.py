"""An approved check runs only where it was approved, a text reaches only the agent it is for, and the allow list is read strictly."""
import json
import os
import shutil
from unittest import mock

from helpers import QuestionCase, git, mosaic
import side_by_side

load_tests = side_by_side.load_tests

TOUCH = QuestionCase.TOUCH


class Escape(QuestionCase):
    """An approval for the trusted project must not run anything in `evil`."""

    def places(self):
        """name -> (trusted project, folder that the check is said to run in). All of them really are `evil`."""
        plain, repo = self.folder("plain"), self.repository("repo")
        evil = self.folder("evil")
        self.folder("plain", ".tasks")
        for link in (os.path.join(plain, ".tasks", "sym"), os.path.join(repo, "sym")):
            os.symlink(evil, link)
        return {"tasks_dots": (plain, f"{plain}/.tasks/../../evil"), "tasks_link": (plain, f"{plain}/.tasks/sym"),
                "git_dots": (repo, f"{repo}/../evil"), "git_link": (repo, f"{repo}/sym")}

    def escape(self, place, how):
        trusted, cwd = self.places()[place]
        evil = os.path.join(self.base, "evil")
        self.assertEqual(os.path.realpath(cwd), evil)
        self.project(trusted)
        self.allow(how, trusted)
        self.hand_out(cwd)
        self.wait(timeout=8)
        self.settle()
        self.assertFalse(os.path.exists(os.path.join(evil, "PWNED")), "the check ran in evil with the approval of " + os.path.basename(trusted))
        self.assertEqual(len(self.questions), 1, "nobody was asked")
        self.assertIn(evil, self.questions[0].text, "the question must name the real folder")

    def test_tasks_dots_saved(self):
        self.escape("tasks_dots", "saved")

    def test_tasks_dots_once(self):
        self.escape("tasks_dots", "once")

    def test_tasks_link_saved(self):
        self.escape("tasks_link", "saved")

    def test_tasks_link_once(self):
        self.escape("tasks_link", "once")

    def test_git_dots_saved(self):
        self.escape("git_dots", "saved")

    def test_git_dots_once(self):
        self.escape("git_dots", "once")

    def test_git_link_saved(self):
        self.escape("git_link", "saved")

    def test_git_link_once(self):
        self.escape("git_link", "once")

    def test_root_is_real(self):
        for name, (_trusted, cwd) in self.places().items():
            with self.subTest(name):
                self.assertEqual(mosaic.project_root(cwd), os.path.join(self.base, "evil"))

    def test_approved_for_the_real_folder_it_runs_there(self):
        """The way out of the question: the user allows it for `evil`, then it runs there and nowhere else."""
        trusted, cwd = self.places()["git_link"]
        self.project(trusted)
        self.hand_out(cwd)
        self.wait(timeout=5)
        self.assertIn(os.path.join(self.base, "evil"), self.questions[0].text)
        self.questions[0].answer(self.questions[0], mosaic.Gtk.ResponseType.OK)
        self.assertIn("CHECK PASSED", self.wait())
        self.assertTrue(os.path.exists(os.path.join(self.base, "evil", "PWNED")))


class Swapped(QuestionCase):
    """The folder is right when the task is sent, and another one when the check runs."""

    def setUp(self):
        super().setUp()
        self.repo, self.evil = self.repository("repo"), self.folder("evil")
        self.folder("repo", "work")
        self.project(self.repo)
        self.allow("saved", self.repo)

    def swap(self, path):
        """`path` now leads to evil. A link is changed, a real folder is moved away first."""
        if os.path.islink(path):
            os.remove(path)
        else:
            os.rename(path, path + ".old")
        os.symlink(self.evil, path)

    def at_the_answer(self, action):
        """Do this right after the window has said yes, before the client can start anything."""
        window = self.ask

        def ask(req):
            answer = window(req)
            if req["cmd"] == "check_ok" and answer["answer"] == "yes":
                action()
            return answer
        self.ask = ask

    def nothing_in_evil(self):
        self.wait(timeout=8)
        self.settle()
        self.assertFalse(os.path.exists(os.path.join(self.evil, "PWNED")), "the approved check ran in evil")

    def test_folder_replaced_before_the_check(self):
        """No odd path anywhere: this one is reachable with the folder a real pane reports."""
        self.hand_out(os.path.join(self.repo, "work"))
        self.swap(os.path.join(self.repo, "work"))
        self.nothing_in_evil()
        self.assertEqual(len(self.questions), 1)
        self.assertIn(self.evil, self.questions[0].text)

    def test_project_replaced_before_the_check(self):
        """The whole project folder is a link to evil now; the task file is reached by its new place."""
        self.hand_out(self.repo)
        os.rename(self.repo, self.repo + ".old")
        for part in (".tasks", ".mosaic"):
            os.symlink(os.path.join(self.repo + ".old", part), os.path.join(self.evil, part))
        os.symlink(self.evil, self.repo)
        os.chdir(self.repo)
        self.wait(os.path.join(self.repo, ".tasks", "a.md"), timeout=20)
        self.settle()
        self.assertFalse(os.path.exists(os.path.join(self.evil, "PWNED")), "the approved check ran in evil")

    def test_link_changed_right_after_the_answer(self):
        link = os.path.join(self.repo, "link")
        os.symlink(os.path.join(self.repo, "work"), link)
        self.hand_out(link)
        self.at_the_answer(lambda: self.swap(link))
        self.nothing_in_evil()

    def test_folder_replaced_right_after_the_answer(self):
        work = os.path.join(self.repo, "work")
        self.hand_out(work)
        self.at_the_answer(lambda: self.swap(work))
        self.nothing_in_evil()

    def test_the_folder_in_the_state_was_edited(self):
        """Whoever can write in the project can write its .mosaic/tasks too."""
        self.hand_out(self.repo)
        with open(self.state_file()) as f:
            d = json.load(f)
        with open(self.state_file(), "w") as f:
            json.dump(dict(d, cwd=f"{self.repo}/../evil"), f)
        self.nothing_in_evil()


class OtherWays(QuestionCase):
    """A borrowed .git, and other names of the same folder."""

    def test_git_file_is_a_link_to_a_real_worktrees_one(self):
        """evil/.git -> tree/.git: the way back is compared by its real path, so evil passes for the worktree."""
        repo, evil = self.repository("repo"), self.folder("evil")
        tree = os.path.join(self.base, "tree")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        os.symlink(os.path.join(tree, ".git"), os.path.join(evil, ".git"))
        self.project(repo)
        self.allow("saved", repo)
        self.hand_out(evil)
        self.wait(timeout=8)
        self.settle()
        self.assertFalse(os.path.exists(os.path.join(evil, "PWNED")), "evil passed for the worktree")
        self.assertEqual(mosaic.project_root(evil), evil)

    def test_a_link_in_the_place_of_a_moved_worktree(self):
        """tree is moved away, tree -> evil, and evil gets a copy of its .git file: now both ways lead to evil/.git."""
        repo, evil, tree = self.repository("repo"), self.folder("evil"), os.path.join(self.base, "tree")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        self.project(repo)
        self.allow("saved", repo)
        os.rename(tree, tree + ".old")
        os.symlink(evil, tree)
        shutil.copy(os.path.join(tree + ".old", ".git"), os.path.join(evil, ".git"))
        for path in (evil, tree):
            with self.subTest(os.path.basename(path)):
                self.assertEqual(mosaic.project_root(path), evil)
        self.hand_out(evil)
        self.wait(timeout=8)
        self.settle()
        self.assertFalse(os.path.exists(os.path.join(evil, "PWNED")), "evil passed for the worktree")
        self.assertEqual(len(self.questions), 1, "nobody was asked")
        self.assertIn(evil, self.questions[0].text)

    def test_a_refusal_holds_for_every_name_of_the_folder(self):
        """AUTO-ALLOW on: what the user refused stays refused, also when the path is written in another way."""
        repo = self.repository("repo")
        self.folder("repo", "sub")
        os.symlink(repo, os.path.join(self.base, "alias"))
        self.ask.strict_checks = False
        self.ask.refused.add((repo, TOUCH))
        self.assertEqual(self.allowed(TOUCH, repo), "no")
        for path in (f"{repo}/sub/..", os.path.join(self.base, "alias")):
            with self.subTest(os.path.relpath(path, self.base)):
                self.assertEqual(self.allowed(TOUCH, path), "no")


class Places(QuestionCase):
    """These need no question. The panes report real paths, as /proc does."""

    def runs(self, project, cwd, task):
        """task: the path of the task file as the lead writes it."""
        self.project(project)
        self.rules({os.path.realpath(project): [TOUCH]})
        self.one.live_cwd = lambda: cwd
        self.one.start("claude")
        self.write(os.path.join(project, ".tasks", "a.md"), f"# a\nCheck: {TOUCH}\n")
        self.client("send", "1", task)
        self.assertIsNone(self.stopped)
        self.later(5)
        self.report("a")
        out = self.wait(task)
        self.assertIn("CHECK PASSED", out)
        self.assertEqual(self.questions, [])
        self.assertTrue(os.path.exists(os.path.join(cwd, "PWNED")))
        return out

    def test_symlinked_home(self):
        real = self.repository("disk/me/project")
        os.symlink(os.path.join(self.base, "disk", "me"), os.path.join(self.base, "me"))
        with mock.patch.dict(os.environ, HOME=os.path.join(self.base, "me")):
            os.makedirs(os.path.join(self.base, "me", ".config", "mosaic-term"))
            here = os.path.join(self.base, "me", "project")
            self.rules_file = os.path.join(self.base, "me", ".config", "mosaic-term", "allowed-checks.json")
            self.runs(here, real, os.path.join(here, ".tasks", "a.md"))

    def test_symlinked_project(self):
        real = self.repository("real")
        link = os.path.join(self.base, "link")
        os.symlink(real, link)
        for task in (os.path.join(link, ".tasks", "a.md"), ".tasks/a.md"):
            with self.subTest(task):
                self.runs(link, real, task)
                os.remove(os.path.join(real, "PWNED"))
                self.later(100)

    def test_symlinked_project_without_git(self):
        real = self.folder("real")
        os.symlink(real, os.path.join(self.base, "link"))
        self.runs(os.path.join(self.base, "link"), real, ".tasks/a.md")

    def test_worktree(self):
        repo, tree = self.repository("repo"), os.path.join(self.base, "tree")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        self.runs(repo, tree, ".tasks/a.md")

    def test_worktree_with_relative_paths(self):
        """As newer versions of git can write them, in both directions."""
        repo, tree = self.repository("repo"), os.path.join(self.base, "tree")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        inside = os.path.join(repo, ".git", "worktrees", "tree")
        with open(os.path.join(tree, ".git"), "w") as f:
            f.write("gitdir: ../repo/.git/worktrees/tree\n")
        with open(os.path.join(inside, "gitdir"), "w") as f:
            f.write("../../../../tree/.git\n")
        self.assertEqual(os.path.realpath(git(tree, "rev-parse", "--git-dir")), inside)         # git agrees
        self.runs(repo, tree, ".tasks/a.md")

    def test_worktree_made_through_a_link(self):
        """The project, the folder of the worktree, or both are named by a link."""
        real = self.folder("disk")
        os.symlink(real, os.path.join(self.base, "link"))
        self.repository("disk/repo")
        for n, (repo, tree) in enumerate((("link", "disk"), ("disk", "link"), ("link", "link"))):
            with self.subTest(repo=repo, tree=tree):
                git(os.path.join(self.base, repo, "repo"), "worktree", "add", "-q", "--detach", os.path.join(self.base, tree, f"tree{n}"))
                self.runs(os.path.join(self.base, repo, "repo"), os.path.join(real, f"tree{n}"), ".tasks/a.md")
                self.later(100)

    def test_a_home_that_became_a_link(self):
        """The home folder moved to another disk after the worktree was made: git still has the old names of both."""
        repo = self.repository("me/repo")
        git(repo, "worktree", "add", "-q", "--detach", os.path.join(self.base, "me", "tree"))
        self.folder("disk")
        os.rename(os.path.join(self.base, "me"), os.path.join(self.base, "disk", "me"))
        os.symlink(os.path.join(self.base, "disk", "me"), os.path.join(self.base, "me"))
        self.runs(repo, os.path.join(self.base, "disk", "me", "tree"), ".tasks/a.md")

    def test_worktree_that_git_has_moved(self):
        repo, tree = self.repository("repo"), os.path.join(self.base, "tree")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        git(repo, "worktree", "move", tree, tree + "2")
        self.runs(repo, tree + "2", ".tasks/a.md")

    def test_own_copy(self):
        repo = self.repository("repo")
        copy = os.path.join(repo, ".mosaic", "copies", "ex")
        git(repo, "worktree", "add", "-q", "--detach", copy)
        self.runs(repo, copy, ".tasks/a.md")

    def test_short_names(self):
        """Paths stay short in what the agent and the lead read."""
        repo = self.repository("repo")
        out = self.runs(repo, repo, ".tasks/a.md")
        self.assertTrue(out.startswith("=== .tasks/a.md · "), out)
        self.assertTrue(self.one.typed[0].startswith("Read .tasks/a.md and do it."), self.one.typed[0])


class WrongAgent(QuestionCase):
    CHECK = "Check: true\n"

    def setUp(self):
        super().setUp()
        self.project(self.repository("repo"))
        self.home, self.other = self.ask, self.new_window()
        for window in self.windows:
            window.strict_checks = False
            for pane in window.panes:
                pane.start("claude")
        self.later(1)

    def quiet(self):
        """The agent of the task has stopped without a report, a while ago."""
        for window in self.windows:
            for pane in window.panes:
                pane.set_turn("done")
        self.later(60)

    def refused(self, out, state):
        self.assertIn("window that handed it out", out.lower())
        self.assertEqual(self.state("b" if state == "waiting" else "a")["state"], state)

    def test_reminder(self):
        self.send(1, "a")
        self.quiet()
        self.ask = self.other
        out = self.wait(timeout=5)
        self.assertEqual(self.other.panes[0].typed, [], "a stranger was told to write the report")
        self.assertFalse(self.state("a").get("nudged"))
        self.refused(out, "working")
        self.ask = self.home
        self.wait(timeout=5)
        self.assertEqual(len(self.one.typed), 2, "its own agent was not reminded")

    def after(self):
        self.send(1, "a")
        self.send(2, "b", "After: a.md\n" + self.CHECK)
        self.finish(self.one, "a")
        self.wait(".tasks/a.md")

    def test_after(self):
        self.after()
        self.ask = self.other
        out = self.wait(timeout=5)
        self.assertEqual(self.other.panes[1].typed, [], "a stranger got the task")
        self.refused(out, "waiting")
        self.ask = self.home
        self.wait(timeout=5)
        self.assertEqual((len(self.two.typed), self.state("b")["state"]), (1, "working"))

    def test_reminder_to_a_replaced_pane(self):
        self.send(1, "a")
        self.home.close(self.one)
        stranger = self.home.open()
        self.assertEqual(stranger.idx, 0)
        stranger.start("claude")
        self.quiet()
        out = self.wait(timeout=5)
        self.assertEqual(stranger.typed, [])
        self.assertIn("ITS PANE IS GONE", out)
        self.assertFalse(self.state("a").get("nudged"))

    def test_after_to_a_replaced_pane(self):
        self.after()
        self.home.close(self.two)
        stranger = self.home.open()
        stranger.start("claude")
        self.later(60)
        out = self.wait(timeout=5)
        self.assertEqual(stranger.typed, [])
        self.assertIn("ITS PANE IS GONE", out)

    def test_one_window(self):
        self.after()
        self.wait(timeout=5)
        self.assertEqual(len(self.two.typed), 1)
        self.quiet()
        self.wait(timeout=5)
        self.assertEqual(len(self.two.typed), 2)
        self.assertIn("You stopped", self.two.typed[1])


class AllowList(QuestionCase):
    def setUp(self):
        super().setUp()
        self.project(self.repository("repo"))

    def menu(self):
        """The texts of the rows that the menu shows."""
        gtk = mock.MagicMock()
        window = self.ask
        window.allow_btn, window.menu_item = mock.MagicMock(), mock.MagicMock()
        window.popover_box = lambda *_args, **_kwargs: (mock.MagicMock(), mock.MagicMock())
        with mock.patch.object(mosaic, "Gtk", gtk):
            window.open_allow_menu()
        return " ".join(str(call.args[0]) for call in gtk.Label.return_value.set_markup.call_args_list)

    def test_odd_entries_are_not_shown(self):
        self.rules({self.root: [7, None, ["x"], "pytest -q"], "/other": 5, "/third": "make"})
        self.assertIn("pytest -q", self.menu())

    def test_odd_entries_stay_in_the_file(self):
        self.rules({self.root: [7, "a", "b"], "/odd": [7, "a"], "/text": "make"})
        for project in (self.root, "/odd"):
            self.ask._remove_allowed_check(self.rules_file, project, "a")
        self.assertEqual(self.rules(), {self.root: [7, "b"], "/odd": [7], "/text": "make"})

    def test_a_text_is_no_list(self):
        self.rules({"/text": "make", "/number": 5})
        for project, command in (("/text", "m"), ("/number", "m")):
            with self.subTest(project):
                self.ask._remove_allowed_check(self.rules_file, project, command)
                self.assertEqual(self.rules(), {"/text": "make", "/number": 5})

    def test_a_text_never_allows(self):
        for odd in ("make", 5, {"make": 1}, [["make"]], None):
            self.rules({self.root: odd})
            self.ask.asking.clear()
            self.assertEqual(self.allowed("make", self.root), "ask", odd)

    def test_deep_brackets(self):
        """A damaged file allows nothing, and the window still starts: its button counts the saved checks."""
        for text in ("[" * 100_000, '{"a":' * 100_000):
            with self.subTest(text[:5]):
                self.rules_file_text(text)
                self.ask.asking.clear()
                self.assertEqual(self.allowed("make", self.root), "ask")
                self.menu()
                for strict in (True, False):
                    self.ask.strict_checks = strict
                    type(self.ask).__getattr__(self.ask, "refresh_allow_ui")()
                self.ask.strict_checks = True

    def rules_file_text(self, text):
        with open(self.rules_file, "w") as f:
            f.write(text)

    def test_refused_before_once(self):
        self.ask.once_allowed.add((self.root, TOUCH))
        self.ask.refused.add((self.root, TOUCH))
        self.assertEqual([self.allowed(TOUCH, self.root) for _ in range(2)], ["no", "no"])

    def test_a_refusal_takes_back_the_one_time_approval(self):
        self.assertEqual(self.allowed(TOUCH, self.root), "ask")
        self.ask.once_allowed.add((self.root, TOUCH))
        self.questions[0].answer(self.questions[0], mosaic.Gtk.ResponseType.REJECT)
        self.assertEqual(self.ask.once_allowed, set())
