from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.node_sources import parse_share_links
from app.schemas import ServicePublic


def make_v2rayn_db(path: Path, secret: str) -> None:
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE ProfileItem(
            IndexId TEXT, Remarks TEXT, ConfigType INTEGER, Address TEXT, Port INTEGER,
            Password TEXT, Network TEXT, StreamSecurity TEXT, Sni TEXT,
            ProtoExtra TEXT, TransportExtra TEXT
        )
        """
    )
    connection.execute(
        "INSERT INTO ProfileItem VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            "node-1",
            "日本Z05 | 下载专用 | x0.01",
            1,
            "jp05.example.test",
            443,
            secret,
            "raw",
            "",
            "",
            json.dumps({"AlterId": "1", "VmessSecurity": "auto"}),
            json.dumps({"RawHeaderType": "none"}),
        ),
    )
    connection.commit()
    connection.close()


def test_v2rayn_subscription_to_node_to_service(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:
    secret = "11111111-2222-3333-4444-555555555555"
    database = tmp_path / "guiNDB.db"
    make_v2rayn_db(database, secret)
    monkeypatch.setenv("PROXYDECK_XRAY_PATH", sys.executable)

    created = auth_client.post(
        "/api/proxy-subscriptions",
        json={
            "name": "本机 v2rayN",
            "kind": "local_v2rayn",
            "location": str(database),
            "autoRefresh": False,
        },
    )
    assert created.status_code == 201, created.text
    subscription = created.json()
    assert "guiNDB.db" in subscription["maskedLocation"]

    refreshed = auth_client.post(f"/api/proxy-subscriptions/{subscription['id']}/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["nodeCount"] == 1
    assert refreshed.json()["lastStatus"] == "success"

    nodes = auth_client.get(f"/api/proxy-nodes?subscriptionId={subscription['id']}").json()
    assert len(nodes) == 1
    node = nodes[0]
    assert node["remark"].startswith("日本Z05")
    assert node["protocol"] == "vmess"
    assert node["multiplier"] == 0.01
    assert "下载" in node["tags"]
    assert "jp05.example.test" not in json.dumps(nodes)
    assert secret not in json.dumps(nodes)

    service = auth_client.post(
        f"/api/proxy-nodes/{node['id']}/service",
        json={"name": "z05-test", "port": 10822, "start": False},
    )
    assert service.status_code == 201, service.text
    data = service.json()
    assert data["proxyNodeId"] == node["id"]
    assert data["status"] == "stopped"
    assert data["args"][0] == "-c"
    generated = Path(data["args"][1])
    assert generated.is_file() and generated.stat().st_size > 0
    config = json.loads(generated.read_text())
    assert config["inbounds"][0]["port"] == 10822
    assert config["outbounds"][0]["protocol"] == "vmess"
    assert secret not in auth_client.get("/api/events").text

    start_mock = AsyncMock(return_value=ServicePublic.model_validate(data))
    monkeypatch.setattr(auth_client.app.state.proxy_nodes.services, "start_service", start_mock)
    started = auth_client.post(
        f"/api/proxy-nodes/{node['id']}/service",
        json={"name": "z05-start-test", "port": 10823, "start": True},
    )
    assert started.status_code == 201, started.text
    assert start_mock.await_count == 1


def test_clash_yaml_subscription_and_share_links(auth_client: TestClient, tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        "\n".join(
            [
                "proxies:",
                "  - name: HK-Test",
                "    type: ss",
                "    server: hk.example.test",
                "    port: 8388",
                "    cipher: aes-256-gcm",
                "    password: not-visible",
            ]
        ),
        encoding="utf-8",
    )
    created = auth_client.post(
        "/api/proxy-subscriptions",
        json={"name": "Clash 本地", "kind": "local_clash", "location": str(config)},
    )
    assert created.status_code == 201
    refreshed = auth_client.post(f"/api/proxy-subscriptions/{created.json()['id']}/refresh")
    assert refreshed.status_code == 200
    nodes = auth_client.get("/api/proxy-nodes?tag=下载").json()
    assert nodes == []
    all_nodes = auth_client.get("/api/proxy-nodes").json()
    assert len(all_nodes) == 1
    assert all_nodes[0]["protocol"] == "shadowsocks"
    assert "not-visible" not in json.dumps(all_nodes)


def test_vmess_share_link_parser_masks_remark_and_tags() -> None:
    raw = json.dumps(
        {"ps": "日本Z05 | 下载专用 | x0.01", "add": "jp05.example.test", "port": "443", "id": "u", "aid": "0", "scy": "auto", "net": "raw"},
        ensure_ascii=False,
    )
    import base64

    line = "vmess://" + base64.b64encode(raw.encode()).decode()
    nodes = parse_share_links(line, 1)
    assert len(nodes) == 1
    assert nodes[0]["protocol"] == "vmess"
    assert nodes[0]["multiplier"] == 0.01
    assert nodes[0]["masked_address"] == "jp05***test"
