from __future__ import annotations

import asyncio
import atexit
import time
from pathlib import Path

from .artifacts import list_artifacts
from .config import Settings
from .errors import DoubaoWebError
from .task_model import Task
from .tasks import TaskManager
from .watermark import remove_image_watermark, remove_video_watermark

try:  # MCP 2.x
    from mcp.server.mcpserver import MCPServer as _Server

    _MCP_V2 = True
except ImportError:  # MCP 1.x
    from mcp.server.fastmcp import FastMCP as _Server

    _MCP_V2 = False

VERSION = "0.7.0"


def _task_payload(task: Task) -> dict:
    payload = task.to_dict()
    payload["directory"] = str(task.directory) if task.directory else None
    payload["file_paths"] = (
        [str(task.directory / name) for name in task.files] if task.directory else []
    )
    payload["clean_paths"] = (
        [str(task.directory / name) for name in task.clean_files]
        if task.directory
        else []
    )
    return payload


def build_server(settings: Settings | None = None, *, start: bool = True):
    settings = settings or Settings.from_env()
    manager = TaskManager(settings)
    if start:
        manager.start()
    atexit.register(manager.stop)

    kwargs = {
        "instructions": (
            "Generate images and videos through a logged-in Doubao web account. "
            "Images are synchronous; videos are async tasks. "
            "Use list_accounts to see the account pool."
        )
    }
    if _MCP_V2:
        kwargs["version"] = VERSION
    server = _Server("doubao-web2api", **kwargs)

    @server.tool()
    def list_accounts() -> list[dict]:
        """List Doubao accounts, status, cooldown and availability."""
        return manager.store.statuses()

    @server.tool()
    async def generate_image(
        prompt: str,
        model: str = "doubao-image",
        account: str | None = None,
        remove_watermark: bool | None = None,
    ) -> dict:
        """Generate one or more images and wait for the result."""
        params: dict = {"model": model}
        if remove_watermark is not None:
            params["remove_watermark"] = remove_watermark
        try:
            task = manager.submit("image", prompt, params, account=account)
        except ValueError as exc:
            return {"error": str(exc)}
        await asyncio.to_thread(manager.wait, task.id, min(settings.timeout, 300))
        return _task_payload(task)

    @server.tool()
    def generate_video(
        prompt: str,
        model: str = "seedance-2.0-mini",
        duration: int = 10,
        ratio: str = "16:9",
        account: str | None = None,
        first_frame: str | None = None,
        last_frame: str | None = None,
        remove_watermark: bool | None = None,
    ) -> dict:
        """Create an async video task. Poll with get_task or wait_for_task."""
        params: dict = {
            "model": model,
            "duration": duration,
            "ratio": ratio,
            "first_frame": first_frame,
            "last_frame": last_frame,
        }
        if remove_watermark is not None:
            params["remove_watermark"] = remove_watermark
        try:
            task = manager.submit("video", prompt, params, account=account)
        except ValueError as exc:
            return {"error": str(exc)}
        return _task_payload(task)

    @server.tool()
    def get_task(task_id: str) -> dict:
        """Get a task's current status, progress and files."""
        task = manager.get(task_id)
        if task is None:
            return {"error": f"task not found: {task_id}"}
        return _task_payload(task)

    @server.tool()
    async def wait_for_task(task_id: str, timeout: float = 600) -> dict:
        """Block until a task finishes, or return its current state on timeout."""
        task = manager.get(task_id)
        if task is None:
            return {"error": f"task not found: {task_id}"}
        await asyncio.to_thread(manager.wait, task_id, timeout)
        return _task_payload(task)

    @server.tool()
    def list_tasks(limit: int = 20) -> list[dict]:
        """List recent tasks."""
        return [_task_payload(task) for task in manager.list()[: max(1, limit)]]

    @server.tool()
    def list_artifacts(limit: int = 50) -> list[dict]:
        """List downloaded artifacts with metadata and clean-file hints."""
        return list_artifacts(settings.output_dir)[: max(1, limit)]

    @server.tool()
    async def remove_watermark_file(path: str, kind: str = "image") -> dict:
        """Remove the Doubao watermark from a local image or video file."""
        source = Path(path).expanduser()
        if not source.is_file():
            return {"error": f"file not found: {source}"}
        target = source.with_name(f"{source.stem}-clean{source.suffix}")
        try:
            if kind == "video":
                await asyncio.to_thread(remove_video_watermark, source, target)
            else:
                await asyncio.to_thread(remove_image_watermark, source, target)
        except DoubaoWebError as exc:
            return {"error": str(exc)}
        return {"output": str(target), "size": target.stat().st_size}

    server._doubao_manager = manager  # exposed for tests / embedding
    return server


def run_mcp(settings: Settings | None = None) -> None:
    server = build_server(settings)
    if _MCP_V2:
        server.run("stdio")
    else:  # pragma: no cover - MCP 1.x
        server.run()
