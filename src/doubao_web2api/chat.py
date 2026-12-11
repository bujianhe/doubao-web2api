from __future__ import annotations

import time
from typing import Callable

from playwright.sync_api import Locator, Page

from .errors import GenerationTimeout, LoginRequired, VerificationRequired

CHAT_URL = "https://www.doubao.com/chat/"
CAPTCHA_MARKERS = (
    "请选择所有符合",
    "拖拽到下方",
    "拖动滑块",
    "完成验证",
    "安全验证",
)


def body_text(page: Page) -> str:
    try:
        return page.locator("body").inner_text()
    except Exception:
        return ""


def dismiss_download_modal(page: Page) -> None:
    """The download-app promo covers the composer on first visit."""
    try:
        text = body_text(page)
        if "下载电脑版" in text or "立即下载" in text:
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            if "下载电脑版" in body_text(page):
                close = page.locator('[class*="close"]').first
                if close.count():
                    close.click(timeout=1500)
    except Exception:
        pass


def open_chat(page: Page) -> None:
    page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(3000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    dismiss_download_modal(page)


def login_button(page: Page) -> Locator:
    return page.get_by_role("button", name="登录", exact=True)


def is_logged_in(page: Page) -> bool:
    try:
        button = login_button(page)
        if button.count() and button.first.is_visible():
            return False
    except Exception:
        pass
    text = body_text(page)
    return not any(marker in text for marker in ("扫码登录", "手机号登录", "飞书一键登录"))


def ensure_logged_in(page: Page) -> None:
    if not is_logged_in(page):
        raise LoginRequired("豆包未登录或登录已过期，请先运行 `doubao-web2api login` 扫码")


def has_captcha(page: Page) -> bool:
    return any(marker in body_text(page) for marker in CAPTCHA_MARKERS)


def ensure_no_captcha(page: Page) -> None:
    if has_captcha(page):
        raise VerificationRequired(
            "豆包弹出了人机验证。请用 `--mode headed` 运行并在窗口里手动完成一次，之后会复用登录态"
        )


def ensure_ready(page: Page) -> None:
    """Raise a precise error when the session degrades mid-task."""
    ensure_logged_in(page)
    ensure_no_captcha(page)


def start_new_chat(page: Page) -> None:
    try:
        page.get_by_text("新对话", exact=True).first.click(timeout=4000)
        page.wait_for_timeout(1500)
    except Exception:
        open_chat(page)


def select_skill(page: Page, name: str) -> None:
    page.get_by_text(name, exact=True).first.click(timeout=6000)
    page.wait_for_timeout(1500)


def send_message(page: Page, text: str) -> None:
    editor = page.locator("[contenteditable=true]").last
    editor.click(timeout=5000)
    editor.fill(text)
    page.wait_for_timeout(600)
    for selector in ('button[class*="send"]', 'button[type=submit]', 'button:has-text("发送")'):
        locator = page.locator(selector).last
        try:
            if locator.count() and locator.is_visible():
                locator.click(timeout=3000)
                return
        except Exception:
            continue
    editor.press("Enter")


def scroll_to_bottom(page: Page) -> None:
    try:
        page.evaluate(
            """() => {
              document.querySelectorAll('div').forEach(el => {
                if (el.scrollHeight > el.clientHeight + 50) el.scrollTop = el.scrollHeight;
              });
            }"""
        )
        page.mouse.wheel(0, 6000)
        page.wait_for_timeout(1200)
    except Exception:
        pass


def wait_for(
    page: Page,
    predicate: Callable[[str], bool],
    *,
    timeout: float,
    interval: float,
    description: str,
) -> str:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        last = body_text(page)
        if predicate(last):
            return last
        ensure_ready(page)
        page.wait_for_timeout(interval * 1000)
    raise GenerationTimeout(f"等待{description}超时")
