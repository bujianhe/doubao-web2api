from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .errors import DoubaoWebError

TEMPLATE_PATH = Path(__file__).parent / "assets" / "watermark_video_template.png"
REFERENCE_SIZE = 720.0
Progress = Callable[[str], None]


def _load_cv():
    try:
        import cv2
        import numpy as np
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise DoubaoWebError(
            "去水印需要 OpenCV，请安装：pip install 'doubao-web2api[watermark]'"
        ) from exc
    return cv2, np


def ffmpeg_bin() -> str:
    explicit = os.environ.get("FFMPEG_BIN")
    if explicit:
        return explicit
    full = Path("/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg")
    if full.exists():
        return str(full)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise DoubaoWebError("找不到 ffmpeg，无法合并视频音轨（可设置 FFMPEG_BIN）")


def remove_image_watermark(src: Path, dst: Path, *, radius: int = 4) -> Path:
    """Remove the bottom-right Doubao watermark from an image."""
    cv2, np = _load_cv()
    image = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if image is None:
        raise DoubaoWebError(f"无法读取图片: {src}")

    height, width = image.shape[:2]
    mask = np.zeros((height, width), np.uint8)

    # Tight region used to decide whether the background is plain.
    tx0, ty0 = int(width * 0.86), int(height * 0.94)
    tight = cv2.cvtColor(image[ty0:height, tx0:width], cv2.COLOR_BGR2GRAY)
    plain = float((tight > 230).mean()) > 0.6

    if plain:
        # White/plain background: a rectangle inpaint is cleanest.
        mask[ty0:height, tx0:width] = 255
    else:
        # Textured background: mask pixels that differ from the local median.
        x0, y0 = int(width * 0.79), int(height * 0.93)
        roi = cv2.cvtColor(image[y0:height, x0:width], cv2.COLOR_BGR2GRAY)
        background = cv2.medianBlur(roi, 41)
        diff = cv2.absdiff(roi, background)
        region = (diff > 10).astype(np.uint8) * 255
        region = cv2.morphologyEx(region, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        region = cv2.dilate(region, np.ones((2, 2), np.uint8), iterations=1)
        mask[y0:height, x0:width] = region

    result = cv2.inpaint(image, mask, radius, cv2.INPAINT_TELEA)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(dst), result)
    return dst


def _mux_audio(silent: Path, original: Path, dst: Path) -> None:
    command = [
        ffmpeg_bin(),
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(silent),
        "-i",
        str(original),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0?",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "veryfast",
        "-c:a",
        "copy",
        "-shortest",
        str(dst),
    ]
    subprocess.run(command, check=True)


def remove_video_watermark(
    src: Path,
    dst: Path,
    *,
    on_progress: Progress | None = None,
    threshold: float = 0.3,
    pad: int = 6,
) -> Path:
    """Remove the dynamic Doubao watermark from a video.

    Doubao moves the watermark between corners, so each frame is matched
    against a bundled template and inpainted where a match is found.
    """
    cv2, np = _load_cv()
    template = cv2.imread(str(TEMPLATE_PATH), cv2.IMREAD_GRAYSCALE)
    if template is None:
        raise DoubaoWebError(f"水印模板缺失: {TEMPLATE_PATH}")

    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise DoubaoWebError(f"无法读取视频: {src}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

    scale = min(width, height) / REFERENCE_SIZE
    if abs(scale - 1.0) > 0.01:
        new_size = (max(1, int(template.shape[1] * scale)), max(1, int(template.shape[0] * scale)))
        template = cv2.resize(template, new_size, interpolation=cv2.INTER_AREA)
    template_height, template_width = template.shape

    silent = dst.with_name(f"{dst.stem}-silent.mp4")
    dst.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(silent), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
    )
    if not writer.isOpened():
        cap.release()
        raise DoubaoWebError("无法创建临时视频文件")

    mask = np.zeros((height, width), np.uint8)
    index = 0
    hits = 0
    report_every = max(1, total // 10) if total else 30
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            result = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
            _, score, _, location = cv2.minMaxLoc(result)
            x, y = location
            near_corner = (x < width * 0.3 or x > width * 0.6) and (
                y < height * 0.25 or y > height * 0.65
            )
            if score >= threshold and near_corner:
                mask[:] = 0
                x0 = max(0, x - pad)
                y0 = max(0, y - pad)
                x1 = min(width, x + template_width + pad)
                y1 = min(height, y + template_height + pad)
                mask[y0:y1, x0:x1] = 255
                frame = cv2.inpaint(frame, mask, 4, cv2.INPAINT_TELEA)
                hits += 1
            writer.write(frame)
            index += 1
            if on_progress and index % report_every == 0 and total:
                on_progress(f"去水印 {min(99, index * 100 // total)}%")
    finally:
        cap.release()
        writer.release()

    if on_progress:
        on_progress("合并音轨")
    try:
        _mux_audio(silent, src, dst)
    except subprocess.CalledProcessError as exc:  # pragma: no cover - ffmpeg dependent
        shutil.move(str(silent), str(dst))
        raise DoubaoWebError(f"ffmpeg 合并音轨失败，已输出去水印无音轨文件: {dst}") from exc
    finally:
        silent.unlink(missing_ok=True)
    return dst
