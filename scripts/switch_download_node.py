#!/usr/bin/env python3
"""Reconfigure one ProxyDeck-managed xray service to a v2rayN node and verify egress."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import socket
import sys
import time

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build_download_proxy_config import build_config, load_profile  # noqa: E402


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--remark", required=True)
    parser.add_argument("--service-id", type=int, required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--port", type=int, default=10819)
    parser.add_argument("--no-test", action="store_true", help="只配置并启动，不执行出网测试")
    args = parser.parse_args()

    credential = os.getenv("PROXYDECK_PASSWORD")
    if not credential:
        print("missing PROXYDECK_PASSWORD", file=sys.stderr)
        return 2
    config_path = pathlib.Path(args.config).expanduser().resolve()
    config = build_config(load_profile(pathlib.Path(args.db).expanduser().resolve(), args.remark), args.port)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.chmod(config_path, 0o600)

    base = "http://127.0.0.1:8765"
    client = httpx.Client(
        base_url=base,
        trust_env=False,
        timeout=30,
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    login = client.post("/api/auth/login", json={"username": os.getenv("PROXYDECK_USERNAME", "admin"), "password": credential})
    if login.status_code != 200:
        print(f"login failed: {login.status_code}", file=sys.stderr)
        return 1
    sid = args.service_id
    stop = client.post(f"/api/services/{sid}/stop")
    if stop.status_code not in {200, 404}:
        print(f"stop failed: {stop.status_code} {stop.text[:200]}", file=sys.stderr)
        return 1
    for _ in range(25):
        if port_free(args.port):
            break
        time.sleep(0.2)
    patch = client.patch(
        f"/api/services/{sid}",
        json={"name": args.name, "args": ["-c", str(config_path)], "port": args.port, "healthCheck": "tcp"},
    )
    if patch.status_code != 200:
        print(f"patch failed: {patch.status_code} {patch.text[:200]}", file=sys.stderr)
        return 1
    start = client.post(f"/api/services/{sid}/start")
    if start.status_code != 200:
        print(f"start failed: {start.status_code} {start.text[:200]}", file=sys.stderr)
        return 1
    if args.no_test:
        print(f"{args.name}: proxy {args.port} configured and started")
        return 0
    status = "ERR"
    try:
        response = httpx.get(
            "https://www.google.com/generate_204",
            proxy=f"http://127.0.0.1:{args.port}",
            trust_env=False,
            timeout=15,
        )
        status = str(response.status_code)
    except httpx.HTTPError:
        pass
    print(f"{args.name}: proxy {args.port} -> {status}")
    return 0 if status.startswith("2") else 1


if __name__ == "__main__":
    raise SystemExit(main())
