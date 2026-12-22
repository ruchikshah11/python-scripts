"""SYNOPSIS: Git Repository Manager CLI launcher.
DESCRIPTION: Start the standalone CLI and optionally the desktop application.
EXAMPLE: python GitRepositoryManager.py --help
NOTES: Requires Python 3.8+ and Git 2.23+.
"""
from git_repository_manager.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
