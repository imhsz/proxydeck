from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=lambda name: "".join(
            [name.split("_")[0], *(part.capitalize() for part in name.split("_")[1:])]
        ),
        populate_by_name=True,
        from_attributes=True,
    )


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise ValueError("datetime must include a timezone")
    return value


ServiceMode = Literal["persistent", "temporary"]
HealthCheck = Literal["none", "tcp", "http"]
ServiceStatus = Literal[
    "stopped", "starting", "running", "degraded", "stopping", "restarting", "failed"
]


class ServiceCreate(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    mode: ServiceMode = "persistent"
    command: str = Field(min_length=1, max_length=4096)
    args: list[str] = Field(default_factory=list, max_length=256)
    working_dir: str | None = Field(default=None, max_length=4096)
    port: int | None = Field(default=None, ge=1, le=65535)
    health_check: HealthCheck = "none"
    health_target: str | None = Field(default=None, max_length=2048)
    auto_restart: bool = False
    max_retries: int = Field(default=3, ge=0, le=100)
    restart_backoff_seconds: float = Field(default=2.0, ge=0.1, le=3600)
    subscription_id: int | None = Field(default=None, ge=1)
    proxy_node_id: int | None = Field(default=None, ge=1)
    restart_on_subscription: bool = False
    expires_at: datetime | None = None
    env_vars: dict[str, str] = Field(default_factory=dict)

    @field_validator("name", "command")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("value cannot be empty or contain NUL")
        return value

    @field_validator("args")
    @classmethod
    def validate_args(cls, values: list[str]) -> list[str]:
        if any("\x00" in value for value in values):
            raise ValueError("arguments cannot contain NUL")
        return values

    @field_validator("working_dir", "health_target")
    @classmethod
    def reject_nul(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("value cannot contain NUL")
        return value

    @field_validator("env_vars")
    @classmethod
    def validate_env(cls, values: dict[str, str]) -> dict[str, str]:
        if len(values) > 256:
            raise ValueError("too many environment variables")
        for key, value in values.items():
            if not key or "=" in key or "\x00" in key or "\x00" in value:
                raise ValueError("invalid environment variable")
        return values

    @field_validator("expires_at")
    @classmethod
    def validate_timezone(cls, value: datetime | None) -> datetime | None:
        return _aware(value)

    @model_validator(mode="after")
    def validate_expiration(self) -> "ServiceCreate":
        if self.mode == "temporary" and self.expires_at is None:
            raise ValueError("temporary services require expiresAt")
        return self


class ServiceUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    command: str | None = Field(default=None, min_length=1, max_length=4096)
    args: list[str] | None = Field(default=None, max_length=256)
    working_dir: str | None = Field(default=None, max_length=4096)
    port: int | None = Field(default=None, ge=1, le=65535)
    health_check: HealthCheck | None = None
    health_target: str | None = Field(default=None, max_length=2048)
    auto_restart: bool | None = None
    max_retries: int | None = Field(default=None, ge=0, le=100)
    restart_backoff_seconds: float | None = Field(default=None, ge=0.1, le=3600)
    subscription_id: int | None = Field(default=None, ge=1)
    proxy_node_id: int | None = Field(default=None, ge=1)
    restart_on_subscription: bool | None = None
    expires_at: datetime | None = None
    env_vars: dict[str, str] | None = None

    @field_validator("expires_at")
    @classmethod
    def validate_timezone(cls, value: datetime | None) -> datetime | None:
        return _aware(value)

    @field_validator("name", "command")
    @classmethod
    def strip_required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("value cannot be empty or contain NUL")
        return value

    @field_validator("args")
    @classmethod
    def validate_args(cls, values: list[str] | None) -> list[str] | None:
        if values is not None and any("\x00" in value for value in values):
            raise ValueError("arguments cannot contain NUL")
        return values

    @field_validator("working_dir", "health_target")
    @classmethod
    def reject_nul(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("value cannot contain NUL")
        return value

    @field_validator("env_vars")
    @classmethod
    def validate_env(cls, values: dict[str, str] | None) -> dict[str, str] | None:
        if values is None:
            return None
        return ServiceCreate.validate_env(values)


class ServicePublic(ApiModel):
    id: int
    name: str
    description: str
    mode: ServiceMode
    command: str
    args: list[str]
    working_dir: str | None
    port: int | None
    health_check: HealthCheck
    health_target: str | None
    auto_restart: bool
    max_retries: int
    restart_backoff_seconds: float
    subscription_id: int | None
    proxy_node_id: int | None = None
    proxy_node_remark: str | None = None
    proxy_subscription_id: int | None = None
    restart_on_subscription: bool
    expires_at: datetime | None
    env_keys: list[str]
    enabled_desired: bool
    status: ServiceStatus
    pid: int | None
    started_at: datetime | None
    last_exit_code: int | None
    last_error: str | None
    restart_count: int
    cpu_percent: float
    memory_bytes: int
    listening: bool
    created_at: datetime
    updated_at: datetime


class ServiceAdopt(ServiceCreate):
    pid: int = Field(ge=1)
    process_create_time: float = Field(gt=0)


class ServiceRebind(ApiModel):
    pid: int = Field(ge=1)
    process_create_time: float = Field(gt=0)


class DiscoveredProcess(ApiModel):
    pid: int
    name: str
    executable: str | None
    args: list[str]
    create_time: float
    ports: list[int]
    process_status: str
    kind: Literal["proxy", "system", "other"]
    managed: bool
    service_id: int | None
    adoptable: bool
    reason: str | None
    cpu_percent: float
    memory_bytes: int


class SubscriptionCreate(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=4096)
    output_path: str = Field(min_length=1, max_length=4096)
    interval_seconds: int = Field(default=3600, ge=60, le=2_592_000)
    auto_refresh: bool = True

    @field_validator("name", "url", "output_path")
    @classmethod
    def clean(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("value cannot be empty or contain NUL")
        return value


class SubscriptionUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    url: str | None = Field(default=None, min_length=1, max_length=4096)
    output_path: str | None = Field(default=None, min_length=1, max_length=4096)
    interval_seconds: int | None = Field(default=None, ge=60, le=2_592_000)
    auto_refresh: bool | None = None

    @field_validator("name", "url", "output_path")
    @classmethod
    def clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("value cannot be empty or contain NUL")
        return value


class SubscriptionPublic(ApiModel):
    id: int
    name: str
    masked_url: str
    output_path: str
    interval_seconds: int
    auto_refresh: bool
    last_refresh_at: datetime | None
    next_refresh_at: datetime | None
    last_status: Literal["idle", "success", "error"]
    last_error: str | None
    content_hash: str | None
    content_size: int
    created_at: datetime
    updated_at: datetime


ProxySubscriptionKind = Literal["local_v2rayn", "local_clash", "url"]


class ProxySubscriptionCreate(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    kind: ProxySubscriptionKind
    location: str = Field(min_length=1, max_length=4096)
    auto_refresh: bool = True
    refresh_interval_seconds: int = Field(default=3600, ge=60, le=2_592_000)

    @field_validator("name", "location")
    @classmethod
    def clean(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("value cannot be empty or contain NUL")
        return value


class ProxySubscriptionUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    location: str | None = Field(default=None, min_length=1, max_length=4096)
    auto_refresh: bool | None = None
    refresh_interval_seconds: int | None = Field(default=None, ge=60, le=2_592_000)
    enabled: bool | None = None


class ProxySubscriptionPublic(ApiModel):
    id: int
    name: str
    kind: ProxySubscriptionKind
    masked_location: str
    auto_refresh: bool
    refresh_interval_seconds: int
    enabled: bool
    last_refresh_at: datetime | None
    next_refresh_at: datetime | None
    last_status: Literal["idle", "success", "error"]
    last_error: str | None
    node_count: int
    created_at: datetime
    updated_at: datetime


class ProxyNodePublic(ApiModel):
    id: int
    subscription_id: int
    subscription_name: str
    node_key: str
    remark: str
    protocol: str
    address_masked: str
    port: int
    network: str
    tls: str
    tags: list[str]
    multiplier: float | None
    enabled: bool
    service_id: int | None = None
    service_status: str | None = None
    service_port: int | None = None
    created_at: datetime
    updated_at: datetime


class NodeServiceCreate(ApiModel):
    name: str = Field(min_length=1, max_length=100)
    port: int = Field(ge=1, le=65535)
    description: str = Field(default="", max_length=1000)
    health_check: HealthCheck = "tcp"
    auto_restart: bool = True
    max_retries: int = Field(default=3, ge=0, le=100)
    restart_backoff_seconds: float = Field(default=2.0, ge=0.1, le=3600)
    start: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("value cannot be empty or contain NUL")
        return value


class LocalSourceCandidate(ApiModel):
    name: str
    kind: ProxySubscriptionKind
    location: str
    exists: bool


class LoginRequest(ApiModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class AuthUser(ApiModel):
    username: str


class LogLines(ApiModel):
    lines: list[str]


class AuditEvent(ApiModel):
    id: int
    type: str
    message: str
    severity: Literal["info", "success", "warning", "error"]
    service_id: int | None
    created_at: datetime


class HostOverview(ApiModel):
    hostname: str
    platform: str
    cpu_percent: float
    memory_percent: float
    memory_used: int
    memory_total: int
    uptime_seconds: float


class OverviewStats(ApiModel):
    total: int
    running: int
    degraded: int
    stopped: int
    listening_ports: int
    subscriptions: int
    discovered_processes: int = 0
    discovered_ports: int = 0
    unmanaged_processes: int = 0
    proxy_processes: int = 0
    unmanaged_proxy_processes: int = 0
    adoptable_proxy_processes: int = 0
    proxy_subscriptions: int = 0
    proxy_nodes: int = 0
    node_services: int = 0
    discovery_error: str | None = None


class HistoryPoint(ApiModel):
    timestamp: datetime
    cpu_percent: float
    memory_percent: float
    running: int


class Overview(ApiModel):
    host: HostOverview
    stats: OverviewStats
    history: list[HistoryPoint]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
