from __future__ import annotations

import json

from fastapi.testclient import TestClient

from doubao_web2api.api import create_app
from doubao_web2api.config import Settings


def make_settings(tmp_path) -> Settings:
    return Settings(
        home=tmp_path,
        profile_dir=tmp_path / "profile",
        output_dir=tmp_path / "out",
        tabs_per_account=2,
        max_parallel=0,
    )


def test_api_smoke(tmp_path):
    app = create_app(make_settings(tmp_path))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        accounts = client.get("/api/accounts").json()["data"]
        assert accounts[0]["name"] == "default"
        settings = client.get("/api/settings").json()
        assert settings["tabs_per_account"] == 2
        assert settings["max_parallel"] == 2

        patched = client.patch(
            "/api/settings", json={"tabs_per_account": 1, "max_parallel": 1}
        ).json()
        assert patched["tabs_per_account"] == 1
        assert patched["max_parallel"] == 1
        assert client.get("/api/artifacts").json()["data"] == []
        models = client.get("/v1/models").json()["data"]
        assert any(item["id"] == "seedance-2.0-fast" for item in models)
        assert any(item["id"] == "seedream-5.5" for item in models)
        assert client.get("/").status_code == 200


def test_api_token(tmp_path):
    settings = make_settings(tmp_path)
    settings.token = "secret"
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/accounts").status_code == 401
        headers = {"Authorization": "Bearer secret"}
        assert client.get("/api/accounts", headers=headers).status_code == 200
        assert client.get("/api/accounts?token=secret").status_code == 200


def test_artifacts_list_get_delete(tmp_path):
    from doubao_web2api.artifacts import delete_artifact, get_artifact, list_artifacts

    output = tmp_path / "out"
    task = output / "20261211-120000-image-abcd"
    task.mkdir(parents=True)
    (task / "metadata.json").write_text(
        json.dumps(
            {
                "task_id": task.name,
                "kind": "image",
                "prompt": "cat",
                "account": "default",
                "created_at": "2026-12-11T12:00:00+0800",
                "conversation_url": "https://www.doubao.com/chat/123",
            }
        ),
        encoding="utf-8",
    )
    (task / "image-1.png").write_bytes(b"png")

    items = list_artifacts(output)
    assert len(items) == 1
    assert items[0]["files"][0]["name"] == "image-1.png"
    assert get_artifact(output, task.name)["conversation_url"].endswith("/123")
    assert delete_artifact(output, task.name)
    assert not task.exists()
    assert not delete_artifact(output, "../etc")


def test_limiter_runtime_limit():
    from doubao_web2api.limiters import Limiter

    limiter = Limiter(1)
    assert limiter.acquire(blocking=False)
    assert not limiter.acquire(blocking=False)
    limiter.set_limit(2)
    assert limiter.acquire(blocking=False)
    limiter.release()
    limiter.release()
    assert limiter.active == 0


def test_settings_persist(tmp_path):
    from doubao_web2api.config import apply_saved_settings, save_settings

    settings = Settings(home=tmp_path, tabs_per_account=3, max_parallel=5)
    save_settings(settings)
    loaded = Settings(home=tmp_path)
    apply_saved_settings(loaded)
    assert loaded.tabs_per_account == 3
    assert loaded.max_parallel == 5


def test_api_delete_account(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        manager = client.app.state.manager
        account = manager.store.ensure("work")
        assert account.profile_path.is_dir()

        response = client.delete("/api/accounts/work?delete_profile=true")
        assert response.status_code == 200
        assert response.json()["profile_removed"] is True
        names = [item["name"] for item in client.get("/api/accounts").json()["data"]]
        assert "work" not in names
        assert not account.profile_path.exists()
