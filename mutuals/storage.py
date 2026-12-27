"""Reads and writes the local files: .env, exceptions and blocked accounts."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path


class StorageError(Exception):
    """A local file can't be used. The message is safe to show the user."""


def load_env(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines from a .env file. Real environment variables win."""
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            values[name.strip()] = value.strip().strip("\"'")
    values.update(os.environ)
    return values


def load_exceptions(path: Path) -> set[str]:
    """Read one username per line, ignoring blank lines, # comments and case."""
    if not path.exists():
        return set()
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        name = line.split("#", 1)[0].strip().lstrip("@").lower()
        if name:
            names.add(name)
    return names


class BlockedAccounts:
    """Accounts that can't be followed, remembered between runs."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._entries: dict[str, dict[str, str]] = {}
        if path.exists():
            try:
                self._entries = dict(json.loads(path.read_text(encoding="utf-8"))["blocked"])
            except (ValueError, KeyError, TypeError) as error:
                raise StorageError(f"{path} is damaged. Fix or delete it, then try again.") from error

    @property
    def keys(self) -> set[str]:
        return set(self._entries)

    def reason(self, key: str) -> str:
        return self._entries[key]["reason"]

    def add(self, key: str, reason: str) -> None:
        self._entries[key] = {"reason": reason, "since": date.today().isoformat()}

    def discard(self, key: str) -> None:
        self._entries.pop(key, None)

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a second file first, so a crash can't leave half a file behind.
        temporary = self._path.with_suffix(".tmp")
        content = json.dumps({"blocked": self._entries}, indent=2, sort_keys=True)
        temporary.write_text(content + "\n", encoding="utf-8")
        temporary.replace(self._path)
