from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient


def service_payload(**overrides):
    payload = {
        "name": "worker",
        "description": "test child",
        "mode": "persistent",
        "command": sys.executable,
        "args": ["-c", "import time; time.sleep(30)"],
        "healthCheck": "none",
        "autoRestart": False,
        "maxRetries": 3,
        "restartBackoffSeconds": 0.1,
        "restartOnSubscription": False,
        "envVars": {"API_TOKEN": "never-return-this", "EMPTY": ""},
    }
    payload.update(overrides)
    return payload


def test_service_crud_validation_and_secret_exclusion(auth_client: TestClient) -> None:
    response = auth_client.post("/api/services", json=service_payload())
    assert response.status_code == 201, response.text
    service = response.json()
    assert service["id"] > 0
    assert service["workingDir"] is None
    assert service["envKeys"] == ["API_TOKEN", "EMPTY"]
    assert service["enabledDesired"] is False
    assert service["status"] == "stopped"
    assert "envVars" not in service
    assert "env_json" not in service
    assert "processCreateTime" not in service
    assert "never-return-this" not in response.text

    listed = auth_client.get("/api/services").json()
    assert len(listed) == 1
    assert auth_client.get(f"/api/services/{service['id']}").json()["name"] == "worker"

    response = auth_client.patch(
        f"/api/services/{service['id']}",
        json={"name": "renamed", "description": "updated"},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "renamed"

    assert auth_client.post(
        "/api/services", json=service_payload(port=70000)
    ).status_code == 422
    assert auth_client.post(
        "/api/services", json=service_payload(healthCheck="http", port=None)
    ).status_code == 422
    assert auth_client.post(
        "/api/services", json=service_payload(subscriptionId=999)
    ).status_code == 400
    assert auth_client.post(
        "/api/services", json=service_payload(mode="temporary", expiresAt=None)
    ).status_code == 422
    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    assert auth_client.post(
        "/api/services", json=service_payload(mode="temporary", expiresAt=past)
    ).status_code == 422

    assert auth_client.delete(f"/api/services/{service['id']}").status_code == 204
    assert auth_client.get(f"/api/services/{service['id']}").status_code == 404


def test_overview_and_events(auth_client: TestClient) -> None:
    created = auth_client.post("/api/services", json=service_payload()).json()
    response = auth_client.get("/api/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["stats"]["total"] == 1
    assert body["stats"]["stopped"] == 1
    assert body["host"]["memoryTotal"] > 0
    assert isinstance(body["history"], list)
    assert body["history"]

    events = auth_client.get("/api/events?limit=10")
    assert events.status_code == 200
    assert any(event["type"] == "service.created" for event in events.json())
    assert all("never-return-this" not in event["message"] for event in events.json())

    logs = auth_client.get(f"/api/services/{created['id']}/logs?tail=200")
    assert logs.status_code == 200
    assert logs.json() == {"lines": []}
