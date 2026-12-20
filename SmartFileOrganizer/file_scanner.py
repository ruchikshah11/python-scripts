"""File inventory, large-file detection, and SHA-256 duplicate detection."""
from __future__ import annotations
from pathlib import Path
import hashlib

def scan_directory(directory: Path, *, large_file_mb: float = 100.0) -> list[dict]:
    directory = Path(directory).expanduser().resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")
    threshold = large_file_mb * 1024 * 1024
    records = []
    for path in directory.rglob("*"):
        if not path.is_file():
            continue
        try:
            stat = path.stat()
            records.append({
                "path": str(path), "name": path.name, "extension": path.suffix.lower(),
                "size_bytes": stat.st_size, "modified": stat.st_mtime,
                "is_large": stat.st_size >= threshold
            })
        except OSError:
            continue
    return records

def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()

def find_duplicates(directory: Path) -> list[list[Path]]:
    """Group exact duplicate files; size filtering avoids hashing unique-sized files."""
    directory = Path(directory).expanduser().resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")
    by_size: dict[int, list[Path]] = {}
    for path in directory.rglob("*"):
        if path.is_file():
            try:
                by_size.setdefault(path.stat().st_size, []).append(path)
            except OSError:
                pass
    groups: dict[str, list[Path]] = {}
    for paths in by_size.values():
        if len(paths) < 2:
            continue
        for path in paths:
            try:
                groups.setdefault(sha256_file(path), []).append(path)
            except OSError:
                continue
    return [paths for paths in groups.values() if len(paths) > 1]
