"""SYNOPSIS: Package CLI launcher.
DESCRIPTION: Run the API workspace through module invocation.
EXAMPLE: python -m api_testing_tool --help
NOTES: Run from the project directory.
"""
from .cli import main
if __name__=="__main__":
    raise SystemExit(main())
