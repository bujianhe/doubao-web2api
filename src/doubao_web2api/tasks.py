from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings
from .download import new_task_id
from .errors import DoubaoWebError
from .image import generate_image
from .video import generate_video


@dataclass
class Task:
    id: str
    kind: str
    prompt: str
    params: dict[str, Any] = field(default_factory=dict)
    status: str = "queued"
    progress: str | None = None
    directory: Path | None = None
    files: list[str] = field(default_factory=list)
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
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "files": self.files,
            "error": self.error,
            "error_type": self.error_type,
        }


class TaskManager:
    """Runs one Doubao browser session at a time on a background thread."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._queue: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="doubao-worker", daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def submit(self, kind: str, prompt: str, params: dict[str, Any] | None = None) -> Task:
        if kind not in {"video", "image"}:
            raise ValueError(f"unsupported kind: {kind}")
        task = Task(id=new_task_id(kind), kind=kind, prompt=prompt, params=params or {})
        with self._lock:
            self._tasks[task.id] = task
        self._queue.put(task.id)
        return task

    def get(self, task_id: str) -> Task | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list(self) -> list[Task]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda item: item.created_at, reverse=True)

    def wait(self, task_id: str, timeout: float | None = None) -> Task | None:
        task = self.get(task_id)
        if task is not None:
            task.done.wait(timeout)
        return task

    def _progress(self, task: Task, message: str) -> None:
        task.progress = message

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                task_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            task = self.get(task_id)
            if task is None:
                continue
            task.status = "running"
            try:
                if task.kind == "video":
                    result = generate_video(
                        self.settings,
                        task.prompt,
                        task_id=task.id,
                        on_progress=lambda message: self._progress(task, message),
                        **task.params,
                    )
                    task.directory = result.directory
                    task.files = [path.name for path in [result.video]]
                    task.source_urls = [result.source_url]
                else:
                    result = generate_image(
                        self.settings,
                        task.prompt,
                        task_id=task.id,
                        on_progress=lambda message: self._progress(task, message),
                        **task.params,
                    )
                    task.directory = result.directory
                    task.files = [path.name for path in result.images]
                    task.source_urls = result.source_urls
                task.status = "succeeded"
                task.progress = "完成"
            except DoubaoWebError as exc:
                task.status = "failed"
                task.error = str(exc)
                task.error_type = type(exc).__name__
            except Exception as exc:  # pragma: no cover - defensive
                task.status = "failed"
                task.error = str(exc)
                task.error_type = type(exc).__name__
            finally:
                task.finished_at = time.time()
                task.done.set()
                self._queue.task_done()
