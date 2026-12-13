from __future__ import annotations

import time

from doubao_web2api.config import Settings
from doubao_web2api.task_model import Task
from doubao_web2api.task_store import TaskStore
from doubao_web2api.tasks import TaskManager


def test_task_store_roundtrip(tmp_path):
    store = TaskStore(tmp_path / "tasks.sqlite3")
    task = Task(
        id="t1",
        kind="video",
        prompt="dog",
        params={"duration": 10, "remove_watermark": True},
        account="work",
        actual_account="work",
        tried={"backup"},
        status="running",
        progress="生成中",
        directory=tmp_path / "out",
        files=["video.mp4"],
        clean_files=["video-clean.mp4"],
        source_urls=["https://example.com/v.mp4"],
        created_at=1.0,
    )
    store.save(task)
    loaded = store.load_all()[0]
    assert loaded.id == "t1"
    assert loaded.params["duration"] == 10
    assert loaded.tried == {"backup"}
    assert loaded.clean_files == ["video-clean.mp4"]
    assert loaded.directory == tmp_path / "out"
    store.close()


def test_manager_recovers_interrupted_and_queued_tasks(tmp_path):
    path = tmp_path / "tasks.sqlite3"
    store = TaskStore(path)
    store.save(Task(id="running", kind="video", prompt="a", status="running"))
    store.save(Task(id="queued", kind="image", prompt="b", status="queued"))
    store.close()

    settings = Settings(home=tmp_path, profile_dir=tmp_path / "profile", output_dir=tmp_path / "out")
    manager = TaskManager(settings)
    interrupted = manager.get("running")
    assert interrupted.status == "failed"
    assert interrupted.error_type == "Interrupted"
    assert manager.get("queued").status == "queued"
    assert manager._queue.qsize() == 1
    manager.task_store.close()


def test_submit_is_persisted(tmp_path):
    settings = Settings(home=tmp_path, profile_dir=tmp_path / "profile", output_dir=tmp_path / "out")
    manager = TaskManager(settings)
    task = manager.submit("image", "cat", account="default")
    manager.task_store.close()

    reopened = TaskStore(tmp_path / "tasks.sqlite3")
    ids = [item.id for item in reopened.load_all()]
    assert task.id in ids
    reopened.close()
