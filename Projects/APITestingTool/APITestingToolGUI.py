"""SYNOPSIS: Desktop API workspace launcher.
DESCRIPTION: Open the graphical API testing application.
EXAMPLE: python APITestingToolGUI.py
NOTES: Tkinter and a graphical desktop are required.
"""
import sys
from api_testing_tool.cli import main
if __name__=="__main__":
    raise SystemExit(main(["gui"]+sys.argv[1:]))
