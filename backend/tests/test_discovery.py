from __future__ import annotations

import os
import subprocess
import sys

import psutil
from fastapi.testclient import TestClient

from app.discovery import adoption_block_reason, classify_process, parse_lsof_listeners

from test_processes import wait_for
from test_services_api import service_payload


def test_discover_and_adopt_real_listener_without_respawn(auth_client: TestClient) -> None:
    script = (
        "import socket,time; s=socket.socket(); s.bind(('127.0.0.1',0)); "
        "s.listen(); print(s.getsockname()[1],flush=True); time.sleep(60)"
    )
    child = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        assert child.stdout is not None
        port = int(child.stdout.readline().strip())
        process = psutil.Process(child.pid)
        created = process.create_time()
        response = auth_client.get(f"/api/processes?query={child.pid}")
        assert response.status_code == 200, response.text
        matches = [item for item in response.json() if item["pid"] == child.pid]
        assert len(matches) == 1
        discovered = matches[0]
        assert discovered["ports"] == [port]
        assert discovered["managed"] is False
        assert discovered["adoptable"] is True

        payload = service_payload(
            name="adopted-listener",
            command="this-value-is-not-trusted",
            args=[],
            port=port,
            autoRestart=True,
        )
        payload.update({"pid": child.pid, "processCreateTime": created})
        adopted_response = auth_client.post("/api/services/adopt", json=payload)
        assert adopted_response.status_code == 201, adopted_response.text
        adopted = adopted_response.json()
        assert adopted["pid"] == child.pid
        assert adopted["status"] == "running"
        assert adopted["listening"] is True
        # Adoption itself must never spawn or terminate the original process.
        assert adopted["command"] == process.exe()
        assert child.poll() is None
        assert auth_client.post("/api/services/adopt", json=payload).status_code == 409

        unmanaged = auth_client.get("/api/processes?unmanagedOnly=true").json()
        assert child.pid not in {item["pid"] for item in unmanaged}
        stopped = auth_client.post(f"/api/services/{adopted['id']}/stop")
        assert stopped.status_code == 200, stopped.text
        wait_for(lambda: child.poll() is not None)
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(2)
            except subprocess.TimeoutExpired:
                child.kill()
        if child.stdout:
            child.stdout.close()


def test_adoption_rejects_pid_reuse_and_backend_itself(auth_client: TestClient) -> None:
    current = psutil.Process(os.getpid())
    payload = service_payload()
    payload.update({"pid": os.getpid(), "processCreateTime": current.create_time()})
    response = auth_client.post("/api/services/adopt", json=payload)
    assert response.status_code == 409
    assert auth_client.get("/api/services").json() == []


def test_macos_lsof_parser_extracts_pid_and_ports_only() -> None:
    output = "\n".join(
        [
            "p1234",
            "cxray",
            "PTCP",
            "n127.0.0.1:10808",
            "p5678",
            "csing-box",
            "PTCP",
            "n*:10821",
            "n[::1]:10818",
            "p9999",
            "cno-port",
            "PTCP",
            "n*",
        ]
    )
    assert parse_lsof_listeners(output) == {1234: [10808], 5678: [10821, 10818]}


def test_process_classification_is_explicit() -> None:
    assert classify_process(1000, "xray.exe") == "proxy"
    assert classify_process(1000, "mihomo") == "proxy"
    assert classify_process(4, "System") == "system"
    assert classify_process(1000, "python.exe") == "other"
    assert classify_process(1084, "svchost.exe", r"C:\Windows\System32\svchost.exe") == "system"
    assert classify_process(1084, "svchost.exe") == "system"
    assert (
        adoption_block_reason(
            1084, "svchost.exe", r"C:\Windows\System32\svchost.exe", ["-k", "RPCSS"], False
        )
        == "Windows 系统目录进程禁止接管"
    )
