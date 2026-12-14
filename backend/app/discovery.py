from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import psutil
from fastapi import HTTPException, status

from .database import Database
from .schemas import DiscoveredProcess


PROXY_NAME_MARKERS = {
    "mihomo", "clash", "sing-box", "singbox", "xray", "v2ray", "hysteria",
    "naive", "tuic", "gost", "brook", "shadowsocks", "ss-local", "sslocal",
    "trojan", "privoxy", "tinyproxy",
}
PROTECTED_NAMES = {
    "system", "system idle process", "registry", "smss.exe", "csrss.exe",
    "wininit.exe", "services.exe", "lsass.exe", "winlogon.exe", "svchost.exe",
    "spoolsv.exe", "dwm.exe", "fontdrvhost.exe", "ctfmon.exe", "searchindexer.exe",
    "audiodg.exe", "wudfhost.exe", "dllhost.exe", "runtimebroker.exe",
    "sihost.exe", "taskhostw.exe", "explorer.exe", "msmpeng.exe",
    "securityhealthservice.exe", "systemsettings.exe", "init", "launchd",
    "kernel_task", "dockerd", "containerd", "sshd", "sshd.exe",
}


def in_windows_directory(executable: str | None) -> bool:
    if not executable:
        return False
    windows_dir = Path(os.getenv("WINDIR", r"C:\Windows")).resolve()
    try:
        path = Path(executable).resolve()
        return path == windows_dir or windows_dir in path.parents
    except (OSError, ValueError):
        return False


def classify_process(pid: int, name: str, executable: str | None = None) -> str:
    normalized = name.lower()
    if (
        pid in {0, 1, 4, os.getpid()}
        or normalized in PROTECTED_NAMES
        or in_windows_directory(executable)
    ):
        return "system"
    if any(marker in normalized for marker in PROXY_NAME_MARKERS):
        return "proxy"
    return "other"


def adoption_block_reason(
    pid: int,
    name: str,
    executable: str | None,
    args: list[str],
    managed: bool,
) -> str | None:
    if managed:
        return "进程已由 ProxyDeck 托管"
    if in_windows_directory(executable):
        return "Windows 系统目录进程禁止接管"
    if classify_process(pid, name, executable) == "system":
        return "系统关键进程或管控后端自身禁止接管"
    if not executable or not args:
        return "无法读取可执行文件或启动参数，不能安全接管"
    return None


def parse_lsof_listeners(output: str) -> dict[int, list[int]]:
    """Parse `lsof -F pcPn` output without executing a shell or exposing paths."""
    ports: dict[int, list[int]] = defaultdict(list)
    pid: int | None = None
    for line in output.splitlines():
        # In lsof -F output, lowercase p is PID; uppercase P is the protocol (TCP).
        if line.startswith("p"):
            try:
                pid = int(line[1:])
            except ValueError:
                pid = None
        elif line.startswith("n") and pid:
            address = line[1:]
            port = address.rsplit(":", 1)[-1] if ":" in address else ""
            if port.isdigit():
                ports[pid].append(int(port))
    return ports


def lsof_listeners() -> dict[int, list[int]]:
    if not shutil.which("lsof"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "macOS 进程发现需要 psutil 权限或 lsof，可安装 lsof 后重试",
        )
    try:
        result = subprocess.run(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pcPn"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "读取 macOS 监听连接失败") from exc
    return parse_lsof_listeners(result.stdout)


class ProcessDiscovery:
    def __init__(self, db: Database):
        self.db = db

    def _managed(self) -> dict[int, int]:
        return {
            row["pid"]: row["id"]
            for row in self.db.all("SELECT id,pid FROM services WHERE pid IS NOT NULL")
        }

    def list_processes(
        self,
        query: str | None = None,
        unmanaged_only: bool = False,
        proxy_only: bool = False,
    ) -> list[DiscoveredProcess]:
        ports: dict[int, list[int]] = defaultdict(list)
        try:
            connections = psutil.net_connections(kind="tcp")
        except (psutil.AccessDenied, PermissionError) as exc:
            if sys.platform != "darwin":
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    "读取系统监听连接需要更高权限，请以适当权限运行管控后端",
                ) from exc
            # macOS frequently denies psutil.net_connections for other processes
            # even when lsof can list the same user's listening sockets.
            ports = lsof_listeners()
        else:
            for connection in connections:
                if (
                    connection.pid
                    and connection.laddr
                    and connection.status == psutil.CONN_LISTEN
                ):
                    ports[connection.pid].append(connection.laddr.port)

        managed = self._managed()
        normalized_query = (query or "").strip().lower()
        discovered: list[DiscoveredProcess] = []
        for pid, listening_ports in sorted(ports.items()):
            try:
                process = psutil.Process(pid)
                if not process.is_running() or process.status() == psutil.STATUS_ZOMBIE:
                    continue
                name = process.name() or f"PID {pid}"
                create_time = process.create_time()
                try:
                    executable = process.exe() or None
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                    executable = None
                try:
                    command_line = process.cmdline()
                    args = command_line[1:] if command_line else []
                    if not executable and command_line:
                        executable = command_line[0]
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                    args = []
                kind = classify_process(pid, name, executable)
                if kind == "system":
                    args = []
                is_managed = pid in managed
                reason = adoption_block_reason(pid, name, executable, args, is_managed)
                if unmanaged_only and is_managed:
                    continue
                if proxy_only and kind != "proxy":
                    continue
                searchable = f"{pid} {name} {executable or ''} {' '.join(map(str, listening_ports))}".lower()
                if normalized_query and normalized_query not in searchable:
                    continue
                try:
                    cpu = process.cpu_percent(interval=None)
                    memory = process.memory_info().rss
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                    cpu, memory = 0.0, 0
                discovered.append(
                    DiscoveredProcess.model_validate(
                        {
                            "pid": pid,
                            "name": name,
                            "executable": executable,
                            "args": args,
                            "createTime": create_time,
                            "ports": sorted(set(listening_ports)),
                            "processStatus": process.status(),
                            "kind": kind,
                            "managed": is_managed,
                            "serviceId": managed.get(pid),
                            "adoptable": reason is None,
                            "reason": reason,
                            "cpuPercent": round(cpu, 2),
                            "memoryBytes": memory,
                        }
                    )
                )
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                continue
            except (psutil.AccessDenied, PermissionError):
                # The connection is still real; expose it as non-adoptable rather than
                # silently dropping a service just because its command line is protected.
                if unmanaged_only or proxy_only:
                    continue
                discovered.append(
                    DiscoveredProcess.model_validate(
                        {
                            "pid": pid,
                            "name": f"PID {pid}",
                            "executable": None,
                            "args": [],
                            "createTime": 1.0,
                            "ports": sorted(set(listening_ports)),
                            "processStatus": "access-denied",
                            "kind": "other",
                            "managed": pid in managed,
                            "serviceId": managed.get(pid),
                            "adoptable": False,
                            "reason": "没有读取该进程身份的权限",
                            "cpuPercent": 0,
                            "memoryBytes": 0,
                        }
                    )
                )
        return discovered

    def summary(self) -> dict[str, Any]:
        processes = self.list_processes()
        return {
            "discoveredProcesses": len(processes),
            "discoveredPorts": len({port for process in processes for port in process.ports}),
            "unmanagedProcesses": sum(not process.managed for process in processes),
            "proxyProcesses": sum(process.kind == "proxy" for process in processes),
            "unmanagedProxyProcesses": sum(
                process.kind == "proxy" and not process.managed for process in processes
            ),
            "adoptableProxyProcesses": sum(
                process.kind == "proxy" and process.adoptable for process in processes
            ),
        }
