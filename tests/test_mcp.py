from __future__ import annotations

import asyncio
import json
from pathlib import Path

from doubao_web2api.config import Settings


def test_mcp_tools(tmp_path):
    __import__("pytest").importorskip("mcp")
    from doubao_web2api.mcp_server import build_server

    settings = Settings(
        home=tmp_path,
        profile_dir=tmp_path / "profile",
        output_dir=tmp_path / "out",
    )
    server = build_server(settings, start=False)
    tools = asyncio.run(server.list_tools())
    names = {tool.name for tool in tools}
    assert {
        "generate_image",
        "generate_video",
        "get_task",
        "wait_for_task",
        "list_accounts",
        "list_tasks",
        "list_artifacts",
        "remove_watermark_file",
    } <= names
    server._doubao_manager.task_store.close()
