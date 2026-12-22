"""SYNOPSIS: Module launcher.
DESCRIPTION: Run the same CLI using Python module invocation.
EXAMPLE: python -m git_repository_manager --help
NOTES: Run from the project directory.
"""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
