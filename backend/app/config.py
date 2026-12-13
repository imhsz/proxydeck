from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"Invalid boolean environment value: {value}")


def _integer(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    try:
        value = default if raw is None else int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}")
    return value


def _number(name: str, default: float, minimum: float = 0) -> float:
    raw = os.getenv(name)
    try:
        value = default if raw is None else float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}")
    return value


@dataclass(frozen=True)
class Settings:
    env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8765
    username: str = "admin"
    password: str = "proxydeck-dev"
    data_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parent.parent / "data"
    )
    database_path: Path | None = None
    allowed_subscription_roots: tuple[Path, ...] = ()
    allow_private_subscription_urls: bool = False
    session_seconds: int = 43_200
    login_rate_limit: int = 5
    login_rate_window_seconds: int = 60
    monitor_interval_seconds: float = 2.0
    health_failure_threshold: int = 3
    health_grace_seconds: float = 10.0
    stop_timeout_seconds: float = 5.0
    subscription_timeout_seconds: float = 20.0
    subscription_max_bytes: int = 5 * 1024 * 1024
    subscription_redirect_limit: int = 3
    history_interval_seconds: float = 5.0
    history_limit: int = 360
    frontend_dir: Path | None = field(
        default_factory=lambda: Path(__file__).resolve().parent.parent.parent / "frontend"
    )
    cookie_secure: bool = False

    @property
    def db_path(self) -> Path:
        return self.database_path or self.data_dir / "proxydeck.db"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def default_subscription_root(self) -> Path:
        return self.data_dir / "subscriptions"

    @property
    def subscription_roots(self) -> tuple[Path, ...]:
        roots = [self.default_subscription_root, *self.allowed_subscription_roots]
        # Preserve order while removing duplicate paths.
        return tuple(dict.fromkeys(path.expanduser().resolve() for path in roots))

    def prepare_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        for root in self.subscription_roots:
            root.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.getenv("ENV", "development").strip().lower()
        password = os.getenv("PROXYDECK_PASSWORD")
        if env == "development":
            password = password or "proxydeck-dev"
        elif not password:
            raise RuntimeError(
                "PROXYDECK_PASSWORD must be configured when ENV is not development"
            )

        data_dir = Path(
            os.getenv("PROXYDECK_DATA_DIR", Path(__file__).resolve().parent.parent / "data")
        )
        extra_roots = tuple(
            Path(item)
            for item in os.getenv("PROXYDECK_ALLOWED_WRITE_ROOTS", "").split(os.pathsep)
            if item.strip()
        )
        database_raw = os.getenv("PROXYDECK_DATABASE_PATH")
        frontend_raw = os.getenv("PROXYDECK_FRONTEND_DIR")
        settings = cls(
            env=env,
            host=os.getenv("PROXYDECK_HOST", "127.0.0.1"),
            port=_integer("PROXYDECK_PORT", 8765, 1),
            username=os.getenv("PROXYDECK_USERNAME", "admin"),
            password=password,
            data_dir=data_dir,
            database_path=Path(database_raw) if database_raw else None,
            allowed_subscription_roots=extra_roots,
            allow_private_subscription_urls=_bool(
                os.getenv("PROXYDECK_ALLOW_PRIVATE_SUBSCRIPTION_URLS")
            ),
            session_seconds=_integer("PROXYDECK_SESSION_SECONDS", 43_200, 1),
            login_rate_limit=_integer("PROXYDECK_LOGIN_RATE_LIMIT", 5, 1),
            login_rate_window_seconds=_integer(
                "PROXYDECK_LOGIN_RATE_WINDOW_SECONDS", 60, 1
            ),
            monitor_interval_seconds=_number(
                "PROXYDECK_MONITOR_INTERVAL_SECONDS", 2.0, 0.1
            ),
            health_failure_threshold=_integer(
                "PROXYDECK_HEALTH_FAILURE_THRESHOLD", 3, 1
            ),
            health_grace_seconds=_number("PROXYDECK_HEALTH_GRACE_SECONDS", 10.0),
            stop_timeout_seconds=_number("PROXYDECK_STOP_TIMEOUT_SECONDS", 5.0, 0.1),
            subscription_timeout_seconds=_number(
                "PROXYDECK_SUBSCRIPTION_TIMEOUT_SECONDS", 20.0, 0.1
            ),
            subscription_redirect_limit=_integer(
                "PROXYDECK_SUBSCRIPTION_REDIRECT_LIMIT", 3, 0
            ),
            history_interval_seconds=_number("PROXYDECK_HISTORY_INTERVAL_SECONDS", 5.0, 0.1),
            history_limit=_integer("PROXYDECK_HISTORY_LIMIT", 360, 1),
            cookie_secure=_bool(
                os.getenv("PROXYDECK_COOKIE_SECURE"), default=env == "production"
            ),
            frontend_dir=(
                Path(frontend_raw)
                if frontend_raw
                else Path(__file__).resolve().parent.parent.parent / "frontend"
            ),
        )
        if not settings.username:
            raise RuntimeError("PROXYDECK_USERNAME cannot be empty")
        if settings.port > 65535:
            raise RuntimeError("PROXYDECK_PORT must be <= 65535")
        return settings
