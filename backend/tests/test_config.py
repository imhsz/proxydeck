from __future__ import annotations

import pytest

from app.config import Settings


def test_production_requires_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("PROXYDECK_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="PROXYDECK_PASSWORD"):
        Settings.from_env()


def test_development_has_only_documented_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "development")
    monkeypatch.delenv("PROXYDECK_PASSWORD", raising=False)
    settings = Settings.from_env()
    assert settings.username == "admin"
    assert settings.password == "proxydeck-dev"
    assert settings.host == "127.0.0.1"
