#!/usr/bin/env python3
"""Query exit IP geolocation through temporary services for working Japan nodes."""

from __future__ import annotations

import os
import socket
import sys

import httpx

BASE = "http://127.0.0.1:8765"
WORKING_IDS = [94, 103, 92, 105, 90, 102, 104, 100, 96, 74]


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def main() -> int:
    credential = os.getenv("PROXYDECK_PASSWORD")
    if not credential:
        return 2
    with httpx.Client(
        base_url=BASE, trust_env=False, timeout=35,
        headers={"X-Requested-With": "XMLHttpRequest"},
    ) as client:
        login = client.post(
            "/api/auth/login",
            json={"username": os.getenv("PROXYDECK_USERNAME", "admin"), "password": credential},
        )
        if login.status_code != 200:
            return 1
        nodes = {item["id"]: item for item in client.get("/api/proxy-nodes?query=日本").json()}
        print("ID\t节点\t出口IP\t地区\t运营商")
        for index, node_id in enumerate(WORKING_IDS):
            node = nodes.get(node_id)
            if not node:
                continue
            port = 12200 + index
            while not port_free(port):
                port += 1
            service_id = None
            try:
                created = client.post(
                    f"/api/proxy-nodes/{node_id}/service",
                    json={
                        "name": f"geo-jp-{node_id}",
                        "port": port,
                        "healthCheck": "none",
                        "autoRestart": False,
                        "start": True,
                    },
                )
                if created.status_code != 201:
                    print(f"{node_id}\t{node['remark']}\t?\tCREATE_{created.status_code}\t?")
                    continue
                service_id = created.json()["id"]
                response = httpx.get(
                    "https://ipwho.is/",
                    proxy=f"http://127.0.0.1:{port}",
                    trust_env=False,
                    timeout=15,
                )
                data = response.json()
                place = "/".join(str(data.get(key) or "?") for key in ("country", "region", "city"))
                org = (data.get("connection") or {}).get("org") or (data.get("connection") or {}).get("isp") or "?"
                print(
                    f"{node_id}\t{node['remark']}\t{data.get('ip')}\t{place}\t{org}"
                )
            except httpx.HTTPError as exc:
                print(f"{node_id}\t{node['remark']}\t?\t{type(exc).__name__}\t?")
            finally:
                if service_id:
                    client.post(f"/api/services/{service_id}/stop")
                    client.request("DELETE", f"/api/services/{service_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
