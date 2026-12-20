"""Safe file organization with dry-run support and collision handling."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import shutil
from config import category_for
from logger_setup import get_logger

def unique_destination(destination: Path) -> Path:
    """Return a non-existing path by appending _1, _2, ... before suffix."""
    if not destination.exists():
        return destination
    counter = 1
    while True:
        candidate = destination.with_name(f"{destination.stem}_{counter}{destination.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1

def organize_directory(directory: Path, *, apply: bool = False,
                       recursive: bool = False, by_date: bool = True) -> list[dict]:
    directory = Path(directory).expanduser().resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")
    logger = get_logger(directory)
    iterator = directory.rglob("*") if recursive else directory.iterdir()
    # Snapshot first; never reorganize files created as destination folders during this run.
    candidates = [p for p in iterator if p.is_file() and not any(
        part.lower() in {"logs", "reports"} for part in p.relative_to(directory).parts[:-1]
    )]
    results = []
    for source in candidates:
        category = category_for(source)
        target_dir = directory / category
        if by_date:
            modified = datetime.fromtimestamp(source.stat().st_mtime)
            target_dir = target_dir / f"{modified.year:04d}" / f"{modified.month:02d}"
        destination = unique_destination(target_dir / source.name)
        moved = False
        try:
            if apply:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
                moved = True
                logger.info("Moved %s -> %s", source, destination)
            else:
                logger.info("DRY RUN %s -> %s", source, destination)
            results.append({"source": str(source), "destination": str(destination), "category": category, "moved": moved})
        except OSError as exc:
            logger.exception("Could not move %s", source)
            results.append({"source": str(source), "destination": str(destination), "category": category,
                            "moved": False, "error": str(exc)})
    return results
