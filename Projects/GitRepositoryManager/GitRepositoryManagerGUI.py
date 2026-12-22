"""SYNOPSIS: Git Repository Manager GUI launcher.
DESCRIPTION: Start the Tkinter application; arguments are forwarded to GUI mode.
EXAMPLE: python GitRepositoryManagerGUI.py --root "D:/Projects/Git"
NOTES: Tkinter must be available; CLI global flags use the main launcher.
"""
import sys
from git_repository_manager.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["gui"] + sys.argv[1:]))
