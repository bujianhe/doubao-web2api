from __future__ import annotations

from .errors import GenerationFailed, QuotaExceeded

LOGIN_MARKERS = ("登录",)
VIDEO_CONFIRM_MARKERS = ("视频生成参数确认", "请先确认以下参数", "确认后我再开始生成视频")
VIDEO_DONE_MARKERS = ("视频生成好了", "视频生成完成", "视频已生成")
VIDEO_FAIL_MARKERS = ("视频生成失败", "生成失败", "未能生成")
IMAGE_CONFIRM_MARKERS = ("图片生成参数确认", "请先确认以下参数")
IMAGE_DONE_MARKERS = ("图片生成好了", "图片生成完成", "图片已生成")
QUOTA_MARKERS = ("额度已用完", "今日额度", "免费额度已用完", "次数已用完")


def has_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def is_video_confirmation(text: str) -> bool:
    return has_any(text, VIDEO_CONFIRM_MARKERS)


def is_video_done(text: str) -> bool:
    return has_any(text, VIDEO_DONE_MARKERS)


def is_image_confirmation(text: str) -> bool:
    return has_any(text, IMAGE_CONFIRM_MARKERS)


def is_image_done(text: str) -> bool:
    return has_any(text, IMAGE_DONE_MARKERS)


def raise_for_reported_failure(text: str, *, kind: str) -> None:
    if has_any(text, QUOTA_MARKERS):
        raise QuotaExceeded(f"豆包提示{kind}额度已用完")
    if has_any(text, VIDEO_FAIL_MARKERS) or has_any(text, ("图片生成失败",)):
        raise GenerationFailed(f"豆包提示{kind}生成失败")
