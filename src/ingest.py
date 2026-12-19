"""Добавление новых дней (экзаменационное продолжение) в локальные CSV в output/.

Ожидает каталог с файлами stock.csv, batches.csv, md.csv, promo.csv, sales.csv
(допустимы и исходные имена stock_batches/markdowns/stock_batches). Строки
дописываются в output/*.csv без потери старых данных. Повторный запуск
идемпотентен: уже присутствующие ключи пропускаются, конфликтующие — ошибка.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from . import config

ALIASES = {
    "stock_batches": ["stock.csv", "stock_batches.csv"],
    "batches": ["batches.csv"],
    "markdowns": ["md.csv", "markdowns.csv"],
    "promo": ["promo.csv"],
    "sales": ["sales.csv"],
}
KEYS = {
    "stock_batches": ["store_id", "product_id", "batch_id", "date"],
    "batches": ["store_id", "product_id", "batch_id"],
    "markdowns": ["store_id", "product_id", "date"],
    "promo": ["store_id", "product_id", "date"],
    "sales": ["store_id", "product_id", "date"],
}
REQUIRED = {
    "stock_batches": ["store_id", "product_id", "batch_id", "date", "qty_on_hand"],
    "batches": ["store_id", "product_id", "batch_id", "received_at", "expiry_date",
                "qty_received", "cost_per_unit"],
    "markdowns": ["store_id", "product_id", "date", "markdown_pct", "qty_sold"],
    "promo": ["store_id", "product_id", "date", "promo_flag"],
    "sales": ["store_id", "product_id", "date", "qty", "revenue"],
}


def _find(source: Path, names: list[str]) -> Path | None:
    for name in names:
        path = source / name
        if path.exists():
            return path
    return None


def append_new_data(source: Path, output_dir: Path | None = None, verbose: bool = True) -> dict:
    source = Path(source)
    output_dir = Path(output_dir or config.DATA_DIR)
    added: dict[str, int] = {}
    for table, names in ALIASES.items():
        src = _find(source, names)
        dest = output_dir / f"{table}.csv"
        if src is None:
            if verbose:
                print(f"[ingest] {table}: файл не найден в {source}, пропуск")
            continue
        if not dest.exists():
            raise FileNotFoundError(f"Нет базового файла {dest}")
        new = pd.read_csv(src)
        missing = [c for c in REQUIRED[table] if c not in new.columns]
        if missing:
            raise ValueError(f"{src.name}: нет колонок {missing}")
        base = pd.read_csv(dest)
        keys = KEYS[table]
        new = new.drop_duplicates(subset=keys, keep="last")
        overlap = new[keys].merge(base[keys].drop_duplicates(), on=keys, how="inner")
        if len(overlap):
            # конфликт ключей: сверяем значения по общим колонкам
            cols = [c for c in new.columns if c in base.columns]
            merged = new.merge(base, on=keys, how="inner", suffixes=("_new", "_old"))
            conflicts = 0
            for col in cols:
                if col in keys:
                    continue
                a = merged[f"{col}_new"]
                b = merged[f"{col}_old"]
                an, bn = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
                if an.notna().all() and bn.notna().all():
                    same = (an - bn).abs() <= 1e-9
                else:
                    same = a.astype(str) == b.astype(str)
                conflicts += int((~same).sum())
            if conflicts:
                raise ValueError(f"{src.name}: {conflicts} конфликтующих значений с {dest.name}")
            if verbose:
                print(f"[ingest] {table}: {len(overlap)} строк уже есть, пропущены")
            new = new[~new.set_index(keys).index.isin(base.set_index(keys).index)]
        if len(new):
            # Дописываем только новые строки, не переписывая старые (сохраняем
            # исходные переводы строк, BOM и форматирование чисел в output).
            new = new[[*base.columns, *[c for c in new.columns if c not in base.columns]]]
            text = new.to_csv(index=False, header=False, lineterminator="\n", encoding="utf-8")
            raw_base = dest.read_bytes()
            if raw_base and not raw_base.endswith(b"\n"):
                raw_base += b"\n"
            dest.write_bytes(raw_base + text.encode("utf-8"))
        added[table] = int(len(new))
        if verbose:
            print(f"[ingest] {table}: +{len(new)} строк, всего {len(base) + len(new)}")
    return added


def main(argv: list[str] | None = None) -> int:
    import traceback
    from time import perf_counter

    from . import applog

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="папка с новыми CSV")
    args = parser.parse_args(argv)
    started = perf_counter()
    applog.info("ingest.start", f"Добавление CSV из {args.source}")
    try:
        added = append_new_data(args.source)
    except Exception as exc:  # noqa: BLE001 - журналируем и пробрасываем
        applog.error("ingest.failed", f"{type(exc).__name__}: {exc}",
                     source=str(args.source), traceback=traceback.format_exc())
        raise
    total = sum(added.values())
    applog.info("ingest.done", f"Добавлено строк: {total} за {perf_counter() - started:.1f} с",
                source=str(args.source), added=added)
    return 0


if __name__ == "__main__":
    sys.exit(main())
