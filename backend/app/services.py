from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

import httpx
import psutil
from fastapi import HTTPException, status

from .config import Settings
from .database import Database, dumps, loads
from .discovery import adoption_block_reason
from .schemas import ServiceAdopt, ServiceCreate, ServicePublic, ServiceRebind, ServiceUpdate, utc_now


@dataclass
class ServiceRuntime:
    process: psutil.Process | None = None
    popen: subprocess.Popen[bytes] | None = None
    create_time: float | None = None
    started_monotonic: float = 0.0
    health_failures: int = 0
    retry_attempts: int = 0
    retry_exhausted: bool = False
    next_restart_monotonic: float | None = None
    stable_since: float | None = None


class ServiceManager:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        sample_callback: Callable[[int], Awaitable[None]] | None = None,
    ):
        self.db = db
        self.settings = settings
        self._runtimes: dict[int, ServiceRuntime] = {}
        self._operation_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._sample_callback = sample_callback
        self._last_sample = 0.0

    # ---------- serialization and CRUD ----------

    def _public(self, row: Any) -> ServicePublic:
        data = dict(row)
        data["args"] = loads(data.pop("args_json"), [])
        env = loads(data.pop("env_json"), {})
        data["env_keys"] = sorted(env)
        data["enabled_desired"] = bool(data["enabled_desired"])
        data["auto_restart"] = bool(data["auto_restart"])
        data["restart_on_subscription"] = bool(data["restart_on_subscription"])
        data.pop("process_create_time", None)
        node = self.db.one(
            """
            SELECT pn.id AS node_id, pn.remark AS node_remark, ps.id AS subscription_id
            FROM services s
            LEFT JOIN proxy_nodes pn ON pn.id=s.proxy_node_id
            LEFT JOIN proxy_subscriptions ps ON ps.id=pn.subscription_id
            WHERE s.id=?
            """,
            (data["id"],),
        )
        data["proxy_node_id"] = node["node_id"] if node else None
        data["proxy_node_remark"] = node["node_remark"] if node else None
        data["proxy_subscription_id"] = node["subscription_id"] if node else None
        runtime = self._runtimes.get(data["id"])
        process = runtime.process if runtime and self._alive(runtime) else None
        data["pid"] = process.pid if process else None
        cpu = 0.0
        memory = 0
        listening = False
        if process:
            cpu, memory = self._process_metrics(process)
            listening = self._listening(process, data["port"])
        data["cpu_percent"] = round(cpu, 2)
        data["memory_bytes"] = memory
        data["listening"] = listening
        return ServicePublic.model_validate(data)

    def _row(self, service_id: int) -> Any:
        row = self.db.one("SELECT * FROM services WHERE id=?", (service_id,))
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "服务不存在")
        return row

    def list_services(self) -> list[ServicePublic]:
        return [self._public(row) for row in self.db.all("SELECT * FROM services ORDER BY id")]

    def get_service(self, service_id: int) -> ServicePublic:
        return self._public(self._row(service_id))

    def _validate_subscription(self, subscription_id: int | None) -> None:
        if subscription_id is not None and not self.db.one(
            "SELECT id FROM subscriptions WHERE id=?", (subscription_id,)
        ):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "关联的订阅不存在")

    @staticmethod
    def _parse_tcp_target(target: str) -> tuple[str, int]:
        try:
            parsed = urlsplit(f"//{target}")
            if not parsed.hostname or parsed.port is None or parsed.path not in {"", "/"}:
                raise ValueError
            return parsed.hostname, parsed.port
        except ValueError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "TCP healthTarget 必须为 host:port",
            ) from exc

    def _validate_health(self, config: ServiceCreate) -> None:
        if config.health_check == "tcp":
            if config.health_target:
                self._parse_tcp_target(config.health_target)
            elif not config.port:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "TCP 健康检查需要 healthTarget 或 port",
                )
        elif config.health_check == "http":
            target = config.health_target or (
                f"http://127.0.0.1:{config.port}/" if config.port else None
            )
            if not target:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "HTTP 健康检查需要 healthTarget 或 port",
                )
            try:
                parsed = urlsplit(target)
                if (
                    parsed.scheme not in {"http", "https"}
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.fragment
                ):
                    raise ValueError
                _ = parsed.port
            except ValueError as exc:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "HTTP healthTarget 必须是不含凭证和 fragment 的 http/https URL",
                ) from exc

    @staticmethod
    def _validate_future_expiration(config: ServiceCreate) -> None:
        if config.expires_at is not None and config.expires_at <= utc_now():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "expiresAt 必须晚于当前时间")

    def create_service(self, payload: ServiceCreate) -> ServicePublic:
        self._validate_health(payload)
        self._validate_future_expiration(payload)
        self._validate_subscription(payload.subscription_id)
        now = utc_now().isoformat()
        service_id = self.db.execute(
            """
            INSERT INTO services(
                name,description,mode,command,args_json,working_dir,port,health_check,
                health_target,auto_restart,max_retries,restart_backoff_seconds,subscription_id,proxy_node_id,
                restart_on_subscription,expires_at,env_json,enabled_desired,status,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,'stopped',?,?)
            """,
            (
                payload.name,
                payload.description,
                payload.mode,
                payload.command,
                dumps(payload.args),
                payload.working_dir,
                payload.port,
                payload.health_check,
                payload.health_target,
                int(payload.auto_restart),
                payload.max_retries,
                payload.restart_backoff_seconds,
                payload.subscription_id,
                payload.proxy_node_id,
                int(payload.restart_on_subscription),
                payload.expires_at.isoformat() if payload.expires_at else None,
                dumps(payload.env_vars),
                now,
                now,
            ),
        )
        self.db.event("service.created", f"服务 {payload.name} 已创建", "success", service_id)
        return self.get_service(service_id)

    def update_service(self, service_id: int, payload: ServiceUpdate) -> ServicePublic:
        row = self._row(service_id)
        changed = payload.model_fields_set
        runtime = self._runtimes.get(service_id)
        protected = {"command", "args", "working_dir", "port", "health_check", "health_target", "env_vars"}
        if runtime and self._alive(runtime) and changed & protected:
            raise HTTPException(status.HTTP_409_CONFLICT, "请先停止服务再修改进程配置")
        if not changed:
            return self._public(row)

        current = self._config_from_row(row)
        updates = payload.model_dump(exclude_unset=True)
        merged = current.model_copy(update=updates)
        self._validate_health(merged)
        self._validate_future_expiration(merged)
        self._validate_subscription(merged.subscription_id)

        columns = {
            "name": "name",
            "description": "description",
            "command": "command",
            "args": "args_json",
            "working_dir": "working_dir",
            "port": "port",
            "health_check": "health_check",
            "health_target": "health_target",
            "auto_restart": "auto_restart",
            "max_retries": "max_retries",
            "restart_backoff_seconds": "restart_backoff_seconds",
            "subscription_id": "subscription_id",
            "proxy_node_id": "proxy_node_id",
            "restart_on_subscription": "restart_on_subscription",
            "expires_at": "expires_at",
            "env_vars": "env_json",
        }
        assignments: list[str] = []
        values: list[Any] = []
        for field in changed:
            value = updates[field]
            if field == "args" or field == "env_vars":
                value = dumps(value)
            elif field == "expires_at":
                value = value.isoformat() if value else None
            elif field in {"auto_restart", "restart_on_subscription"}:
                value = int(value)
            assignments.append(f"{columns[field]}=?")
            values.append(value)
        assignments.append("updated_at=?")
        values.extend([utc_now().isoformat(), service_id])
        self.db.execute(f"UPDATE services SET {','.join(assignments)} WHERE id=?", tuple(values))
        self.db.event("service.updated", f"服务 {merged.name} 配置已更新", service_id=service_id)
        return self.get_service(service_id)

    @staticmethod
    def _config_from_row(row: Any) -> ServiceCreate:
        return ServiceCreate.model_validate(
            {
                "name": row["name"],
                "description": row["description"],
                "mode": row["mode"],
                "command": row["command"],
                "args": loads(row["args_json"], []),
                "workingDir": row["working_dir"],
                "port": row["port"],
                "healthCheck": row["health_check"],
                "healthTarget": row["health_target"],
                "autoRestart": bool(row["auto_restart"]),
                "maxRetries": row["max_retries"],
                "restartBackoffSeconds": row["restart_backoff_seconds"],
                "subscriptionId": row["subscription_id"],
                "proxyNodeId": row["proxy_node_id"],
                "restartOnSubscription": bool(row["restart_on_subscription"]),
                "expiresAt": row["expires_at"],
                "envVars": loads(row["env_json"], {}),
            }
        )

    async def adopt_service(self, payload: ServiceAdopt) -> ServicePublic:
        """Attach an existing process without signalling or respawning it."""
        self._validate_health(payload)
        self._validate_future_expiration(payload)
        self._validate_subscription(payload.subscription_id)
        async with self._operation_lock:
            for existing in self.db.all("SELECT * FROM services WHERE pid=?", (payload.pid,)):
                if self._verified_process(existing["pid"], existing["process_create_time"]):
                    raise HTTPException(status.HTTP_409_CONFLICT, "该进程已被托管")
            process = self._verified_process(payload.pid, payload.process_create_time)
            if process is None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "进程已退出或 PID 已复用，请刷新进程列表后重试",
                )
            try:
                executable = process.exe() or None
                command_line = process.cmdline()
                args = command_line[1:] if command_line else []
                name = process.name()
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError) as exc:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "无法读取进程启动信息") from exc
            reason = adoption_block_reason(payload.pid, name, executable, args, managed=False)
            if reason:
                raise HTTPException(status.HTTP_403_FORBIDDEN, reason)
            working_dir = payload.working_dir
            if not working_dir:
                try:
                    working_dir = process.cwd()
                except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                    working_dir = None
            now = utc_now()
            started_at = datetime.fromtimestamp(payload.process_create_time, timezone.utc)
            service_id = self.db.execute(
                """
                INSERT INTO services(
                    name,description,mode,command,args_json,working_dir,port,health_check,
                    health_target,auto_restart,max_retries,restart_backoff_seconds,subscription_id,
                    restart_on_subscription,expires_at,env_json,enabled_desired,status,pid,
                    process_create_time,started_at,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'{}',1,'running',?,?,?,?,?)
                """,
                (
                    payload.name,
                    payload.description,
                    payload.mode,
                    executable,
                    dumps(args),
                    working_dir,
                    payload.port,
                    payload.health_check,
                    payload.health_target,
                    int(payload.auto_restart),
                    payload.max_retries,
                    payload.restart_backoff_seconds,
                    payload.subscription_id,
                    int(payload.restart_on_subscription),
                    payload.expires_at.isoformat() if payload.expires_at else None,
                    payload.pid,
                    payload.process_create_time,
                    started_at.isoformat(),
                    now.isoformat(),
                    now.isoformat(),
                ),
            )
            self._runtimes[service_id] = ServiceRuntime(
                process=process,
                popen=None,
                create_time=payload.process_create_time,
                started_monotonic=time.monotonic(),
                stable_since=time.monotonic(),
            )
            self.db.event(
                "service.adopted",
                f"已接管现有进程 {payload.name}（PID {payload.pid}），未发送启动或停止信号",
                "success",
                service_id,
            )
            return self.get_service(service_id)

    async def rebind_service(self, service_id: int, payload: ServiceRebind) -> ServicePublic:
        """Reattach a managed service to an already running replacement process."""
        row = self._row(service_id)
        runtime = self._runtimes.get(service_id)
        if runtime and self._alive(runtime):
            if runtime.process and runtime.process.pid == payload.pid:
                return self.get_service(service_id)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "当前托管进程仍在运行，请先停止后再重绑",
            )
        async with self._operation_lock:
            for other in self.db.all(
                "SELECT id FROM services WHERE pid=? AND id<>?", (payload.pid, service_id)
            ):
                if self._verified_process(payload.pid, other["process_create_time"]):
                    raise HTTPException(status.HTTP_409_CONFLICT, "该进程已由其他服务托管")
            process = self._verified_process(payload.pid, payload.process_create_time)
            if process is None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "进程已退出或 PID 已复用，请刷新后重试",
                )
            try:
                executable = process.exe() or None
                command_line = process.cmdline()
                args = command_line[1:] if command_line else []
                name = process.name()
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError) as exc:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "无法读取进程启动信息") from exc
            reason = adoption_block_reason(payload.pid, name, executable, args, managed=False)
            if reason:
                raise HTTPException(status.HTTP_403_FORBIDDEN, reason)
            port = row["port"]
            if port and not self._listening(process, port):
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"目标进程未监听服务端口 {port}",
                )
            working_dir = row["working_dir"]
            if not working_dir:
                try:
                    working_dir = process.cwd()
                except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                    pass
            started_at = datetime.fromtimestamp(payload.process_create_time, timezone.utc)
            now = utc_now().isoformat()
            self.db.execute(
                """
                UPDATE services SET command=?,args_json=?,working_dir=?,status='running',
                    enabled_desired=1,pid=?,process_create_time=?,started_at=?,last_error=NULL,
                    updated_at=?
                WHERE id=?
                """,
                (
                    executable,
                    dumps(args),
                    working_dir,
                    payload.pid,
                    payload.process_create_time,
                    started_at.isoformat(),
                    now,
                    service_id,
                ),
            )
            self._runtimes[service_id] = ServiceRuntime(
                process=process,
                popen=None,
                create_time=payload.process_create_time,
                started_monotonic=time.monotonic(),
                stable_since=time.monotonic(),
            )
            self.db.event(
                "service.rebound",
                f"服务 {row['name']} 已重绑到现有进程 PID {payload.pid}，未发送启动或停止信号",
                "success",
                service_id,
            )
            return self.get_service(service_id)

    async def delete_service(self, service_id: int) -> None:
        row = self._row(service_id)
        await self.stop_service(service_id, missing_ok=True)
        async with self._operation_lock:
            self.db.execute("DELETE FROM services WHERE id=?", (service_id,))
            self._runtimes.pop(service_id, None)
        self.db.event("service.deleted", f"服务 {row['name']} 已删除")

    # ---------- process lifecycle ----------

    async def start(self) -> None:
        self._stopping = False
        await asyncio.to_thread(self._recover_processes)
        self._task = asyncio.create_task(self._monitor_loop(), name="proxydeck-process-monitor")

    async def shutdown(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        # Intentionally do not terminate managed processes during backend shutdown.

    def _recover_processes(self) -> None:
        now = time.monotonic()
        for row in self.db.all("SELECT * FROM services"):
            service_id = row["id"]
            process = self._verified_process(row["pid"], row["process_create_time"])
            if process:
                self._runtimes[service_id] = ServiceRuntime(
                    process=process,
                    create_time=row["process_create_time"],
                    started_monotonic=now,
                    stable_since=now,
                )
                self.db.execute(
                    "UPDATE services SET status='running',last_error=NULL,updated_at=? WHERE id=?",
                    (utc_now().isoformat(), service_id),
                )
                continue

            runtime = ServiceRuntime(started_monotonic=now)
            self._runtimes[service_id] = runtime
            expired = self._is_expired(row)
            if expired:
                self.db.execute(
                    """UPDATE services SET enabled_desired=0,status='stopped',pid=NULL,
                    process_create_time=NULL,started_at=NULL,last_error=?,updated_at=? WHERE id=?""",
                    ("临时服务已到期", utc_now().isoformat(), service_id),
                )
            elif row["enabled_desired"]:
                # A backend restart is not a service failure: restore desired services once,
                # even when autoRestart was disabled. A stale/mismatched PID is never signalled.
                runtime.next_restart_monotonic = now
                self.db.execute(
                    """UPDATE services SET status='stopped',pid=NULL,process_create_time=NULL,
                    started_at=NULL,last_error=?,updated_at=? WHERE id=?""",
                    ("等待恢复服务进程", utc_now().isoformat(), service_id),
                )
            else:
                self.db.execute(
                    """UPDATE services SET status='stopped',pid=NULL,process_create_time=NULL,
                    started_at=NULL,updated_at=? WHERE id=?""",
                    (utc_now().isoformat(), service_id),
                )

    async def start_service(self, service_id: int) -> ServicePublic:
        async with self._operation_lock:
            row = self._row(service_id)
            runtime = self._runtimes.setdefault(service_id, ServiceRuntime())
            if self._alive(runtime):
                return self._public(row)
            if self._is_expired(row):
                await self._expire_locked(row)
                raise HTTPException(status.HTTP_409_CONFLICT, "临时服务已到期，无法启动")
            self.db.execute(
                """UPDATE services SET enabled_desired=1,status='starting',last_error=NULL,
                restart_count=0,updated_at=? WHERE id=?""",
                (utc_now().isoformat(), service_id),
            )
            runtime.retry_attempts = 0
            runtime.retry_exhausted = False
            runtime.health_failures = 0
            runtime.next_restart_monotonic = None
            try:
                await asyncio.to_thread(self._spawn_locked, self._row(service_id), runtime)
            except HTTPException:
                self.db.execute(
                    "UPDATE services SET enabled_desired=0,status='failed',updated_at=? WHERE id=?",
                    (utc_now().isoformat(), service_id),
                )
                raise
            except Exception as exc:
                message = self._safe_os_error(exc)
                self.db.execute(
                    """UPDATE services SET enabled_desired=0,status='failed',last_error=?,updated_at=?
                    WHERE id=?""",
                    (message, utc_now().isoformat(), service_id),
                )
                self.db.event("service.start_failed", "服务启动失败", "error", service_id)
                raise HTTPException(status.HTTP_400_BAD_REQUEST, message) from exc
            return self.get_service(service_id)

    def _spawn_locked(self, row: Any, runtime: ServiceRuntime) -> None:
        if runtime.process and self._alive(runtime):
            return
        if self._is_expired(row):
            raise HTTPException(status.HTTP_409_CONFLICT, "临时服务已到期")
        port = row["port"]
        if port:
            listener = self._port_listener(port)
            if listener is not None:
                detail = f"端口 {port} 已被占用"
                if listener > 0:
                    detail += f"（PID {listener}）"
                self.db.execute(
                    "UPDATE services SET status='failed',last_error=?,updated_at=? WHERE id=?",
                    (detail, utc_now().isoformat(), row["id"]),
                )
                raise HTTPException(status.HTTP_409_CONFLICT, detail)

        working_dir = row["working_dir"]
        if working_dir:
            directory = Path(working_dir).expanduser()
            if not directory.is_dir():
                message = "workingDir 不是有效目录"
                self.db.execute(
                    "UPDATE services SET status='failed',last_error=?,updated_at=? WHERE id=?",
                    (message, utc_now().isoformat(), row["id"]),
                )
                raise HTTPException(status.HTTP_400_BAD_REQUEST, message)

        env = os.environ.copy()
        env.update(loads(row["env_json"], {}))
        log_path = self.settings.log_dir / f"service-{row['id']}.log"
        # Keep at most two bounded log files per service. Rotation happens only while
        # the process is stopped, so Windows never has to replace an open handle.
        if log_path.exists() and log_path.stat().st_size >= 10 * 1024 * 1024:
            os.replace(log_path, log_path.with_suffix(".1.log"))
        log_handle = log_path.open("ab", buffering=0)
        try:
            popen = subprocess.Popen(
                [row["command"], *loads(row["args_json"], [])],
                cwd=working_dir,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                shell=False,
                start_new_session=os.name != "nt",
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )
            process = psutil.Process(popen.pid)
            create_time = process.create_time()
        finally:
            log_handle.close()

        now = time.monotonic()
        runtime.process = process
        runtime.popen = popen
        runtime.create_time = create_time
        runtime.started_monotonic = now
        runtime.health_failures = 0
        runtime.next_restart_monotonic = None
        runtime.stable_since = now
        self.db.execute(
            """UPDATE services SET enabled_desired=1,status='running',pid=?,process_create_time=?,
            started_at=?,last_exit_code=NULL,last_error=NULL,updated_at=? WHERE id=?""",
            (popen.pid, create_time, utc_now().isoformat(), utc_now().isoformat(), row["id"]),
        )
        self.db.event("service.started", f"服务 {row['name']} 已启动（PID {popen.pid}）", "success", row["id"])

    async def stop_service(self, service_id: int, missing_ok: bool = False) -> ServicePublic | None:
        async with self._operation_lock:
            try:
                row = self._row(service_id)
            except HTTPException:
                if missing_ok:
                    return None
                raise
            runtime = self._runtimes.setdefault(service_id, ServiceRuntime())
            # Persist intent before signalling anything so the monitor cannot resurrect it.
            self.db.execute(
                "UPDATE services SET enabled_desired=0,status='stopping',updated_at=? WHERE id=?",
                (utc_now().isoformat(), service_id),
            )
            runtime.next_restart_monotonic = None
            await asyncio.to_thread(self._terminate_runtime, runtime, row["name"], service_id)
            self.db.execute(
                """UPDATE services SET status='stopped',pid=NULL,process_create_time=NULL,
                started_at=NULL,last_error=NULL,updated_at=? WHERE id=?""",
                (utc_now().isoformat(), service_id),
            )
            self.db.event("service.stopped", f"服务 {row['name']} 已停止", service_id=service_id)
            return self.get_service(service_id)

    async def restart_service(self, service_id: int, from_subscription: bool = False) -> ServicePublic:
        async with self._operation_lock:
            row = self._row(service_id)
            if self._is_expired(row):
                await self._expire_locked(row)
                raise HTTPException(status.HTTP_409_CONFLICT, "临时服务已到期，无法重启")
            runtime = self._runtimes.setdefault(service_id, ServiceRuntime())
            self.db.execute(
                """UPDATE services SET enabled_desired=1,status='restarting',last_error=NULL,
                restart_count=restart_count+1,updated_at=? WHERE id=?""",
                (utc_now().isoformat(), service_id),
            )
            runtime.next_restart_monotonic = None
            runtime.retry_attempts = 0
            runtime.retry_exhausted = False
            await asyncio.to_thread(self._terminate_runtime, runtime, row["name"], service_id)
            try:
                await asyncio.to_thread(self._spawn_locked, self._row(service_id), runtime)
            except HTTPException:
                self.db.execute(
                    "UPDATE services SET enabled_desired=0,status='failed',updated_at=? WHERE id=?",
                    (utc_now().isoformat(), service_id),
                )
                raise
            except Exception as exc:
                message = self._safe_os_error(exc)
                self.db.execute(
                    """UPDATE services SET enabled_desired=0,status='failed',last_error=?,updated_at=?
                    WHERE id=?""",
                    (message, utc_now().isoformat(), service_id),
                )
                raise HTTPException(status.HTTP_400_BAD_REQUEST, message) from exc
            if from_subscription:
                self.db.event(
                    "service.subscription_restarted",
                    f"服务 {row['name']} 已随订阅更新重启",
                    "info",
                    service_id,
                )
            return self.get_service(service_id)

    async def restart_for_subscription(self, subscription_id: int) -> None:
        rows = self.db.all(
            """SELECT id FROM services WHERE subscription_id=? AND restart_on_subscription=1
            AND enabled_desired=1 ORDER BY id""",
            (subscription_id,),
        )
        for row in rows:
            service_id = row["id"]
            runtime = self._runtimes.get(service_id)
            if not runtime or not self._alive(runtime):
                continue
            try:
                await self.restart_service(service_id, from_subscription=True)
            except HTTPException as exc:
                self.db.event(
                    "service.subscription_restart_failed",
                    f"关联服务重启失败：{exc.detail}",
                    "error",
                    service_id,
                )

    def _terminate_runtime(self, runtime: ServiceRuntime, name: str, service_id: int) -> None:
        process = runtime.process
        if process and self._alive(runtime):
            processes: list[psutil.Process] = []
            try:
                processes.extend(process.children(recursive=True))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            processes.append(process)
            for item in processes:
                try:
                    item.terminate()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            _, alive = psutil.wait_procs(processes, timeout=self.settings.stop_timeout_seconds)
            for item in alive:
                try:
                    item.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            if alive:
                psutil.wait_procs(alive, timeout=1)
        elif process:
            self.db.event(
                "service.pid_mismatch",
                f"服务 {name} 的 PID 已失效或被复用，未发送停止信号",
                "warning",
                service_id,
            )
        if runtime.popen:
            try:
                runtime.popen.wait(timeout=0.2)
            except (subprocess.TimeoutExpired, OSError):
                pass
        runtime.process = None
        runtime.popen = None
        runtime.create_time = None
        runtime.health_failures = 0

    @staticmethod
    def _safe_os_error(exc: Exception) -> str:
        if isinstance(exc, FileNotFoundError):
            return "服务命令不存在或不可执行"
        if isinstance(exc, PermissionError):
            return "服务命令没有执行权限"
        return f"进程操作失败：{type(exc).__name__}"

    # ---------- monitoring ----------

    async def _monitor_loop(self) -> None:
        while not self._stopping:
            try:
                await self.monitor_once()
                if self._sample_callback and time.monotonic() - self._last_sample >= self.settings.history_interval_seconds:
                    self._last_sample = time.monotonic()
                    running = sum(
                        row["status"] == "running" for row in self.db.all("SELECT status FROM services")
                    )
                    await self._sample_callback(running)
            except asyncio.CancelledError:
                raise
            except Exception:
                # Keep the supervisor alive. Specific operational errors are persisted per service.
                pass
            await asyncio.sleep(self.settings.monitor_interval_seconds)

    async def monitor_once(self) -> None:
        async with self._operation_lock:
            for original in self.db.all("SELECT * FROM services ORDER BY id"):
                service_id = original["id"]
                runtime = self._runtimes.setdefault(service_id, ServiceRuntime())
                row = self._row(service_id)
                if self._is_expired(row):
                    await self._expire_locked(row)
                    continue

                if runtime.next_restart_monotonic is not None:
                    if time.monotonic() >= runtime.next_restart_monotonic:
                        await self._automatic_restart_locked(row, runtime)
                    continue

                if runtime.process and not self._alive(runtime):
                    exit_code = runtime.popen.poll() if runtime.popen else None
                    runtime.process = None
                    runtime.popen = None
                    runtime.create_time = None
                    runtime.health_failures = 0
                    failed = exit_code not in {0, None}
                    self.db.execute(
                        """UPDATE services SET status=?,pid=NULL,process_create_time=NULL,started_at=NULL,
                        last_exit_code=?,last_error=?,updated_at=? WHERE id=?""",
                        (
                            "failed" if failed else "stopped",
                            exit_code,
                            "进程异常退出" if failed else "进程已退出",
                            utc_now().isoformat(),
                            service_id,
                        ),
                    )
                    if row["enabled_desired"] and row["auto_restart"]:
                        self._schedule_retry(row, runtime, "进程退出，等待自动重启")
                    elif row["enabled_desired"]:
                        self.db.execute(
                            "UPDATE services SET enabled_desired=0,updated_at=? WHERE id=?",
                            (utc_now().isoformat(), service_id),
                        )
                    self.db.event(
                        "service.exited",
                        f"服务 {row['name']} 已退出" + (f"（退出码 {exit_code}）" if exit_code is not None else ""),
                        "error" if failed else "warning",
                        service_id,
                    )
                    continue

                if runtime.process:
                    await self._check_health_locked(row, runtime)

    def _schedule_retry(self, row: Any, runtime: ServiceRuntime, reason: str) -> None:
        if runtime.retry_exhausted:
            return
        if runtime.retry_attempts >= row["max_retries"]:
            runtime.next_restart_monotonic = None
            runtime.retry_exhausted = True
            message = f"已达到最大重试次数（{row['max_retries']}）"
            self.db.execute(
                "UPDATE services SET status='failed',last_error=?,updated_at=? WHERE id=?",
                (message, utc_now().isoformat(), row["id"]),
            )
            self.db.event("service.retry_exhausted", f"服务 {row['name']} {message}", "error", row["id"])
            return
        runtime.retry_attempts += 1
        delay = min(300.0, row["restart_backoff_seconds"] * (2 ** (runtime.retry_attempts - 1)))
        runtime.next_restart_monotonic = time.monotonic() + delay
        self.db.execute(
            """UPDATE services SET status='restarting',restart_count=restart_count+1,
            last_error=?,updated_at=? WHERE id=?""",
            (f"{reason}；第 {runtime.retry_attempts} 次重试将在 {delay:.1f} 秒后进行", utc_now().isoformat(), row["id"]),
        )

    async def _automatic_restart_locked(self, row: Any, runtime: ServiceRuntime) -> None:
        runtime.next_restart_monotonic = None
        if self._is_expired(row):
            await self._expire_locked(row)
            return
        await asyncio.to_thread(self._terminate_runtime, runtime, row["name"], row["id"])
        try:
            await asyncio.to_thread(self._spawn_locked, self._row(row["id"]), runtime)
            self.db.event("service.restarted", f"服务 {row['name']} 自动重启成功", "success", row["id"])
        except Exception as exc:
            message = exc.detail if isinstance(exc, HTTPException) else self._safe_os_error(exc)
            self.db.execute(
                "UPDATE services SET status='failed',last_error=?,updated_at=? WHERE id=?",
                (str(message), utc_now().isoformat(), row["id"]),
            )
            if row["enabled_desired"] and row["auto_restart"]:
                self._schedule_retry(row, runtime, "自动重启失败")

    async def _check_health_locked(self, row: Any, runtime: ServiceRuntime) -> None:
        if row["health_check"] == "none":
            if runtime.stable_since and time.monotonic() - runtime.stable_since >= 60:
                runtime.retry_attempts = 0
            if row["status"] != "running":
                self.db.execute(
                    "UPDATE services SET status='running',last_error=NULL,updated_at=? WHERE id=?",
                    (utc_now().isoformat(), row["id"]),
                )
            return
        if time.monotonic() - runtime.started_monotonic < self.settings.health_grace_seconds:
            return

        healthy = await self._health_probe(row)
        if healthy:
            runtime.health_failures = 0
            runtime.retry_exhausted = False
            if runtime.stable_since and time.monotonic() - runtime.stable_since >= 60:
                runtime.retry_attempts = 0
            if row["status"] != "running" or row["last_error"]:
                self.db.execute(
                    "UPDATE services SET status='running',last_error=NULL,updated_at=? WHERE id=?",
                    (utc_now().isoformat(), row["id"]),
                )
            return

        if runtime.retry_exhausted:
            if row["status"] != "failed":
                self.db.execute(
                    "UPDATE services SET status='failed',last_error=?,updated_at=? WHERE id=?",
                    (f"已达到最大重试次数（{row['max_retries']}）", utc_now().isoformat(), row["id"]),
                )
            return

        runtime.health_failures += 1
        count = runtime.health_failures
        self.db.execute(
            "UPDATE services SET status='degraded',last_error=?,updated_at=? WHERE id=?",
            (f"健康检查连续失败 {count} 次", utc_now().isoformat(), row["id"]),
        )
        if count >= self.settings.health_failure_threshold:
            runtime.health_failures = 0
            if row["enabled_desired"] and row["auto_restart"]:
                self._schedule_retry(row, runtime, "健康检查连续失败")
            else:
                self.db.event(
                    "service.unhealthy",
                    f"服务 {row['name']} 健康检查连续失败 {count} 次",
                    "error",
                    row["id"],
                )

    async def _health_probe(self, row: Any) -> bool:
        try:
            if row["health_check"] == "tcp":
                target = row["health_target"] or f"127.0.0.1:{row['port']}"
                host, port = self._parse_tcp_target(target)
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(host, port), timeout=3
                )
                del reader
                writer.close()
                await writer.wait_closed()
                return True
            target = row["health_target"] or f"http://127.0.0.1:{row['port']}/"
            timeout = httpx.Timeout(5.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                response = await client.get(target)
                return 200 <= response.status_code < 400
        except (OSError, asyncio.TimeoutError, httpx.HTTPError, ValueError):
            return False

    async def _expire_locked(self, row: Any) -> None:
        runtime = self._runtimes.setdefault(row["id"], ServiceRuntime())
        self.db.execute(
            "UPDATE services SET enabled_desired=0,status='stopping',updated_at=? WHERE id=?",
            (utc_now().isoformat(), row["id"]),
        )
        runtime.next_restart_monotonic = None
        await asyncio.to_thread(self._terminate_runtime, runtime, row["name"], row["id"])
        self.db.execute(
            """UPDATE services SET status='stopped',pid=NULL,process_create_time=NULL,started_at=NULL,
            last_error=?,updated_at=? WHERE id=?""",
            ("临时服务已到期", utc_now().isoformat(), row["id"]),
        )
        self.db.event("service.expired", f"临时服务 {row['name']} 已到期停止", "warning", row["id"])

    # ---------- process information ----------

    @staticmethod
    def _verified_process(pid: int | None, create_time: float | None) -> psutil.Process | None:
        if not pid or create_time is None or pid == os.getpid():
            return None
        try:
            process = psutil.Process(pid)
            if not process.is_running() or process.status() == psutil.STATUS_ZOMBIE:
                return None
            # A small tolerance covers filesystem/platform timestamp rounding only.
            if abs(process.create_time() - create_time) > 0.01:
                return None
            return process
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            return None

    def _alive(self, runtime: ServiceRuntime) -> bool:
        if runtime.process is None:
            return False
        return self._verified_process(runtime.process.pid, runtime.create_time) is not None

    @staticmethod
    def _process_metrics(process: psutil.Process) -> tuple[float, int]:
        processes = [process]
        try:
            processes.extend(process.children(recursive=True))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        cpu = 0.0
        memory = 0
        for item in processes:
            try:
                cpu += item.cpu_percent(interval=None)
                memory += item.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return cpu, memory

    @staticmethod
    def _port_listener(port: int) -> int | None:
        try:
            for connection in psutil.net_connections(kind="tcp"):
                if (
                    connection.laddr
                    and connection.laddr.port == port
                    and connection.status == psutil.CONN_LISTEN
                ):
                    return connection.pid or 0
        except (psutil.AccessDenied, PermissionError):
            # Limited fallback when connection ownership is restricted by the OS.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                try:
                    sock.bind(("", port))
                except OSError:
                    return 0
        return None

    @staticmethod
    def _listening(process: psutil.Process, port: int | None) -> bool:
        if not port:
            return False
        pids = {process.pid}
        try:
            pids.update(child.pid for child in process.children(recursive=True))
            for connection in psutil.net_connections(kind="tcp"):
                if (
                    connection.pid in pids
                    and connection.laddr
                    and connection.laddr.port == port
                    and connection.status == psutil.CONN_LISTEN
                ):
                    return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, PermissionError):
            pass
        return False

    @staticmethod
    def _is_expired(row: Any) -> bool:
        if row["mode"] != "temporary" or not row["expires_at"]:
            return False
        try:
            expires = datetime.fromisoformat(row["expires_at"])
            return expires <= datetime.now(timezone.utc)
        except (ValueError, TypeError):
            return True

    async def read_logs(self, service_id: int, tail: int) -> list[str]:
        self._row(service_id)
        path = self.settings.log_dir / f"service-{service_id}.log"

        def read() -> list[str]:
            if not path.exists():
                return []
            with path.open("rb") as handle:
                lines = deque(handle, maxlen=tail)
            return [line.rstrip(b"\r\n").decode("utf-8", errors="replace") for line in lines]

        return await asyncio.to_thread(read)
