import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings
from .database import Database
from .discovery import ProcessDiscovery
from .overview import SystemOverview
from .proxy_nodes import ProxyNodeManager
from .schemas import (
    AuditEvent,
    AuthUser,
    DiscoveredProcess,
    LocalSourceCandidate,
    LogLines,
    LoginRequest,
    NodeServiceCreate,
    Overview,
    OverviewStats,
    ProxyNodePublic,
    ProxySubscriptionCreate,
    ProxySubscriptionPublic,
    ProxySubscriptionUpdate,
    ServiceAdopt,
    ServiceCreate,
    ServicePublic,
    ServiceRebind,
    ServiceUpdate,
    SubscriptionCreate,
    SubscriptionPublic,
    SubscriptionUpdate,
)
from .security import AuthManager, Session
from .services import ServiceManager
from .subscriptions import SubscriptionManager


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.prepare_directories()
    db = Database(settings.db_path)
    auth = AuthManager(settings)
    overview = SystemOverview(settings.history_limit)
    services = ServiceManager(db, settings, overview.sample)
    discovery = ProcessDiscovery(db)
    subscriptions = SubscriptionManager(db, settings, services)
    proxy_nodes = ProxyNodeManager(db, services)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await services.start()
        await subscriptions.start()
        running = sum(service.status == "running" for service in services.list_services())
        await overview.sample(running)
        try:
            yield
        finally:
            await subscriptions.shutdown()
            await services.shutdown()
            db.close()

    app = FastAPI(
        title="ProxyDeck API",
        version="1.2.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.env == "development" else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.auth = auth
    app.state.services = services
    app.state.discovery = discovery
    app.state.subscriptions = subscriptions
    app.state.proxy_nodes = proxy_nodes
    app.state.overview = overview

    CurrentSession = Annotated[Session, Depends(auth.authenticate)]

    def secure_response(response: Response, request: Request) -> Response:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path == "/docs":
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data:; "
                "base-uri 'self'; frame-ancestors 'none'; object-src 'none'; form-action 'self'"
            )
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; "
                "object-src 'none'; form-action 'self'"
            )
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        if settings.env == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.middleware("http")
    async def csrf_and_security_headers(request: Request, call_next):
        if (
            request.url.path.startswith("/api")
            and request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.headers.get("X-Requested-With") != "XMLHttpRequest"
        ):
            response = JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "修改请求必须携带 X-Requested-With: XMLHttpRequest"},
            )
            return secure_response(response, request)
        response = await call_next(request)
        return secure_response(response, request)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "请求处理失败"
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": detail},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Deliberately do not echo submitted values: envVars and passwords are write-only.
        errors = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            message = str(error.get("msg", "invalid value"))
            errors.append(f"{location}: {message}" if location else message)
        detail = "请求参数校验失败" + (f"：{'; '.join(errors)}" if errors else "")
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": detail[:2000]},
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Do not serialize exception text or tracebacks into API/audit responses.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "服务器内部错误"},
        )

    @app.post("/api/auth/login", response_model=AuthUser)
    def login(payload: LoginRequest, request: Request, response: Response) -> AuthUser:
        client = request.client.host if request.client else "unknown"
        token = auth.login(payload.username, payload.password, client)
        response.set_cookie(
            "proxydeck_session",
            token,
            max_age=settings.session_seconds,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            path="/api",
        )
        return AuthUser(username=payload.username)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response, session: CurrentSession) -> dict[str, str]:
        auth.logout(request)
        response.delete_cookie(
            "proxydeck_session", path="/api", httponly=True, samesite="strict"
        )
        return {"detail": "已退出登录"}

    @app.get("/api/auth/me", response_model=AuthUser)
    def me(session: CurrentSession) -> AuthUser:
        return AuthUser(username=session.username)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/proxy-sources/detect", response_model=list[LocalSourceCandidate])
    def detect_proxy_sources(session: CurrentSession) -> list[LocalSourceCandidate]:
        return proxy_nodes.detect_sources()

    @app.get("/api/proxy-subscriptions", response_model=list[ProxySubscriptionPublic])
    def list_proxy_subscriptions(session: CurrentSession) -> list[ProxySubscriptionPublic]:
        return proxy_nodes.list_subscriptions()

    @app.post(
        "/api/proxy-subscriptions",
        response_model=ProxySubscriptionPublic,
        status_code=status.HTTP_201_CREATED,
    )
    def create_proxy_subscription(
        payload: ProxySubscriptionCreate, session: CurrentSession
    ) -> ProxySubscriptionPublic:
        return proxy_nodes.create_subscription(payload)

    @app.patch("/api/proxy-subscriptions/{subscription_id}", response_model=ProxySubscriptionPublic)
    def update_proxy_subscription(
        subscription_id: int, payload: ProxySubscriptionUpdate, session: CurrentSession
    ) -> ProxySubscriptionPublic:
        return proxy_nodes.update_subscription(subscription_id, payload)

    @app.delete("/api/proxy-subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_proxy_subscription(subscription_id: int, session: CurrentSession) -> None:
        proxy_nodes.delete_subscription(subscription_id)

    @app.post("/api/proxy-subscriptions/{subscription_id}/refresh", response_model=ProxySubscriptionPublic)
    def refresh_proxy_subscription(
        subscription_id: int, session: CurrentSession
    ) -> ProxySubscriptionPublic:
        return proxy_nodes.refresh_subscription(subscription_id)

    @app.get("/api/proxy-nodes", response_model=list[ProxyNodePublic])
    def list_proxy_nodes(
        session: CurrentSession,
        subscription_id: int | None = None,
        query: str | None = None,
        tag: str | None = None,
        enabled_only: Annotated[bool, Query(alias="enabledOnly")] = False,
    ) -> list[ProxyNodePublic]:
        return proxy_nodes.list_nodes(subscription_id, query, tag, enabled_only)

    @app.post(
        "/api/proxy-nodes/{node_id}/service",
        response_model=ServicePublic,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_service_from_node(
        node_id: int, payload: NodeServiceCreate, session: CurrentSession
    ) -> ServicePublic:
        return await proxy_nodes.create_service(node_id, payload)

    @app.get("/api/processes", response_model=list[DiscoveredProcess])
    def list_processes(
        session: CurrentSession,
        query: str | None = None,
        unmanaged_only: Annotated[bool, Query(alias="unmanagedOnly")] = False,
        proxy_only: Annotated[bool, Query(alias="proxyOnly")] = False,
    ) -> list[DiscoveredProcess]:
        return discovery.list_processes(query, unmanaged_only, proxy_only)

    @app.get("/api/services", response_model=list[ServicePublic])
    def list_services(session: CurrentSession) -> list[ServicePublic]:
        return services.list_services()

    @app.post(
        "/api/services", response_model=ServicePublic, status_code=status.HTTP_201_CREATED
    )
    def create_service(payload: ServiceCreate, session: CurrentSession) -> ServicePublic:
        return services.create_service(payload)

    @app.post(
        "/api/services/adopt", response_model=ServicePublic, status_code=status.HTTP_201_CREATED
    )
    async def adopt_service(payload: ServiceAdopt, session: CurrentSession) -> ServicePublic:
        return await services.adopt_service(payload)

    @app.post("/api/services/{service_id}/rebind", response_model=ServicePublic)
    async def rebind_service(
        service_id: int, payload: ServiceRebind, session: CurrentSession
    ) -> ServicePublic:
        return await services.rebind_service(service_id, payload)

    @app.get("/api/services/{service_id}", response_model=ServicePublic)
    def get_service(service_id: int, session: CurrentSession) -> ServicePublic:
        return services.get_service(service_id)

    @app.patch("/api/services/{service_id}", response_model=ServicePublic)
    def update_service(
        service_id: int, payload: ServiceUpdate, session: CurrentSession
    ) -> ServicePublic:
        return services.update_service(service_id, payload)

    @app.delete("/api/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_service(service_id: int, session: CurrentSession) -> Response:
        await services.delete_service(service_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/services/{service_id}/start", response_model=ServicePublic)
    async def start_service(service_id: int, session: CurrentSession) -> ServicePublic:
        return await services.start_service(service_id)

    @app.post("/api/services/{service_id}/stop", response_model=ServicePublic)
    async def stop_service(service_id: int, session: CurrentSession) -> ServicePublic | None:
        return await services.stop_service(service_id)

    @app.post("/api/services/{service_id}/restart", response_model=ServicePublic)
    async def restart_service(service_id: int, session: CurrentSession) -> ServicePublic:
        return await services.restart_service(service_id)

    @app.get("/api/services/{service_id}/logs", response_model=LogLines)
    async def service_logs(
        service_id: int,
        session: CurrentSession,
        tail: Annotated[int, Query(ge=1, le=1000)] = 200,
    ) -> LogLines:
        return LogLines(lines=await services.read_logs(service_id, tail))

    @app.get("/api/subscriptions", response_model=list[SubscriptionPublic])
    def list_subscriptions(session: CurrentSession) -> list[SubscriptionPublic]:
        return subscriptions.list_subscriptions()

    @app.post(
        "/api/subscriptions",
        response_model=SubscriptionPublic,
        status_code=status.HTTP_201_CREATED,
    )
    def create_subscription(
        payload: SubscriptionCreate, session: CurrentSession
    ) -> SubscriptionPublic:
        return subscriptions.create_subscription(payload)

    @app.patch("/api/subscriptions/{subscription_id}", response_model=SubscriptionPublic)
    def update_subscription(
        subscription_id: int, payload: SubscriptionUpdate, session: CurrentSession
    ) -> SubscriptionPublic:
        return subscriptions.update_subscription(subscription_id, payload)

    @app.delete("/api/subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_subscription(subscription_id: int, session: CurrentSession) -> Response:
        await subscriptions.delete_subscription(subscription_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/subscriptions/{subscription_id}/refresh", response_model=SubscriptionPublic)
    async def refresh_subscription(
        subscription_id: int, session: CurrentSession
    ) -> SubscriptionPublic:
        return await subscriptions.refresh(subscription_id)

    @app.get("/api/overview", response_model=Overview)
    async def get_overview(session: CurrentSession) -> Overview:
        service_items = await asyncio.to_thread(services.list_services)
        host = await asyncio.to_thread(overview.host)
        running = sum(item.status == "running" for item in service_items)
        degraded = sum(item.status == "degraded" for item in service_items)
        try:
            discovery_stats = await asyncio.to_thread(discovery.summary)
            discovery_stats.update(proxy_nodes.stats())
        except (HTTPException, OSError, PermissionError) as exc:
            message = exc.detail if isinstance(exc, HTTPException) else "读取本机进程失败"
            discovery_stats = {"discoveryError": message}
        stats = OverviewStats(
            total=len(service_items),
            running=running,
            degraded=degraded,
            stopped=len(service_items) - running - degraded,
            listeningPorts=len({item.port for item in service_items if item.listening and item.port}),
            subscriptions=db.one("SELECT COUNT(*) AS count FROM subscriptions")["count"],
            **discovery_stats,
        )
        return Overview(host=host, stats=stats, history=await overview.history())

    @app.get("/api/events", response_model=list[AuditEvent])
    def events(
        session: CurrentSession, limit: Annotated[int, Query(ge=1, le=500)] = 100
    ) -> list[AuditEvent]:
        rows = db.all("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        return [AuditEvent.model_validate(dict(row)) for row in rows]

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str) -> Response:
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "接口不存在")
        root = settings.frontend_dir
        if not root:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "页面不存在")
        try:
            root = root.resolve()
            # Source checkouts keep the production bundle in frontend/dist, while
            # the Docker image points directly at the copied bundle directory.
            if (root / "dist" / "index.html").is_file():
                root = root / "dist"
            index = root / "index.html"
            if full_path:
                candidate = (root / full_path).resolve()
                if candidate.is_relative_to(root) and candidate.is_file():
                    return FileResponse(candidate)
            if index.is_file():
                return FileResponse(index)
        except (OSError, RuntimeError):
            pass
        raise HTTPException(status.HTTP_404_NOT_FOUND, "页面不存在")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = app.state.settings
    uvicorn.run(app, host=settings.host, port=settings.port)
