from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.subscriptions import SubscriptionManager

from conftest import TEST_PASSWORD, login
from test_services_api import service_payload


def subscription_payload(**overrides):
    payload = {
        "name": "nodes",
        "url": "https://example.com/config.yaml?token=very-secret-token",
        "outputPath": "nested/config.yaml",
        "intervalSeconds": 60,
        "autoRefresh": False,
    }
    payload.update(overrides)
    return payload


def test_subscription_url_masking_and_path_security(auth_client: TestClient, tmp_path: Path) -> None:
    for url in [
        "ftp://example.com/file",
        "http://127.0.0.1/config?token=private-secret",
        "http://localhost/config",
        "http://169.254.1.1/config",
        "https://user:pass@example.com/config",
    ]:
        response = auth_client.post("/api/subscriptions", json=subscription_payload(url=url))
        assert response.status_code == 400
        assert "private-secret" not in response.text
        assert "pass" not in response.json()["detail"]

    response = auth_client.post(
        "/api/subscriptions", json=subscription_payload(outputPath=str(tmp_path / "outside"))
    )
    assert response.status_code == 400

    assert auth_client.post(
        "/api/subscriptions", json=subscription_payload(intervalSeconds=30)
    ).status_code == 422

    response = auth_client.post("/api/subscriptions", json=subscription_payload())
    assert response.status_code == 201, response.text
    subscription = response.json()
    assert subscription["maskedUrl"] == "https://example.com/…"
    assert "url" not in subscription
    assert "very-secret-token" not in response.text
    assert subscription["lastStatus"] == "idle"

    response = auth_client.patch(
        f"/api/subscriptions/{subscription['id']}", json={"name": "renamed", "autoRefresh": True}
    )
    assert response.status_code == 200
    assert response.json()["nextRefreshAt"] is not None
    assert auth_client.delete(f"/api/subscriptions/{subscription['id']}").status_code == 204


def test_extra_allowed_write_root(settings: Settings, tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    settings = replace(settings, allowed_subscription_roots=(allowed,))
    with TestClient(create_app(settings)) as client:
        client.headers["X-Requested-With"] = "XMLHttpRequest"
        login(client)
        response = client.post(
            "/api/subscriptions",
            json=subscription_payload(outputPath=str(allowed / "sub" / "nodes.txt")),
        )
        assert response.status_code == 201, response.text
        assert Path(response.json()["outputPath"]).is_relative_to(allowed)


def test_refresh_writes_atomically_and_never_exposes_url(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    subscription = auth_client.post(
        "/api/subscriptions", json=subscription_payload()
    ).json()

    async def fake_fetch(self: SubscriptionManager, url: str) -> bytes:
        assert "very-secret-token" in url
        return b"alpha: 1\n"

    monkeypatch.setattr(SubscriptionManager, "_fetch", fake_fetch)
    response = auth_client.post(f"/api/subscriptions/{subscription['id']}/refresh")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lastStatus"] == "success"
    assert body["contentSize"] == 9
    assert len(body["contentHash"]) == 64
    assert "very-secret-token" not in response.text
    assert Path(body["outputPath"]).read_bytes() == b"alpha: 1\n"

    events = auth_client.get("/api/events?limit=100").text
    assert "very-secret-token" not in events
    assert TEST_PASSWORD not in events


def test_changed_subscription_restarts_only_linked_running_service(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    subscription = auth_client.post(
        "/api/subscriptions", json=subscription_payload()
    ).json()
    service = auth_client.post(
        "/api/services",
        json=service_payload(
            name="subscription-consumer",
            subscriptionId=subscription["id"],
            restartOnSubscription=True,
        ),
    ).json()
    started = auth_client.post(f"/api/services/{service['id']}/start").json()

    async def fake_fetch(self: SubscriptionManager, url: str) -> bytes:
        return b"new-subscription-content"

    monkeypatch.setattr(SubscriptionManager, "_fetch", fake_fetch)
    response = auth_client.post(f"/api/subscriptions/{subscription['id']}/refresh")
    assert response.status_code == 200, response.text
    restarted = auth_client.get(f"/api/services/{service['id']}").json()
    assert restarted["status"] == "running"
    assert restarted["pid"] != started["pid"]
    assert restarted["restartCount"] == 1
