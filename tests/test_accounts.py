from __future__ import annotations

import time

from doubao_web2api.accounts import Account, AccountStore, next_midnight
from doubao_web2api.config import Settings
from doubao_web2api.tasks import TaskManager


def test_ensure_creates_isolated_profiles(tmp_path):
    store = AccountStore(tmp_path)
    work = store.ensure("work")
    personal = store.ensure("personal")
    assert work.profile_path != personal.profile_path
    assert work.profile_path.is_dir()
    assert personal.profile_path.is_dir()
    assert (tmp_path / "accounts.json").is_file()


def test_migrates_legacy_single_profile(tmp_path):
    (tmp_path / "profile").mkdir()
    store = AccountStore(tmp_path)
    assert store.get("default") is not None
    assert store.get("default").profile_path == tmp_path / "profile"


def test_choose_least_recently_used_available(tmp_path):
    store = AccountStore(tmp_path)
    a = store.ensure("a")
    b = store.ensure("b")
    store.mark_active("a")
    store.mark_active("b")
    a.last_used_at = time.time() - 100
    b.last_used_at = time.time()
    store.save()
    assert store.choose().name == "a"


def test_cooldown_and_needs_login_are_excluded(tmp_path):
    store = AccountStore(tmp_path)
    store.ensure("a")
    store.ensure("b")
    store.mark_active("a")
    store.mark_active("b")
    store.mark_cooldown("a", time.time() + 3600)
    store.mark_needs_login("b")
    assert store.choose() is None
    assert store.choose(exclude={"a", "b"}) is None


def test_available_respects_cooldown():
    account = Account(name="a", profile_dir="/tmp/a", cooldown_until=time.time() + 10)
    assert not account.available()
    account.cooldown_until = time.time() - 1
    assert account.available()
    account.status = "needs_login"
    assert not account.available()


def test_next_midnight_is_in_the_future():
    assert next_midnight() > time.time()


def test_task_manager_rejects_unknown_account(tmp_path):
    import pytest

    settings = Settings(home=tmp_path, profile_dir=tmp_path / "profile", output_dir=tmp_path / "out")
    manager = TaskManager(settings)
    with pytest.raises(ValueError):
        manager.submit("image", "x", account="missing")
    task = manager.submit("image", "x", account="default")
    assert task.account == "default"


def test_settings_parallel_env(monkeypatch):
    monkeypatch.setenv("DOUBAO_TABS_PER_ACCOUNT", "3")
    monkeypatch.setenv("DOUBAO_MAX_PARALLEL", "5")
    settings = Settings.from_env()
    assert settings.tabs_per_account == 3
    assert settings.max_parallel == 5


def test_task_manager_auto_parallelism(tmp_path):
    settings = Settings(
        home=tmp_path,
        profile_dir=tmp_path / "profile",
        output_dir=tmp_path / "out",
        tabs_per_account=2,
        max_parallel=0,
    )
    manager = TaskManager(settings)
    assert manager.max_parallel == 2  # one account * two tabs

    store = manager.store
    store.ensure("second")
    settings2 = Settings(
        home=tmp_path,
        profile_dir=tmp_path / "profile",
        output_dir=tmp_path / "out",
        tabs_per_account=3,
        max_parallel=0,
    )
    assert TaskManager(settings2).max_parallel == 6  # two accounts * three tabs


def test_account_store_remove(tmp_path):
    store = AccountStore(tmp_path)
    store.ensure("work")
    assert store.remove("work") is not None
    assert store.get("work") is None
    assert store.remove("work") is None
