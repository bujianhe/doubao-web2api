from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .accounts import Account, AccountStore, next_midnight
from .browser import browser_context
from .chat import is_logged_in, open_chat, open_login_panel, refresh_qr_if_expired
from .config import Settings
from .errors import AccountUnavailable, DoubaoWebError, LoginRequired, QuotaExceeded
from .image import generate_image
from .video import generate_video

Progress = Callable[[str], None]


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings.from_env()
    if getattr(args, "profile", None):
        settings.profile_dir = Path(args.profile).expanduser()
    if getattr(args, "out", None):
        settings.output_dir = Path(args.out).expanduser()
    if getattr(args, "mode", None):
        settings.mode = args.mode
    if getattr(args, "tabs_per_account", None):
        settings.tabs_per_account = max(1, args.tabs_per_account)
    if getattr(args, "max_parallel", None) is not None:
        settings.max_parallel = max(0, args.max_parallel)
    return settings


def _print_progress(message: str) -> None:
    print(f"[doubao] {message}", file=sys.stderr, flush=True)


def _select_account(
    store: AccountStore, requested: str | None, tried: set[str]
) -> Account | None:
    if requested:
        return store.get(requested)
    return store.choose(exclude=tried)


def _run_generation(
    kind: str,
    settings: Settings,
    store: AccountStore,
    requested: str | None,
    prompt: str,
    params: dict[str, Any],
    progress: Progress,
):
    """Run with account rotation for CLI usage (no background queue)."""
    tried: set[str] = set()
    while True:
        account = _select_account(store, requested, tried)
        if account is None:
            raise AccountUnavailable("没有可用账号（全部冷却或需要登录）")
        if not account.available():
            raise AccountUnavailable(
                f"账号 {account.name} 当前不可用（{account.status}，冷却到 "
                f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(account.cooldown_until))}）"
            )
        store.mark_used(account.name)
        scoped = settings.with_profile(account.profile_path)
        try:
            if kind == "video":
                return generate_video(
                    scoped,
                    prompt,
                    account=account.name,
                    on_progress=progress,
                    **params,
                )
            return generate_image(
                scoped, prompt, account=account.name, on_progress=progress, **params
            )
        except QuotaExceeded:
            store.mark_cooldown(account.name, next_midnight())
            if requested:
                raise
            tried.add(account.name)
            progress(f"账号 {account.name} 额度用完，切换账号")
        except LoginRequired:
            store.mark_needs_login(account.name)
            if requested:
                raise
            tried.add(account.name)
            progress(f"账号 {account.name} 登录失效，切换账号")
        except AccountUnavailable:
            if requested:
                raise
            tried.add(account.name)


