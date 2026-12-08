"""Atomic and corruption-tolerant world snapshots."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .simulation import World


def save_world(world: World, path: str | os.PathLike[str]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(world.to_dict(), handle, ensure_ascii=False, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, destination)


def load_world(path: str | os.PathLike[str], seed: int = 7, strict: bool = False) -> World:
    source = Path(path)
    if not source.exists():
        return World(seed=seed)
    try:
        with source.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("version") not in (1,2,3):
            raise ValueError("unsupported world snapshot version")
        return World.from_dict(data)
    except (OSError, ValueError, TypeError, KeyError):
        if strict:
            raise
        corrupt = source.with_suffix(".corrupt")
        try:
            os.replace(source, corrupt)
        except OSError:
            pass
        return World(seed=seed)
