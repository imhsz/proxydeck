from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import HTTPException, Request, status

from .config import Settings


@dataclass(frozen=True)
class Session:
    username: str
    expires_at: float


class AuthManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._sessions: dict[str, Session] = {}
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.RLock()

    def login(self, username: str, password: str, client_key: str) -> str:
        now = time.monotonic()
        key = f"{client_key}:{username}"
        with self._lock:
            attempts = self._attempts[key]
            while attempts and attempts[0] <= now - self.settings.login_rate_window_seconds:
                attempts.popleft()
            if len(attempts) >= self.settings.login_rate_limit:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "登录尝试过于频繁，请稍后再试",
                    headers={"Retry-After": str(self.settings.login_rate_window_seconds)},
                )
            attempts.append(now)

        valid_user = hmac.compare_digest(username, self.settings.username)
        valid_password = hmac.compare_digest(password, self.settings.password)
        if not (valid_user and valid_password):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")

        with self._lock:
            self._attempts.pop(key, None)
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._purge_expired(now)
            self._sessions[token] = Session(
                username=username, expires_at=time.time() + self.settings.session_seconds
            )
        return token

    def _purge_expired(self, monotonic_now: float | None = None) -> None:
        now = time.time()
        expired = [token for token, session in self._sessions.items() if session.expires_at <= now]
        for token in expired:
            self._sessions.pop(token, None)
        cutoff = (monotonic_now or time.monotonic()) - self.settings.login_rate_window_seconds
        empty = []
        for key, attempts in self._attempts.items():
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                empty.append(key)
        for key in empty:
            self._attempts.pop(key, None)

    def authenticate(self, request: Request) -> Session:
        token = request.cookies.get("proxydeck_session")
        if not token:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "请先登录")
        with self._lock:
            session = self._sessions.get(token)
            if session is None or session.expires_at <= time.time():
                self._sessions.pop(token, None)
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "会话无效或已过期")
            return session

    def logout(self, request: Request) -> None:
        token = request.cookies.get("proxydeck_session")
        if token:
            with self._lock:
                self._sessions.pop(token, None)
