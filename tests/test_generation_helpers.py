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


def test_watermark_image_removal(tmp_path):
    cv2 = __import__("pytest").importorskip("cv2")
    numpy = __import__("pytest").importorskip("numpy")
    from doubao_web2api.watermark import remove_image_watermark

    source = tmp_path / "source.png"
    image = numpy.full((300, 400, 3), 255, dtype=numpy.uint8)
    cv2.putText(
        image, "AI", (360, 294), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (170, 170, 170), 2
    )
    cv2.imwrite(str(source), image)

    target = tmp_path / "clean.png"
    remove_image_watermark(source, target)
    cleaned = cv2.imread(str(target))
    assert cleaned is not None
    before = cv2.imread(str(source))[260:300, 240:400]
    after = cleaned[260:300, 240:400]
    assert float(after.mean()) > float(before.mean())


def test_artifact_prefers_clean_file(tmp_path):
    import json

    from doubao_web2api.artifacts import list_artifacts

    task = tmp_path / "task"
    task.mkdir()
    (task / "metadata.json").write_text(
        json.dumps(
            {
                "task_id": "task",
                "kind": "image",
                "files": ["image-1.png"],
                "clean_files": ["image-1-clean.png"],
                "watermark_removed": True,
            }
        ),
        encoding="utf-8",
    )
    (task / "image-1.png").write_bytes(b"a")
    (task / "image-1-clean.png").write_bytes(b"b")
    item = list_artifacts(tmp_path)[0]
    assert item["clean_file"] == "image-1-clean.png"
    assert item["watermark_removed"] is True


def test_model_label_mapping():
    from doubao_web2api.models import IMAGE_MODELS, VIDEO_MODELS, resolve_label

    assert resolve_label(VIDEO_MODELS, "seedance-2.0-fast", "Seedance 2.0 Mini") == "Seedance 2.0 Fast"
    assert resolve_label(VIDEO_MODELS, "Seedance 2.5", "Seedance 2.0 Mini") == "Seedance 2.5"
    assert resolve_label(IMAGE_MODELS, "doubao-image", "Seedream 5.5") == "Seedream 5.5"
    assert resolve_label(IMAGE_MODELS, "seedream-5.0-flash", "Seedream 5.5") == "Seedream 5.0 Flash"
