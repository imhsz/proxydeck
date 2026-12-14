#!/usr/bin/env python3
"""Build a standalone xray HTTP-inbound config from an exact v2rayN profile.

The script reads the v2rayN SQLite database read-only, copies the selected VMess
outbound into a separate config, and never prints addresses, UUIDs or passwords.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any


def load_profile(database: Path, remark: str) -> dict[str, Any]:
    connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    try:
        columns = [row[1] for row in connection.execute('PRAGMA table_info("ProfileItem")')]
        select = ", ".join(f'"{column}"' for column in columns)
        row = connection.execute(
            f'SELECT {select} FROM "ProfileItem" WHERE "Remarks" = ?', (remark,)
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        raise ValueError("节点备注不存在")
    return dict(zip(columns, row))


def parse_json_field(value: Any) -> dict[str, Any]:
    if not isinstance(value, str) or not value.strip():
        return {}
    parsed = json.loads(value)
    return parsed if isinstance(parsed, dict) else {}


def build_shadowsocks_config(profile: dict[str, Any], listen_port: int, proto_extra: dict[str, Any]) -> dict[str, Any]:
    address = str(profile.get("Address") or "").strip()
    port = int(profile.get("Port") or 0)
    method = str(proto_extra.get("SsMethod") or profile.get("Security") or "").strip()
    credential = str(profile.get("Password") or "").strip()
    if not address or not method or not credential or not 1 <= port <= 65535:
        raise ValueError("Shadowsocks 节点配置不完整")
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {
                "tag": "download-in",
                "listen": "127.0.0.1",
                "port": listen_port,
                "protocol": "http",
                "settings": {"auth": "noauth", "udp": False},
            }
        ],
        "outbounds": [
            {
                "tag": "download-node",
                "protocol": "shadowsocks",
                "settings": {
                    "address": address,
                    "port": port,
                    "level": 0,
                    "method": method,
                    "ota": False,
                    "password": credential,
                },
                "streamSettings": {"network": "raw", "security": "none"},
            }
        ],
        "routing": {
            "rules": [{"type": "field", "inboundTag": ["download-in"], "outboundTag": "download-node"}]
        },
    }


def build_config(profile: dict[str, Any], listen_port: int) -> dict[str, Any]:
    proto_extra = parse_json_field(profile.get("ProtoExtra"))
    if profile.get("ConfigType") == 3:
        return build_shadowsocks_config(profile, listen_port, proto_extra)
    if profile.get("ConfigType") != 1:
        raise ValueError("仅支持 v2rayN ConfigType=1 的 VMess 节点")
    if str(profile.get("Network") or "raw").lower() != "raw":
        raise ValueError("下载节点必须使用 raw 传输")
    if str(profile.get("StreamSecurity") or "").lower() not in {"", "none"}:
        raise ValueError("下载节点配置要求无 TLS")
    proto_extra = parse_json_field(profile.get("ProtoExtra"))
    transport_extra = parse_json_field(profile.get("TransportExtra"))
    address = str(profile.get("Address") or "").strip()
    # v2rayN stores VMess UUID in Id or, for some profiles, in Password.
    user_id = str(profile.get("Id") or profile.get("Password") or "").strip()
    port = int(profile.get("Port") or 0)
    if not address or not user_id or not 1 <= port <= 65535 or len(user_id) != 36:
        raise ValueError("节点配置缺少有效地址、端口或 UUID")
    header = str(transport_extra.get("RawHeaderType") or profile.get("HeaderType") or "none")
    security = str(
        proto_extra.get("VmessSecurity") or profile.get("Security") or "auto"
    )
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {
                "tag": "download-in",
                "listen": "127.0.0.1",
                "port": listen_port,
                "protocol": "http",
                "settings": {"auth": "noauth", "udp": False},
            }
        ],
        "outbounds": [
            {
                "tag": "download-node",
                "protocol": "vmess",
                "settings": {
                    "vnext": [
                        {
                            "address": address,
                            "port": port,
                            "users": [
                                {
                                    "id": user_id,
                                    "alterId": int(proto_extra.get("AlterId") or profile.get("AlterId") or 0),
                                    "security": security,
                                }
                            ],
                        }
                    ]
                },
                "streamSettings": {
                    "network": "raw",
                    "security": "none",
                    "rawSettings": {"header": {"type": header}},
                },
            }
        ],
        "routing": {
            "rules": [{"type": "field", "inboundTag": ["download-in"], "outboundTag": "download-node"}]
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="v2rayN guiNDB.db 路径")
    parser.add_argument("--remark", required=True, help="精确节点备注")
    parser.add_argument("--port", type=int, required=True, help="本地 HTTP 代理监听端口")
    parser.add_argument("--output", required=True, help="输出配置路径，不会打印内容")
    args = parser.parse_args()
    try:
        profile = load_profile(Path(args.db).expanduser().resolve(), args.remark)
        config = build_config(profile, args.port)
        output = Path(args.output).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.chmod(output, 0o600)
        print(f"config written: {output} (mode 0600), listen 127.0.0.1:{args.port}")
        return 0
    except (ValueError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
