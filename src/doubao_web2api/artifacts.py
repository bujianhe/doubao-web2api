from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

TASK_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _safe_dir(output_dir: Path, task_id: str) -> Path | None:
    if not TASK_ID_RE.match(task_id):
        return None
    root = output_dir.resolve()
    directory = (root / task_id).resolve()
    if root not in directory.parents:
        return None
    return directory


def _artifact(directory: Path, metadata: dict) -> dict:
    files = []
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.name != "metadata.json":
            files.append({"name": path.name, "size": path.stat().st_size})
    return {
        "task_id": metadata.get("task_id") or directory.name,
        "directory": directory.name,
        "kind": metadata.get("kind"),
        "prompt": metadata.get("prompt"),
        "account": metadata.get("account"),
        "created_at": metadata.get("created_at"),
        "files": files,
        "clean_file": metadata.get("clean_file")
        or ((metadata.get("clean_files") or [None])[0]),
        "watermark_removed": bool(metadata.get("watermark_removed")),
        "conversation_url": metadata.get("conversation_url"),
        "conversation_id": metadata.get("conversation_id"),
        "source_urls": metadata.get("source_urls") or [],
        "metadata": metadata,
    }


def list_artifacts(output_dir: Path) -> list[dict]:
    if not output_dir.is_dir():
        return []
    items = []
    for metadata_path in output_dir.glob("*/metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items.append(_artifact(metadata_path.parent, metadata))
    items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return items


def get_artifact(output_dir: Path, task_id: str) -> dict | None:
    directory = _safe_dir(output_dir, task_id)
    if directory is None or not directory.is_dir():
        return None
    metadata_path = directory / "metadata.json"
    if not metadata_path.is_file():
        return None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return _artifact(directory, metadata)


def delete_artifact(output_dir: Path, task_id: str) -> bool:
    directory = _safe_dir(output_dir, task_id)
    if directory is None or not directory.is_dir():
        return False
    shutil.rmtree(directory)
    return True
