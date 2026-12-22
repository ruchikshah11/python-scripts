"""SYNOPSIS: Configure daily logs and correlation identifiers.
DESCRIPTION: Write dated log files and retain the most recent seven days.
EXAMPLE: logger = setup_logging(Path("Logs"))
NOTES: Git output and credential values are not written to logs.
"""
import logging
import uuid
from datetime import date, timedelta
from pathlib import Path


class DailyFileHandler(logging.Handler):
    """Switch log files at local midnight; prune only this app's dated logs."""

    def __init__(self, directory):
        super().__init__()
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.day = None
        self.stream = None
        self._rotate()

    def _rotate(self):
        today = date.today()
        if today == self.day:
            return
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.stream = (self.directory / ("GitRepositoryManager-" + today.isoformat() + ".log")).open(
            "a", encoding="utf-8"
        )
        self.day = today
        for candidate in self.directory.glob("GitRepositoryManager-????-??-??.log"):
            try:
                stamp = date.fromisoformat(candidate.stem.rsplit("GitRepositoryManager-", 1)[1])
                if stamp < today - timedelta(days=6):
                    candidate.unlink()
            except (ValueError, OSError):
                # A locked log must not prevent repository operations.
                pass

    def emit(self, record):
        try:
            self._rotate()
            self.stream.write(self.format(record) + "\n")
            self.stream.flush()
        except Exception:
            self.handleError(record)

    def close(self):
        self.acquire()
        try:
            if self.stream:
                self.stream.close()
                self.stream = None
            super().close()
        finally:
            self.release()


def setup_logging(directory, verbose=False):
    """Return a unique per-run LoggerAdapter; all worker threads share its ID."""
    correlation_id = uuid.uuid4().hex
    logger = logging.getLogger("git_repository_manager." + correlation_id)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False
    handler = DailyFileHandler(directory)
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | CorrelationID=%(correlation_id)s | %(message)s"
    ))
    logger.addHandler(handler)
    return logging.LoggerAdapter(logger, {"correlation_id": correlation_id})
