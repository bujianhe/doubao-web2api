from __future__ import annotations

import json
import random
import time
from pathlib import Path

from playwright.sync_api import BrowserContext

from .errors import GenerationFailed

REFERER = "https://www.doubao.com/"


def new_task_id(kind: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = "".join(random.choices("abcdef0123456789", k=4))
    return f"{stamp}-{kind}-{suffix}"


def download(context: BrowserContext, url: str, target: Path) -> Path:
    response = context.request.get(url, headers={"Referer": REFERER}, timeout=120_000)
    if response.status != 200:
        raise GenerationFailed(f"下载失败 HTTP {response.status}: {url[:120]}")
    body = response.body()
    if not body:
        raise GenerationFailed(f"下载结果为空: {url[:120]}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    return target


def write_metadata(directory: Path, metadata: dict) -> Path:
    path = directory / "metadata.json"
    path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
