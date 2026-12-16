#!/usr/bin/env python3
"""Resolve working Japanese proxy nodes to IP/geolocation and check DNS drift."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from pathlib import Path

DB = Path("/Volumes/MAC-DATA/workspace/proxydeck/backend/data/proxydeck.db")
WORKING_IDS = {90, 92, 74, 94, 96, 100, 102, 103, 104, 105}


def dig_answer(host: str) -> tuple[str, str, str]:
    output = subprocess.run(
        ["dig", "+noall", "+answer", "A", host],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    ).stdout
    ttl = ""
    cname = ""
    address = ""
    for line in output.splitlines():
        parts = line.split()
        if "CNAME" in parts and len(parts) >= 5:
            ttl = parts[1]
            cname = parts[4].rstrip(".")
        if "IN" in parts and "A" in parts and len(parts) >= 5:
            ttl = ttl or parts[1]
            address = parts[4]
    return ttl, cname, address


def geo(ip: str) -> dict:
    output = subprocess.run(
        [
            "curl", "--proxy", "http://127.0.0.1:10818", "--max-time", "12", "-sS",
            f"https://ipinfo.io/{ip}/json",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    ).stdout
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return {"city": "?", "region": "?", "country": "?", "org": "?"}
    return {key: data.get(key) for key in ("city", "region", "country", "org")}


def main() -> None:
    connection = sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        "SELECT id,remark,raw_json FROM proxy_nodes WHERE remark LIKE '%日本%'"
    ).fetchall()
    connection.close()
    nodes = []
    for row in rows:
        if row["id"] not in WORKING_IDS:
            continue
        raw = json.loads(row["raw_json"])
        nodes.append((row["id"], row["remark"], raw["address"]))
    nodes.sort()
    first: dict[int, str] = {}
    print("ID\t节点\t域名\tIP\tTTL\t地区\t运营商\tCNAME")
    for node_id, remark, host in nodes:
        ttl, cname, ip = dig_answer(host)
        first[node_id] = ip
        location = geo(ip) if ip else {}
        place = "/".join(str(location.get(key) or "?") for key in ("country", "region", "city"))
        print(
            f"{node_id}\t{remark}\t{host}\t{ip or '?'}\t{ttl or '?'}\t"
            f"{place}\t{location.get('org') or '?'}\t{cname or '?'}"
        )
        time.sleep(0.4)
    print("DRIFT_CHECK")
    for node_id, remark, host in nodes:
        _, _, ip = dig_answer(host)
        print(f"{node_id}\t{remark}\t{first.get(node_id)}\t{ip}\t{'SAME' if ip == first.get(node_id) else 'CHANGED'}")


if __name__ == "__main__":
    main()
