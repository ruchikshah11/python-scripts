"""SYNOPSIS: Discover and safely manage local Git repositories.
DESCRIPTION: Shared Git engine, structured status, branch and history queries,
             guarded mutations, and parallel read-only inventory.
EXAMPLE: GitManager().status(Path("D:/Projects/Git/python-scripts"))
NOTES: Operate only on trusted repositories; no force push, reset or clean.
"""
import logging
import os
import re
import shutil
import subprocess
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

DEFAULT_IGNORES = {".git", ".venv", "venv", "node_modules", "__pycache__", ".idea", ".vs", "bin", "obj"}


class GitError(RuntimeError):
    """Expected error with a useful, sanitized diagnostic."""


def redact(value):
    # Suppress common credential forms in diagnostic output. Logs never include output.
    value = re.sub(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^\s/@]+(?::[^\s/@]*)?@", r"\1[redacted]@", value)
    value = re.sub(r"(?i)([?&](?:access_token|token|password|key|api_key)=)[^\s&]+", r"\1[redacted]", value)
    value = re.sub(r"(?i)\b(?:gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)\b", "[redacted]", value)
    return value


@dataclass
class Change:
    kind: str
    index: str
    worktree: str
    path: str
    original_path: str = ""


@dataclass
class RepoStatus:
    path: str
    branch: str = ""
    commit: str = ""
    upstream: str = ""
    ahead: Optional[int] = None
    behind: Optional[int] = None
    changes: List[Change] = field(default_factory=list)
    error: str = ""

    @property
    def staged(self):
        return sum(c.kind not in ("?", "u") and c.index != "." for c in self.changes)

    @property
    def unstaged(self):
        return sum(c.kind not in ("?", "u") and c.worktree != "." for c in self.changes)

    @property
    def untracked(self):
        return sum(c.kind == "?" for c in self.changes)

    @property
    def conflicts(self):
        return sum(c.kind == "u" for c in self.changes)

    @property
    def state(self):
        if self.error:
            return "Error"
        if self.conflicts:
            return "Conflict"
        return "Dirty" if self.changes else "Clean"

    @property
    def name(self):
        return Path(self.path).name


@dataclass
class Branch:
    name: str
    current: bool
    upstream: str


@dataclass
class Commit:
    hash: str
    short_hash: str
    author: str
    date: str
    subject: str


def parse_status(path, output):
    """Parse porcelain v2 NUL records, preserving spaces and newlines in paths."""
    status = RepoStatus(path=str(path))
    records = iter(output.split("\0"))
    for item in records:
        if not item:
            continue
        if item.startswith("# branch.head "):
            status.branch = item[len("# branch.head "):]
        elif item.startswith("# branch.oid "):
            status.commit = item[len("# branch.oid "):]
        elif item.startswith("# branch.upstream "):
            status.upstream = item[len("# branch.upstream "):]
        elif item.startswith("# branch.ab "):
            fields = item.split()
            status.ahead = int(fields[2][1:])
            status.behind = int(fields[3][1:])
        elif item.startswith("1 "):
            fields = item.split(" ", 8)
            status.changes.append(Change("1", fields[1][0], fields[1][1], fields[8]))
        elif item.startswith("2 "):
            fields = item.split(" ", 9)
            origin = next(records, "")
            status.changes.append(Change("2", fields[1][0], fields[1][1], fields[9], origin))
        elif item.startswith("u "):
            fields = item.split(" ", 10)
            status.changes.append(Change("u", fields[1][0], fields[1][1], fields[10]))
        elif item.startswith("? "):
            status.changes.append(Change("?", "?", "?", item[2:]))
    return status


