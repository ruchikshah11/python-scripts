"""Logging setup with rotating log files."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

def get_logger(base_dir: Path) -> logging.Logger:
    log_dir = Path(base_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("smart_file_organizer")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(log_dir / "organizer.log", maxBytes=1_000_000,
                                      backupCount=7, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
        logger.addHandler(handler)
    return logger
