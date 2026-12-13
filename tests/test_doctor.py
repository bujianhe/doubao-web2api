from __future__ import annotations

from doubao_web2api.config import Settings
from doubao_web2api.doctor import format_checks, run_doctor


def test_doctor_non_live(tmp_path):
    settings = Settings(
        home=tmp_path,
        profile_dir=tmp_path / "profile",
        output_dir=tmp_path / "out",
    )
    checks = run_doctor(settings, live=False)
    names = {check.name for check in checks}
    assert {"Python", "Chrome", "账号", "输出目录", "ffmpeg", "OpenCV", "水印模板"} <= names
    assert all(check.status in {"ok", "warn", "fail"} for check in checks)
    text = format_checks(checks)
    assert "Python" in text and "输出目录" in text
