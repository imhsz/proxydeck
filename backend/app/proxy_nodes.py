from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException, status

from .database import Database, dumps, loads
from .node_sources import (
    build_xray_config,
    default_local_sources,
    fetch_subscription,
    find_xray_executable,
    mask_address,
    parse_subscription_text,
    parse_v2rayn_db,
)
from .schemas import (
    LocalSourceCandidate,
    NodeServiceCreate,
    ProxyNodePublic,
    ProxySubscriptionCreate,
    ProxySubscriptionPublic,
    ProxySubscriptionUpdate,
    ServiceCreate,
    ServicePublic,
    utc_now,
)
from .services import ServiceManager


def mask_location(location: str) -> str:
    parsed = urlsplit(location)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "***" if parsed.query else "", ""))
    return location


class ProxyNodeManager:
    def __init__(self, db: Database, services: ServiceManager):
        self.db = db
        self.services = services

    def _subscription_row(self, subscription_id: int) -> Any:
        row = self.db.one("SELECT * FROM proxy_subscriptions WHERE id=?", (subscription_id,))
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "节点订阅不存在")
        return row

    def _public_subscription(self, row: Any) -> ProxySubscriptionPublic:
        data = dict(row)
        data["masked_location"] = mask_location(data.pop("location"))
        data["auto_refresh"] = bool(data["auto_refresh"])
        data["enabled"] = bool(data["enabled"])
        return ProxySubscriptionPublic.model_validate(data)

    def list_subscriptions(self) -> list[ProxySubscriptionPublic]:
        return [
            self._public_subscription(row)
            for row in self.db.all("SELECT * FROM proxy_subscriptions ORDER BY id")
        ]

    def detect_sources(self) -> list[LocalSourceCandidate]:
        existing = {
            (row["kind"], row["location"])
            for row in self.db.all("SELECT kind,location FROM proxy_subscriptions")
        }
        return [
            LocalSourceCandidate.model_validate(
                {**item, "exists": (item["kind"], item["location"]) not in existing}
            )
            for item in default_local_sources()
        ]

    def create_subscription(self, payload: ProxySubscriptionCreate) -> ProxySubscriptionPublic:
        now = utc_now().isoformat()
        subscription_id = self.db.execute(
            """
            INSERT INTO proxy_subscriptions(
                name,kind,location,auto_refresh,refresh_interval_seconds,enabled,
                created_at,updated_at,next_refresh_at
            ) VALUES(?,?,?,?,?,1,?,?,?)
            """,
            (
                payload.name,
                payload.kind,
                payload.location,
                int(payload.auto_refresh),
                payload.refresh_interval_seconds,
                now,
                now,
                now if payload.auto_refresh else None,
            ),
        )
        self.db.event("proxy_subscription.created", f"节点订阅 {payload.name} 已创建", "success")
        return self._public_subscription(self._subscription_row(subscription_id))

    def update_subscription(self, subscription_id: int, payload: ProxySubscriptionUpdate) -> ProxySubscriptionPublic:
        self._subscription_row(subscription_id)
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            return self._public_subscription(self._subscription_row(subscription_id))
        assignments: list[str] = []
        values: list[Any] = []
        for field, value in updates.items():
            column = {
                "name": "name",
                "location": "location",
                "auto_refresh": "auto_refresh",
                "refresh_interval_seconds": "refresh_interval_seconds",
                "enabled": "enabled",
            }[field]
            assignments.append(f"{column}=?")
            values.append(int(value) if isinstance(value, bool) else value)
        assignments.extend(["updated_at=?", "next_refresh_at=?"])
        now = utc_now().isoformat()
        values.extend([now, now])
        values.append(subscription_id)
        self.db.execute(
            f"UPDATE proxy_subscriptions SET {','.join(assignments)} WHERE id=?",
            tuple(values),
        )
        return self._public_subscription(self._subscription_row(subscription_id))

    def delete_subscription(self, subscription_id: int) -> None:
        row = self._subscription_row(subscription_id)
        self.db.execute(
            "UPDATE services SET proxy_node_id=NULL WHERE proxy_node_id IN (SELECT id FROM proxy_nodes WHERE subscription_id=?)",
            (subscription_id,),
        )
        self.db.execute("DELETE FROM proxy_subscriptions WHERE id=?", (subscription_id,))
        self.db.event("proxy_subscription.deleted", f"节点订阅 {row['name']} 已删除")

    def refresh_subscription(self, subscription_id: int) -> ProxySubscriptionPublic:
        row = self._subscription_row(subscription_id)
        kind = row["kind"]
        location = row["location"]
        try:
            if kind == "local_v2rayn":
                nodes = parse_v2rayn_db(location, subscription_id)
                content_hash = ""
            elif kind == "local_clash":
                text = Path(location).expanduser().read_text(encoding="utf-8-sig", errors="replace")
                nodes = parse_subscription_text(text, subscription_id)
                content_hash = ""
            else:
                text, content_hash = fetch_subscription(location)
                nodes = parse_subscription_text(text, subscription_id)
        except (HTTPException, OSError, ValueError):
            now = utc_now().isoformat()
            self.db.execute(
                "UPDATE proxy_subscriptions SET last_status='error',last_error=?,last_refresh_at=?,updated_at=? WHERE id=?",
                ("读取或解析节点失败", now, now, subscription_id),
            )
            raise
        now_dt = utc_now()
        now = now_dt.isoformat()
        keys = [node["key"] for node in nodes]
        with self.db.transaction() as connection:
            connection.execute("BEGIN")
            for node in nodes:
                connection.execute(
                    """
                    INSERT INTO proxy_nodes(
                        subscription_id,node_key,remark,protocol,address,port,network,tls,
                        tags_json,multiplier,raw_json,enabled,created_at,updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,1,?,?)
                    ON CONFLICT(subscription_id,node_key) DO UPDATE SET
                        remark=excluded.remark, protocol=excluded.protocol, address=excluded.address,
                        port=excluded.port, network=excluded.network, tls=excluded.tls,
                        tags_json=excluded.tags_json, multiplier=excluded.multiplier,
                        raw_json=excluded.raw_json, enabled=1, updated_at=excluded.updated_at
                    """,
                    (
                        subscription_id,
                        node["key"],
                        node["remark"],
                        node["protocol"],
                        node["address"],
                        node["port"],
                        node["network"],
                        node["tls"],
                        dumps(node["tags"]),
                        node["multiplier"],
                        dumps(node),
                        now,
                        now,
                    ),
                )
            if keys:
                placeholders = ",".join("?" for _ in keys)
                connection.execute(
                    f"DELETE FROM proxy_nodes WHERE subscription_id=? AND node_key NOT IN ({placeholders})",
                    (subscription_id, *keys),
                )
            else:
                connection.execute("DELETE FROM proxy_nodes WHERE subscription_id=?", (subscription_id,))
            connection.execute(
                """
                UPDATE proxy_subscriptions
                SET last_status='success',last_error=NULL,last_refresh_at=?,updated_at=?,
                    next_refresh_at=?,node_count=?,content_hash=?
                WHERE id=?
                """,
                (
                    now,
                    now,
                    (now_dt + timedelta(seconds=int(row["refresh_interval_seconds"]))).isoformat(),
                    len(nodes),
                    content_hash or row["content_hash"] or "",
                    subscription_id,
                ),
            )
        self.db.event(
            "proxy_subscription.refreshed",
            f"节点订阅 {row['name']} 刷新完成，共 {len(nodes)} 个节点",
            "success",
        )
        return self._public_subscription(self._subscription_row(subscription_id))

    def list_nodes(
        self,
        subscription_id: int | None = None,
        query: str | None = None,
        tag: str | None = None,
        enabled_only: bool = False,
    ) -> list[ProxyNodePublic]:
        clauses: list[str] = []
        params: list[Any] = []
        if subscription_id is not None:
            clauses.append("pn.subscription_id=?")
            params.append(subscription_id)
        if enabled_only:
            clauses.append("pn.enabled=1")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = self.db.all(
            f"""
            SELECT pn.*, ps.name AS subscription_name,
                   s.id AS service_id, s.status AS service_status, s.port AS service_port
            FROM proxy_nodes pn
            JOIN proxy_subscriptions ps ON ps.id=pn.subscription_id
            LEFT JOIN services s ON s.proxy_node_id=pn.id AND s.enabled_desired=1
            {where}
            ORDER BY ps.id, pn.remark
            """,
            tuple(params),
        )
        normalized_query = (query or "").strip().lower()
        result: list[ProxyNodePublic] = []
        for row in rows:
            data = dict(row)
            tags = loads(data.pop("tags_json"), []) or []
            data["tags"] = tags
            data["address_masked"] = mask_address(data.pop("address", ""))
            data.pop("raw_json", None)
            if tag and tag not in tags:
                continue
            if normalized_query and normalized_query not in f"{data['remark']} {data['protocol']} {data['node_key']}".lower():
                continue
            result.append(ProxyNodePublic.model_validate(data))
        return result

    async def create_service(self, node_id: int, payload: NodeServiceCreate) -> ServicePublic:
        row = self.db.one(
            """
            SELECT pn.*, ps.name AS subscription_name
            FROM proxy_nodes pn JOIN proxy_subscriptions ps ON ps.id=pn.subscription_id
            WHERE pn.id=?
            """,
            (node_id,),
        )
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "节点不存在")
        node = loads(row["raw_json"], {}) or {}
        executable = find_xray_executable()
        if not executable:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "未找到 xray 可执行文件，可通过 PROXYDECK_XRAY_PATH 指定")
        executable_path = Path(executable).resolve()
        asset_dir = executable_path.parent
        if not (asset_dir / "geoip.dat").is_file() and (asset_dir.parent / "geoip.dat").is_file():
            asset_dir = asset_dir.parent
        env_vars = {"XRAY_LOCATION_ASSET": str(asset_dir)} if (asset_dir / "geoip.dat").is_file() else {}
        config = build_xray_config(node, payload.port)
        generated = Path(self.db.path).parent / "generated"
        generated.mkdir(parents=True, exist_ok=True)
        safe_key = str(row["node_key"])[:24]
        config_path = generated / f"node-{safe_key}-{payload.port}.json"
        descriptor = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(dumps(config))
            handle.write("\n")
        os.chmod(config_path, 0o600)
        service_payload = ServiceCreate.model_validate(
            {
                "name": payload.name,
                "description": payload.description or f"来源：{row['subscription_name']} / {row['remark']}",
                "mode": "persistent",
                "command": executable,
                "args": ["-c", str(config_path)],
                "port": payload.port,
                "healthCheck": payload.health_check,
                "autoRestart": payload.auto_restart,
                "maxRetries": payload.max_retries,
                "restartBackoffSeconds": payload.restart_backoff_seconds,
                "proxyNodeId": node_id,
                "envVars": env_vars,
            }
        )
        service = self.services.create_service(service_payload)
        if payload.start:
            service = await self.services.start_service(service.id)
        return service

    def stats(self) -> dict[str, int]:
        return {
            "proxySubscriptions": self.db.one("SELECT COUNT(*) AS c FROM proxy_subscriptions")["c"],
            "proxyNodes": self.db.one("SELECT COUNT(*) AS c FROM proxy_nodes WHERE enabled=1")["c"],
            "nodeServices": self.db.one("SELECT COUNT(*) AS c FROM services WHERE proxy_node_id IS NOT NULL")["c"],
        }
