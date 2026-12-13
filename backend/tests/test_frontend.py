from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_serves_built_frontend_from_source_checkout(tmp_path) -> None:
    web = tmp_path / "frontend"
    dist = web / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<div id="root">built</div>', encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    settings = Settings(
        env="test",
        password="test-password",
        data_dir=tmp_path / "data",
        frontend_dir=web,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/").status_code == 200
        assert "built" in client.get("/").text
        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text
        # The SPA fallback must not swallow unknown API routes.
        assert client.get("/api/not-a-route").status_code == 404


def test_interactive_docs_are_disabled_outside_development(tmp_path) -> None:
    settings = Settings(
        env="production",
        password="a-long-test-password",
        data_dir=tmp_path / "data",
        frontend_dir=None,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 200
