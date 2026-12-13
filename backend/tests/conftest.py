from __future__ import annotations

import os
import tempfile
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

# Set before importing app.main, whose module-level ASGI app must remain importable.
os.environ["ENV"] = "test"
os.environ["PROXYDECK_PASSWORD"] = "test-password"
os.environ["PROXYDECK_DATA_DIR"] = tempfile.mkdtemp(prefix="proxydeck-import-")

from app.config import Settings
from app.main import create_app


TEST_PASSWORD = "correct-horse"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        env="test",
        password=TEST_PASSWORD,
        data_dir=tmp_path / "data",
        monitor_interval_seconds=0.05,
        health_grace_seconds=0,
        history_interval_seconds=0.05,
        stop_timeout_seconds=1,
        frontend_dir=None,
    )


@pytest.fixture
def client(settings: Settings) -> Generator[TestClient, None, None]:
    with TestClient(create_app(settings)) as test_client:
        test_client.headers["X-Requested-With"] = "XMLHttpRequest"
        yield test_client
        # Tests may intentionally exercise backend shutdown with live processes themselves;
        # ordinary fixture users are cleaned up here without exposing process handles.
        try:
            login(test_client)
            for service in test_client.get("/api/services").json():
                if service["pid"] is not None:
                    test_client.post(f"/api/services/{service['id']}/stop")
        except Exception:
            pass


def login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": TEST_PASSWORD}
    )
    assert response.status_code == 200, response.text


@pytest.fixture
def auth_client(client: TestClient) -> TestClient:
    login(client)
    return client
