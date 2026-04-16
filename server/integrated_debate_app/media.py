from __future__ import annotations

import re
import uuid
from pathlib import Path

from .config import RUNTIME_DIR, ensure_runtime_dirs


def sanitize_stem(text: str, fallback: str = "item") -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-")
    return stem[:48] or fallback


def unique_runtime_path(folder: str, stem: str, suffix: str) -> Path:
    ensure_runtime_dirs()
    target_dir = RUNTIME_DIR / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:10]
    return (target_dir / f"{sanitize_stem(stem)}_{token}{suffix}").resolve()


def media_url(path: str | Path) -> str:
    rel_path = Path(path).resolve().relative_to(RUNTIME_DIR.resolve())
    return "/media/" + rel_path.as_posix()
