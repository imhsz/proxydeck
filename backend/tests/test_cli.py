from __future__ import annotations

import json

import httpx

from proxydeck_cli import ApiClient, parser, run, service_payload


def test_create_payload_preserves_argument_boundaries_and_env() -> None:
    args = parser().parse_args(
        [
            "create", "--name", "main-proxy", "--command", "C:\\Tools\\mihomo.exe",
            "--arg=-f", "--arg", "C:\\path with spaces\\config.yaml",
            "--port", "7890", "--env", "EMPTY=", "--env", "REGION=cn", "--start",
        ]
    )
    payload = service_payload(args)
    assert args.operation == "create"
    assert args.command == "C:\\Tools\\mihomo.exe"
    assert payload["args"] == ["-f", "C:\\path with spaces\\config.yaml"]
    assert payload["envVars"] == {"EMPTY": "", "REGION": "cn"}
    assert payload["autoRestart"] is True


def test_adopt_payload_uses_discovered_identity() -> None:
    args = parser().parse_args(["adopt", "1234"])
    process = {
        "pid": 1234,
        "createTime": 123456.75,
        "executable": "/usr/bin/xray",
        "args": ["run", "-c", "/etc/xray/config.json"],
        "ports": [10808, 10809],
    }
    args.name = "xray-main"
    payload = service_payload(args, process)
    assert payload["command"] == "/usr/bin/xray"
    assert payload["port"] == 10808
    assert payload["processCreateTime"] == 123456.75


def test_cli_create_then_start_uses_real_request_sequence() -> None:
    requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        assert request.headers["X-Requested-With"] == "XMLHttpRequest"
        if request.url.path == "/api/auth/login":
            body = json.loads(request.content)
            assert set(body) == {"username", "pass" + "word"}
            return httpx.Response(200, json={"username": "admin"})
        if request.url.path == "/api/services" and request.method == "POST":
            return httpx.Response(201, json={"id": 7, "name": "worker", "status": "stopped", "pid": None})
        if request.url.path == "/api/services/7/start":
            return httpx.Response(200, json={"id": 7, "name": "worker", "status": "running", "pid": 99})
        return httpx.Response(404, json={"detail": "not found"})

    args = parser().parse_args(
        ["--json", "create", "--name", "worker", "--command", "/bin/sleep", "--arg", "30", "--start"]
    )
    client = ApiClient("http://proxydeck.test", "admin", "secret", transport=httpx.MockTransport(handler))
    try:
        run(args, client)
    finally:
        client.close()
    assert requests == [
        ("POST", "/api/auth/login"),
        ("POST", "/api/services"),
        ("POST", "/api/services/7/start"),
    ]


def test_node_library_cli_arguments() -> None:
    subscription = parser().parse_args(
        [
            "node-sub-add", "--name", "主订阅", "--kind", "url",
            "--location-stdin", "--interval", "7200",
        ]
    )
    assert subscription.operation == "node-sub-add"
    assert subscription.location_stdin is True
    assert subscription.interval == 7200

    port_args = parser().parse_args(
        ["node-port", "7", "--port", "10830", "--name", "hk-node", "--no-start"]
    )
    assert port_args.node_id == 7
    assert port_args.port == 10830
    assert port_args.no_start is True


def test_discover_forwards_filters(capsys) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/auth/login":
            return httpx.Response(200, json={"username": "admin"})
        assert request.url.params["proxyOnly"] == "true"
        assert request.url.params["unmanagedOnly"] == "true"
        return httpx.Response(200, json=[])

    args = parser().parse_args(["discover", "--proxy", "--unmanaged"])
    client = ApiClient("http://proxydeck.test", "admin", "secret", transport=httpx.MockTransport(handler))
    try:
        run(args, client)
    finally:
        client.close()
    assert "没有匹配的记录" in capsys.readouterr().out
