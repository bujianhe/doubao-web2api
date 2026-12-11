from __future__ import annotations

from doubao_web2api.messages import (
    is_image_confirmation,
    is_video_confirmation,
    is_video_done,
    raise_for_reported_failure,
)
from doubao_web2api.urls import is_image_media_url, is_video_media_url, pick_video_url

VIDEO_URL = (
    "https://v26-vdl.doubao.com/abc/video/tos/cn/tos-cn-v-123/"
    "oABC/?a=1&mime_type=video_mp4&l=20261210"
)


def test_video_url_detected_and_selected_as_most_recent():
    urls = [
        "https://lf-flow-web-cdn.doubao.com/static/js/app.js",
        VIDEO_URL,
        "https://lf-flow-web-cdn.doubao.com/static/css/async/video.css",
        VIDEO_URL + "&copy=2",
    ]
    assert is_video_media_url(VIDEO_URL)
    assert pick_video_url(urls) == VIDEO_URL + "&copy=2"


def test_non_video_urls_ignored():
    assert pick_video_url(["https://example.com/a.css", "https://example.com/b.js"]) is None


def test_image_url_detection():
    assert is_image_media_url("https://p3-flow-imagex.doubao.com/a.png")
    assert is_image_media_url("https://p3.doubao.com/a.webp?x=1")
    assert not is_image_media_url("https://example.com/a.js")


def test_video_confirmation_and_done_markers():
    text = "我将为你生成一条短视频，请先确认以下参数：视频生成参数确认"
    assert is_video_confirmation(text)
    assert is_video_done("你的视频生成好了。")
    assert not is_image_confirmation("视频生成参数确认")


def test_quota_error_is_classified():
    import pytest

    from doubao_web2api.errors import QuotaExceeded

    with pytest.raises(QuotaExceeded):
        raise_for_reported_failure("今日免费额度已用完", kind="视频")
