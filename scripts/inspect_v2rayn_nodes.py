#!/usr/bin/env python3
"""Read-only inspector for v2rayN node remarks; never prints addresses or secrets."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def find_remarks(database: Path, keywords: tuple[str, ...]) -> int:
    if not database.is_file():
        print(f"database not found: {database}")
        return 2
    connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]
        print("tables:", ", ".join(tables))
        matched = 0
        for table in tables:
            columns = [
                row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')
            ]
            remark_columns = [
                column
                for column in columns
                if any(word in column.lower() for word in ("remark", "name", "tag"))
            ]
            if not remark_columns:
                continue
            conditions = [
                f'CAST("{column}" AS TEXT) LIKE ?'
                for column in remark_columns
                for _ in keywords
            ]
            params = [f"%{word}%" for _ in remark_columns for word in keywords]
            select = ", ".join(f'"{column}"' for column in remark_columns)
            rows = connection.execute(
                f'SELECT {select} FROM "{table}" WHERE ' + " OR ".join(conditions),
                params,
            ).fetchall()
            if not rows:
                continue
            matched += len(rows)
            print(f"{table} columns={remark_columns} matches={len(rows)}")
            for row in rows[:40]:
                print("  ", row)
        print("total matches:", matched)
        return 0
    finally:
        connection.close()


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: inspect_v2rayn_nodes.py <guiNDB.db> [keyword ...]")
        return 2
    database = Path(sys.argv[1]).expanduser().resolve()
    keywords = tuple(sys.argv[2:]) or ("Z05", "Z06")
    return find_remarks(database, keywords)


if __name__ == "__main__":
    raise SystemExit(main())
