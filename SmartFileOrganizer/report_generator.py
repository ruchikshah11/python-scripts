"""Export scan or duplicate results to timestamped CSV and JSON files."""
from __future__ import annotations
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

def write_reports(records: list[dict], output_dir: Path, *, prefix: str = "file_inventory") -> list[Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = output_dir / f"{prefix}_{stamp}.csv"
    json_path = output_dir / f"{prefix}_{stamp}.json"
    normalized = []
    for record in records:
        normalized.append({k: (str(v) if isinstance(v, Path) else v) for k, v in record.items()})
    if normalized:
        fields = list(dict.fromkeys(key for row in normalized for key in row))
        with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(normalized)
    else:
        csv_path.write_text("No records found.\n", encoding="utf-8")
    with json_path.open("w", encoding="utf-8") as stream:
        json.dump({"generated_at": datetime.now(timezone.utc).isoformat(),
                   "record_count": len(normalized), "records": normalized},
                  stream, indent=2, ensure_ascii=False)
    return [csv_path, json_path]
