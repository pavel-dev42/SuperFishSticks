"""Прогноз вероятностей списания на дни 91..105 (экзаменационное продолжение).

Модель — та же HGB + изотоническая калибровка, что победила на валидации, но
дообученная на всей доступной истории с известными метками: дни 1..87
(метка D+1..D+3 полностью закрыта списаниями до дня 90). Признаки на каждый
день D строятся только из данных <= D, поэтому будущие дни не влияют на прошлое.

Результат:
  predictions_days_91_105.csv  — store_id, product_id, batch_id, date, probability
  artifacts/forecast_days_91_105.csv, artifacts/recommendations_future.csv,
  artifacts/future_summary.json — для веб-интерфейса.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .data import clean_data, load_raw
from .features import build_batch_day, compute_label
from .model import fit_ml, predict_ml
from .recommend import REC_COLS, assign_action_and_discount, build_recommendations

KEYS = ["store_id", "product_id", "batch_id", "date"]


def _save(df: pd.DataFrame, path: Path, **kwargs) -> None:
    df.to_csv(path, index=False, encoding="utf-8-sig", **kwargs)


def run_forecast(out_path: Path | None = None, verbose: bool = True) -> dict:
    out_path = Path(out_path or (Path(config.ROOT) / "predictions_days_91_105.csv"))
    A = config.ARTIFACTS_DIR

    raw = load_raw()
    clean = clean_data(raw)
    tables = clean.tables
    start = clean.start_date

    df = build_batch_day(tables, start, n_days=config.FORECAST_END)
    train_end = config.HISTORY_END - config.LABEL_HORIZON  # 87: метка закрыта днём 90
    df["label"] = compute_label(df, tables["writeoffs"], horizon=config.LABEL_HORIZON,
                                max_day=train_end)
    if verbose:
        print(f"[forecast] days={df['day_num'].min()}..{df['day_num'].max()}, rows={len(df)}")

    train = df[(df["day_num"] <= train_end) & df["label"].notna()].copy()
    if train.empty:
        raise RuntimeError("Нет размеченных данных для обучения")
    threshold = 0.25
    summary_path = A / "final_summary.json"
    model_name = "hgb_cal"
    if summary_path.exists():
        prev = json.loads(summary_path.read_text(encoding="utf-8-sig"))
        threshold = float(prev.get("prob_threshold", threshold))
        model_name = str(prev.get("final_model", model_name))
    if verbose:
        print(f"[forecast] train days<= {train_end}: rows={len(train)}, "
              f"positive_rate={train['label'].mean():.4f}, threshold={threshold}")

    model = fit_ml(train, kind="hgb", calibrate=True)
    future = df[(df["day_num"] >= config.FORECAST_START) &
                (df["day_num"] <= config.FORECAST_END)].copy()
    future["prob"] = np.clip(predict_ml(model, future), 0.0, 1.0)

    # Полный набор ключей — все строки stock_batches за дни 91..105, включая нулевые остатки.
    stock_future = tables["stock_batches"][
        tables["stock_batches"]["day_num"].between(config.FORECAST_START, config.FORECAST_END)
    ][[*KEYS, "day_num", "qty_on_hand"]].copy()

    prob_cols = [*KEYS, "prob"]
    scored = future[[*KEYS, "prob"]].copy()
    out = stock_future.merge(scored, on=KEYS, how="left", validate="one_to_one")
    missing_positive = int(((out["qty_on_hand"] > 0) & out["prob"].isna()).sum()) if len(out) else 0
    if missing_positive:
        raise RuntimeError(f"Не посчитана вероятность для {missing_positive} строк с остатком > 0")
    # При нулевом остатке списывать нечего — вероятность 0.
    out["probability"] = np.where(out["qty_on_hand"] > 0, out["prob"].fillna(0.0), 0.0)
    out["probability"] = out["probability"].clip(0.0, 1.0)

    submission = out[[*KEYS, "probability"]].copy()
    submission["date"] = pd.to_datetime(submission["date"]).dt.strftime("%Y-%m-%d")
    submission = submission.sort_values(KEYS, kind="stable").reset_index(drop=True)
    _save(submission, out_path, float_format="%.6f")
    _save(submission, A / "forecast_days_91_105.csv", float_format="%.6f")

    # Рекомендации для интерфейса: те же правила действий и топ-20 на магазин-день.
    future = assign_action_and_discount(future, prob_threshold=threshold)
    future["risk_prob"] = future["prob"].clip(0.0, 1.0)
    future["expected_loss"] = future["risk_prob"] * future["qty_on_hand"] * future["unit_cost"]
    recs = build_recommendations(future, prob_threshold=threshold)
    rec_cols = [c for c in REC_COLS if c in recs.columns]
    recs_out = recs[rec_cols].copy()
    recs_out["date"] = pd.to_datetime(recs_out["date"]).dt.strftime("%Y-%m-%d")
    recs_out = recs_out.sort_values(["day_num", "store_id", "rank_in_store_day"], kind="stable")
    _save(recs_out, A / "recommendations_future.csv", float_format="%.6f")

    per_day = []
    for day_num, grp in out.groupby("day_num", sort=True):
        stock_day = stock_future[stock_future["day_num"] == day_num]
        day_recs = recs_out[recs_out["day_num"] == day_num] if len(recs_out) else recs_out
        date = pd.to_datetime(stock_day["date"]).min().strftime("%Y-%m-%d")
        high = int(((grp["qty_on_hand"] > 0) & (grp["prob"] >= threshold)).sum())
        per_day.append({
            "day_num": int(day_num),
            "date": date,
            "n_stock_rows": int(len(stock_day)),
            "n_zero_qty": int((stock_day["qty_on_hand"] <= 0).sum()),
            "n_high_risk": high,
            "n_recommendations": int(len(day_recs)),
            "expected_loss_sum": float(future.loc[future["day_num"] == day_num,
                                                  "expected_loss"].sum()),
        })

    future_summary = {
        "model": "HGB + isotonic (retrained)",
        "validated_model": model_name,
        "train_days": [1, int(train_end)],
        "train_rows": int(len(train)),
        "horizon_days": config.LABEL_HORIZON,
        "prob_threshold": threshold,
        "days_range": [config.FORECAST_START, config.FORECAST_END],
        "n_days": int(len(per_day)),
        "stores": sorted(int(x) for x in stock_future["store_id"].unique()),
        "n_stock_rows": int(len(out)),
        "n_scored": int((out["qty_on_hand"] > 0).sum()),
        "n_zero_qty": int((out["qty_on_hand"] <= 0).sum()),
        "n_high_risk": int(((out["qty_on_hand"] > 0) & (out["prob"] >= threshold)).sum()),
        "mean_probability": float(out.loc[out["qty_on_hand"] > 0, "prob"].mean()),
        "n_recommendations": int(len(recs_out)),
        "n_markdown": int((recs_out.get("is_markdown_rec", pd.Series(dtype=int)) == 1).sum()),
        "n_shelf": int((recs_out.get("is_shelf_rec", pd.Series(dtype=int)) == 1).sum()),
        "expected_loss_sum": float(recs_out["expected_loss"].sum()) if len(recs_out) else 0.0,
        "days": per_day,
        "submission_file": out_path.name,
        "note": ("Модель обучена на днях 1..87 (метка D+1..D+3 известна по списаниям до дня 90). "
                 "Прогноз для каждой строки stock.csv дней 91..105; при qty_on_hand <= 0 вероятность 0."),
    }
    A.joinpath("future_summary.json").write_text(
        json.dumps(future_summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if verbose:
        print(f"[forecast] saved {out_path}: {len(submission)} rows, "
              f"scored={future_summary['n_scored']}, high_risk={future_summary['n_high_risk']}")
        print(f"[forecast] recommendations={future_summary['n_recommendations']} "
              f"(markdown={future_summary['n_markdown']}, shelf={future_summary['n_shelf']})")
    return {"summary": future_summary, "submission": submission, "recommendations": recs_out,
            "model": model}


def main(argv: list[str] | None = None) -> int:
    import traceback
    from time import perf_counter

    from . import applog

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=None,
                        help="куда сохранить submission CSV (по умолчанию predictions_days_91_105.csv)")
    args = parser.parse_args(argv)
    started = perf_counter()
    applog.info("forecast.start", "Запуск прогноза дней 91–105")
    try:
        result = run_forecast(args.out)
    except Exception as exc:  # noqa: BLE001 - журналируем и пробрасываем
        applog.error("forecast.failed", f"{type(exc).__name__}: {exc}",
                     traceback=traceback.format_exc())
        raise
    summary = result["summary"]
    applog.info("forecast.done",
                f"Прогноз готов за {perf_counter() - started:.1f} с: строк {len(result['submission'])}, "
                f"рекомендаций {summary['n_recommendations']}",
                rows=int(len(result["submission"])),
                recommendations=int(summary["n_recommendations"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
