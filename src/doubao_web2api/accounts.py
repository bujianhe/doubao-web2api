from __future__ import annotations

import datetime as dt
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

ACCOUNT_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

STATUS_ACTIVE = "active"
STATUS_NEEDS_LOGIN = "needs_login"
STATUS_DISABLED = "disabled"


def next_midnight(now: dt.datetime | None = None) -> float:
    now = now or dt.datetime.now()
    tomorrow = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return tomorrow.timestamp()


@dataclass
class Account:
    name: str
    profile_dir: str
    display_name: str | None = None
    status: str = STATUS_ACTIVE
    cooldown_until: float = 0.0
    last_used_at: float = 0.0

    @property
    def profile_path(self) -> Path:
        return Path(self.profile_dir)

    def available(self, now: float | None = None) -> bool:
        now = now if now is not None else time.time()
        return self.status == STATUS_ACTIVE and self.cooldown_until <= now

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "profile_dir": self.profile_dir,
            "display_name": self.display_name,
            "status": self.status,
            "cooldown_until": self.cooldown_until,
            "last_used_at": self.last_used_at,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "Account":
        return cls(
            name=name,
            profile_dir=str(data.get("profile_dir", "")),
            display_name=data.get("display_name"),
            status=data.get("status", STATUS_ACTIVE),
            cooldown_until=float(data.get("cooldown_until", 0) or 0),
            last_used_at=float(data.get("last_used_at", 0) or 0),
        )


class AccountStore:
    """Registry of Chrome profiles, one per Doubao account."""

    def __init__(self, home: Path):
        self.home = Path(home)
        self.path = self.home / "accounts.json"
        self._accounts: dict[str, Account] = {}
        self.load()

    def load(self) -> None:
        if self.path.is_file():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._accounts = {
                name: Account.from_dict(name, item) for name, item in data.items()
            }
            return
        legacy = self.home / "profile"
        if legacy.is_dir():
            self._accounts["default"] = Account(name="default", profile_dir=str(legacy))
            self.save()

    def save(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        payload = {name: account.to_dict() for name, account in self._accounts.items()}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def list(self) -> list[Account]:
        return sorted(self._accounts.values(), key=lambda item: item.name)

    def get(self, name: str) -> Account | None:
        return self._accounts.get(name)

    def ensure(self, name: str) -> Account:
        if not ACCOUNT_NAME_RE.match(name):
            raise ValueError("账号名只能包含字母、数字、下划线和中划线，最长 32 位")
        existing = self.get(name)
        if existing is not None:
            existing.profile_path.mkdir(parents=True, exist_ok=True)
            return existing
        if name == "default" and (self.home / "profile").is_dir():
            profile = self.home / "profile"
        else:
            profile = self.home / "accounts" / name / "profile"
        profile.mkdir(parents=True, exist_ok=True)
        account = Account(
            name=name, profile_dir=str(profile), status=STATUS_NEEDS_LOGIN
        )
        self._accounts[name] = account
        self.save()
        return account

    def choose(self, exclude: set[str] | None = None) -> Account | None:
        exclude = exclude or set()
        candidates = [
            account
            for account in self._accounts.values()
            if account.name not in exclude and account.available()
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda item: item.last_used_at or 0)

    def remove(self, name: str) -> Account | None:
        account = self._accounts.pop(name, None)
        if account is not None:
            self.save()
        return account

    def mark_used(self, name: str) -> None:
        account = self.get(name)
        if account is not None:
            account.last_used_at = time.time()
            self.save()

    def mark_cooldown(self, name: str, until: float) -> None:
        account = self.get(name)
        if account is not None:
            account.cooldown_until = until
            self.save()

    def mark_needs_login(self, name: str) -> None:
        account = self.get(name)
        if account is not None:
            account.status = STATUS_NEEDS_LOGIN
            self.save()

    def mark_active(self, name: str, display_name: str | None = None) -> None:
        account = self.get(name)
        if account is not None:
            account.status = STATUS_ACTIVE
            account.cooldown_until = 0.0
            if display_name:
                account.display_name = display_name
            self.save()

    def statuses(self) -> list[dict]:
        now = time.time()
        result = []
        for account in self.list():
            item = account.to_dict()
            item["available"] = account.available(now)
            result.append(item)
        return result
