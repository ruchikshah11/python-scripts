"""SYNOPSIS: Export repository inventory.
DESCRIPTION: Export JSON or spreadsheet-safe CSV without overwriting files.
EXAMPLE: write_report(results, Path("inventory.csv"), "csv")
NOTES: Reports contain local paths and branch names; review before sharing.
"""
import csv
import json
from dataclasses import asdict
from pathlib import Path


FIELDS = ["name", "path", "branch", "state", "commit", "upstream", "ahead", "behind",
          "staged", "unstaged", "untracked", "conflicts", "error"]


def summary(repo):
    return {key: getattr(repo, key) for key in FIELDS}


def safe_csv(value):
    if isinstance(value, str) and (value.lstrip().startswith(("=", "+", "-", "@"))
                                   or value.startswith(("\t", "\r", "\n"))):
        return "'" + value
    return value


def write_report(repos, path, format_name):
    path = Path(path).expanduser()
    if format_name not in ("json", "csv"):
        raise ValueError("Report format must be json or csv.")
    # Exclusive creation prevents accidental overwrites, including existing symlinks.
    stream = path.open("x", encoding="utf-8-sig" if format_name == "csv" else "utf-8", newline="")
    try:
        with stream:
            if format_name == "json":
                json.dump([dict(asdict(r), **summary(r)) for r in repos], stream,
                          indent=2, ensure_ascii=False)
                stream.write("\n")
            else:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows({k: safe_csv(v) for k, v in summary(r).items()} for r in repos)
    except BaseException:
        # Remove only our newly created incomplete report.
        try:
            path.unlink()
        except OSError:
            pass
        raise
    return path.resolve()
