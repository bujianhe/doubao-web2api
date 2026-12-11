from __future__ import annotations

from doubao_web2api.image import dedupe_image_urls
from doubao_web2api.video import _augment_prompt


def test_dedupe_prefers_full_size_variant():
    thumb = "https://p3/rc_gen_image/abc.png~tplv-cthumb_dwm3.png?sig=1"
    full = "https://p26/rc_gen_image/abc.png~tplv-cgen_dwm3.png?sig=2"
    other = "https://p3/rc_gen_image/def.png~tplv-cthumb_dwm3.png?sig=3"
    assert dedupe_image_urls([thumb, full, other]) == [full, other]


def test_augment_prompt_keeps_existing_duration_and_ratio():
    assert _augment_prompt("猫，10s，16:9", 10, "16:9") == "猫，10s，16:9"


def test_augment_prompt_adds_missing_parts():
    assert _augment_prompt("猫", 5, "9:16") == "猫，5s，9:16"
    assert _augment_prompt("猫，5秒", 10, "16:9") == "猫，5秒，16:9"


def test_normalize_frames_keeps_order(tmp_path):
    from doubao_web2api.video import normalize_frames

    first = tmp_path / "a.png"
    last = tmp_path / "b.png"
    first.write_bytes(b"a")
    last.write_bytes(b"b")
    assert normalize_frames(str(first), str(last)) == [first, last]
    assert normalize_frames(str(first), None) == [first]


def test_normalize_frames_rejects_last_without_first(tmp_path):
    import pytest

    from doubao_web2api.video import normalize_frames

    last = tmp_path / "b.png"
    last.write_bytes(b"b")
    with pytest.raises(ValueError):
        normalize_frames(None, str(last))


def test_normalize_frames_rejects_unsupported_suffix(tmp_path):
    import pytest

    from doubao_web2api.video import normalize_frames

    bad = tmp_path / "a.gif"
    bad.write_bytes(b"gif")
    with pytest.raises(ValueError):
        normalize_frames(str(bad), None)


def test_decode_image_accepts_data_url(tmp_path):
    import base64

    from doubao_web2api.api import _decode_image

    data = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 8).decode()
    path = _decode_image(f"data:image/png;base64,{data}", tmp_path)
    assert path.suffix == ".png"
    assert path.read_bytes().startswith(b"\x89PNG")
