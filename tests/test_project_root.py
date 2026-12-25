"""Which folder a task belongs to, and that send, wait, list and the Files: test all look there."""
import os
import unittest

from helpers import ProjectCase, git, mosaic
import side_by_side

load_tests = side_by_side.load_tests


class ProjectRoot(ProjectCase):
    GIT = False

    def folder(self, *parts):
        path = os.path.join(self.root, *parts)
        os.makedirs(path, exist_ok=True)
        return path

    def repository(self, name="repo"):
        repo = self.folder(name)
        git(repo, "init", "-q")
        git(repo, "commit", "-q", "--allow-empty", "-m", "start")
        return repo

    def worktree(self, repo):
        git(repo, "worktree", "add", "-q", "--detach", os.path.join(self.root, "tree"))
        return os.path.join(self.root, "tree")

    def test_repository_and_folders_in_it(self):
        repo = self.repository()
        inner = self.folder("repo", ".tasks", "team1")
        for place in (repo, inner):
            self.assertEqual(mosaic.project_root(place), repo)

    def test_worktree_leads_to_its_repository(self):
        repo = self.repository()
        tree = self.worktree(repo)
        inner = self.folder("tree", "a", ".tasks")
        for place in (tree, inner):
            self.assertEqual(mosaic.project_root(place), repo)

    def test_a_git_file_alone_is_no_proof(self):
        """A folder must not get the saved checks of a repository by naming one of its worktrees."""
        repo = self.repository()
        self.worktree(repo)
        real = os.listdir(os.path.join(repo, ".git", "worktrees"))[0]
        evil = self.folder("evil")
        for name in (real, "no-such-tree"):
            with open(os.path.join(evil, ".git"), "w") as f:
                f.write(f"gitdir: {repo}/.git/worktrees/{name}\n")
            self.assertEqual(mosaic.project_root(evil), evil)

    def test_without_git_the_folder_itself(self):
        plain = self.folder("plain", "sub")
        self.assertEqual(mosaic.project_root(plain), plain)

    def test_without_git_the_folder_that_holds_tasks(self):
        plain = self.folder("plain")
        for place in (self.folder("plain", ".tasks"), self.folder("plain", ".tasks", "team1", "deep")):
            self.assertEqual(mosaic.project_root(place), plain)

    def test_without_git_the_innermost_tasks_folder(self):
        inner = self.folder("plain", ".tasks", "copy")
        self.assertEqual(mosaic.project_root(self.folder("plain", ".tasks", "copy", ".tasks", "x")), inner)

    def test_similar_names_are_no_tasks_folder(self):
        for name in (".tasks-old", "tasks", "my.tasks"):
            place = self.folder("plain", name, "x")
            self.assertEqual(mosaic.project_root(place), place)

    def test_git_wins_over_a_tasks_folder(self):
        repo = self.repository()
        self.assertEqual(mosaic.project_root(self.folder("repo", "sub", ".tasks")), repo)


class Tracking(ProjectCase):
    """A task that was handed out is found again from the project folder."""
    GIT = False

    def follow(self, folder, home):
        """Send .tasks/team1/a.md from `folder`; its state belongs in `home`."""
        os.chdir(folder)
        self.ask.panes[1]["cwd"] = self.ask.panes[2]["cwd"] = folder
        path = os.path.join(folder, ".tasks", "team1", "a.md")
        self.write(path, "# a\nFiles: src/login/\n")
        self.write(os.path.join(folder, ".tasks", "team2", "b.md"), "# b\nFiles: src/login/form.py\n")
        self.client("send", "1", ".tasks/team1/a.md")
        self.assertIsNone(self.stopped)
        self.assertTrue(mosaic.Task(path).file("json").startswith(os.path.join(home, ".mosaic", "tasks") + os.sep))

        self.assertIn(".tasks/team1/a.md", self.client("list"))
        self.client("send", "2", ".tasks/team2/b.md")               # another folder of tasks, the same file
        self.assertIn("src/login/form.py", str(self.stopped))
        self.assertIn("already belongs to .tasks/team1/a.md", str(self.stopped))
        self.assertEqual(len(self.ask.typed), 1)

        self.clock.now += 5
        self.write(os.path.join(folder, ".tasks", "team1", "a.done.md"), "Result: fine")
        out = self.wait()                                           # without a name: it has to find the task itself
        self.assertIn("=== .tasks/team1/a.md · ex 1 · REPORTED (no check defined)\nResult: fine", out)

    def test_without_git(self):
        self.follow(self.root, self.root)

    def test_with_git(self):
        git(self.root, "init", "-q")
        self.follow(self.root, self.root)

    def test_in_a_worktree(self):
        repo, tree = os.path.join(self.root, "repo"), os.path.join(self.root, "tree")
        os.mkdir(repo)
        git(repo, "init", "-q")
        git(repo, "commit", "-q", "--allow-empty", "-m", "start")
        git(repo, "worktree", "add", "-q", "--detach", tree)
        self.follow(tree, repo)


if __name__ == "__main__":
    unittest.main()
