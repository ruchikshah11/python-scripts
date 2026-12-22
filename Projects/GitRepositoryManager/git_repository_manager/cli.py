"""SYNOPSIS: Command-line interface for Git Repository Manager.
DESCRIPTION: Scan, inspect, export, fetch, pull, push and manage branches.
EXAMPLE: python GitRepositoryManager.py scan "D:/Projects/Git" --depth 3
NOTES: No remote write or branch change without explicit user confirmation.
"""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .core import GitManager, GitError, redact
from .logging_setup import setup_logging
from .reports import summary, write_report

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def build_parser():
    parser = argparse.ArgumentParser(description="Discover and manage local Git repositories.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--log-dir", type=Path, default=PROJECT_ROOT / "Logs")
    parser.add_argument("--timeout", type=int, default=120, help="Seconds allowed per Git command")
    parser.add_argument("--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="Discover repositories and inspect status")
    scan.add_argument("root", type=Path)
    scan.add_argument("--depth", type=int, default=5)
    scan.add_argument("--workers", type=int, default=4)
    scan.add_argument("--json", action="store_true", help="Print complete inventory as JSON")
    scan.add_argument("--output", type=Path, help="Create a new .json or .csv report")
    for name in ("status", "branches", "history", "remotes", "fetch", "pull", "push", "switch", "create-branch"):
        sub = commands.add_parser(name)
        sub.add_argument("repo", type=Path)
        if name in ("status", "branches", "history", "remotes"):
            sub.add_argument("--json", action="store_true")
        if name == "history":
            sub.add_argument("--limit", type=int, default=20)
        if name in ("switch", "create-branch"):
            sub.add_argument("branch")
        if name in ("pull", "push", "switch", "create-branch"):
            sub.add_argument("--yes", action="store_true",
                             help="Confirm the requested change for unattended use")
    gui = commands.add_parser("gui", help="Launch the Tkinter app")
    gui.add_argument("--root", type=Path, default=Path.cwd())
    return parser


def _serialize(repo):
    return dict(asdict(repo), **summary(repo))


def _json(value):
    print(json.dumps(value, indent=2, ensure_ascii=True))


def _print_status(repo):
    fields = summary(repo)
    for key, value in fields.items():
        print("{:12}: {}".format(key.capitalize(), "-" if value is None else value))
    if repo.changes:
        print("\nChanges (index / working tree):")
        for change in repo.changes:
            print("  {}{}  {}{}".format(change.index, change.worktree,
                  repr(change.original_path) + " -> " if change.original_path else "", repr(change.path)))


def _confirm(args):
    if args.yes:
        return
    if not sys.stdin.isatty():
        raise GitError("Non-interactive operation requires --yes.")
    prompt = "Run {} on {}{}? [y/N] ".format(
        args.command, args.repo, " (" + args.branch + ")" if hasattr(args, "branch") else "")
    if input(prompt).strip().lower() not in ("y", "yes"):
        raise GitError("Operation cancelled.")


def main(argv=None):
    args = build_parser().parse_args(argv)
    logger = None
    try:
        logger = setup_logging(args.log_dir, args.verbose)
        logger.info("CLI started: %s", args.command)
        manager = GitManager(logger, timeout=args.timeout)
        command = args.command
        if command == "gui":
            from .gui import launch
            launch(manager, logger, args.root)
            return 0
        if command == "scan":
            repos = manager.inventory(args.root, args.depth, args.workers)
            if args.output:
                format_name = args.output.suffix.lower().lstrip(".")
                output = write_report(repos, args.output, format_name)
                print("Report created: {}".format(output), file=sys.stderr)
            if args.json:
                _json([_serialize(repo) for repo in repos])
            else:
                for repo in repos:
                    print("{} | {} | {} | +{} / -{} | {}".format(
                        repo.state, repo.branch or "-", repo.upstream or "-",
                        repo.ahead if repo.ahead is not None else "?",
                        repo.behind if repo.behind is not None else "?", repo.path))
                    if repo.error:
                        print("  " + repo.error)
                print("\n{} repositories; {} dirty; {} errors.".format(
                    len(repos), sum(r.state in ("Dirty", "Conflict") for r in repos),
                    sum(bool(r.error) for r in repos)))
            return 1 if any(repo.error for repo in repos) else 0
        if command == "status":
            repo = manager.status(args.repo)
            _json(_serialize(repo)) if args.json else _print_status(repo)
        elif command == "branches":
            rows = manager.branches(args.repo)
            if args.json:
                _json([asdict(row) for row in rows])
            else:
                for row in rows:
                    print("{} {} {}".format("*" if row.current else " ", row.name,
                          ("-> " + row.upstream) if row.upstream else ""))
        elif command == "history":
            rows = manager.history(args.repo, args.limit)
            if args.json:
                _json([asdict(row) for row in rows])
            else:
                for row in rows:
                    print("{}  {}  {}  {}".format(row.short_hash, row.date, row.author, row.subject))
        elif command == "remotes":
            rows = manager.remotes(args.repo)
            _json(rows) if args.json else print("\n".join(rows) or "No remotes configured.")
        elif command == "fetch":
            print(manager.fetch(args.repo))
        elif command in ("pull", "push"):
            _confirm(args)
            print(getattr(manager, command)(args.repo))
        elif command in ("switch", "create-branch"):
            _confirm(args)
            print(manager.switch(args.repo, args.branch, create=command == "create-branch"))
        logger.info("CLI completed: %s", command)
        return 0
    except KeyboardInterrupt:
        if logger:
            logger.warning("Interrupted by user")
        print("Interrupted; inspect Git status before retrying.", file=sys.stderr)
        return 130
    except Exception as exc:
        if logger:
            # Do not log raw paths, Git stderr, authentication diagnostics or secrets.
            logger.error("Command failed (%s)", type(exc).__name__)
        print("Error: " + redact(str(exc)), file=sys.stderr)
        if logger:
            print("CorrelationID: " + logger.extra["correlation_id"], file=sys.stderr)
        return 1
    finally:
        if logger:
            for handler in list(logger.logger.handlers):
                handler.close()
                logger.logger.removeHandler(handler)
