from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field

from .accounts import Account, AccountStore
from .browser import browser_context
from .browser_pool import BrowserPool
from .chat import (
    is_logged_in,
    open_chat,
    open_login_panel,
    refresh_qr_if_expired,
)
from .config import Settings
from .errors import GenerationTimeout


@dataclass
class LoginSession:
    name: str
    status: str = "starting"
    message: str = "准备启动浏览器"
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    qr_path: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "message": self.message,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "qr": bool(self.qr_path),
        }


class LoginManager:
    """Runs interactive QR login on the server machine."""

    def __init__(self, settings: Settings, store: AccountStore, pool: BrowserPool):
        self.settings = settings
        self.store = store
        self.pool = pool
        self.directory = settings.home / "login"
        self.directory.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, LoginSession] = {}
        self._lock = threading.Lock()

    def get(self, name: str) -> LoginSession | None:
        with self._lock:
            return self._sessions.get(name)

    def cancel(self, name: str) -> None:
        with self._lock:
            session = self._sessions.pop(name, None)
        if session is not None:
            session.cancel.set()

    def start(self, name: str) -> LoginSession:
        account = self.store.ensure(name)
        with self._lock:
            existing = self._sessions.get(name)
            if existing and existing.status in {"starting", "waiting"}:
                return existing
            session = LoginSession(name=name)
            self._sessions[name] = session
        # A running Chrome for this profile would block the login browser.
        self.pool.stop_account(name)
        thread = threading.Thread(
            target=self._run, args=(session, account), name=f"login-{name}", daemon=True
        )
        thread.start()
        return session

    def _screenshot(self, page, name: str) -> str:
        path = self.directory / f"{name}.png"
        temp = self.directory / f"{name}.tmp.png"
        page.screenshot(path=str(temp))
        os.replace(temp, path)
        return str(path)

    def _success(self, session: LoginSession) -> None:
        self.store.mark_active(session.name)
        session.status = "succeeded"
        session.message = "登录成功"
        session.finished_at = time.time()

    def _run(self, session: LoginSession, account: Account) -> None:
        try:
            with browser_context(
                self.settings.with_profile(account.profile_path), mode="headed"
            ) as context:
                page = context.pages[0] if context.pages else context.new_page()
                open_chat(page)
                try:
                    page.bring_to_front()
                except Exception:
                    pass
                session.status = "waiting"
                session.message = "正在检查登录状态"
                if is_logged_in(page):
                    self._success(session)
                    return
                if not open_login_panel(page):
                    raise GenerationTimeout("登录面板未打开")
                session.message = "请扫码登录"
                session.qr_path = self._screenshot(page, session.name)
                deadline = time.monotonic() + 600
                while time.monotonic() < deadline:
                    if session.cancel.is_set():
                        session.status = "cancelled"
                        session.message = "已取消"
                        session.finished_at = time.time()
                        return
                    if is_logged_in(page):
                        self._success(session)
                        return
                    if refresh_qr_if_expired(page):
                        session.message = "二维码已刷新，请重新扫码"
                    session.qr_path = self._screenshot(page, session.name)
                    page.wait_for_timeout(2000)
                raise GenerationTimeout("登录超时")
        except Exception as exc:
            if session.cancel.is_set():
                session.status = "cancelled"
                session.message = "已取消"
                session.finished_at = time.time()
                return
            session.status = "failed"
            session.message = str(exc)
            session.finished_at = time.time()
