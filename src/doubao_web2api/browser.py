from __future__ import annotations

import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from playwright.sync_api import BrowserContext, Playwright, sync_playwright

from .config import Settings
from .errors import BrowserLaunchFailed


def resolve_chrome_executable(explicit: str | None = None) -> str | None:
    """Return a Chrome/Chromium executable, or None to let Playwright decide."""
    if explicit:
        return explicit
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def launch_context(playwright: Playwright, settings: Settings, mode: str | None = None) -> BrowserContext:
    mode = mode or settings.mode
    headless = mode == "headless"
    args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
        "--no-sandbox",
    ]
    if mode == "offscreen":
        args += ["--window-size=1440,900", "--window-position=-2000,-2000"]
    elif mode == "headed":
        args += ["--window-size=1200,800", "--window-position=120,80"]

    executable = resolve_chrome_executable(settings.chrome_executable)
    try:
        return playwright.chromium.launch_persistent_context(
            str(settings.profile_dir),
            headless=headless,
            executable_path=executable,
            args=args,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            accept_downloads=True,
        )
    except Exception as exc:  # pragma: no cover - depends on local Chrome
        raise BrowserLaunchFailed(f"无法启动 Chrome: {exc}") from exc


@contextmanager
def browser_context(settings: Settings, mode: str | None = None) -> Iterator[BrowserContext]:
    settings.prepare()
    with sync_playwright() as playwright:
        context = launch_context(playwright, settings, mode=mode)
        try:
            yield context
        finally:
            context.close()
