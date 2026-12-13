from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .task_model import Task

TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    prompt TEXT NOT NULL,
    params TEXT NOT NULL,
    account TEXT,
    actual_account TEXT,
    tried TEXT NOT NULL,
    status TEXT NOT NULL,
    progress TEXT,
    directory TEXT,
    files TEXT NOT NULL,
    clean_files TEXT NOT NULL,
    source_urls TEXT NOT NULL,
    error TEXT,
    error_type TEXT,
    created_at REAL NOT NULL,
    finished_at REAL
);
"""


class TaskStore:
    """SQLite-backed task history.

    The manager is multi-threaded, so every operation is serialized by a lock
    and the connection is opened with ``check_same_thread=False``.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute(SCHEMA)
        self._conn.commit()

    def save(self, task: Task) -> None:
        row = (
            task.id,
            task.kind,
            task.prompt,
            json.dumps(task.params, ensure_ascii=False),
            task.account,
            task.actual_account,
            json.dumps(sorted(task.tried), ensure_ascii=False),
            task.status,
            task.progress,
            str(task.directory) if task.directory else None,
            json.dumps(task.files, ensure_ascii=False),
            json.dumps(task.clean_files, ensure_ascii=False),
            json.dumps(task.source_urls, ensure_ascii=False),
            task.error,
            task.error_type,
            task.created_at,
            task.finished_at,
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO tasks (
                    id, kind, prompt, params, account, actual_account, tried,
                    status, progress, directory, files, clean_files, source_urls,
                    error, error_type, created_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    kind=excluded.kind,
                    prompt=excluded.prompt,
                    params=excluded.params,
                    account=excluded.account,
                    actual_account=excluded.actual_account,
                    tried=excluded.tried,
                    status=excluded.status,
                    progress=excluded.progress,
                    directory=excluded.directory,
                    files=excluded.files,
                    clean_files=excluded.clean_files,
                    source_urls=excluded.source_urls,
                    error=excluded.error,
                    error_type=excluded.error_type,
                    created_at=excluded.created_at,
                    finished_at=excluded.finished_at
                """,
                row,
            )
            self._conn.commit()

    def load_all(self) -> list[Task]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, kind, prompt, params, account, actual_account, tried,
                       status, progress, directory, files, clean_files, source_urls,
                       error, error_type, created_at, finished_at
                FROM tasks ORDER BY created_at ASC
                """
            ).fetchall()
        tasks = []
        for row in rows:
            task = Task(
                id=row[0],
                kind=row[1],
                prompt=row[2],
                params=json.loads(row[3] or "{}"),
                account=row[4],
                actual_account=row[5],
                tried=set(json.loads(row[6] or "[]")),
                status=row[7],
                progress=row[8],
                directory=Path(row[9]) if row[9] else None,
                files=json.loads(row[10] or "[]"),
                clean_files=json.loads(row[11] or "[]"),
                source_urls=json.loads(row[12] or "[]"),
                error=row[13],
                error_type=row[14],
                created_at=row[15],
                finished_at=row[16],
            )
            if task.status in TERMINAL_STATUSES:
                task.done.set()
            tasks.append(task)
        return tasks

    def delete(self, task_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
