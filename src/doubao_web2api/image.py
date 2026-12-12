from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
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
    select_skill,
    send_message,
    start_new_chat,
)
from .config import Settings
from .download import download, new_task_id, write_metadata
from .errors import GenerationTimeout
from .messages import raise_for_reported_failure
from .models import IMAGE_MODELS, resolve_label
from .watermark import remove_image_watermark

Progress = Callable[[str], None]

COLLECT_IMAGES_JS = """() => Array.from(document.querySelectorAll('img'))
  .map(el => el.currentSrc || el.src)
  .filter(u => u && u.includes('rc_gen_image'))"""


@dataclass
class ImageResult:
    task_id: str
    directory: Path
    images: list[Path]
    source_urls: list[str]
    metadata: dict
    clean_images: list[Path] = field(default_factory=list)


def _noop(_: str) -> None:
    return None


def dedupe_image_urls(urls: list[str]) -> list[str]:
    """Doubao exposes a thumbnail and a full-size URL for the same image.

    The two variants can live on different CDN hosts, so the de-dupe key is the
    image path (``/rc_gen_image/<hash>.png``), not the whole URL.
    """
    chosen: dict[str, str] = {}
    for url in urls:
        match = re.search(r"/rc_gen_image/([^~?]+)", url)
        key = match.group(1) if match else url.split("~tplv")[0]
        current = chosen.get(key)
        if current is None or ("cgen" in url and "cgen" not in current):
            chosen[key] = url
    return list(chosen.values())


def _collect_image_urls(page: Page) -> list[str]:
    try:
        return page.evaluate(COLLECT_IMAGES_JS)
    except Exception:
        return []


def _wait_for_images(page: Page, settings: Settings, timeout: float) -> list[str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ensure_ready(page)
        urls = _collect_image_urls(page)
        if urls:
            page.wait_for_timeout(1500)
            return dedupe_image_urls(_collect_image_urls(page) or urls)
        raise_for_reported_failure(body_text(page), kind="图片")
        page.wait_for_timeout(settings.poll_interval * 1000)
    raise GenerationTimeout("等待图片生成超时")


def _generate_image_on_page(
    page: Page,
    context,
    settings: Settings,
    prompt: str,
    *,
    size: str | None,
    model: str,
    remove_watermark: bool,
    account: str | None,
    task_id: str,
    out_dir: Path,
    progress: Progress,
) -> ImageResult:
    progress("打开豆包")
    open_chat(page)
    ensure_logged_in(page)
    ensure_no_captcha(page)

    progress("选择图片生成")
    start_new_chat(page)
    select_skill(page, "图片生成")
    model_label = resolve_label(IMAGE_MODELS, model, "Seedream 5.5")
    progress(f"模型 {model_label}")
    select_model(page, model_label, "Seedream")

    text = f"{prompt}，{size}" if size else prompt
    progress("发送提示词")
    send_message(page, text)

    progress("生成中")
    urls = _wait_for_images(page, settings, timeout=settings.timeout)

    progress("下载图片")
    files: list[Path] = []
    clean_files: list[Path] = []
    for index, url in enumerate(urls, start=1):
        target = download(context, url, out_dir / f"image-{index}.png")
        files.append(target)
        if remove_watermark:
            progress(f"去水印 {index}/{len(urls)}")
            clean_files.append(
                remove_image_watermark(target, out_dir / f"image-{index}-clean.png")
            )

    match = re.search(r"/chat/(\d+)", page.url)
    conversation_url = page.url if match else None
    conversation_id = match.group(1) if match else None
    metadata = {
        "task_id": task_id,
        "kind": "image",
        "provider": "doubao-web",
        "account": account,
        "prompt": prompt,
        "model": model_label,
        "size": size,
        "files": [path.name for path in files],
        "clean_files": [path.name for path in clean_files],
        "watermark_removed": bool(clean_files),
        "source_urls": urls,
        "conversation_url": conversation_url,
        "conversation_id": conversation_id,
        "watermark": True,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    write_metadata(out_dir, metadata)
    return ImageResult(task_id, out_dir, files, urls, metadata, clean_files)


def generate_image(
    settings: Settings,
    prompt: str,
    *,
    size: str | None = None,
    model: str = "doubao-image",
    remove_watermark: bool = False,
    account: str | None = None,
    task_id: str | None = None,
    on_progress: Progress | None = None,
    mode: str | None = None,
    page: Page | None = None,
) -> ImageResult:
    settings.prepare()
    progress = on_progress or _noop
    task_id = task_id or new_task_id("image")
    out_dir = settings.task_dir(task_id)
    kwargs = dict(
        size=size,
        model=model,
        remove_watermark=remove_watermark,
        account=account,
        task_id=task_id,
        out_dir=out_dir,
        progress=progress,
    )

    if page is not None:
        return _generate_image_on_page(page, page.context, settings, prompt, **kwargs)

    with browser_context(settings, mode=mode) as context:
        page = context.pages[0] if context.pages else context.new_page()
        return _generate_image_on_page(page, context, settings, prompt, **kwargs)
