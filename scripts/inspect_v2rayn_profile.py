#!/usr/bin/env python3
"""Print only schema/structure of one v2rayN profile, never secrets or addresses."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: inspect_v2rayn_profile.py <guiNDB.db> <exact-remark>")
        return 2
    database = Path(sys.argv[1]).expanduser().resolve()
    remark = sys.argv[2]
    connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    try:
        columns = [row[1] for row in connection.execute('PRAGMA table_info("ProfileItem")')]
        print("columns:", columns)
        placeholders = ",".join(f'"{column}"' for column in columns)
        row = connection.execute(
            f'SELECT {placeholders} FROM "ProfileItem" WHERE "Remarks" = ?', (remark,)
        ).fetchone()
        if row is None:
            print("profile not found")
            return 1
        data = dict(zip(columns, row))
        safe_fields = ("ConfigType", "Network", "Security", "StreamSecurity", "HeaderType", "CoreType")
        print("safe enums:", {field: data.get(field) for field in safe_fields})
        for column, value in data.items():
            if not isinstance(value, str) or not value.strip().startswith("{"):
                continue
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                continue
            print(f"--- {column} structure ---")
            print("keys:", list(parsed)[:30])
            if column == "ProtoExtra":
                print("proto values:", {key: parsed.get(key) for key in ("AlterId", "VmessSecurity")})
            if column == "TransportExtra":
                print("header type:", parsed.get("RawHeaderType"))
            outbounds = parsed.get("outbounds")
            if isinstance(outbounds, list):
                print("outbound protocols:", [item.get("protocol") or item.get("type") for item in outbounds[:10]])
            inbounds = parsed.get("inbounds")
            if isinstance(inbounds, list):
                print("inbound count:", len(inbounds))
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
