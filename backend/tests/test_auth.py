from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_is_public_and_has_security_headers(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_login_session_csrf_and_logout(client: TestClient) -> None:
    assert client.get("/api/services").status_code == 401
    assert client.get("/api/auth/me").status_code == 401

    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "用户名或密码错误"}

    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse"},
        headers={"X-Requested-With": ""},
    )
    assert response.status_code == 400

    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse"},
    )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "proxydeck_session=" in cookie
    assert client.get("/api/auth/me").json() == {"username": "admin"}

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_login_is_rate_limited(client: TestClient) -> None:
    for _ in range(5):
        response = client.post(
            "/api/auth/login", json={"username": "admin", "password": "bad"}
        )
        assert response.status_code == 401
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "bad"}
    )
    assert response.status_code == 429
    assert "retry-after" in response.headers
