"""The app's database (SQLite): remembers which stories were shown, so they do not repeat."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "data" / "history.sqlite"


def _open(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=MEMORY")
    con.execute("""CREATE TABLE IF NOT EXISTS shown (
        day TEXT NOT NULL, section TEXT NOT NULL, title TEXT NOT NULL,
        original_title TEXT NOT NULL, url TEXT NOT NULL, source TEXT,
        PRIMARY KEY (day, url))""")
    return con


def titles_before(day: str, days: int = 14, path: Path = DB) -> list[str]:
    """Headlines shown in the last `days` days, not counting today."""
    with closing(_open(path)) as con:
        rows = con.execute(
            "SELECT original_title FROM shown WHERE day < ? AND day >= date(?, ?)",
            (day, day, f"-{int(days)} days")).fetchall()
    return [r[0] for r in rows]


def save(day: str, stories: list[dict], path: Path = DB) -> None:
    with closing(_open(path)) as con, con:
        con.execute("DELETE FROM shown WHERE day = ?", (day,))
        con.executemany(
            "INSERT OR REPLACE INTO shown VALUES (?,?,?,?,?,?)",
            [(day, s["section"], s["title"], s["original_title"], s["url"], s["source"]) for s in stories])
