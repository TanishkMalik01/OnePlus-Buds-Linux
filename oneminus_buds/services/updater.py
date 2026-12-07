"""Privacy-safe version check helper without telemetry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable
import asyncio

from .. import __version__


@dataclass(slots=True)
class UpdateStatus:
    current_version: str = __version__
    latest_version: str | None = None
    update_available: bool = False
    checking: bool = False
    downloading: bool = False
    release_url: str | None = None
    notes: str | None = None
    error: str | None = None
    last_checked_utc: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "currentVersion": self.current_version,
            "latestVersion": self.latest_version,
            "updateAvailable": self.update_available,
            "checking": self.checking,
            "downloading": self.downloading,
            "releaseUrl": self.release_url,
            "notes": self.notes,
            "error": self.error,
            "lastCheckedUtc": self.last_checked_utc,
        }


class UpdateService:
    """Provides local version status for the Linux studio."""

    def __init__(self) -> None:
        self._status = UpdateStatus()
        self._listeners: list[Callable[[dict[str, Any]], Awaitable[None] | None]] = []

    def add_listener(self, cb: Callable[[dict[str, Any]], Awaitable[None] | None]) -> None:
        self._listeners.append(cb)

    def get_status(self) -> dict[str, Any]:
        return self._status.to_dict()

    async def check_for_updates_async(self) -> dict[str, Any]:
        self._status.checking = False
        self._status.latest_version = __version__
        self._status.update_available = False
        self._status.error = None
        self._status.last_checked_utc = datetime.now(timezone.utc).isoformat()
        snap = self._status.to_dict()
        for cb in list(self._listeners):
            try:
                res = cb(snap)
                if asyncio.iscoroutine(res):
                    asyncio.create_task(res)
            except Exception:
                pass
        return snap
