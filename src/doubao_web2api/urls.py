from __future__ import annotations

from collections.abc import Iterable


def is_video_media_url(url: str) -> bool:
    """True for the signed MP4 URLs Doubao hands to its canvas player."""
    lowered = url.lower()
    if "mime_type=video_mp4" in lowered:
        return True
    return "video/tos" in lowered and (".mp4" in lowered or "mime_type=video" in lowered)


def pick_video_url(urls: Iterable[str]) -> str | None:
    """Pick the most recent signed video URL from a capture buffer."""
    for url in reversed(list(urls)):
        if is_video_media_url(url):
            return url
    return None


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def is_image_media_url(url: str) -> bool:
    lowered = url.lower()
    if any(ext in lowered for ext in IMAGE_EXTENSIONS):
        return True
    return "imagex" in lowered or "tplv-" in lowered


def pick_image_url(urls: Iterable[str]) -> str | None:
    for url in reversed(list(urls)):
        if is_image_media_url(url):
            return url
    return None
