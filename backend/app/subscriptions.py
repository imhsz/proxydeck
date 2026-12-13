from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import os
import socket
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException, status

from .config import Settings
from .database import Database
from .schemas import SubscriptionCreate, SubscriptionPublic, SubscriptionUpdate, utc_now
from .services import ServiceManager


class SubscriptionError(Exception):
    """An error safe to show to users and persist in audit-visible fields."""


def _parsed_url(url: str) -> Any:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError
        _ = parsed.port
        return parsed
    except ValueError as exc:
        raise SubscriptionError(
            "订阅 URL 必须是不含凭证和 fragment 的 http/https 地址"
        ) from exc


def _ip_allowed(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
    )


def validate_url_at_creation(url: str, allow_private: bool) -> None:
    parsed = _parsed_url(url)
    hostname = parsed.hostname or ""
    if allow_private:
        return
    if hostname.lower() == "localhost" or hostname.lower().endswith(".localhost"):
        raise SubscriptionError("默认禁止访问环回、私网或链路本地订阅地址")
    try:
        addresses = [ipaddress.ip_address(hostname)]
    except ValueError:
        return
    if any(not _ip_allowed(str(address)) for address in addresses):
        raise SubscriptionError("默认禁止访问环回、私网或链路本地订阅地址")


async def validate_resolved_url(url: str, allow_private: bool) -> None:
    parsed = _parsed_url(url)
    if allow_private:
        return
    validate_url_at_creation(url, allow_private=False)
    host = parsed.hostname or ""
    try:
        ipaddress.ip_address(host)
        return
    except ValueError:
        pass
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(
                host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
            ),
            timeout=5,
        )
    except (socket.gaierror, asyncio.TimeoutError, OSError) as exc:
        raise SubscriptionError("无法解析订阅地址") from exc
    if not infos:
        raise SubscriptionError("无法解析订阅地址")
    if any(not _ip_allowed(info[4][0]) for info in infos):
        raise SubscriptionError("默认禁止访问环回、私网或链路本地订阅地址")


def mask_url(url: str) -> str:
    parsed = _parsed_url(url)
    host = parsed.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if parsed.scheme == "https" else 80
    port = f":{parsed.port}" if parsed.port and parsed.port != default_port else ""
    return f"{parsed.scheme}://{host}{port}/…"


