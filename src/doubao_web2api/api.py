from __future__ import annotations

import asyncio
import base64
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .artifacts import delete_artifact, list_artifacts
from .config import Settings, save_settings
from .login_manager import LoginManager
from .models import IMAGE_MODELS, VIDEO_MODELS
from .tasks import TaskManager


class ImageRequest(BaseModel):
    prompt: str
    model: str = "doubao-image"
    n: int = Field(default=1, ge=1, le=1)
    size: str | None = None
    response_format: str = "url"
    remove_watermark: bool | None = None
    account: str | None = Field(default=None, description="指定账号，不传则自动选择")


class SettingsPatch(BaseModel):
    tabs_per_account: int | None = Field(default=None, ge=1, le=16)
    max_parallel: int | None = Field(default=None, ge=0, le=32)
    remove_watermark: bool | None = None


class VideoRequest(BaseModel):
    prompt: str
    model: str = "seedance-2.0-mini"
    duration: int = Field(default=10, ge=1, le=60)
    ratio: str = "16:9"
    first_frame: str | None = Field(default=None, description="首帧图片，base64 或 data URL")
    last_frame: str | None = Field(default=None, description="尾帧图片，base64 或 data URL")
    remove_watermark: bool | None = None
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
    login_manager = LoginManager(settings, manager.store, manager.pool)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        settings.prepare()
        manager.start()
        yield
        manager.stop()

    app = FastAPI(
        title="doubao-web2api",
        description="Local OpenAI-style API for Doubao web image and video generation",
        version="0.6.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.manager = manager
    app.state.login_manager = login_manager
    app.state.settings = settings

    def verify_token(request: Request) -> None:
        if not settings.token:
            return
        header = request.headers.get("Authorization", "")
        query_token = request.query_params.get("token")
        if header != f"Bearer {settings.token}" and query_token != settings.token:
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
        data = []
        for model_id in VIDEO_MODELS:
            data.append({"id": model_id, "object": "model", "owned_by": "doubao-web", "type": "video"})
        for model_id in IMAGE_MODELS:
            data.append({"id": model_id, "object": "model", "owned_by": "doubao-web", "type": "image"})
        return {"object": "list", "data": data}

    @app.post("/v1/images/generations", dependencies=[Depends(verify_token)])
    async def create_image(req: ImageRequest, request: Request) -> dict[str, Any]:
        try:
            task = manager.submit(
                "image",
                req.prompt,
                {
                    "size": req.size,
                    "model": req.model,
                    "remove_watermark": req.remove_watermark
                    if req.remove_watermark is not None
                    else settings.remove_watermark,
                },
                account=req.account,
            )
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
        chosen = task.clean_files or task.files
        data = [{"url": file_url(request, task.id, name)} for name in chosen]
        return {"created": int(task.created_at), "data": data}

    @app.post("/v1/videos/generations", dependencies=[Depends(verify_token)])
    def create_video(req: VideoRequest) -> dict[str, Any]:
        if req.last_frame and not req.first_frame:
            raise HTTPException(status_code=422, detail="last_frame 必须和 first_frame 一起提交")
        params: dict[str, Any] = {
            "duration": req.duration,
            "ratio": req.ratio,
            "model": req.model,
            "remove_watermark": req.remove_watermark
            if req.remove_watermark is not None
            else settings.remove_watermark,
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
            "clean_files": [file_url(request, task.id, name) for name in task.clean_files],
            "source_urls": task.source_urls,
        }
        return payload

    @app.get("/api/accounts", dependencies=[Depends(verify_token)])
    def api_accounts() -> dict[str, Any]:
        data = manager.store.statuses()
        for item in data:
            session = login_manager.get(item["name"])
            item["login"] = session.to_dict() if session else {"status": "idle"}
        return {"data": data}

    @app.post("/api/accounts/{name}/login", dependencies=[Depends(verify_token)])
    def api_login(name: str) -> dict[str, Any]:
        try:
            return login_manager.start(name).to_dict()
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.delete("/api/accounts/{name}", dependencies=[Depends(verify_token)])
    def api_delete_account(name: str, delete_profile: bool = True) -> dict[str, Any]:
        account = manager.store.get(name)
        if account is None:
            raise HTTPException(status_code=404, detail="账号不存在")
        active = [
            task
            for task in manager.list()
            if (task.actual_account or task.account) == name
            and task.status in {"queued", "running"}
        ]
        if active:
            raise HTTPException(status_code=409, detail="该账号还有运行中的任务，请等待完成后再删除")
        login_manager.cancel(name)
        manager.pool.stop_account(name)
        removed = manager.store.remove(name)
        profile_removed = False
        if delete_profile and removed is not None:
            path = Path(removed.profile_dir).resolve()
            home = settings.home.resolve()
            if path == home or home in path.parents:
                shutil.rmtree(path, ignore_errors=True)
                profile_removed = True
                parent = path.parent
                if parent.name == name and parent.parent.name == "accounts":
                    try:
                        parent.rmdir()
                    except OSError:
                        pass
        return {"ok": True, "profile_removed": profile_removed}

    @app.get("/api/accounts/{name}/login", dependencies=[Depends(verify_token)])
    def api_login_status(name: str) -> dict[str, Any]:
        session = login_manager.get(name)
        return session.to_dict() if session else {"status": "idle"}

    @app.get("/api/accounts/{name}/login/qr", dependencies=[Depends(verify_token)])
    def api_login_qr(name: str) -> FileResponse:
        session = login_manager.get(name)
        if session is None or not session.qr_path or not Path(session.qr_path).is_file():
            raise HTTPException(status_code=404, detail="二维码尚未生成")
        return FileResponse(
            session.qr_path, headers={"Cache-Control": "no-store"}
        )

    @app.get("/api/settings", dependencies=[Depends(verify_token)])
    def api_settings() -> dict[str, Any]:
        return {
            "tabs_per_account": manager.tabs_per_account,
            "max_parallel": manager.max_parallel,
            "configured_max_parallel": settings.max_parallel,
            "remove_watermark": settings.remove_watermark,
            "output_dir": str(settings.output_dir),
            "home": str(settings.home),
            "mode": settings.mode,
        }

    @app.patch("/api/settings", dependencies=[Depends(verify_token)])
    def api_update_settings(req: SettingsPatch) -> dict[str, Any]:
        tabs = req.tabs_per_account if req.tabs_per_account is not None else manager.tabs_per_account
        max_parallel = (
            req.max_parallel if req.max_parallel is not None else settings.max_parallel
        )
        manager.reconfigure(tabs, max_parallel)
        if req.remove_watermark is not None:
            settings.remove_watermark = req.remove_watermark
        save_settings(settings)
        return api_settings()

    @app.get("/api/artifacts", dependencies=[Depends(verify_token)])
    def api_artifacts() -> dict[str, Any]:
        return {"data": list_artifacts(settings.output_dir)}

    @app.delete("/api/artifacts/{task_id}", dependencies=[Depends(verify_token)])
    def api_delete_artifact(task_id: str) -> dict[str, Any]:
        if not delete_artifact(settings.output_dir, task_id):
            raise HTTPException(status_code=404, detail="产物不存在")
        return {"ok": True}

    @app.get("/api/tasks", dependencies=[Depends(verify_token)])
    def api_tasks() -> dict[str, Any]:
        return {"data": [task.to_dict() for task in manager.list()]}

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

    web_dir = Path(__file__).parent / "web"
    if web_dir.is_dir():
        app.mount("/ui", StaticFiles(directory=str(web_dir), html=True), name="ui")

        @app.get("/")
        def index() -> RedirectResponse:
            return RedirectResponse(url="/ui/")

    return app


def run_server(settings: Settings | None = None) -> None:
    import uvicorn

    settings = settings or Settings.from_env()
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
