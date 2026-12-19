"""Технические API MVP: рабочее место продавца, загрузка CSV, журнал.

- ``/api/mvp/seller/`` — ценники к замене для продавца (без вероятностей и
  финансовых оценок);
- ``/api/mvp/upload/`` (POST) — принимает CSV, сохраняет во временную папку,
  запускает ``src.ingest`` -> ``src.pipeline`` -> ``src.forecast`` ->
  ``manage.py load_tables`` в фоне; ``/api/mvp/upload/status/<job_id>/`` —
  состояние задачи;
- ``/api/mvp/logs/`` и ``/api/mvp/logs/export/`` — записи файлового журнала
  ``logs/app.log`` (JSON Lines).
"""
from __future__ import annotations

import copy
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from src import applog
from src.ingest import REQUIRED

from .mvp import _int_param, api_view, error, load_csv, records

MAX_LOG_LIMIT = 1000
MAX_UPLOAD_BYTES = 200 * 1024 * 1024

# поле формы / имя файла -> (таблица output/, имя файла для src.ingest)
_FILE_TARGETS = {
    "stock": ("stock_batches", "stock.csv"),
    "stock_batches": ("stock_batches", "stock.csv"),
    "batches": ("batches", "batches.csv"),
    "md": ("markdowns", "md.csv"),
    "markdowns": ("markdowns", "md.csv"),
    "promo": ("promo", "promo.csv"),
    "sales": ("sales", "sales.csv"),
}
_BY_FILENAME = {
    "stock.csv": ("stock_batches", "stock.csv"),
    "stock_batches.csv": ("stock_batches", "stock.csv"),
    "batches.csv": ("batches", "batches.csv"),
    "md.csv": ("markdowns", "md.csv"),
    "markdowns.csv": ("markdowns", "md.csv"),
    "promo.csv": ("promo", "promo.csv"),
    "sales.csv": ("sales", "sales.csv"),
}

_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()
_JOB_RUN_LOCK = threading.Lock()  # пересчёт общих output/ и artifacts/ выполняем по одному


# --------------------------------------------------------------------------
# Продавец
# --------------------------------------------------------------------------

