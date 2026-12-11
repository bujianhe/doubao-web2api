from __future__ import annotations

import argparse
import json
import sys
import time

from .browser import browser_context
from .chat import body_text, is_logged_in, open_chat
from .config import Settings
from .errors import DoubaoWebError
from .image import generate_image
from .video import generate_video


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings.from_env()
    if getattr(args, "profile", None):
        settings.profile_dir = args.profile
    if getattr(args, "out", None):
        settings.output_dir = args.out
    if getattr(args, "mode", None):
        settings.mode = args.mode
    return settings


def _print_progress(message: str) -> None:
    print(f"[doubao] {message}", file=sys.stderr, flush=True)


def cmd_login(args: argparse.Namespace) -> int:
    settings = _settings(args)
    settings.prepare()
    with browser_context(settings, mode="headed") as context:
        page = context.pages[0] if context.pages else context.new_page()
        open_chat(page)
        if is_logged_in(page):
            print("已登录，无需扫码。")
            return 0
        try:
            page.get_by_role("button", name="登录", exact=True).click(timeout=5000)
        except Exception:
            pass
        print("请在弹出的 Chrome 窗口中勾选协议并扫码登录（最多等待 5 分钟）...", flush=True)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            if is_logged_in(page):
                print("登录成功，登录态已保存。")
                return 0
            page.wait_for_timeout(2000)
        print("登录超时，请重新运行 `doubao-web2api login`。", file=sys.stderr)
        return 1


def cmd_status(args: argparse.Namespace) -> int:
    settings = _settings(args)
    with browser_context(settings, mode=args.mode or "headless") as context:
        page = context.pages[0] if context.pages else context.new_page()
        open_chat(page)
        logged_in = is_logged_in(page)
        print(json.dumps({"logged_in": logged_in, "profile": str(settings.profile_dir)}, ensure_ascii=False))
        return 0 if logged_in else 1


def cmd_video(args: argparse.Namespace) -> int:
    settings = _settings(args)
    result = generate_video(
        settings,
        args.prompt,
        duration=args.duration,
        ratio=args.ratio,
        model=args.model,
        first_frame=args.first_frame,
        last_frame=args.last_frame,
        on_progress=_print_progress,
        mode=args.mode,
    )
    print(
        json.dumps(
            {
                "task_id": result.task_id,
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
    result = generate_image(
        settings,
        args.prompt,
        size=args.size,
        on_progress=_print_progress,
        mode=args.mode,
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
    login.add_argument("--profile", help="Chrome profile 目录")
    login.set_defaults(func=cmd_login)

    status = sub.add_parser("status", help="检查登录态")
    status.add_argument("--profile", help="Chrome profile 目录")
    status.add_argument("--mode", default="headless", choices=["headed", "offscreen", "headless"])
    status.set_defaults(func=cmd_status)

    video = sub.add_parser("video", help="生成视频")
    video.add_argument("prompt")
    video.add_argument("--duration", type=int, default=10)
    video.add_argument("--ratio", default="16:9")
    video.add_argument("--model", default="seedance-2.0-mini")
    video.add_argument("--first-frame", help="首帧图片路径（png/jpg/jpeg/webp/apng）")
    video.add_argument("--last-frame", help="尾帧图片路径，必须和 --first-frame 一起用")
    video.add_argument("--out", help="输出目录")
    video.add_argument("--profile", help="Chrome profile 目录")
    video.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    video.set_defaults(func=cmd_video)

    image = sub.add_parser("image", help="生成图片")
    image.add_argument("prompt")
    image.add_argument("--size", help="尺寸描述，如 1024x1024")
    image.add_argument("--out", help="输出目录")
    image.add_argument("--profile", help="Chrome profile 目录")
    image.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    image.set_defaults(func=cmd_image)

    serve = sub.add_parser("serve", help="启动本地 HTTP 服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8787)
    serve.add_argument("--out", help="输出目录")
    serve.add_argument("--profile", help="Chrome profile 目录")
    serve.add_argument("--mode", choices=["headed", "offscreen", "headless"])
    serve.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except DoubaoWebError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已取消", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
