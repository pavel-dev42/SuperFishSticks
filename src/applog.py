"""Файловый журнал приложения (JSON Lines).

Пишет технические события в ``logs/app.log`` без зависимостей от Django,
поэтому его можно использовать и из CLI-скриптов (``python -m src.*``),
и из веб-приложения. Формат — одна JSON-запись на строку.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = Path(os.getenv("MAGNIT_LOG_DIR", BASE_DIR / "logs"))
LOG_FILE = LOG_DIR / "app.log"
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def log(level: str, event: str, message: str = "", **extra) -> dict:
    """Дописывает запись в журнал и возвращает её словарём."""
    entry = {
        "ts": _now(),
        "level": str(level).upper(),
        "event": event,
        "message": message,
    }
    entry.update(extra)
    line = json.dumps(entry, ensure_ascii=False, default=str)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with LOG_FILE.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
    return entry


def debug(event: str, message: str = "", **extra) -> dict:
    return log("DEBUG", event, message, **extra)


def info(event: str, message: str = "", **extra) -> dict:
    return log("INFO", event, message, **extra)


def warning(event: str, message: str = "", **extra) -> dict:
    return log("WARNING", event, message, **extra)


def error(event: str, message: str = "", **extra) -> dict:
    return log("ERROR", event, message, **extra)


def read_logs(limit: int | None = 200, level: str | None = None, q: str | None = None) -> list[dict]:
    """Последние записи журнала (сначала новые)."""
    if not LOG_FILE.exists():
        return []
    with _LOCK:
        raw = LOG_FILE.read_text(encoding="utf-8", errors="replace")
    entries: list[dict] = []
    needle = (q or "").casefold()
    wanted_level = (level or "").upper()
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict):
                raise ValueError
        except (ValueError, TypeError):
            entry = {"ts": "", "level": "INFO", "event": "raw", "message": line}
        if wanted_level and str(entry.get("level", "")).upper() != wanted_level:
            continue
        if needle and needle not in json.dumps(entry, ensure_ascii=False).casefold():
            continue
        entries.append(entry)
    entries.reverse()
    if limit is not None and limit > 0:
        entries = entries[:limit]
    return entries


def file_info() -> dict:
    """Сведения о файле журнала для технической страницы."""
    if not LOG_FILE.exists():
        return {"path": str(LOG_FILE), "exists": False, "size": 0, "lines": 0, "updated_at": None}
    stat = LOG_FILE.stat()
    try:
        lines = sum(1 for _ in LOG_FILE.open("r", encoding="utf-8", errors="replace"))
    except OSError:
        lines = 0
    return {
        "path": str(LOG_FILE),
        "exists": True,
        "size": int(stat.st_size),
        "lines": int(lines),
        "updated_at": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
    }