@api_view
def seller(request):
    """Ценники к замене на выбранный магазин и день (по умолчанию — первый день)."""
    frame = load_csv("recommendations_future.csv")
    stores = sorted(int(x) for x in frame["store_id"].unique())
    days = [
        {"day_num": int(day), "date": str(group["date"].iloc[0])}
        for day, group in frame.groupby("day_num", sort=True)
    ]
    day_nums = {item["day_num"] for item in days}

    store_id = _int_param(request, "store_id")
    day_num = _int_param(request, "day_num")
    if store_id is not None and store_id not in stores:
        raise ValueError("неизвестный магазин")
    if day_num is not None and day_num not in day_nums:
        raise ValueError("неизвестный день")
    selected_store = store_id if store_id is not None else stores[0]
    selected_day = day_num if day_num is not None else days[0]["day_num"]

    filtered = frame[(frame["store_id"] == selected_store) & (frame["day_num"] == selected_day)]
    filtered = filtered.sort_values(["rank_in_store_day"], kind="stable")
    selected_date = str(filtered["date"].iloc[0]) if len(filtered) else ""

    rows = []
    for raw in records(filtered):
        is_markdown = raw.get("is_markdown_rec") == 1
        is_shelf = raw.get("is_shelf_rec") == 1
        discount = raw.get("discount_pct")
        discount = int(round(float(discount))) if is_markdown and discount is not None else 0
        retail = raw.get("retail_price")
        new_price = None
        if is_markdown and retail is not None:
            # Цена на ценнике: обычное округление до копеек (0,5 — вверх)
            raw_new = Decimal(str(retail)) * Decimal(100 - discount) / Decimal(100)
            new_price = float(raw_new.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        rows.append({
            "rank_in_store_day": raw.get("rank_in_store_day"),
            "product_id": raw.get("product_id"),
            "category": raw.get("category"),
            "batch_id": raw.get("batch_id"),
            "action": raw.get("action"),
            "is_markdown_rec": 1 if is_markdown else 0,
            "is_shelf_rec": 1 if is_shelf else 0,
            "discount_pct": discount,
            "retail_price": retail,
            "new_price": new_price,
            "qty_on_hand": raw.get("qty_on_hand"),
            "days_to_expiry": raw.get("days_to_expiry"),
        })

    markdown = [row for row in rows if row["is_markdown_rec"]]
    shelf = [row for row in rows if row["is_shelf_rec"]]
    return JsonResponse({
        "store_id": selected_store,
        "day_num": selected_day,
        "date": selected_date,
        "stores": stores,
        "days": days,
        "rows": rows,
        "summary": {
            "total": len(rows),
            "markdown": len(markdown),
            "shelf": len(shelf),
        },
    })


# --------------------------------------------------------------------------
# Загрузка новых CSV
# --------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _update(job_id: str, **fields) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            job.update(fields)


def _snapshot(job_id: str) -> dict | None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        return copy.deepcopy(job) if job is not None else None


def _read_header(blob: bytes) -> list[str]:
    text = blob[:65536].decode("utf-8-sig", errors="replace")
    first_line = text.splitlines()[0] if text.splitlines() else ""
    try:
        return [cell.strip() for cell in next(csv.reader(io.StringIO(first_line)), [])]
    except (csv.Error, StopIteration):
        return [cell.strip() for cell in first_line.split(",")]


def _run_command(command: list[str]) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(
        command,
        cwd=str(settings.BASE_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
    )
    return completed.returncode, completed.stdout or "", completed.stderr or ""


def _tail(text: str, lines: int = 12, chars: int = 4000) -> str:
    rows = text.strip().splitlines()
    return "\n".join(rows[-lines:])[-chars:]


def _run_job(job_id: str, folder: Path) -> None:
    """Выполняет задачу под общим замком, чтобы две загрузки не шли одновременно."""
    with _JOB_RUN_LOCK:
        _run_job_steps(job_id, folder)


def _run_job_steps(job_id: str, folder: Path) -> None:
    """Выполняет шаги загрузки; вызывается в фоновом потоке."""
    job = _snapshot(job_id) or {}
    steps = [
        ("ingest", "Добавление строк в output/", [sys.executable, "-m", "src.ingest", str(folder)]),
        ("pipeline", "Пересчёт рекомендаций и метрик MVP", [sys.executable, "-m", "src.pipeline"]),
        ("forecast", "Прогноз вероятностей на дни 91–105", [sys.executable, "-m", "src.forecast"]),
        ("tables", "Обновление сводной таблицы data_4", [sys.executable, "manage.py", "load_tables"]),
    ]
    _update(job_id, state="running", step="ingest")
    applog.info("upload.job.start", "Фоновая задача загрузки запущена",
                job_id=job_id, files=job.get("files", []))
    try:
        for key, title, command in steps:
            _update(job_id, step=key)
            applog.info("upload.step.start", title, job_id=job_id, step=key, command=command)
            code, stdout, stderr = _run_command(command)
            tail = _tail((stdout or "") + ("\n" + stderr if stderr else ""))
            current = _snapshot(job_id) or {}
            step_list = list(current.get("steps", []))
            step_list.append({
                "step": key,
                "title": title,
                "exit_code": int(code),
                "output": tail,
            })
            if code != 0:
                message = f"Шаг «{title}» завершился с кодом {code}"
                _update(job_id, state="failed", step=key, error=message,
                        steps=step_list, finished_at=_now_iso(), log_tail=tail)
                applog.error("upload.step.failed", message, job_id=job_id, step=key,
                             exit_code=int(code), output=tail)
                return
            _update(job_id, steps=step_list)
            applog.info("upload.step.done", f"Шаг «{title}» выполнен",
                        job_id=job_id, step=key, exit_code=0, output=tail)
    except subprocess.TimeoutExpired as exc:
        message = f"Шаг «{exc.cmd}» превысил лимит времени"
        _update(job_id, state="failed", error=message, finished_at=_now_iso())
        applog.error("upload.job.failed", message, job_id=job_id)
        return
    except Exception as exc:  # noqa: BLE001 - любая ошибка задачи попадает в журнал
        import traceback

        message = f"{type(exc).__name__}: {exc}"
        _update(job_id, state="failed", error=message, finished_at=_now_iso())
        applog.error("upload.job.failed", message, job_id=job_id, traceback=traceback.format_exc())
        return

    _update(job_id, state="done", step="done", finished_at=_now_iso(), error=None)
    applog.info("upload.job.done", "Данные добавлены, артефакты и прогноз обновлены",
                job_id=job_id, files=job.get("files", []))
    shutil.rmtree(folder, ignore_errors=True)


def upload(request):
    """POST: принять CSV, сохранить во временную папку и запустить пересчёт."""
    if request.method != "POST":
        return error("Метод не поддерживается, нужен POST", status=405)

    collected: list[tuple[str, str, object]] = []
    for field in ("stock", "stock_batches", "batches", "md", "markdowns", "promo", "sales"):
        for uploaded in request.FILES.getlist(field):
            table, saved_name = _FILE_TARGETS[field]
            collected.append((table, saved_name, uploaded))
    for uploaded in request.FILES.getlist("files"):
        filename = Path(str(uploaded.name)).name.casefold()
        target = _BY_FILENAME.get(filename)
        if target is None:
            applog.warning("upload.rejected", "Неизвестное имя файла", filename=uploaded.name)
            return error(
                f"Неизвестный файл «{uploaded.name}». Допустимы: stock.csv (stock_batches.csv), "
                "batches.csv, md.csv, promo.csv, sales.csv.", status=400)
        collected.append((target[0], target[1], uploaded))

    if not collected:
        applog.warning("upload.rejected", "Файлы не переданы")
        return error("Выберите хотя бы один CSV-файл: stock.csv, batches.csv, md.csv, promo.csv или sales.csv.",
                     status=400)

    seen: set[str] = set()
    payload: list[tuple[str, str, bytes, object]] = []
    for table, saved_name, uploaded in collected:
        if table in seen:
            applog.warning("upload.rejected", "Файл для таблицы передан дважды", table=table)
            return error(f"Файл для таблицы {table} передан несколько раз.", status=400)
        size = int(getattr(uploaded, "size", 0) or 0)
        if size > MAX_UPLOAD_BYTES:
            applog.warning("upload.rejected", "Слишком большой файл", table=table, size=size)
            return error(f"Файл «{uploaded.name}» больше 200 МБ.", status=400)
        blob = uploaded.read()
        header = _read_header(blob)
        missing = [column for column in REQUIRED[table] if column not in header]
        if missing:
            applog.warning("upload.rejected", "В файле нет обязательных колонок",
                           table=table, filename=uploaded.name, missing=missing)
            return error(
                f"{uploaded.name}: не хватает колонок {', '.join(missing)}. "
                f"Для таблицы {table} нужны: {', '.join(REQUIRED[table])}.", status=400)
        seen.add(table)
        payload.append((table, saved_name, blob, uploaded.name))

    job_id = uuid.uuid4().hex[:12]
    upload_root = settings.BASE_DIR / "logs" / "uploads"
    upload_root.mkdir(parents=True, exist_ok=True)
    try:
        folder = Path(tempfile.mkdtemp(prefix=f"upload-{job_id}-", dir=str(upload_root)))
    except OSError as exc:
        applog.error("upload.rejected", f"Не удалось создать временную папку: {exc}", job_id=job_id)
        return error("Не удалось создать временную папку для загрузки.", status=500)

    files_meta: list[dict] = []
    try:
        for table, saved_name, blob, original_name in payload:
            (folder / saved_name).write_bytes(blob)
            files_meta.append({
                "name": original_name,
                "saved_as": saved_name,
                "table": table,
                "size": len(blob),
                "rows": max(0, len(blob.splitlines()) - 1),
            })
    except OSError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        applog.error("upload.rejected", f"Не удалось сохранить файл: {exc}", job_id=job_id)
        return error("Не удалось сохранить загруженный файл на диск.", status=500)

    job = {
        "id": job_id,
        "state": "queued",
        "step": "queued",
        "files": files_meta,
        "steps": [],
        "error": None,
        "started_at": _now_iso(),
        "finished_at": None,
        "folder": str(folder),
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        # храним только последние 50 задач
        if len(_JOBS) > 50:
            for old in sorted(_JOBS, key=lambda key: _JOBS[key].get("started_at") or "")[:-50]:
                if _JOBS[old].get("state") in ("done", "failed"):
                    _JOBS.pop(old, None)
    applog.info("upload.received", "CSV приняты и сохранены во временную папку",
                job_id=job_id, folder=str(folder), files=files_meta)
    threading.Thread(target=_run_job, args=(job_id, folder), daemon=True,
                     name=f"upload-{job_id}").start()
    return JsonResponse(_snapshot(job_id), status=202)


@require_GET
def upload_status(request, job_id: str):
    job = _snapshot(job_id)
    if job is None:
        return error("Задача загрузки не найдена (возможно, сервер был перезапущен).", status=404)
    return JsonResponse(job)


# --------------------------------------------------------------------------
# Журнал
# --------------------------------------------------------------------------

def _log_query(request) -> tuple[int, str, str]:
    limit = _int_param(request, "limit", 200)
    if not 1 <= limit <= MAX_LOG_LIMIT:
        raise ValueError(f"limit должен быть от 1 до {MAX_LOG_LIMIT}")
    level = request.GET.get("level", "").strip().upper()
    if level and level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        raise ValueError("level должен быть DEBUG, INFO, WARNING или ERROR")
    q = request.GET.get("q", "").strip()
    return limit, level, q


@api_view
def logs(request):
    limit, level, q = _log_query(request)
    info = applog.file_info()
    return JsonResponse({
        "entries": applog.read_logs(limit=limit, level=level or None, q=q or None),
        "log_file": info,
        "filter": {"limit": limit, "level": level, "q": q},
    })


@api_view
def logs_export(request):
    _limit, level, q = _log_query(request)
    entries = applog.read_logs(limit=None, level=level or None, q=q or None)
    text = "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in reversed(entries))
    response = HttpResponse(text, content_type="application/x-ndjson; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="app.log"'
    return response
