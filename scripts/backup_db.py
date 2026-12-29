"""Back up the database. Safe while the app is running.

Run from the project root: uv run python -m scripts.backup_db
"""

import sqlite3
from contextlib import closing
from datetime import datetime

from app.config import DATA_DIR, DB_PATH

BACKUP_DIR = DATA_DIR / "backups"
KEEP_LAST = 14


def backup_database() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"No database found at {DB_PATH}")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"{DB_PATH.stem}_{datetime.now():%Y%m%d_%H%M%S}.db"

    # SQLite's backup API, because copying the file mid-write can corrupt the copy.
    with closing(sqlite3.connect(DB_PATH)) as source, closing(sqlite3.connect(target)) as dest:
        source.backup(dest)
    print(f"Backed up to {target}")

    for old in sorted(BACKUP_DIR.glob(f"{DB_PATH.stem}_*.db"))[:-KEEP_LAST]:
        old.unlink()


if __name__ == "__main__":
    backup_database()
