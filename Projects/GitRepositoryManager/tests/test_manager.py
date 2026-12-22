"""SYNOPSIS: Unit and local integration tests for Git Repository Manager.
DESCRIPTION: Exercise actual temporary Git repositories, CLI, reports and logging.
EXAMPLE: python -m unittest discover -s tests -v
NOTES: No network, permanent commits or user repository modifications.
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from git_repository_manager.core import GitManager, GitError, RepoStatus, parse_status, redact
from git_repository_manager.logging_setup import setup_logging
from git_repository_manager.reports import write_report

PROJECT = Path(__file__).resolve().parent.parent


class ParserTests(unittest.TestCase):
    def test_porcelain_v2(self):
        payload = ("# branch.oid abc\0# branch.head main\0# branch.upstream origin/main\0"
                   "# branch.ab +2 -3\0"
                   "1 M. N... 100644 100644 100644 a b staged name.txt\0"
                   "2 R. N... 100644 100644 100644 a b R100 new name\0old name\0"
                   "u UU N... 100644 100644 100644 100644 a b c conflicted.txt\0"
                   "? newline\nname.txt\0")
        status = parse_status("/tmp/repo", payload)
        self.assertEqual((status.branch, status.ahead, status.behind), ("main", 2, 3))
        self.assertEqual((status.staged, status.unstaged, status.untracked, status.conflicts), (2, 0, 1, 1))
        self.assertEqual(status.changes[1].original_path, "old name")
        self.assertEqual(status.changes[-1].path, "newline\nname.txt")
        self.assertEqual(status.state, "Conflict")

    def test_untracked_and_initial(self):
        status = parse_status("test", "# branch.oid (initial)\0# branch.head main\0? x\0")
        self.assertEqual(status.commit, "(initial)")
        self.assertIsNone(status.ahead)
        self.assertEqual(status.state, "Dirty")

    def test_redaction(self):
        text = redact("https://user:secret@example.com/a?token=abcd github_pat_123abc")
        self.assertNotIn("secret", text)
        self.assertNotIn("abcd", text)
        self.assertNotIn("123abc", text)

    def test_reports(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            repos = [RepoStatus(str(root / "=formula"), branch="@formula")]
            output = write_report(repos, root / "out.json", "json")
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))[0]["state"], "Clean")
            output = write_report(repos, root / "out.csv", "csv")
            with output.open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
                self.assertEqual(row["branch"], "'@formula")
                self.assertEqual(row["name"], "'=formula")
            with self.assertRaises(FileExistsError):
                write_report(repos, output, "csv")
            with self.assertRaises(ValueError):
                write_report(repos, root / "bad", "xlsx")

    def test_logging(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            old = root / ("GitRepositoryManager-" + (date.today() - timedelta(days=8)).isoformat() + ".log")
            old.write_text("old")
            keep = root / "OtherApp.log"
            keep.write_text("keep")
            logger = setup_logging(root)
            try:
                logger.info("Test event")
                log = next(root.glob("GitRepositoryManager-*.log"))
                contents = log.read_text(encoding="utf-8")
                self.assertIn("CorrelationID=" + logger.extra["correlation_id"], contents)
                self.assertIn("Test event", contents)
                self.assertFalse(old.exists())
                self.assertTrue(keep.exists())
            finally:
                for handler in list(logger.logger.handlers):
                    handler.close()
                    logger.logger.removeHandler(handler)

    def test_timeout_error(self):
        if not shutil.which("git"):
            self.skipTest("Git executable required")
        manager = GitManager(timeout=1)
        with patch("git_repository_manager.core.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("git", 1)):
            with self.assertRaisesRegex(GitError, "timed out"):
                manager._run(None, ["--version"])

    def test_git_missing_dependency(self):
        with self.assertRaisesRegex(GitError, "not found"):
            GitManager(executable="not-a-real-git-executable-92747")


@unittest.skipUnless(shutil.which("git"), "Git executable required")
class GitIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                                     "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Test User",
                                     "GIT_AUTHOR_EMAIL": "test@example.invalid",
                                     "GIT_COMMITTER_NAME": "Test User",
                                     "GIT_COMMITTER_EMAIL": "test@example.invalid"})
        env.start()
        self.addCleanup(env.stop)
        self.manager = GitManager(timeout=15)
        self.repo = self.root / "repo with spaces"
        self.init_repo(self.repo)

    def git(self, path, *args):
        return subprocess.run(["git", "-C", str(path), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout.strip()

    def init_repo(self, path, bare=False, commit=True):
        path.mkdir()
        self.git(path, "init", *(["--bare"] if bare else []))
        self.git(path, "symbolic-ref", "HEAD", "refs/heads/main")
        if not bare and commit:
            (path / "README.md").write_text("initial", encoding="utf-8")
            self.git(path, "add", "--", "README.md")
            self.git(path, "commit", "-m", "First commit")

    def commit(self, path, filename, contents):
        (path / filename).write_text(contents, encoding="utf-8")
        self.git(path, "add", "--", filename)
        self.git(path, "commit", "-m", "Update " + filename)

    def setup_remote(self):
        remote = self.root / "remote.git"
        self.init_repo(remote, bare=True)
        self.git(self.repo, "remote", "add", "origin", str(remote))
        self.git(self.repo, "push", "-u", "origin", "main")
        other = self.root / "other"
        self.git(self.root, "clone", str(remote), str(other))
        return remote, other

    def test_clean_dirty_and_history(self):
        clean = self.manager.status(self.repo)
        self.assertEqual((clean.state, clean.branch), ("Clean", "main"))
        (self.repo / "README.md").write_text("modified", encoding="utf-8")
        (self.repo / "file with spaces.txt").write_text("untracked", encoding="utf-8")
        dirty = self.manager.status(self.repo)
        self.assertEqual((dirty.unstaged, dirty.untracked), (1, 1))
        self.git(self.repo, "add", "--", "README.md")
        self.assertEqual(self.manager.status(self.repo).staged, 1)
        history = self.manager.history(self.repo)
        self.assertEqual(history[0].subject, "First commit")
        self.assertEqual(history[0].author, "Test User")
        self.assertEqual(self.manager.branches(self.repo)[0].name, "main")
        self.assertEqual(self.manager.remotes(self.repo), [])

    def test_discover_nested_and_worktree(self):
        self.init_repo(self.repo / "nested")
        worktree = self.root / "worktree"
        self.git(self.repo, "worktree", "add", "-b", "feature", str(worktree))
        self.assertEqual(set(self.manager.discover(self.root, 1)), {self.repo, worktree})
        rows = self.manager.inventory(self.root, 3, 2)
        self.assertEqual({Path(r.path) for r in rows}, {self.repo, self.repo / "nested", worktree})
        self.assertTrue(all(not r.error for r in rows))

    def test_scan_isolates_invalid_candidate(self):
        invalid = self.root / "invalid"
        invalid.mkdir()
        (invalid / ".git").write_text("invalid git pointer")
        rows = self.manager.inventory(self.root, max_depth=1)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r.state for r in rows}, {"Clean", "Error"})

    def test_conflict_status_and_switch_guard(self):
        self.manager.switch(self.repo, "feature", create=True)
        self.commit(self.repo, "README.md", "feature")
        self.manager.switch(self.repo, "main")
        self.commit(self.repo, "README.md", "main")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(self.repo, "merge", "feature")
        status = self.manager.status(self.repo)
        self.assertEqual(status.state, "Conflict")
        self.assertEqual(status.conflicts, 1)
        with self.assertRaises(GitError):
            self.manager.switch(self.repo, "feature")

    def test_invalid_repo_and_unborn(self):
        with self.assertRaises(GitError):
            self.manager.status(self.root)
        empty = self.root / "empty"
        self.init_repo(empty, commit=False)
        self.assertEqual(self.manager.status(empty).commit, "(initial)")
        self.assertEqual(self.manager.history(empty), [])
        with self.assertRaises(GitError):
            self.manager.switch(empty, "feature", create=True)

    def test_create_switch_and_dirty_guard(self):
        self.manager.switch(self.repo, "feature/test", create=True)
        self.assertEqual(self.manager.status(self.repo).branch, "feature/test")
        self.manager.switch(self.repo, "main")
        self.assertEqual(self.manager.status(self.repo).branch, "main")
        with self.assertRaises(GitError):
            self.manager.switch(self.repo, "-bad", create=True)
        with self.assertRaises(GitError):
            self.manager.switch(self.repo, "absent")
        (self.repo / "dirty.txt").write_text("dirty")
        with self.assertRaisesRegex(GitError, "not clean"):
            self.manager.switch(self.repo, "feature/test")
        self.assertEqual(self.manager.status(self.repo).branch, "main")

    def test_fetch_pull_push_local_remote(self):
        remote, other = self.setup_remote()
        self.commit(other, "other.txt", "hello")
        self.git(other, "push")
        self.manager.fetch(self.repo)
        self.assertEqual(self.manager.status(self.repo).behind, 1)
        self.manager.pull(self.repo)
        self.assertTrue((self.repo / "other.txt").exists())
        self.assertEqual(self.manager.status(self.repo).behind, 0)
        self.commit(self.repo, "mine.txt", "mine")
        self.assertEqual(self.manager.status(self.repo).ahead, 1)
        self.manager.push(self.repo)
        self.assertEqual(self.manager.status(self.repo).ahead, 0)
        self.assertEqual(self.git(remote, "rev-parse", "refs/heads/main"),
                         self.git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(len(self.manager.history(self.repo, 2)), 2)

    def test_divergent_pull_and_non_force_push(self):
        remote, other = self.setup_remote()
        self.commit(other, "other.txt", "hello")
        self.git(other, "push")
        self.commit(self.repo, "mine.txt", "mine")
        before = self.git(self.repo, "rev-parse", "HEAD")
        remote_before = self.git(remote, "rev-parse", "refs/heads/main")
        with self.assertRaises(GitError):
            self.manager.pull(self.repo)
        with self.assertRaises(GitError):
            self.manager.push(self.repo)
        self.assertEqual(before, self.git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(remote_before, self.git(remote, "rev-parse", "refs/heads/main"))

    def test_refuses_dirty_pull_push_and_missing_upstream(self):
        with self.assertRaises(GitError):
            self.manager.pull(self.repo)
        with self.assertRaises(GitError):
            self.manager.push(self.repo)
        self.setup_remote()
        (self.repo / "dirty.txt").write_text("dirty")
        for method in (self.manager.pull, self.manager.push):
            with self.assertRaisesRegex(GitError, "not clean"):
                method(self.repo)

    def test_rename_status(self):
        self.git(self.repo, "mv", "README.md", "new name.md")
        status = self.manager.status(self.repo)
        self.assertEqual(status.changes[0].original_path, "README.md")
        self.assertEqual(status.changes[0].path, "new name.md")

    def test_detached_head(self):
        self.git(self.repo, "checkout", "--detach")
        status = self.manager.status(self.repo)
        self.assertEqual(status.branch, "(detached)")
        with self.assertRaises(GitError):
            self.manager.push(self.repo)

    def test_cli_json_report_and_noninteractive_confirmation(self):
        base = [sys.executable, str(PROJECT / "GitRepositoryManager.py"), "--log-dir", str(self.root / "Logs")]
        output = self.root / "report.json"
        result = subprocess.run(base + ["scan", str(self.root), "--json", "--output", str(output)],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)[0]["branch"], "main")
        self.assertTrue(output.exists())
        denied = subprocess.run(base + ["create-branch", str(self.repo), "feature"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("--yes", denied.stderr)
        subprocess.run(base + ["create-branch", str(self.repo), "feature", "--yes"],
                       capture_output=True, text=True, check=True)
        self.assertEqual(self.manager.status(self.repo).branch, "feature")


if __name__ == "__main__":
    unittest.main()
