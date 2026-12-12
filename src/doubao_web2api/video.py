from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from playwright.sync_api import Page

from .browser import browser_context
from .chat import (
    body_text,
    ensure_logged_in,
    ensure_no_captcha,
    ensure_ready,
    open_chat,
    select_model,
    scroll_to_bottom,
    select_skill,
    send_message,
    start_new_chat,
    wait_for,
)
from .config import Settings
from .download import download, new_task_id, write_metadata
from .errors import GenerationTimeout
from .messages import is_video_confirmation, is_video_done, raise_for_reported_failure
from .models import VIDEO_MODELS, resolve_label
from .urls import is_video_media_url, pick_video_url
from .watermark import remove_video_watermark

CONFIRM_TEXT = "确认，按以上参数开始生成"
CONFIRM_BUTTON_TEXTS = ("确认",)
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".apng"}
Progress = Callable[[str], None]


@dataclass
class VideoResult:
    task_id: str
    directory: Path
    video: Path
    source_url: str
    metadata: dict
    clean_video: Path | None = None


def _noop(_: str) -> None:
    return None


def _augment_prompt(prompt: str, duration: int, ratio: str) -> str:
    """Add duration/ratio only when the user did not already mention them."""
    parts = []
    if not re.search(r"\d+\s*(s|sec|秒)", prompt, re.IGNORECASE):
        parts.append(f"{duration}s")
    if ratio not in prompt:
        parts.append(ratio)
    return f"{prompt}，{'，'.join(parts)}" if parts else prompt


def normalize_frames(
    first_frame: str | Path | None,
    last_frame: str | Path | None,
) -> list[Path]:
    """Validate and order frame images: first frame, then last frame."""
    if last_frame and not first_frame:
        raise ValueError("last_frame 必须和 first_frame 一起使用")
    frames: list[Path] = []
    for label, value in (("first_frame", first_frame), ("last_frame", last_frame)):
        if not value:
            continue
        path = Path(value).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"{label} 不存在: {path}")
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError(f"{label} 只支持 png/jpg/jpeg/webp/apng: {path}")
        frames.append(path)
    return frames


def _upload_frames(page: Page, frames: list[Path]) -> None:
    """Attach images to the composer. Doubao maps #1 to first frame, #2 to last."""
    file_input = page.locator("input[type=file]").last
    file_input.set_input_files([str(path) for path in frames])
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if "%" not in body_text(page):
            break
        page.wait_for_timeout(1000)
    page.wait_for_timeout(1500)


def _confirm_safety(page: Page) -> bool:
    """Uploaded assets trigger a '安全确认' dialog before generation."""
    for label in CONFIRM_BUTTON_TEXTS:
        try:
            button = page.get_by_role("button", name=label, exact=True).last
            if button.count() and button.is_visible():
                button.click(timeout=3000)
                return True
        except Exception:
            continue
    return False


def _wait_for_parameter_confirmation(page: Page, settings: Settings, progress: Progress) -> str:
    deadline = time.monotonic() + 180
    safety_clicked = False
    while time.monotonic() < deadline:
        body = body_text(page)
        if not safety_clicked and "安全确认" in body:
            if _confirm_safety(page):
                safety_clicked = True
                progress("已确认素材授权")
                page.wait_for_timeout(2000)
                continue
        if is_video_confirmation(body) or is_video_done(body) or "生成失败" in body:
            return body
        ensure_ready(page)
        page.wait_for_timeout(settings.poll_interval * 1000)
    raise GenerationTimeout("等待参数确认超时")


def _play_video_card(page: Page) -> None:
    deadline = time.monotonic() + 60
    box = None
    while time.monotonic() < deadline:
        box = page.evaluate(
            """() => {
              const el = document.querySelector('[class*="video-player-wrapper"]')
                      || document.querySelector('[class*="block-video"]');
              if (!el) return null;
              el.scrollIntoView({block: 'center', inline: 'center'});
              const r = el.getBoundingClientRect();
              return {x: r.x + r.width / 2, y: r.y + r.height / 2,
                      w: r.width, h: r.height, vh: window.innerHeight, vw: window.innerWidth};
            }"""
        )
        if box:
            break
        scroll_to_bottom(page)
        page.wait_for_timeout(1500)
    if not box:
        return
    if not (0 < box["x"] < box["vw"] and 0 < box["y"] < box["vh"]):
        return
    try:
        page.mouse.click(box["x"], box["y"])
        page.wait_for_timeout(1500)
        page.mouse.click(box["x"], box["y"])
    except Exception:
        pass


