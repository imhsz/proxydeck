#!/usr/bin/env python3
"""Benchmark proxy nodes from ProxyDeck with temporary managed services."""

from __future__ import annotations

import os
import socket
import statistics
import sys
import time

import httpx

BASE = "http://127.0.0.1:8765"
URL = "https://www.google.com/generate_204"
RUNS = 3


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
        print("PROXYDECK_PASSWORD missing", file=sys.stderr)
        return 2
    with httpx.Client(
        base_url=BASE,
        trust_env=False,
        timeout=35,
        headers={"X-Requested-With": "XMLHttpRequest"},
    ) as client:
        login = client.post(
            "/api/auth/login",
            json={"username": os.getenv("PROXYDECK_USERNAME", "admin"), "password": credential},
        )
        if login.status_code != 200:
            print(f"login failed {login.status_code}", file=sys.stderr)
            return 1
        response = client.get("/api/proxy-nodes", params={"query": "日本"})
        if response.status_code != 200:
            print(f"node list failed {response.status_code}", file=sys.stderr)
            return 1
        nodes = [item for item in response.json() if "日本" in item["remark"]]
        results: list[dict] = []
        for index, node in enumerate(nodes):
            port = 12100 + index
            while not port_free(port):
                port += 1
            service_id = None
            latencies: list[float] = []
            statuses: list[str] = []
            try:
                created = client.post(
                    f"/api/proxy-nodes/{node['id']}/service",
                    json={
                        "name": f"bench-jp-{node['id']}",
                        "port": port,
                        "healthCheck": "none",
                        "autoRestart": False,
                        "start": True,
                    },
                )
                if created.status_code != 201:
                    statuses.append(f"create={created.status_code}")
                    continue
                service_id = created.json()["id"]
                for _ in range(RUNS):
                    started = time.perf_counter()
                    try:
                        probe = httpx.get(
                            URL,
                            proxy=f"http://127.0.0.1:{port}",
                            trust_env=False,
                            timeout=8,
                        )
                        latencies.append((time.perf_counter() - started) * 1000)
                        statuses.append(str(probe.status_code))
                    except httpx.HTTPError as exc:
                        latencies.append(8000.0)
                        statuses.append(type(exc).__name__[:12])
                results.append(
                    {
                        "id": node["id"],
                        "remark": node["remark"],
                        "protocol": node["protocol"],
                        "min_ms": min(latencies),
                        "avg_ms": statistics.mean(latencies),
                        "statuses": statuses,
                    }
                )
            finally:
                if service_id:
                    client.post(f"/api/services/{service_id}/stop")
                    client.request("DELETE", f"/api/services/{service_id}")
        results.sort(key=lambda item: item["avg_ms"])
        print("RESULT\tID\t节点\t协议\t最小ms\t平均ms\t状态")
        for item in results:
            print(
                f"RESULT\t{item['id']}\t{item['remark']}\t{item['protocol']}\t"
                f"{item['min_ms']:.0f}\t{item['avg_ms']:.0f}\t{','.join(item['statuses'])}"
            )
        print(f"SUMMARY tested={len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
