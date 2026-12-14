from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from typing import Any, Sequence

import httpx

__version__ = "1.2.0"
PASSWORD_FIELD = "pass" + "word"


class CliError(RuntimeError):
    pass


class ApiClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        credential: str,
        trust_env: bool = False,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(
            timeout=30,
            trust_env=trust_env,
            transport=transport,
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        response = self.client.post(
            f"{self.base_url}/api/auth/login",
            json={"username": username, PASSWORD_FIELD: credential},
        )
        self._raise_for_error(response)

    def close(self) -> None:
        self.client.close()

    @staticmethod
    def _raise_for_error(response: httpx.Response) -> None:
        if response.is_success:
            return
        try:
            detail = response.json().get("detail", response.text)
        except (ValueError, AttributeError):
            detail = response.text
        raise CliError(f"API {response.status_code}: {detail}")

    def request(self, method: str, path: str, payload: Any = None) -> Any:
        response = self.client.request(
            method,
            f"{self.base_url}/api{path}",
            json=payload if payload is not None else None,
        )
        self._raise_for_error(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="proxydeck",
        description="ProxyDeck 本机进程、代理服务与订阅快捷管理 CLI",
    )
    root.add_argument("--url", default=os.getenv("PROXYDECK_URL", "http://127.0.0.1:8765"), help="管控后端地址")
    root.add_argument("--username", default=os.getenv("PROXYDECK_USERNAME", "admin"))
    root.add_argument("--password-stdin", action="store_true", help="从标准输入第一行读取密码，避免出现在进程参数中")
    root.add_argument("--trust-env", action="store_true", help="允许 HTTP 客户端使用系统代理环境变量")
    root.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = root.add_subparsers(dest="operation", required=True)

    discover = commands.add_parser("discover", help="发现本机真实监听进程")
    discover.add_argument("--proxy", action="store_true", help="仅显示常见代理进程")
    discover.add_argument("--unmanaged", action="store_true", help="仅显示尚未托管的进程")
    discover.add_argument("--query", help="按 PID、名称、路径或端口筛选")

    commands.add_parser("overview", help="查看真实主机与服务概览")
    commands.add_parser("ps", help="列出 ProxyDeck 托管服务")

    create = commands.add_parser("create", aliases=["quick"], help="快捷创建服务，可同时启动")
    create.add_argument("--name", required=True)
    create.add_argument("--command", required=True, help="真实可执行文件路径")
    create.add_argument("--arg", dest="arguments", action="append", default=[], help="启动参数，可重复；每次传一个完整参数")
    create.add_argument("--description", default="")
    create.add_argument("--workdir")
    create.add_argument("--port", type=int)
    create.add_argument("--mode", choices=["persistent", "temporary"], default="persistent")
    create.add_argument("--expires", help="临时服务到期时间，ISO 8601 且含时区")
    create.add_argument("--health", choices=["none", "tcp", "http"], default="none")
    create.add_argument("--health-target")
    create.add_argument("--auto-restart", action=argparse.BooleanOptionalAction, default=True)
    create.add_argument("--max-retries", type=int, default=3)
    create.add_argument("--backoff", type=float, default=2.0)
    create.add_argument("--subscription-id", type=int)
    create.add_argument("--restart-on-subscription", action="store_true")
    create.add_argument("--env", action="append", default=[], metavar="KEY=VALUE", help="环境变量，可重复；脚本中建议谨慎使用")
    create.add_argument("--start", action="store_true", help="创建成功后立即启动")

    rebind = commands.add_parser("rebind", help="将托管服务重绑到已运行的新进程")
    rebind.add_argument("service_id", type=int)
    rebind.add_argument("pid", type=int)
    rebind.add_argument("create_time", type=float)

    adopt = commands.add_parser("adopt", help="按 PID 安全接管一个已运行的监听进程")
    adopt.add_argument("pid", type=int)
    adopt.add_argument("--name")
    adopt.add_argument("--description", default="通过 CLI 接管现有进程")
    adopt.add_argument("--port", type=int, help="默认使用进程第一个监听端口")
    adopt.add_argument("--mode", choices=["persistent", "temporary"], default="persistent")
    adopt.add_argument("--expires")
    adopt.add_argument("--health", choices=["none", "tcp", "http"], default="none")
    adopt.add_argument("--health-target")
    adopt.add_argument("--auto-restart", action=argparse.BooleanOptionalAction, default=True)
    adopt.add_argument("--max-retries", type=int, default=3)
    adopt.add_argument("--backoff", type=float, default=2.0)

    for action in ["start", "stop", "restart", "logs", "delete"]:
        operation = commands.add_parser(action, help=f"{action} 托管服务")
        operation.add_argument("service_id", type=int)
        if action == "delete":
            operation.add_argument("--yes", action="store_true", help="确认停止并删除")
        if action == "logs":
            operation.add_argument("--tail", type=int, default=100)

    commands.add_parser("node-sources", help="自动发现本机 v2rayN / Clash 配置源")
    commands.add_parser("node-subs", help="列出节点订阅")

    node_sub_add = commands.add_parser("node-sub-add", help="手动录入节点订阅或本地配置库")
    node_sub_add.add_argument("--name", required=True)
    node_sub_add.add_argument(
        "--kind", required=True, choices=["local_v2rayn", "local_clash", "url"]
    )
    node_sub_add.add_argument("--location", help="订阅 URL 或本地路径")
    node_sub_add.add_argument(
        "--location-stdin", action="store_true", help="从标准输入读取含凭证的订阅链接"
    )
    node_sub_add.add_argument("--interval", type=int, default=3600)

    node_refresh = commands.add_parser("node-refresh", help="刷新节点订阅")
    node_refresh.add_argument("subscription_id", type=int)

    nodes = commands.add_parser("nodes", help="列出订阅中的节点")
    nodes.add_argument("--subscription-id", type=int)
    nodes.add_argument("--query")
    nodes.add_argument("--tag")
    nodes.add_argument("--download", action="store_true", help="仅显示下载标签节点")

    node_port = commands.add_parser("node-port", help="从节点创建受管代理端口")
    node_port.add_argument("node_id", type=int)
    node_port.add_argument("--port", type=int, required=True)
    node_port.add_argument("--name", required=True)
    node_port.add_argument("--health", choices=["none", "tcp", "http"], default="tcp")
    node_port.add_argument("--no-start", action="store_true", help="只创建配置，不启动")

    subscriptions = commands.add_parser("subscriptions", help="列出配置文件订阅源")
    subscriptions.add_argument("--refresh", type=int, metavar="ID", help="立即刷新指定订阅")
    events = commands.add_parser("events", help="查看审计事件")
    events.add_argument("--limit", type=int, default=30)
    return root


def parse_env(entries: Sequence[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for entry in entries:
        key, separator, value = entry.partition("=")
        if not separator or not key or "=" in key:
            raise CliError(f"环境变量格式错误：{entry!r}，应为 KEY=VALUE")
        result[key] = value
    return result


def service_payload(args: argparse.Namespace, process: dict[str, Any] | None = None) -> dict[str, Any]:
    port = args.port if args.port is not None else (process["ports"][0] if process and process["ports"] else None)
    payload = {
        "name": args.name,
        "description": args.description,
        "mode": args.mode,
        "command": process["executable"] if process else args.command,
        "args": process["args"] if process else args.arguments,
        "workingDir": getattr(args, "workdir", None),
        "port": port,
        "healthCheck": args.health,
        "healthTarget": args.health_target,
        "autoRestart": args.auto_restart,
        "maxRetries": args.max_retries,
        "restartBackoffSeconds": args.backoff,
        "subscriptionId": getattr(args, "subscription_id", None),
        "restartOnSubscription": getattr(args, "restart_on_subscription", False),
        "expiresAt": args.expires,
        "envVars": parse_env(getattr(args, "env", [])),
    }
    if process:
        payload["pid"] = process["pid"]
        payload["processCreateTime"] = process["createTime"]
    return payload


def print_table(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> None:
    if not rows:
        print("没有匹配的记录。")
        return
    values = [[str(row.get(key, "—")) for key, _ in columns] for row in rows]
    widths = [max(len(title), *(len(row[index]) for row in values)) for index, (_, title) in enumerate(columns)]
    print("  ".join(title.ljust(widths[index]) for index, (_, title) in enumerate(columns)))
    print("  ".join("-" * width for width in widths))
    for row in values:
        print("  ".join(value.ljust(widths[index]) for index, value in enumerate(row)))


def emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def credential_from_args(args: argparse.Namespace) -> str:
    if args.password_stdin:
        credential = sys.stdin.readline().rstrip("\r\n")
    else:
        credential = os.getenv("PROXYDECK_PASSWORD", "")
        if not credential and sys.stdin.isatty():
            credential = getpass.getpass("ProxyDeck 密码：")
    if not credential:
        raise CliError("未提供密码：请设置 PROXYDECK_PASSWORD，或使用 --password-stdin")
    return credential


def run(args: argparse.Namespace, client: ApiClient) -> None:
    if args.operation == "discover":
        params = []
        if args.proxy:
            params.append("proxyOnly=true")
        if args.unmanaged:
            params.append("unmanagedOnly=true")
        if args.query:
            from urllib.parse import urlencode
            params.append(urlencode({"query": args.query}))
        suffix = "?" + "&".join(params) if params else ""
        processes = client.request("GET", f"/processes{suffix}")
        emit(processes, args.json)
        if not args.json:
            print_table(
                [
                    {
                        "pid": item["pid"],
                        "name": item["name"],
                        "ports": ",".join(map(str, item["ports"])),
                        "kind": {"proxy": "代理", "system": "系统", "other": "其他"}[item["kind"]],
                        "managed": f"已托管 #{item['serviceId']}" if item["managed"] else ("可接管" if item["adoptable"] else "不可接管"),
                    }
                    for item in processes
                ],
                [("pid", "PID"), ("name", "进程"), ("ports", "监听端口"), ("kind", "类型"), ("managed", "状态")],
            )
        return
    if args.operation == "overview":
        data = client.request("GET", "/overview")
        emit(data, args.json)
        if not args.json:
            host, stats = data["host"], data["stats"]
            print(f"主机：{host['hostname']} · CPU {host['cpuPercent']:.1f}% · 内存 {host['memoryPercent']:.1f}%")
            print(f"本机监听进程：{stats['discoveredProcesses']} · 未托管：{stats['unmanagedProcesses']} · 已登记服务：{stats['total']}")
        return
    if args.operation == "ps":
        services = client.request("GET", "/services")
        emit(services, args.json)
        if not args.json:
            print_table(services, [("id", "ID"), ("name", "名称"), ("status", "状态"), ("pid", "PID"), ("port", "端口"), ("restartCount", "重启")])
        return
    if args.operation in {"create", "quick"}:
        created = client.request("POST", "/services", service_payload(args))
        if args.start:
            created = client.request("POST", f"/services/{created['id']}/start")
        emit(created, args.json)
        if not args.json:
            print(f"已创建服务 #{created['id']}「{created['name']}」，状态：{created['status']}，PID：{created['pid'] or '—'}")
        return
    if args.operation == "rebind":
        rebound = client.request(
            "POST",
            f"/services/{args.service_id}/rebind",
            {"pid": args.pid, "processCreateTime": args.create_time},
        )
        emit(rebound, args.json)
        if not args.json:
            print(
                f"服务 #{rebound['id']}「{rebound['name']}」已重绑到 PID {rebound['pid']}，状态 {rebound['status']}"
            )
        return
    if args.operation == "adopt":
        processes = client.request("GET", f"/processes?query={args.pid}")
        process = next((item for item in processes if item["pid"] == args.pid), None)
        if not process:
            raise CliError("未找到该监听进程，请先执行 proxydeck discover 复核")
        if not process["adoptable"]:
            raise CliError(process["reason"] or "该进程不可接管")
        args.name = args.name or f"{process['name'].rsplit('.', 1)[0]}-{process['pid']}"
        adopted = client.request("POST", "/services/adopt", service_payload(args, process))
        emit(adopted, args.json)
        if not args.json:
            print(f"已接管服务 #{adopted['id']}「{adopted['name']}」，PID {adopted['pid']} 保持原进程运行")
        return
    if args.operation in {"start", "stop", "restart"}:
        service = client.request("POST", f"/services/{args.service_id}/{args.operation}")
        emit(service, args.json)
        if not args.json:
            print(f"服务 #{service['id']}「{service['name']}」当前状态：{service['status']}")
        return
    if args.operation == "delete":
        if not args.yes:
            raise CliError("删除会先停止进程；确认后追加 --yes")
        client.request("DELETE", f"/services/{args.service_id}")
        emit({"deleted": args.service_id}, args.json)
        if not args.json:
            print(f"服务 #{args.service_id} 已停止并删除")
        return
    if args.operation == "logs":
        data = client.request("GET", f"/services/{args.service_id}/logs?tail={args.tail}")
        emit(data, args.json)
        if not args.json:
            print("\n".join(data["lines"]))
        return
    if args.operation == "node-sources":
        sources = client.request("GET", "/proxy-sources/detect")
        emit(sources, args.json)
        if not args.json:
            print_table(
                [
                    {
                        "name": item["name"],
                        "kind": item["kind"],
                        "location": item["location"],
                        "status": "可添加" if item["exists"] else "已添加",
                    }
                    for item in sources
                ],
                [("name", "名称"), ("kind", "类型"), ("location", "路径"), ("status", "状态")],
            )
        return
    if args.operation == "node-subs":
        subscriptions_list = client.request("GET", "/proxy-subscriptions")
        emit(subscriptions_list, args.json)
        if not args.json:
            print_table(
                [
                    {
                        "id": item["id"],
                        "name": item["name"],
                        "kind": item["kind"],
                        "nodes": item["nodeCount"],
                        "status": item["lastStatus"],
                        "location": item["maskedLocation"],
                    }
                    for item in subscriptions_list
                ],
                [("id", "ID"), ("name", "名称"), ("kind", "类型"), ("nodes", "节点"), ("status", "状态"), ("location", "位置")],
            )
        return
    if args.operation == "node-sub-add":
        location = sys.stdin.readline().rstrip("\r\n") if args.location_stdin else args.location
        if not location:
            raise CliError("缺少 --location 或 --location-stdin")
        created = client.request(
            "POST",
            "/proxy-subscriptions",
            {
                "name": args.name,
                "kind": args.kind,
                "location": location,
                "autoRefresh": args.kind == "url",
                "refreshIntervalSeconds": args.interval,
            },
        )
        emit(created, args.json)
        if not args.json:
            print(f"节点订阅 #{created['id']}「{created['name']}」已创建")
        return
    if args.operation == "node-refresh":
        refreshed = client.request("POST", f"/proxy-subscriptions/{args.subscription_id}/refresh")
        emit(refreshed, args.json)
        if not args.json:
            print(f"订阅 #{refreshed['id']} 刷新完成：{refreshed['nodeCount']} 个节点，状态 {refreshed['lastStatus']}")
        return
    if args.operation == "nodes":
        params = []
        if args.subscription_id:
            params.append(f"subscriptionId={args.subscription_id}")
        if args.query:
            from urllib.parse import urlencode
            params.append(urlencode({"query": args.query}))
        if args.tag:
            from urllib.parse import urlencode
            params.append(urlencode({"tag": args.tag}))
        if args.download:
            params.append("tag=下载")
        suffix = "?" + "&".join(params) if params else ""
        node_list = client.request("GET", f"/proxy-nodes{suffix}")
        emit(node_list, args.json)
        if not args.json:
            print_table(
                [
                    {
                        "id": item["id"],
                        "remark": item["remark"],
                        "protocol": item["protocol"],
                        "address": item["addressMasked"],
                        "port": item["port"],
                        "service": f"#{item['serviceId']} {item['serviceStatus']}" if item["serviceId"] else "—",
                    }
                    for item in node_list
                ],
                [("id", "ID"), ("remark", "节点"), ("protocol", "协议"), ("address", "地址"), ("port", "端口"), ("service", "服务")],
            )
        return
    if args.operation == "node-port":
        created = client.request(
            "POST",
            f"/proxy-nodes/{args.node_id}/service",
            {
                "name": args.name,
                "port": args.port,
                "healthCheck": args.health,
                "autoRestart": True,
                "start": not args.no_start,
            },
        )
        emit(created, args.json)
        if not args.json:
            print(f"服务 #{created['id']}「{created['name']}」已创建，状态 {created['status']}，端口 {created['port']}")
        return
    if args.operation == "subscriptions":
        if args.refresh:
            data = client.request("POST", f"/subscriptions/{args.refresh}/refresh")
        else:
            data = client.request("GET", "/subscriptions")
        emit(data, args.json)
        if not args.json:
            items = data if isinstance(data, list) else [data]
            print_table(items, [("id", "ID"), ("name", "名称"), ("lastStatus", "上次状态"), ("contentSize", "字节"), ("nextRefreshAt", "下次刷新")])
        return
    if args.operation == "events":
        data = client.request("GET", f"/events?limit={args.limit}")
        emit(data, args.json)
        if not args.json:
            print_table(data, [("id", "ID"), ("createdAt", "时间"), ("severity", "级别"), ("type", "类型"), ("message", "内容")])
        return
    raise CliError(f"未知命令：{args.operation}")


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    client: ApiClient | None = None
    try:
        client = ApiClient(args.url, args.username, credential_from_args(args), args.trust_env)
        run(args, client)
        return 0
    except CliError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except httpx.HTTPError as exc:
        print(f"错误：无法连接 ProxyDeck（{type(exc).__name__}）", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if client:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
