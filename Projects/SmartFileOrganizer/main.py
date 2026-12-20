"""Smart File Organizer: command-line and desktop entry point."""
from __future__ import annotations
import argparse
from pathlib import Path
from organizer import organize_directory
from file_scanner import scan_directory, find_duplicates
from report_generator import write_reports
from gui import launch_gui

def build_parser():
    parser = argparse.ArgumentParser(description="Organize files, find duplicates, and generate reports.")
    sub = parser.add_subparsers(dest="command")
    org = sub.add_parser("organize", help="Organize files into folders by type")
    org.add_argument("directory", type=Path)
    org.add_argument("--apply", action="store_true", help="Actually move files (default is dry-run)")
    org.add_argument("--recursive", action="store_true", help="Include nested folders")
    org.add_argument("--no-date", action="store_true", help="Do not create year/month subfolders")
    scan = sub.add_parser("scan", help="Scan files and optionally export reports")
    scan.add_argument("directory", type=Path)
    scan.add_argument("--large-mb", type=float, default=100.0)
    scan.add_argument("--reports", action="store_true", help="Write CSV and JSON reports")
    dup = sub.add_parser("duplicates", help="Find duplicate files using SHA-256")
    dup.add_argument("directory", type=Path)
    dup.add_argument("--reports", action="store_true")
    sub.add_parser("gui", help="Launch desktop interface")
    return parser

def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "gui" or args.command is None:
        launch_gui()
    elif args.command == "organize":
        results = organize_directory(args.directory, apply=args.apply,
                                     recursive=args.recursive, by_date=not args.no_date)
        for item in results:
            status = "MOVED" if item["moved"] else "DRY RUN"
            print(f'{status}: {item["source"]} -> {item["destination"]}')
        print(f"\nFiles processed: {len(results)}")
        print("Dry-run only. Add --apply to move files." if not args.apply else "Organization complete.")
    elif args.command == "scan":
        records = scan_directory(args.directory, large_file_mb=args.large_mb)
        print(f"Scanned {len(records)} files; large files: {sum(r['is_large'] for r in records)}")
        if args.reports:
            print("Reports:", *write_reports(records, args.directory / "organizer_reports"), sep="\n")
    elif args.command == "duplicates":
        groups = find_duplicates(args.directory)
        print(f"Duplicate groups found: {len(groups)}")
        for index, group in enumerate(groups, 1):
            print(f"\nGroup {index} ({len(group)} files):")
            for path in group:
                print("  ", path)
        if args.reports:
            flat = [{"group": i, "path": str(p)} for i, group in enumerate(groups, 1) for p in group]
            print("Reports:", *write_reports(flat, args.directory / "organizer_reports", prefix="duplicates"), sep="\n")

if __name__ == "__main__":
    main()