def cmd_login(args: argparse.Namespace) -> int:
    settings = _settings(args)
    settings.prepare()
    store = AccountStore(settings.home)
    name = args.account or "default"
    account = store.ensure(name)
    with browser_context(settings.with_profile(account.profile_path), mode="headed") as context:
        page = context.pages[0] if context.pages else context.new_page()
        open_chat(page)
        try:
            page.bring_to_front()
        except Exception:
            pass
        if sys.platform == "darwin":
            subprocess.run(
                ["osascript", "-e", 'tell application "Google Chrome" to activate'],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        page.screenshot(path="/tmp/doubao-login-window.png")
        print("登录窗口截图: /tmp/doubao-login-window.png", flush=True)
        if is_logged_in(page):
            store.mark_active(name)
            print(f"账号 {name} 已登录，无需扫码。")
            return 0
        panel = open_login_panel(page)
        page.screenshot(path="/tmp/doubao-login-window.png")
        print(f"登录面板已打开: {panel}", flush=True)
        print(
            f"请在弹出的 Chrome 窗口中勾选协议并扫码登录账号 {name}（最多等待 10 分钟）...",
            flush=True,
        )
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if is_logged_in(page):
                store.mark_active(name)
                print(f"账号 {name} 登录成功，登录态已保存。")
                return 0
            if refresh_qr_if_expired(page):
                print("二维码已刷新，请重新扫码。", flush=True)
            page.wait_for_timeout(2000)
        print("登录超时，请重新运行 `doubao-web2api login`。", file=sys.stderr)
        return 1


def cmd_status(args: argparse.Namespace) -> int:
    settings = _settings(args)
    store = AccountStore(settings.home)
    names = [args.account] if args.account else [account.name for account in store.list()]
    if not names:
        print(json.dumps({"accounts": [], "hint": "先运行 doubao-web2api login"}, ensure_ascii=False))
        return 1
    results = []
    for name in names:
        account = store.get(name)
        if account is None:
            results.append({"name": name, "error": "账号不存在"})
            continue
        with browser_context(
            settings.with_profile(account.profile_path), mode=args.mode or "headless"
        ) as context:
            page = context.pages[0] if context.pages else context.new_page()
            open_chat(page)
            logged_in = is_logged_in(page)
        if logged_in:
            store.mark_active(name)
        else:
            store.mark_needs_login(name)
        results.append(
            {
                "name": name,
                "logged_in": logged_in,
                "status": store.get(name).status,
                "profile": str(account.profile_path),
            }
        )
    print(json.dumps({"accounts": results}, ensure_ascii=False, indent=2))
    return 0 if all(item.get("logged_in") for item in results) else 1


def cmd_video(args: argparse.Namespace) -> int:
    settings = _settings(args)
    store = AccountStore(settings.home)
    params: dict[str, Any] = {
        "duration": args.duration,
        "ratio": args.ratio,
        "model": args.model,
        "first_frame": args.first_frame,
        "last_frame": args.last_frame,
        "remove_watermark": args.remove_watermark
        if args.remove_watermark is not None
        else settings.remove_watermark,
        "mode": args.mode,
    }
    result = _run_generation(
        "video", settings, store, args.account, args.prompt, params, _print_progress
    )
    print(
        json.dumps(
            {
                "task_id": result.task_id,
                "account": result.metadata.get("account"),
                "file": str(result.video),
                "metadata": str(result.directory / "metadata.json"),
                "source_url": result.source_url,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_image(args: argparse.Namespace) -> int:
    settings = _settings(args)
    store = AccountStore(settings.home)
    params = {
        "size": args.size,
        "model": args.model,
        "remove_watermark": args.remove_watermark
        if args.remove_watermark is not None
        else settings.remove_watermark,
        "mode": args.mode,
    }
    result = _run_generation(
        "image", settings, store, args.account, args.prompt, params, _print_progress
    )
    print(
        json.dumps(
            {
                "task_id": result.task_id,
                "files": [str(path) for path in result.images],
                "metadata": str(result.directory / "metadata.json"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .doctor import format_checks, run_doctor

    settings = _settings(args)
    checks = run_doctor(settings, account=args.account, live=not args.no_live)
    print(format_checks(checks))
    return 1 if any(check.status == "fail" for check in checks) else 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import run_mcp

    run_mcp(_settings(args))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    settings = _settings(args)
    settings.host = args.host
    settings.port = args.port
    from .api import run_server

    run_server(settings)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doubao-web2api",
        description="Local OpenAI-style API, CLI and Python library for Doubao web image/video generation",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="扫码登录并保存登录态")
    login.add_argument("--account", default="default", help="账号名，对应独立 Chrome profile")
    login.set_defaults(func=cmd_login)

    status = sub.add_parser("status", help="检查登录态")
    status.add_argument("--account", help="只检查指定账号；不传则检查全部")
    status.add_argument("--mode", default="headless", choices=["headed", "offscreen", "headless"])
    status.set_defaults(func=cmd_status)

    video = sub.add_parser("video", help="生成视频")
    video.add_argument("prompt")
    video.add_argument("--account", help="指定账号；不传则自动选择")
    video.add_argument("--duration", type=int, default=10)
    video.add_argument("--ratio", default="16:9")
    video.add_argument("--model", default="seedance-2.0-mini")
    video.add_argument("--first-frame", help="首帧图片路径（png/jpg/jpeg/webp/apng）")
    video.add_argument("--last-frame", help="尾帧图片路径，必须和 --first-frame 一起用")
    video.add_argument(
        "--remove-watermark",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="下载后去除豆包水印（--no-remove-watermark 可覆盖全局开关）",
    )
    video.add_argument("--out", help="输出目录")
    video.add_argument("--profile", help="直接指定 Chrome profile（单账号模式）")
    video.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    video.set_defaults(func=cmd_video)

    image = sub.add_parser("image", help="生成图片")
    image.add_argument("prompt")
    image.add_argument("--account", help="指定账号；不传则自动选择")
    image.add_argument("--size", help="尺寸描述，如 1024x1024")
    image.add_argument("--model", default="doubao-image", help="图片模型，如 seedream-5.5")
    image.add_argument(
        "--remove-watermark",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="下载后去除豆包水印（--no-remove-watermark 可覆盖全局开关）",
    )
    image.add_argument("--out", help="输出目录")
    image.add_argument("--profile", help="直接指定 Chrome profile（单账号模式）")
    image.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    image.set_defaults(func=cmd_image)

    doctor = sub.add_parser("doctor", help="检查环境、登录态和页面选择器")
    doctor.add_argument("--account", help="指定账号；不传则检查第一个")
    doctor.add_argument("--no-live", action="store_true", help="跳过浏览器检查")
    doctor.add_argument("--out", help="输出目录")
    doctor.add_argument("--profile", help="Chrome profile 目录")
    doctor.set_defaults(func=cmd_doctor)

    mcp = sub.add_parser("mcp", help="以 MCP stdio server 运行")
    mcp.add_argument("--out", help="输出目录")
    mcp.add_argument("--profile", help="Chrome profile 目录")
    mcp.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    mcp.set_defaults(func=cmd_mcp)

    serve = sub.add_parser("serve", help="启动本地 HTTP 服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8787)
    serve.add_argument("--tabs-per-account", type=int, default=None, help="同账号并行 tab 数，默认 2；1 为串行")
    serve.add_argument("--max-parallel", type=int, default=None, help="全局并发上限，默认按账号数自动计算")
    serve.add_argument("--out", help="输出目录")
    serve.add_argument("--profile", help="直接指定 Chrome profile（单账号模式）")
    serve.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    serve.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (DoubaoWebError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已取消", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
