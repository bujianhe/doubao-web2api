from __future__ import annotations

import socket
import threading
import time
import urllib.request
from contextlib import contextmanager
from typing import Iterator

from playwright.sync_api import Page, sync_playwright

from .accounts import Account
from .browser import resolve_chrome_executable
from .config import Settings
from .errors import BrowserLaunchFailed


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class AccountBrowser:
    """One persistent Chrome per account, shared by multiple tabs via CDP."""

    def __init__(self, account: Account, settings: Settings):
        self.account = account
        self.settings = settings
        self.port = free_port()
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._error: Exception | None = None
        self._thread = threading.Thread(
            target=self._run, name=f"chrome-{account.name}", daemon=True
        )

    def _run(self) -> None:
        try:
            with sync_playwright() as playwright:
                mode = self.settings.mode
                args = [
                    f"--remote-debugging-port={self.port}",
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--no-sandbox",
                ]
                if mode == "offscreen":
                    args += ["--window-size=1440,900", "--window-position=-2000,-2000"]
                context = playwright.chromium.launch_persistent_context(
                    str(self.account.profile_path),
                    headless=mode == "headless",
                    executable_path=resolve_chrome_executable(self.settings.chrome_executable),
                    args=args,
                    viewport={"width": 1440, "height": 900},
                    locale="zh-CN",
                    accept_downloads=True,
                )
                self._ready.set()
                self._stop.wait()
                context.close()
        except Exception as exc:  # pragma: no cover - depends on local Chrome
            self._error = exc
            self._ready.set()

    @property
    def alive(self) -> bool:
        return self._thread.is_alive() and not self._stop.is_set()

    def start(self) -> None:
        if self.alive or self._ready.is_set():
            return
        self._thread.start()
        if not self._ready.wait(60):
            raise BrowserLaunchFailed("Chrome 启动超时")
        if self._error is not None:
            raise BrowserLaunchFailed(f"Chrome 启动失败: {self._error}")
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/json/version", timeout=1
                ).read()
                return
            except Exception:
                time.sleep(0.2)
        raise BrowserLaunchFailed("CDP 端口未就绪")

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=15)

    @contextmanager
    def page(self) -> Iterator[Page]:
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(
                f"http://127.0.0.1:{self.port}"
            )
            contexts = browser.contexts
            if not contexts:
                raise BrowserLaunchFailed("CDP 连接没有可用的浏览器上下文")
            page = contexts[0].new_page()
            try:
                yield page
            finally:
                page.close()


class BrowserPool:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._browsers: dict[str, AccountBrowser] = {}
        self._lock = threading.Lock()

    def _get(self, account: Account) -> AccountBrowser:
        with self._lock:
            browser = self._browsers.get(account.name)
            if browser is None or not browser.alive:
                browser = AccountBrowser(account, self.settings)
                self._browsers[account.name] = browser
            browser.start()
        return browser

    @contextmanager
    def page(self, account: Account) -> Iterator[Page]:
        browser = self._get(account)
        with browser.page() as page:
            yield page

    def stop_account(self, name: str) -> None:
        with self._lock:
            browser = self._browsers.pop(name, None)
        if browser is not None:
            browser.stop()

    def stop_all(self) -> None:
        with self._lock:
            browsers = list(self._browsers.values())
            self._browsers.clear()
        for browser in browsers:
            browser.stop()
