# Smart File Organizer

An advanced, cross-platform Python utility with both a command-line interface (CLI) and a Tkinter desktop GUI. It organizes files by type, detects exact duplicates using SHA-256, identifies large files, and exports CSV/JSON inventory reports.

## Features

- **Safe preview:** organization is a dry-run by default; files are not moved until `--apply` is supplied.
- **File classification:** images, documents, spreadsheets, presentations, videos, audio, archives, code, executables, and others.
- **Optional date grouping:** files can be grouped by modification year/month.
- **Collision-safe moves:** existing filenames are preserved; new names receive `_1`, `_2`, etc.
- **Duplicate detection:** size pre-filter followed by streaming SHA-256 hashing.
- **Inventory reports:** timestamped CSV and JSON output.
- **Large-file detection:** configurable threshold in CLI.
- **Rotating logs:** log file with bounded size and seven backups.
- **Desktop GUI:** preview, organize, scan/export, and duplicate search.
- **No third-party dependencies:** uses the Python standard library.

## Requirements

- Python 3.10 or newer recommended.
- Tkinter for the desktop GUI (usually included with standard Windows Python installations).

## Setup

```bash
git clone https://github.com/ruchikshah11/python-scripts.git
cd python-scripts
```

Copy the `SmartFileOrganizer` folder into your repository, then:

```bash
cd SmartFileOrganizer
python --version
```

No `pip install` is required.

## Run the GUI

```bash
python main.py
```

Or explicitly:

```bash
python main.py gui
```

## CLI usage

### Preview organization (recommended first)

```bash
python main.py organize "D:\Downloads"
```

This only prints proposed moves.

### Actually move files

```bash
python main.py organize "D:\Downloads" --apply
```

### Include nested folders

```bash
python main.py organize "D:\Downloads" --recursive
```

### Disable year/month folders

```bash
python main.py organize "D:\Downloads" --apply --no-date
```

### Scan and export inventory

```bash
python main.py scan "D:\Downloads" --reports
```

Set a custom large-file threshold (in MB):

```bash
python main.py scan "D:\Downloads" --large-mb 250 --reports
```

### Find duplicate files

```bash
python main.py duplicates "D:\Downloads"
python main.py duplicates "D:\Downloads" --reports
```

Reports are written under the selected folder's `organizer_reports` directory for CLI commands. The GUI writes scan reports under `reports`.

## Project structure

```text
SmartFileOrganizer/
├── main.py
├── config.py
├── organizer.py
├── file_scanner.py
├── report_generator.py
├── logger_setup.py
├── gui.py
├── requirements.txt
├── README.md
└── logs/                 # created automatically
```

## Safety notes

1. Run a preview before moving files.
2. Test on a temporary folder with copies before using important data.
3. The organizer does not delete files.
4. Duplicate detection reports files only; it does not delete them.
5. Recursive organization can move files from nested directories into category folders. Use it only when that behavior is intended.
6. Do not run organization against system folders or application installation directories.

## Example output

```text
DRY RUN: D:\Downloads\invoice.pdf -> D:\Downloads\Documents\2026\12\invoice.pdf
DRY RUN: D:\Downloads\holiday.jpg -> D:\Downloads\Images\2026\12\holiday.jpg

Files processed: 2
Dry-run only. Add --apply to move files.
```

## Future enhancements

- Undo manifest for restoring moved files.
- Configurable extension mapping through JSON.
- Exclusion patterns and maximum file-size controls.
- Unit tests and CI workflow.
- Optional database-backed file history.

## License

MIT License. Add a `LICENSE` file if you want to publish this project under MIT terms.
