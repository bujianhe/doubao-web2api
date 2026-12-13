from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from pathlib import Path

from .accounts import AccountStore
from .browser import browser_context, resolve_chrome_executable
from .chat import body_text, is_logged_in, open_chat, select_skill, start_new_chat
from .config import Settings
from .errors import DoubaoWebError
from .watermark import TEMPLATE_PATH, ffmpeg_bin


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail
    detail: str
    hint: str = ""


def _non_live_checks(settings: Settings) -> list[Check]:
    checks: list[Check] = []
    checks.append(Check("Python", "ok", platform.python_version()))

    chrome = resolve_chrome_executable(settings.chrome_executable)
    if chrome:
        checks.append(Check("Chrome", "ok", chrome))
    else:
        checks.append(
            Check(
                "Chrome",
                "warn",
                "未找到系统 Chrome，将使用 Playwright 自带 Chromium",
                "playwright install chromium",
            )
        )

    store = AccountStore(settings.home)
    accounts = store.list()
    if accounts:
        detail = ", ".join(f"{item.name}:{item.status}" for item in accounts)
        checks.append(Check("账号", "ok", detail))
    else:
        checks.append(
            Check("账号", "warn", "还没有账号", "doubao-web2api login")
        )

    try:
        settings.output_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.output_dir / ".doctor-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(Check("输出目录", "ok", str(settings.output_dir)))
    except Exception as exc:
        checks.append(
            Check("输出目录", "fail", f"{settings.output_dir}: {exc}", "检查目录权限")
        )

    try:
        checks.append(Check("ffmpeg", "ok", ffmpeg_bin()))
    except DoubaoWebError as exc:
        checks.append(
            Check("ffmpeg", "warn", str(exc), "brew install ffmpeg 或设置 FFMPEG_BIN")
        )

    try:
        import cv2

        checks.append(Check("OpenCV", "ok", cv2.__version__))
    except Exception:
        checks.append(
            Check(
                "OpenCV",
                "warn",
                "未安装，图片去水印不可用",
                "pip install 'doubao-web2api[watermark]'",
            )
        )

    if TEMPLATE_PATH.is_file():
        checks.append(Check("水印模板", "ok", str(TEMPLATE_PATH)))
    else:
        checks.append(Check("水印模板", "fail", f"缺失: {TEMPLATE_PATH}"))

    return checks


def _live_checks(settings: Settings, account_name: str | None) -> list[Check]:
    checks: list[Check] = []
    store = AccountStore(settings.home)
    accounts = store.list()
    if not accounts:
        return [Check("登录态", "warn", "没有账号可检查", "doubao-web2api login")]
    account = store.get(account_name) if account_name else accounts[0]
    if account is None:
        return [Check("登录态", "fail", f"账号不存在: {account_name}")]
    try:
        with browser_context(
            settings.with_profile(account.profile_path), mode="headless"
        ) as context:
            page = context.pages[0] if context.pages else context.new_page()
            open_chat(page)
            logged_in = is_logged_in(page)
            checks.append(
                Check(
                    "登录态",
                    "ok" if logged_in else "warn",
                    f"{account.name}: {'已登录' if logged_in else '未登录'}",
                    "" if logged_in else f"doubao-web2api login --account {account.name}",
                )
            )
            if not logged_in:
                return checks

            start_new_chat(page)
            select_skill(page, "视频生成")
            text = body_text(page)
            checks.append(
                Check(
                    "视频生成入口",
                    "ok" if "视频生成" in text and "Seedance" in text else "fail",
                    "已找到视频生成与模型选择器",
                    "豆包页面可能改版，需要更新选择器",
                )
            )
            checks.append(
                Check(
                    "图片上传入口",
                    "ok" if page.locator("input[type=file]").count() else "fail",
                    "文件输入可用",
                    "豆包页面可能改版，需要更新选择器",
                )
            )

            page.goto(
                "https://www.doubao.com/chat/create-image",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            page.wait_for_timeout(3000)
            page.get_by_text("图像", exact=True).first.click(timeout=5000)
            page.wait_for_timeout(1500)
            image_text = body_text(page)
            checks.append(
                Check(
                    "图片生成入口",
                    "ok" if "Seedream" in image_text else "fail",
                    "已找到 Seedream 模型",
                    "豆包页面可能改版，需要更新选择器",
                )
            )
    except DoubaoWebError as exc:
        checks.append(Check("浏览器/页面", "fail", str(exc), "先停止 serve，再运行 doctor"))
    except Exception as exc:
        checks.append(Check("浏览器/页面", "fail", str(exc), "先停止 serve，再运行 doctor"))
    return checks


def run_doctor(
    settings: Settings, account: str | None = None, live: bool = True
) -> list[Check]:
    checks = _non_live_checks(settings)
    if live:
        checks.extend(_live_checks(settings, account))
    return checks


def format_checks(checks: list[Check]) -> str:
    marks = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}
    lines = []
    for check in checks:
        line = f"[{marks.get(check.status, check.status)}] {check.name}: {check.detail}"
        if check.hint and check.status != "ok":
            line += f"  → {check.hint}"
        lines.append(line)
    return "\n".join(lines)
