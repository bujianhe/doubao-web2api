from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .accounts import Account, AccountStore, next_midnight
from .config import Settings
from .download import new_task_id
from .errors import AccountUnavailable, DoubaoWebError, LoginRequired, QuotaExceeded
from .image import generate_image
from .video import generate_video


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
            "error": self.error,
            "error_type": self.error_type,
        }


class TaskManager:
    """Queue with configurable parallelism; one Chrome profile per account."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = AccountStore(settings.home)
        if not self.store.list():
            self.store.ensure("default")
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._queue: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._account_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        workers = max(1, int(settings.max_parallel))
        self._threads = [
            threading.Thread(target=self._run, name=f"doubao-worker-{index}", daemon=True)
            for index in range(workers)
        ]

    def start(self) -> None:
        for thread in self._threads:
            if not thread.is_alive():
                thread.start()

    def stop(self) -> None:
        self._stop.set()

    def submit(
        self,
        kind: str,
        prompt: str,
        params: dict[str, Any] | None = None,
        account: str | None = None,
    ) -> Task:
        if kind not in {"video", "image"}:
            raise ValueError(f"unsupported kind: {kind}")
        account = account or self.settings.account
        if account and self.store.get(account) is None:
            raise ValueError(f"未知账号: {account}。先运行 `doubao-web2api login --account {account}`")
        task = Task(
            id=new_task_id(kind),
            kind=kind,
            prompt=prompt,
            params=params or {},
            account=account,
        )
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

    def _account_lock(self, name: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._account_locks.get(name)
            if lock is None:
                lock = threading.Lock()
                self._account_locks[name] = lock
            return lock

    def _acquire(
        self, task: Task
    ) -> tuple[Account | None, threading.Lock | None, str | None]:
        if task.account:
            account = self.store.get(task.account)
            if account is None:
                return None, None, f"未知账号: {task.account}"
            if not account.available():
                return None, None, f"账号 {account.name} 当前不可用: {account.status}"
            lock = self._account_lock(account.name)
            while not lock.acquire(timeout=1):
                if self._stop.is_set():
                    return None, None, "服务已停止"
            return account, lock, None

        candidates = sorted(
            (
                account
                for account in self.store.list()
                if account.name not in task.tried and account.available()
            ),
            key=lambda item: item.last_used_at or 0,
        )
        for account in candidates:
            lock = self._account_lock(account.name)
            if lock.acquire(blocking=False):
                return account, lock, None
        if candidates:
            return None, None, "busy"
        return None, None, "no_available"

    def _any_available(self, task: Task) -> bool:
        return any(
            account.available()
            for account in self.store.list()
            if account.name not in task.tried
        )

    def _finish(
        self,
        task: Task,
        status: str,
        *,
        error: str | None = None,
        error_type: str | None = None,
    ) -> None:
        task.status = status
        task.error = error
        task.error_type = error_type
        task.finished_at = time.time()
        task.done.set()

    def _retry(self, task: Task, account_name: str, exc: Exception) -> None:
        task.tried.add(account_name)
        if task.account is not None or not self._any_available(task):
            self._finish(task, "failed", error=str(exc), error_type=type(exc).__name__)
            return
        task.status = "queued"
        task.progress = f"账号 {account_name} 不可用，切换账号"
        self._queue.put(task.id)
        time.sleep(1)

    def _execute(self, task: Task) -> None:
        account, lock, reason = self._acquire(task)
        if account is None or lock is None:
            if reason == "busy" and self._any_available(task):
                task.status = "queued"
                task.progress = "等待空闲账号"
                self._queue.put(task.id)
                time.sleep(1)
                return
            self._finish(
                task,
                "failed",
                error="没有可用账号（全部冷却、需要登录或正在使用）",
                error_type="AccountUnavailable",
            )
            return

        try:
            self.store.mark_used(account.name)
            task.status = "running"
            task.actual_account = account.name
            task.progress = "开始"
            settings = self.settings.with_profile(account.profile_path)
            if task.kind == "video":
                result = generate_video(
                    settings,
                    task.prompt,
                    account=account.name,
                    task_id=task.id,
                    on_progress=lambda message: self._progress(task, message),
                    **task.params,
                )
                task.directory = result.directory
                task.files = [result.video.name]
                task.source_urls = [result.source_url]
            else:
                result = generate_image(
                    settings,
                    task.prompt,
                    account=account.name,
                    task_id=task.id,
                    on_progress=lambda message: self._progress(task, message),
                    **task.params,
                )
                task.directory = result.directory
                task.files = [path.name for path in result.images]
                task.source_urls = result.source_urls
            task.status = "succeeded"
            task.progress = "完成"
            task.finished_at = time.time()
            task.done.set()
        except QuotaExceeded as exc:
            self.store.mark_cooldown(account.name, next_midnight())
            self._retry(task, account.name, exc)
        except LoginRequired as exc:
            self.store.mark_needs_login(account.name)
            self._retry(task, account.name, exc)
        except AccountUnavailable as exc:
            self._retry(task, account.name, exc)
        except DoubaoWebError as exc:
            self._finish(task, "failed", error=str(exc), error_type=type(exc).__name__)
        except Exception as exc:  # pragma: no cover - defensive
            self._finish(task, "failed", error=str(exc), error_type=type(exc).__name__)
        finally:
            lock.release()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                task_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            task = self.get(task_id)
            if task is None or task.done.is_set():
                self._queue.task_done()
                continue
            try:
                self._execute(task)
            except Exception as exc:  # pragma: no cover - defensive
                self._finish(task, "failed", error=str(exc), error_type=type(exc).__name__)
            finally:
                self._queue.task_done()
