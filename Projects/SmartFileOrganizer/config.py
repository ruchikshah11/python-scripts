"""Central configuration for file categories and application behavior."""
from pathlib import Path

CATEGORY_MAP = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".svg", ".heic"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods"},
    "Presentations": {".ppt", ".pptx", ".odp"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm"},
    "Audio": {".mp3", ".wav", ".aac", ".flac", ".m4a", ".ogg"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".java", ".cpp", ".cs", ".json", ".xml", ".yml", ".yaml"},
    "Executables": {".exe", ".msi", ".bat", ".sh", ".app"},
}
DEFAULT_CATEGORY = "Others"
LOG_DIR_NAME = "logs"
REPORT_DIR_NAME = "reports"

def category_for(path: Path) -> str:
    suffix = path.suffix.lower()
    for category, extensions in CATEGORY_MAP.items():
        if suffix in extensions:
            return category
    return DEFAULT_CATEGORY
