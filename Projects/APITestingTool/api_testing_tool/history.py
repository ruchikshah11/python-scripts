"""SYNOPSIS: Metadata-only SQLite request history.
DESCRIPTION: Store timing, status and check outcome without request or response bodies.
EXAMPLE: History(Path("Data/history.sqlite3")).list()
NOTES: Local origins and request names may still be private.
"""
import sqlite3
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path


class History:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, name TEXT NOT NULL,
                method TEXT NOT NULL, origin TEXT NOT NULL, status INTEGER,
                elapsed_ms REAL, bytes INTEGER, passed INTEGER NOT NULL, iteration INTEGER NOT NULL,
                correlation_id TEXT NOT NULL
            )""")

    def _connect(self):
        return sqlite3.connect(str(self.path),timeout=5)

    def add(self,result,correlation_id):
        s=result.summary()
        with closing(self._connect()) as conn, conn:
            conn.execute("INSERT INTO history(timestamp,name,method,origin,status,elapsed_ms,bytes,passed,iteration,correlation_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (datetime.now(timezone.utc).isoformat(timespec="seconds"),s["name"],s["method"],s["origin"],
                          s["status"],s["elapsed_ms"],s["bytes"],int(s["passed"]),s["iteration"],correlation_id))
            # Bound history to 5000 newest rows.
            conn.execute("DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT 5000)")

    def list(self,limit=100):
        if not 1<=limit<=5000: raise ValueError("History limit must be between 1 and 5000.")
        with closing(self._connect()) as conn, conn:
            conn.row_factory=sqlite3.Row
            return [dict(r) for r in conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?",(limit,))]

    def clear(self):
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM history")
