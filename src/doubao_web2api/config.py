from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

BrowserMode = Literal["headed", "offscreen", "headless"]

DEFAULT_HOME = Path.home() / ".doubao-web2api"
SETTINGS_FILENAME = "settings.json"


def apply_saved_settings(settings: "Settings") -> None:
    path = settings.home / SETTINGS_FILENAME
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return
    if "tabs_per_account" in data:
        settings.tabs_per_account = max(1, int(data["tabs_per_account"]))
    if "max_parallel" in data:
        settings.max_parallel = max(0, int(data["max_parallel"]))
    if "remove_watermark" in data:
        settings.remove_watermark = bool(data["remove_watermark"])


def save_settings(settings: "Settings") -> Path:
    settings.home.mkdir(parents=True, exist_ok=True)
    path = settings.home / SETTINGS_FILENAME
    path.write_text(
        json.dumps(
            {
                "tabs_per_account": settings.tabs_per_account,
                "max_parallel": settings.max_parallel,
                "remove_watermark": settings.remove_watermark,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


@dataclass
class Settings:
    """Runtime configuration.

    Every field can be overridden through an environment variable so the same
    package works for the CLI, the HTTP server and embedded library use.
    """

    home: Path = field(default_factory=lambda: DEFAULT_HOME)
    profile_dir: Path = field(default_factory=lambda: DEFAULT_HOME / "profile")
    output_dir: Path = field(default_factory=lambda: Path.cwd() / "output")
    mode: BrowserMode = "offscreen"
    chrome_executable: str | None = None
    timeout: float = 900.0
    poll_interval: float = 2.0
    token: str | None = None
    host: str = "127.0.0.1"
    port: int = 8787
    account: str | None = None
    remove_watermark: bool = False
    tabs_per_account: int = 2
    max_parallel: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        settings = cls()
        home = os.environ.get("DOUBAO_HOME")
        if home:
            settings.home = Path(home).expanduser()
            settings.profile_dir = settings.home / "profile"
        apply_saved_settings(settings)
        profile = os.environ.get("DOUBAO_PROFILE")
        if profile:
            settings.profile_dir = Path(profile).expanduser()
        output = os.environ.get("DOUBAO_OUTPUT")
        if output:
            settings.output_dir = Path(output).expanduser()
        mode = os.environ.get("DOUBAO_MODE")
        if mode:
            if mode not in {"headed", "offscreen", "headless"}:
                raise ValueError("DOUBAO_MODE must be one of headed/offscreen/headless")
            settings.mode = mode  # type: ignore[assignment]
        chrome = os.environ.get("DOUBAO_CHROME")
        if chrome:
            settings.chrome_executable = chrome
        if os.environ.get("DOUBAO_TIMEOUT"):
            settings.timeout = float(os.environ["DOUBAO_TIMEOUT"])
        if os.environ.get("DOUBAO_POLL_INTERVAL"):
            settings.poll_interval = float(os.environ["DOUBAO_POLL_INTERVAL"])
        settings.token = os.environ.get("DOUBAO_WEB2API_TOKEN") or None
        settings.host = os.environ.get("DOUBAO_WEB2API_HOST", settings.host)
        if os.environ.get("DOUBAO_WEB2API_PORT"):
            settings.port = int(os.environ["DOUBAO_WEB2API_PORT"])
        if os.environ.get("DOUBAO_ACCOUNT"):
            settings.account = os.environ["DOUBAO_ACCOUNT"]
        if os.environ.get("DOUBAO_TABS_PER_ACCOUNT"):
            settings.tabs_per_account = max(1, int(os.environ["DOUBAO_TABS_PER_ACCOUNT"]))
        if os.environ.get("DOUBAO_MAX_PARALLEL"):
            settings.max_parallel = max(0, int(os.environ["DOUBAO_MAX_PARALLEL"]))
        if os.environ.get("DOUBAO_REMOVE_WATERMARK"):
            settings.remove_watermark = os.environ["DOUBAO_REMOVE_WATERMARK"].lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        return settings

    def prepare(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def task_dir(self, task_id: str) -> Path:
        path = self.output_dir / task_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def with_profile(self, profile_dir: Path) -> "Settings":
        return replace(self, profile_dir=Path(profile_dir))