class SubscriptionManager:
    def __init__(self, db: Database, settings: Settings, services: ServiceManager):
        self.db = db
        self.settings = settings
        self.services = services
        self._locks: dict[int, asyncio.Lock] = {}
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    def _row(self, subscription_id: int) -> Any:
        row = self.db.one("SELECT * FROM subscriptions WHERE id=?", (subscription_id,))
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "订阅不存在")
        return row

    @staticmethod
    def _public(row: Any) -> SubscriptionPublic:
        return SubscriptionPublic.model_validate(
            {
                "id": row["id"],
                "name": row["name"],
                "maskedUrl": mask_url(row["url"]),
                "outputPath": row["output_path"],
                "intervalSeconds": row["interval_seconds"],
                "autoRefresh": bool(row["auto_refresh"]),
                "lastRefreshAt": row["last_refresh_at"],
                "nextRefreshAt": row["next_refresh_at"],
                "lastStatus": row["last_status"],
                "lastError": row["last_error"],
                "contentHash": row["content_hash"],
                "contentSize": row["content_size"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
            }
        )

    def list_subscriptions(self) -> list[SubscriptionPublic]:
        return [self._public(row) for row in self.db.all("SELECT * FROM subscriptions ORDER BY id")]

    def get_subscription(self, subscription_id: int) -> SubscriptionPublic:
        return self._public(self._row(subscription_id))

    def resolve_output_path(self, raw_path: str) -> Path:
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = self.settings.default_subscription_root / candidate
        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "outputPath 无效") from exc
        if not any(
            resolved != root and resolved.is_relative_to(root)
            for root in self.settings.subscription_roots
        ):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "outputPath 必须位于允许的订阅写入根目录内",
            )
        return resolved

    def create_subscription(self, payload: SubscriptionCreate) -> SubscriptionPublic:
        try:
            validate_url_at_creation(payload.url, self.settings.allow_private_subscription_urls)
        except SubscriptionError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        output = self.resolve_output_path(payload.output_path)
        now = utc_now()
        next_refresh = now + timedelta(seconds=payload.interval_seconds) if payload.auto_refresh else None
        subscription_id = self.db.execute(
            """INSERT INTO subscriptions(name,url,output_path,interval_seconds,auto_refresh,
            last_status,next_refresh_at,created_at,updated_at) VALUES(?,?,?,?,?,'idle',?,?,?)""",
            (
                payload.name,
                payload.url,
                str(output),
                payload.interval_seconds,
                int(payload.auto_refresh),
                next_refresh.isoformat() if next_refresh else None,
                now.isoformat(),
                now.isoformat(),
            ),
        )
        self.db.event(
            "subscription.created", f"订阅 {payload.name} 已创建", "success"
        )
        return self.get_subscription(subscription_id)

    def update_subscription(
        self, subscription_id: int, payload: SubscriptionUpdate
    ) -> SubscriptionPublic:
        row = self._row(subscription_id)
        changed = payload.model_fields_set
        if not changed:
            return self._public(row)
        updates = payload.model_dump(exclude_unset=True)
        if "url" in changed:
            try:
                validate_url_at_creation(
                    updates["url"], self.settings.allow_private_subscription_urls
                )
            except SubscriptionError as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        if "output_path" in changed:
            updates["output_path"] = str(self.resolve_output_path(updates["output_path"]))

        assignments: list[str] = []
        values: list[Any] = []
        for field in changed:
            value = updates[field]
            if field == "auto_refresh":
                value = int(value)
            assignments.append(f"{field}=?")
            values.append(value)
        if changed & {"url", "output_path"}:
            assignments.extend(["content_hash=?", "content_size=0"])
            values.append(None)
        if changed & {"auto_refresh", "interval_seconds", "url"}:
            auto_refresh = updates.get("auto_refresh", bool(row["auto_refresh"]))
            interval = updates.get("interval_seconds", row["interval_seconds"])
            next_refresh = utc_now() + timedelta(seconds=interval) if auto_refresh else None
            assignments.append("next_refresh_at=?")
            values.append(next_refresh.isoformat() if next_refresh else None)
        assignments.append("updated_at=?")
        values.extend([utc_now().isoformat(), subscription_id])
        self.db.execute(
            f"UPDATE subscriptions SET {','.join(assignments)} WHERE id=?", tuple(values)
        )
        name = updates.get("name", row["name"])
        self.db.event("subscription.updated", f"订阅 {name} 配置已更新")
        return self.get_subscription(subscription_id)

    async def delete_subscription(self, subscription_id: int) -> None:
        row = self._row(subscription_id)
        lock = self._locks.setdefault(subscription_id, asyncio.Lock())
        async with lock:
            self.db.execute("DELETE FROM subscriptions WHERE id=?", (subscription_id,))
            self._locks.pop(subscription_id, None)
        self.db.event("subscription.deleted", f"订阅 {row['name']} 已删除")

    async def start(self) -> None:
        self._stopping = False
        self._task = asyncio.create_task(
            self._refresh_loop(), name="proxydeck-subscription-refresh"
        )

    async def shutdown(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _refresh_loop(self) -> None:
        while not self._stopping:
            now = utc_now().isoformat()
            rows = self.db.all(
                """SELECT id FROM subscriptions WHERE auto_refresh=1
                AND next_refresh_at IS NOT NULL AND next_refresh_at<=? ORDER BY next_refresh_at""",
                (now,),
            )
            for row in rows:
                try:
                    await self.refresh(row["id"])
                except (HTTPException, SubscriptionError):
                    pass
            await asyncio.sleep(max(0.2, min(5.0, self.settings.monitor_interval_seconds)))

    async def refresh(self, subscription_id: int) -> SubscriptionPublic:
        row = self._row(subscription_id)
        lock = self._locks.setdefault(subscription_id, asyncio.Lock())
        async with lock:
            row = self._row(subscription_id)
            try:
                content = await self._fetch(row["url"])
                output = self.resolve_output_path(row["output_path"])
                await asyncio.to_thread(self._atomic_write, output, content)
            except (SubscriptionError, HTTPException) as exc:
                message = str(exc.detail if isinstance(exc, HTTPException) else exc)
                self._record_result(row, success=False, error=message)
                self.db.event("subscription.refresh_failed", f"订阅 {row['name']} 刷新失败：{message}", "error")
                raise HTTPException(status.HTTP_400_BAD_REQUEST, message) from exc
            except (OSError, httpx.HTTPError, asyncio.TimeoutError):
                message = "订阅下载或写入失败"
                self._record_result(row, success=False, error=message)
                self.db.event("subscription.refresh_failed", f"订阅 {row['name']} {message}", "error")
                raise HTTPException(status.HTTP_400_BAD_REQUEST, message)

            digest = hashlib.sha256(content).hexdigest()
            changed = digest != row["content_hash"]
            self._record_result(
                row, success=True, content_hash=digest, content_size=len(content)
            )
            self.db.event(
                "subscription.refreshed",
                f"订阅 {row['name']} 刷新成功" + ("，内容已变化" if changed else "，内容未变化"),
                "success",
            )
            if changed:
                await self.services.restart_for_subscription(subscription_id)
            return self.get_subscription(subscription_id)

    async def _fetch(self, url: str) -> bytes:
        timeout = httpx.Timeout(self.settings.subscription_timeout_seconds)
        headers = {"User-Agent": "ProxyDeck/1.0", "Accept": "*/*"}
        current = url
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            for redirect_count in range(self.settings.subscription_redirect_limit + 1):
                await validate_resolved_url(current, self.settings.allow_private_subscription_urls)
                try:
                    async with client.stream("GET", current, headers=headers) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise SubscriptionError("订阅重定向缺少 Location")
                            if redirect_count >= self.settings.subscription_redirect_limit:
                                raise SubscriptionError("订阅重定向次数超过限制")
                            current = urljoin(str(response.url), location)
                            continue
                        if response.status_code != 200:
                            raise SubscriptionError(
                                f"订阅服务器返回 HTTP {response.status_code}"
                            )
                        length = response.headers.get("content-length")
                        if length:
                            try:
                                if int(length) > self.settings.subscription_max_bytes:
                                    raise SubscriptionError("订阅内容超过 5MB 大小限制")
                            except ValueError:
                                pass
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) > self.settings.subscription_max_bytes:
                                raise SubscriptionError("订阅内容超过 5MB 大小限制")
                        return bytes(content)
                except SubscriptionError:
                    raise
                except (httpx.HTTPError, asyncio.TimeoutError, OSError) as exc:
                    raise SubscriptionError("订阅下载失败或连接超时") from exc
        raise SubscriptionError("订阅重定向次数超过限制")

    def _record_result(
        self,
        row: Any,
        success: bool,
        error: str | None = None,
        content_hash: str | None = None,
        content_size: int | None = None,
    ) -> None:
        now = utc_now()
        next_refresh = now + timedelta(seconds=row["interval_seconds"]) if row["auto_refresh"] else None
        self.db.execute(
            """UPDATE subscriptions SET last_refresh_at=?,next_refresh_at=?,last_status=?,
            last_error=?,content_hash=COALESCE(?,content_hash),
            content_size=COALESCE(?,content_size),updated_at=? WHERE id=?""",
            (
                now.isoformat(),
                next_refresh.isoformat() if next_refresh else None,
                "success" if success else "error",
                error,
                content_hash,
                content_size,
                now.isoformat(),
                row["id"],
            ),
        )

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        # Re-resolve after creating parent directories; existing symlinks cannot escape roots
        # because resolve_output_path is called again immediately before this operation.
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=path.parent, prefix=f".{path.name}.", delete=False
            ) as handle:
                temporary_name = handle.name
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
        finally:
            if temporary_name and os.path.exists(temporary_name):
                os.unlink(temporary_name)
