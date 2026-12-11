from __future__ import annotations

import asyncio
import base64
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .config import Settings
from .tasks import TaskManager


class ImageRequest(BaseModel):
    prompt: str
    model: str = "doubao-image"
    n: int = Field(default=1, ge=1, le=1)
    size: str | None = None
    response_format: str = "url"
    account: str | None = Field(default=None, description="指定账号，不传则自动选择")


class VideoRequest(BaseModel):
    prompt: str
    model: str = "seedance-2.0-mini"
    duration: int = Field(default=10, ge=1, le=60)
    ratio: str = "16:9"
    first_frame: str | None = Field(default=None, description="首帧图片，base64 或 data URL")
    last_frame: str | None = Field(default=None, description="尾帧图片，base64 或 data URL")
    account: str | None = Field(default=None, description="指定账号，不传则自动选择")


IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
)


def _decode_image(value: str, directory: Path) -> Path:
    raw = value.strip()
    if raw.startswith("data:"):
        raw = raw.split(",", 1)[-1]
    try:
        data = base64.b64decode(raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"图片 base64 解码失败: {exc}") from exc
    suffix = next((suffix for signature, suffix in IMAGE_SIGNATURES if data.startswith(signature)), None)
    if suffix is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        suffix = ".webp"
    if suffix is None:
        raise HTTPException(status_code=400, detail="仅支持 png/jpg/webp 图片")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    manager = TaskManager(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        settings.prepare()
        manager.start()
        yield
        manager.stop()

    app = FastAPI(
        title="doubao-web2api",
        description="Local OpenAI-style API for Doubao web image and video generation",
        version="0.3.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.manager = manager
    app.state.settings = settings

    def verify_token(request: Request) -> None:
        if not settings.token:
            return
        header = request.headers.get("Authorization", "")
        if header != f"Bearer {settings.token}":
            raise HTTPException(status_code=401, detail="invalid token")

    def file_url(request: Request, task_id: str, filename: str) -> str:
        base = str(request.base_url).rstrip("/")
        return f"{base}/v1/files/{task_id}/{filename}"

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "profile": str(settings.profile_dir),
            "mode": settings.mode,
            "accounts": len(manager.store.list()),
            "tabs_per_account": manager.tabs_per_account,
            "max_parallel": manager.max_parallel,
        }

    @app.get("/v1/accounts", dependencies=[Depends(verify_token)])
    def list_accounts() -> dict[str, Any]:
        return {"object": "list", "data": manager.store.statuses()}

    @app.get("/v1/models", dependencies=[Depends(verify_token)])
    def models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {"id": "seedance-2.0-mini", "object": "model", "owned_by": "doubao-web"},
                {"id": "doubao-image", "object": "model", "owned_by": "doubao-web"},
            ],
        }

    @app.post("/v1/images/generations", dependencies=[Depends(verify_token)])
    async def create_image(req: ImageRequest, request: Request) -> dict[str, Any]:
        try:
            task = manager.submit("image", req.prompt, {"size": req.size}, account=req.account)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await asyncio.to_thread(task.done.wait, min(settings.timeout, 300))
        if task.status == "queued" or task.status == "running":
            raise HTTPException(status_code=504, detail=f"图片生成超时，任务 {task.id} 仍在运行")
        if task.status != "succeeded":
            raise HTTPException(
                status_code=502,
                detail={"task_id": task.id, "error": task.error, "error_type": task.error_type},
            )
        data = [
            {"url": file_url(request, task.id, name)} for name in task.files
        ]
        return {"created": int(task.created_at), "data": data}

    @app.post("/v1/videos/generations", dependencies=[Depends(verify_token)])
    def create_video(req: VideoRequest) -> dict[str, Any]:
        if req.last_frame and not req.first_frame:
            raise HTTPException(status_code=422, detail="last_frame 必须和 first_frame 一起提交")
        params: dict[str, Any] = {
            "duration": req.duration,
            "ratio": req.ratio,
            "model": req.model,
        }
        upload_dir = settings.output_dir / "_inputs"
        if req.first_frame:
            params["first_frame"] = str(_decode_image(req.first_frame, upload_dir))
        if req.last_frame:
            params["last_frame"] = str(_decode_image(req.last_frame, upload_dir))
        try:
            task = manager.submit("video", req.prompt, params, account=req.account)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return task.to_dict()

    @app.get("/v1/videos/generations", dependencies=[Depends(verify_token)])
    def list_videos() -> dict[str, Any]:
        return {"object": "list", "data": [task.to_dict() for task in manager.list()]}

    @app.get("/v1/videos/generations/{task_id}", dependencies=[Depends(verify_token)])
    def get_video(task_id: str, request: Request) -> dict[str, Any]:
        task = manager.get(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        payload = task.to_dict()
        payload["result"] = {
            "files": [file_url(request, task.id, name) for name in task.files],
            "source_urls": task.source_urls,
        }
        return payload

    @app.get("/v1/files/{task_id}/{filename}", dependencies=[Depends(verify_token)])
    def get_file(task_id: str, filename: str) -> FileResponse:
        if Path(filename).name != filename:
            raise HTTPException(status_code=400, detail="invalid filename")
        root = settings.output_dir.resolve()
        directory = (root / task_id).resolve()
        path = (directory / filename).resolve()
        if root not in directory.parents or directory not in path.parents or not path.is_file():
            raise HTTPException(status_code=404, detail="file not found")
        return FileResponse(path)

    return app


def run_server(settings: Settings | None = None) -> None:
    import uvicorn

    settings = settings or Settings.from_env()
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
