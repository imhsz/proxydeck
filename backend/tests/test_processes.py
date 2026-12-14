from __future__ import annotations

import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import psutil
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from conftest import login
from test_services_api import service_payload


def wait_for(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("condition was not met before timeout")


def test_real_process_start_logs_and_manual_stop(auth_client: TestClient) -> None:
    script = "import time; print('child-ready', flush=True); time.sleep(60)"
    created = auth_client.post(
        "/api/services", json=service_payload(args=["-c", script], autoRestart=True)
    ).json()
    service_id = created["id"]
    response = auth_client.post(f"/api/services/{service_id}/start")
    assert response.status_code == 200, response.text
    started = response.json()
    assert started["status"] == "running"
    assert started["pid"] > 0
    assert started["enabledDesired"] is True
    pid = started["pid"]

    def log_ready() -> bool:
        response = auth_client.get(f"/api/services/{service_id}/logs?tail=20")
        return "child-ready" in response.json()["lines"]

    wait_for(log_ready)
    stopped = auth_client.post(f"/api/services/{service_id}/stop").json()
    assert stopped["status"] == "stopped"
    assert stopped["enabledDesired"] is False
    assert stopped["pid"] is None
    wait_for(lambda: not psutil.pid_exists(pid))
    time.sleep(0.2)
    assert auth_client.get(f"/api/services/{service_id}").json()["status"] == "stopped"


def test_rebind_service_to_replacement_process(auth_client: TestClient) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    script = (
        "import socket,time; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); "
        f"s.bind(('127.0.0.1',{port})); s.listen(); time.sleep(60)"
    )
    service = auth_client.post("/api/services", json=service_payload(port=port)).json()
    started = auth_client.post(f"/api/services/{service['id']}/start")
    assert started.status_code == 200, started.text
    old_pid = started.json()["pid"]
    stopped = auth_client.post(f"/api/services/{service['id']}/stop")
    assert stopped.status_code == 200
    wait_for(lambda: not psutil.pid_exists(old_pid))

    replacement = subprocess.Popen([sys.executable, "-c", script])
    try:
        process = psutil.Process(replacement.pid)
        wait_for(lambda: any(c.laddr and c.laddr.port == port for c in process.net_connections("tcp") if c.status == "LISTEN"))
        response = auth_client.post(
            f"/api/services/{service['id']}/rebind",
            json={"pid": replacement.pid, "processCreateTime": process.create_time()},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "running"
        assert body["pid"] == replacement.pid
        assert body["listening"] is True
        assert body["enabledDesired"] is True
    finally:
        if replacement.poll() is None:
            replacement.terminate()
            try:
                replacement.wait(2)
            except subprocess.TimeoutExpired:
                replacement.kill()


def test_port_conflict_preflight(auth_client: TestClient) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        service = auth_client.post(
            "/api/services", json=service_payload(port=port)
        ).json()
        response = auth_client.post(f"/api/services/{service['id']}/start")
        assert response.status_code == 409
        assert str(port) in response.json()["detail"]


def test_temporary_process_expires_and_is_not_restarted(auth_client: TestClient) -> None:
    expires = datetime.now(timezone.utc) + timedelta(seconds=0.4)
    service = auth_client.post(
        "/api/services",
        json=service_payload(mode="temporary", expiresAt=expires.isoformat(), autoRestart=True),
    ).json()
    service_id = service["id"]
    assert auth_client.post(f"/api/services/{service_id}/start").status_code == 200

    def expired() -> bool:
        current = auth_client.get(f"/api/services/{service_id}").json()
        return (
            current["status"] == "stopped"
            and current["enabledDesired"] is False
            and current["lastError"] == "临时服务已到期"
        )

    wait_for(expired)
    time.sleep(0.2)
    assert auth_client.get(f"/api/services/{service_id}").json()["pid"] is None


def test_consecutive_health_failures_use_bounded_restart(auth_client: TestClient) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        unavailable_port = sock.getsockname()[1]
    service = auth_client.post(
        "/api/services",
        json=service_payload(
            healthCheck="tcp",
            healthTarget=f"127.0.0.1:{unavailable_port}",
            autoRestart=True,
            maxRetries=1,
            restartBackoffSeconds=0.1,
        ),
    ).json()
    service_id = service["id"]
    assert auth_client.post(f"/api/services/{service_id}/start").status_code == 200

    def exhausted() -> bool:
        current = auth_client.get(f"/api/services/{service_id}").json()
        return current["status"] == "failed" and current["restartCount"] == 1

    wait_for(exhausted, timeout=20)
    # The unhealthy process is left available for inspection, but no retry loop continues.
    time.sleep(0.3)
    assert auth_client.get(f"/api/services/{service_id}").json()["restartCount"] == 1
    assert auth_client.post(f"/api/services/{service_id}/stop").status_code == 200


def test_backend_restart_recovers_same_pid_without_killing(settings: Settings) -> None:
    app_one = create_app(settings)
    with TestClient(app_one) as first:
        first.headers["X-Requested-With"] = "XMLHttpRequest"
        login(first)
        service = first.post(
            "/api/services", json=service_payload(name="recoverable")
        ).json()
        started = first.post(f"/api/services/{service['id']}/start").json()
        pid = started["pid"]
    # Lifespan shutdown stops only tasks; the user's process remains alive.
    assert psutil.pid_exists(pid)

    app_two = create_app(settings)
    try:
        with TestClient(app_two) as second:
            second.headers["X-Requested-With"] = "XMLHttpRequest"
            login(second)
            recovered = second.get(f"/api/services/{service['id']}").json()
            assert recovered["status"] == "running"
            assert recovered["pid"] == pid
            stopped = second.post(f"/api/services/{service['id']}/stop").json()
            assert stopped["pid"] is None
    finally:
        if psutil.pid_exists(pid):
            try:
                psutil.Process(pid).terminate()
                psutil.Process(pid).wait(2)
            except (psutil.NoSuchProcess, psutil.TimeoutExpired):
                pass