def _wait_for_media_url(captured: list[str], page: Page, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        url = pick_video_url(captured)
        if url:
            return url
        page.wait_for_timeout(1500)
    raise GenerationTimeout("视频已生成，但没有捕获到下载地址")


def _generate_video_on_page(
    page: Page,
    context,
    settings: Settings,
    prompt: str,
    *,
    duration: int,
    ratio: str,
    model: str,
    frames: list[Path],
    remove_watermark: bool,
    account: str | None,
    task_id: str,
    out_dir: Path,
    progress: Progress,
) -> VideoResult:
    captured: list[str] = []
    page.on(
        "response",
        lambda r: captured.append(r.url) if is_video_media_url(r.url) else None,
    )

    progress("打开豆包")
    open_chat(page)
    ensure_logged_in(page)
    ensure_no_captcha(page)

    progress("选择视频生成")
    start_new_chat(page)
    select_skill(page, "视频生成")
    model_label = resolve_label(VIDEO_MODELS, model, "Seedance 2.0 Mini")
    progress(f"模型 {model_label}")
    select_model(page, model_label, "Seedance")

    if frames:
        progress("上传首尾帧")
        _upload_frames(page, frames)

    text = _augment_prompt(prompt, duration, ratio)
    progress("发送提示词")
    send_message(page, text)

    progress("等待参数确认")
    body = _wait_for_parameter_confirmation(page, settings, progress)
    if is_video_confirmation(body) and not is_video_done(body):
        progress("确认参数")
        send_message(page, CONFIRM_TEXT)
    else:
        raise_for_reported_failure(body, kind="视频")

    progress("生成中")
    body = wait_for(
        page,
        lambda t: is_video_done(t) or "生成失败" in t or "额度已用完" in t,
        timeout=settings.timeout,
        interval=settings.poll_interval,
        description="视频生成",
    )
    raise_for_reported_failure(body, kind="视频")

    progress("下载视频")
    _play_video_card(page)
    url = _wait_for_media_url(captured, page, timeout=90)
    target = download(context, url, out_dir / "video.mp4")

    clean_target = None
    if remove_watermark:
        progress("去水印")
        clean_target = remove_video_watermark(
            target, out_dir / "video-clean.mp4", on_progress=progress
        )

    match = re.search(r"/chat/(\d+)", page.url)
    conversation_url = page.url if match else None
    conversation_id = match.group(1) if match else None
    metadata = {
        "task_id": task_id,
        "kind": "video",
        "provider": "doubao-web",
        "account": account,
        "prompt": prompt,
        "model": model_label,
        "duration": duration,
        "ratio": ratio,
        "file": target.name,
        "first_frame": frames[0].name if frames else None,
        "last_frame": frames[1].name if len(frames) > 1 else None,
        "source_url": url,
        "clean_file": clean_target.name if clean_target else None,
        "watermark_removed": bool(clean_target),
        "conversation_url": conversation_url,
        "conversation_id": conversation_id,
        "watermark": True,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    write_metadata(out_dir, metadata)
    return VideoResult(task_id, out_dir, target, url, metadata, clean_target)


def generate_video(
    settings: Settings,
    prompt: str,
    *,
    duration: int = 10,
    ratio: str = "16:9",
    model: str = "seedance-2.0-mini",
    first_frame: str | Path | None = None,
    last_frame: str | Path | None = None,
    remove_watermark: bool = False,
    account: str | None = None,
    task_id: str | None = None,
    on_progress: Progress | None = None,
    mode: str | None = None,
    page: Page | None = None,
) -> VideoResult:
    settings.prepare()
    progress = on_progress or _noop
    task_id = task_id or new_task_id("video")
    out_dir = settings.task_dir(task_id)
    frames = normalize_frames(first_frame, last_frame)
    kwargs = dict(
        duration=duration,
        ratio=ratio,
        model=model,
        frames=frames,
        remove_watermark=remove_watermark,
        account=account,
        task_id=task_id,
        out_dir=out_dir,
        progress=progress,
    )

    if page is not None:
        return _generate_video_on_page(page, page.context, settings, prompt, **kwargs)

    with browser_context(settings, mode=mode) as context:
        page = context.pages[0] if context.pages else context.new_page()
        return _generate_video_on_page(page, context, settings, prompt, **kwargs)
