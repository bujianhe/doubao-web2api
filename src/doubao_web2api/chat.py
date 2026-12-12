from __future__ import annotations

import time
from typing import Callable

from playwright.sync_api import Locator, Page

from .errors import GenerationTimeout, LoginRequired, ModelUnavailable, VerificationRequired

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


def is_logged_in(page: Page, checks: int = 3, delay: float = 1.0) -> bool:
    """Check twice with a delay; the header renders late on cold loads."""
    results: list[bool] = []
    for index in range(checks):
        try:
            button = login_button(page)
            if button.count() and button.first.is_visible():
                results.append(False)
            else:
                text = body_text(page)
                results.append(
                    not any(
                        marker in text
                        for marker in ("扫码登录", "手机号登录", "飞书一键登录")
                    )
                )
        except Exception:
            results.append(False)
        if index < checks - 1:
            page.wait_for_timeout(delay * 1000)
    return all(results)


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


LOGIN_PANEL_MARKERS = ("扫码登录", "手机号登录", "飞书一键登录", "二维码")


def open_login_panel(page: Page, attempts: int = 3) -> bool:
    """Click the header login button and confirm the QR panel is visible."""
    for _ in range(attempts):
        try:
            login_button(page).click(force=True, timeout=5000)
        except Exception:
            try:
                page.mouse.click(1382, 27)
            except Exception:
                pass
        page.wait_for_timeout(2000)
        if any(marker in body_text(page) for marker in LOGIN_PANEL_MARKERS):
            # The agreement checkbox is a custom circle left of the label.
            try:
                label = page.get_by_text("已阅读并同意", exact=False).first
                box = label.bounding_box()
                if box:
                    page.mouse.click(box["x"] - 20, box["y"] + box["height"] / 2)
                    page.wait_for_timeout(500)
            except Exception:
                pass
            return True
        page.wait_for_timeout(1000)
    return False


def refresh_qr_if_expired(page: Page) -> bool:
    text = body_text(page)
    if not any(marker in text for marker in ("已失效", "已过期", "点击刷新", "重新获取")):
        return False
    for label in ("刷新", "点击刷新", "重新获取"):
        try:
            locator = page.get_by_text(label, exact=True).first
            if locator.count() and locator.is_visible():
                locator.click(timeout=2000)
                return True
        except Exception:
            continue
    return False


def has_paywall(page: Page) -> bool:
    for frame in page.frames:
        try:
            if frame.get_by_text("豆包订阅", exact=False).count() > 0:
                return True
        except Exception:
            continue
    return False


def _close_paywall(page: Page) -> None:
    selectors = ('[aria-label="关闭"]', '[aria-label*="关闭"]', '[class*="close"]')
    for frame in [page, *page.frames]:
        for selector in selectors:
            try:
                locator = frame.locator(selector).first
                if locator.count() and locator.is_visible():
                    locator.click(force=True, timeout=2000)
                    page.wait_for_timeout(600)
                    if not has_paywall(page):
                        return
            except Exception:
                continue
    page.keyboard.press("Escape")
    page.wait_for_timeout(600)
    if has_paywall(page):
        size = page.viewport_size or {"width": 1440, "height": 900}
        page.mouse.click(size["width"] * 0.685, size["height"] * 0.13)
        page.wait_for_timeout(500)
    if has_paywall(page):
        for frame in page.frames:
            try:
                frame.evaluate("() => window.close()")
            except Exception:
                pass


def select_model(page: Page, label: str, current_prefix: str) -> None:
    """Open the composer model chip and choose a model by visible label."""
    text = body_text(page)
    if label in text:
        return  # already selected
    chip = page.get_by_text(current_prefix, exact=False).last
    if not chip.count():
        raise ModelUnavailable(f"没有找到模型选择入口: {label}")
    chip.click(timeout=5000)
    page.wait_for_timeout(900)
    if has_paywall(page):
        _close_paywall(page)
        raise ModelUnavailable(f"{label} 需要开通豆包订阅")
    option = page.get_by_text(label, exact=True).first
    if not option.count():
        raise ModelUnavailable(f"模型不可用: {label}")
    option.click(timeout=4000)
    page.wait_for_timeout(1800)
    text = body_text(page)
    if has_paywall(page) or ("开通" in text and "额度" in text):
        _close_paywall(page)
        raise ModelUnavailable(f"{label} 需要开通豆包订阅")
    if label not in text:
        page.wait_for_timeout(1000)
        if has_paywall(page):
            _close_paywall(page)
            raise ModelUnavailable(f"{label} 需要开通豆包订阅")
        raise ModelUnavailable(f"模型切换失败: {label}")
