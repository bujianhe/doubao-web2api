from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Task:
    id: str
    kind: str
    prompt: str
    params: dict[str, Any] = field(default_factory=dict)
    account: str | None = None
    actual_account: str | None = None
    tried: set[str] = field(default_factory=set)
    status: str = "queued"
    progress: str | None = None
    directory: Path | None = None
    files: list[str] = field(default_factory=list)
    clean_files: list[str] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)
    error: str | None = None
    error_type: str | None = None
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    done: threading.Event = field(default_factory=threading.Event, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "object": f"{self.kind}.generation",
            "status": self.status,
            "progress": self.progress,
            "prompt": self.prompt,
            "account": self.actual_account or self.account,
            "requested_account": self.account,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "files": self.files,
            "clean_files": self.clean_files,
            "error": self.error,
            "error_type": self.error_type,
        }
