from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


SCHEMA = """
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    output_path TEXT NOT NULL,
    interval_seconds INTEGER NOT NULL CHECK(interval_seconds >= 60),
    auto_refresh INTEGER NOT NULL DEFAULT 1,
    last_refresh_at TEXT,
    next_refresh_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT,
    content_hash TEXT,
    content_size INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proxy_subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('local_v2rayn', 'local_clash', 'url')),
    location TEXT NOT NULL,
    auto_refresh INTEGER NOT NULL DEFAULT 1,
    refresh_interval_seconds INTEGER NOT NULL DEFAULT 3600 CHECK(refresh_interval_seconds >= 60),
    enabled INTEGER NOT NULL DEFAULT 1,
    last_refresh_at TEXT,
    next_refresh_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT,
    node_count INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proxy_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id INTEGER NOT NULL REFERENCES proxy_subscriptions(id) ON DELETE CASCADE,
    node_key TEXT NOT NULL,
    remark TEXT NOT NULL,
    protocol TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    port INTEGER NOT NULL DEFAULT 0,
    network TEXT NOT NULL DEFAULT 'raw',
    tls TEXT NOT NULL DEFAULT 'none',
    tags_json TEXT NOT NULL DEFAULT '[]',
    multiplier REAL,
    raw_json TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(subscription_id, node_key)
);

CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL,
    command TEXT NOT NULL,
    args_json TEXT NOT NULL,
    working_dir TEXT,
    port INTEGER,
    health_check TEXT NOT NULL DEFAULT 'none',
    health_target TEXT,
    auto_restart INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    restart_backoff_seconds REAL NOT NULL DEFAULT 2,
    subscription_id INTEGER REFERENCES subscriptions(id) ON DELETE SET NULL,
    proxy_node_id INTEGER REFERENCES proxy_nodes(id) ON DELETE SET NULL,
    restart_on_subscription INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT,
    env_json TEXT NOT NULL DEFAULT '{}',
    enabled_desired INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'stopped',
    pid INTEGER,
    process_create_time REAL,
    started_at TEXT,
    last_exit_code INTEGER,
    last_error TEXT,
    restart_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    message TEXT NOT NULL,
    severity TEXT NOT NULL,
    service_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_services_subscription ON services(subscription_id);
CREATE INDEX IF NOT EXISTS idx_services_expiration ON services(mode, expires_at);
CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_subscriptions_next_refresh ON subscriptions(auto_refresh, next_refresh_at);
CREATE INDEX IF NOT EXISTS idx_proxy_nodes_subscription ON proxy_nodes(subscription_id, remark);
CREATE INDEX IF NOT EXISTS idx_proxy_subscriptions_next_refresh ON proxy_subscriptions(enabled, auto_refresh, next_refresh_at);
"""


class Database:
    """A small serialized SQLite gateway; safe for asyncio worker threads."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            service_columns = {
                row[1] for row in self._conn.execute("PRAGMA table_info('services')")
            }
            if "proxy_node_id" not in service_columns:
                self._conn.execute(
                    "ALTER TABLE services ADD COLUMN proxy_node_id INTEGER REFERENCES proxy_nodes(id) ON DELETE SET NULL"
                )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_services_proxy_node ON services(proxy_node_id)"
            )
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.transaction() as conn:
            cursor = conn.execute(sql, params)
            return cursor.lastrowid

    def one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def event(
        self,
        event_type: str,
        message: str,
        severity: str = "info",
        service_id: int | None = None,
        created_at: datetime | None = None,
    ) -> None:
        # Callers pass only safe metadata: never credentials, env values, or source URLs.
        timestamp = (created_at or datetime.now().astimezone()).isoformat()
        self.execute(
            "INSERT INTO events(type,message,severity,service_id,created_at) VALUES(?,?,?,?,?)",
            (event_type, message[:1000], severity, service_id, timestamp),
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default
