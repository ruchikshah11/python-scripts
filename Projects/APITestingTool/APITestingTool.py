"""SYNOPSIS: API Testing Tool CLI launcher.
DESCRIPTION: Run HTTP requests or launch the desktop workspace.
EXAMPLE: python APITestingTool.py --help
NOTES: Python 3.8+.
"""
from api_testing_tool.cli import main
if __name__=="__main__":
    raise SystemExit(main())