class GitManager:
    """Git operations via subprocess argument arrays; no shell interpolation."""

    def __init__(self, logger=None, timeout=120, executable=None):
        self.git = shutil.which(executable or "git")
        if not self.git:
            raise GitError("Git was not found. Install Git 2.23+ and reopen your terminal.")
        if timeout <= 0:
            raise ValueError("Timeout must be positive.")
        self.timeout = timeout
        self.logger = logger or logging.getLogger(__name__)
        version = self._run(None, ["--version"]).strip()
        match = re.search(r"(\d+)\.(\d+)", version)
        if match and tuple(map(int, match.groups())) < (2, 23):
            raise GitError("Git 2.23 or newer is required.")

    def _run(self, path, args):
        operation = args[2] if len(args) > 2 and args[0] == "-c" else (args[0] if args else "unknown")
        command = [self.git]
        if path is not None:
            command += ["-C", str(path)]
        command += args
        env = os.environ.copy()
        # Do not accidentally target a different repository through inherited Git state.
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                    "GIT_NAMESPACE", "GIT_PREFIX", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"):
            env.pop(key, None)
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "Never"
        env["LC_ALL"] = "C"
        self.logger.debug("Git operation started: %s", operation)
        try:
            result = subprocess.run(
                command, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, timeout=self.timeout, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            self.logger.warning("Git operation timed out: %s", operation)
            raise GitError("Git {} timed out after {} seconds. Check repository state before retrying.".format(
                operation, self.timeout)) from exc
        except OSError as exc:
            self.logger.error("Could not start Git operation: %s", operation)
            raise GitError("Could not start Git: " + str(exc)) from exc
        if result.returncode:
            self.logger.warning("Git operation failed: %s (exit %d)", operation, result.returncode)
            diagnostic = result.stderr.decode("utf-8", errors="replace").strip()
            if not diagnostic:
                diagnostic = result.stdout.decode("utf-8", errors="replace").strip()
            raise GitError("git {} failed ({}): {}".format(
                operation, result.returncode, redact(diagnostic)[:2000] or "No diagnostic returned."))
        self.logger.debug("Git operation completed: %s", operation)
        return result.stdout.decode("utf-8", errors="replace")

    def repository(self, path):
        """Require the actual working-tree root, not an arbitrary child or bare repository."""
        try:
            resolved = Path(path).expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise GitError("Repository path does not exist or cannot be accessed.") from exc
        if not resolved.is_dir() or not (resolved / ".git").exists():
            raise GitError("Select a Git working-tree root (a folder containing .git).")
        root = self._run(resolved, ["rev-parse", "--show-toplevel"]).rstrip("\r\n")
        if Path(root).resolve() != resolved:
            raise GitError("The selected folder is not the Git working-tree root.")
        return resolved

    @staticmethod
    def _is_link(path):
        try:
            info = path.lstat()
            return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) &
                getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
        except OSError:
            return True

    def discover(self, root, max_depth=5):
        """Find normal repositories and .git-file worktrees without following symlink dirs."""
        root = Path(root).expanduser().resolve()
        if not root.is_dir():
            raise GitError("Scan root must be an existing directory.")
        if max_depth < 0:
            raise ValueError("Depth cannot be negative.")
        found = []
        def on_error(exc):
            self.logger.warning("Skipped an inaccessible directory during discovery.")
        for current, dirs, files in os.walk(str(root), followlinks=False, onerror=on_error):
            folder = Path(current)
            depth = len(folder.relative_to(root).parts)
            if ".git" in dirs or ".git" in files:
                found.append(folder)
            dirs[:] = sorted(d for d in dirs if d not in DEFAULT_IGNORES
                             and not self._is_link(folder / d))
            if depth >= max_depth:
                dirs[:] = []
        self.logger.info("Discovery completed: %d candidate repositories", len(found))
        return sorted(set(found), key=lambda p: str(p).casefold())

    def status(self, path):
        path = self.repository(path)
        result = self._run(path, ["status", "--porcelain=v2", "-z", "--branch", "--untracked-files=normal"])
        return parse_status(path, result)

    def inventory(self, root, max_depth=5, workers=4):
        paths = self.discover(root, max_depth)
        if not 1 <= workers <= 16:
            raise ValueError("Workers must be between 1 and 16.")
        def read(path):
            try:
                return self.status(path)
            except (GitError, OSError, ValueError) as exc:
                return RepoStatus(str(path), error=redact(str(exc)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(read, paths))
        self.logger.info("Inventory completed: %d repositories, %d errors", len(results),
                         sum(bool(r.error) for r in results))
        return results

    def branches(self, path):
        path = self.repository(path)
        output = self._run(path, ["for-each-ref", "--format=%(HEAD)%00%(refname:lstrip=2)%00%(upstream:short)", "refs/heads"])
        result = []
        for row in output.splitlines():
            current, name, upstream = row.split("\0")
            result.append(Branch(name, current == "*", upstream))
        return result

    def history(self, path, limit=20):
        path = self.repository(path)
        if not 1 <= limit <= 1000:
            raise ValueError("History limit must be between 1 and 1000.")
        if self.status(path).commit == "(initial)":
            return []
        output = self._run(path, ["log", "-z", "--max-count=" + str(limit),
                                  "--format=%H%x00%h%x00%an%x00%aI%x00%s"])
        fields = output.split("\0")
        if fields and fields[-1] == "":
            fields.pop()
        if len(fields) % 5:
            raise GitError("Unexpected Git history format.")
        return [Commit(*fields[i:i+5]) for i in range(0, len(fields), 5)]

    def remotes(self, path):
        return self._run(self.repository(path), ["remote"]).splitlines()

    def _require_clean(self, path):
        status = self.status(path)
        if status.changes:
            raise GitError("Working tree is not clean. Commit or stash changes yourself before continuing.")
        # A clean-looking index can still belong to an in-progress operation.
        for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer"):
            marker = self._run(path, ["rev-parse", "--git-path", name]).rstrip("\r\n")
            if (Path(path) / marker).exists():
                raise GitError("Another Git operation is in progress. Finish or abort it in Git first.")
        return status

    def _upstream(self, path, status):
        if not status.upstream or status.branch == "(detached)" or status.commit == "(initial)":
            raise GitError("A checked-out branch with an upstream is required.")
        ref = "refs/heads/" + status.branch
        data = self._run(path, ["for-each-ref", "--format=%(refname)%00%(upstream:remotename)%00%(upstream:remoteref)", ref])
        for line in data.splitlines():
            full, remote, target = line.split("\0")
            if full == ref and remote and target.startswith("refs/heads/") and remote in self.remotes(path):
                return remote, target
        raise GitError("The branch must track a branch on a named Git remote.")

    def fetch(self, path):
        path = self.repository(path)
        if not self.remotes(path):
            raise GitError("No remotes configured.")
        self._run(path, ["fetch", "--all", "--no-prune", "--no-tags", "--no-recurse-submodules"])
        self.logger.info("Fetch completed")
        return "Fetch completed."

    def pull(self, path):
        path = self.repository(path)
        status = self._require_clean(path)
        remote, target = self._upstream(path, status)
        self._run(path, ["pull", "--ff-only", "--no-rebase", "--no-autostash", "--no-recurse-submodules", "--", remote, target])
        self.logger.info("Fast-forward pull completed")
        return "Fast-forward pull completed."

    def push(self, path):
        path = self.repository(path)
        status = self._require_clean(path)
        remote, target = self._upstream(path, status)
        # Explicit destination, no force and no configured push refspecs.
        self._run(path, ["-c", "push.followTags=false", "push", "--no-force", "--no-mirror", "--no-follow-tags",
                         "--recurse-submodules=no", "--", remote, "HEAD:" + target])
        self.logger.info("Push completed")
        return "Push completed."

    def _valid_branch(self, path, name):
        if not name or name.startswith("-") or name.startswith("@") or "\x00" in name:
            raise GitError("Invalid branch name.")
        validated = self._run(path, ["check-ref-format", "--branch", name]).rstrip("\r\n")
        if validated != name:
            raise GitError("Use an explicit branch name.")

    def switch(self, path, name, create=False):
        path = self.repository(path)
        status = self._require_clean(path)
        if status.commit == "(initial)":
            raise GitError("Create the first commit before switching branches.")
        self._valid_branch(path, name)
        exists = any(branch.name == name for branch in self.branches(path))
        if create and exists:
            raise GitError("Branch already exists.")
        if not create and not exists:
            raise GitError("Local branch does not exist.")
        args = ["switch", "--no-guess", "--no-recurse-submodules"]
        args += ["-c", name] if create else ["--", name]
        self._run(path, args)
        self.logger.info("Branch operation completed")
        return "Created and switched to " + name if create else "Switched to " + name
