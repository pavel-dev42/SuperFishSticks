"""Проверки решения (>= 4): утечка, границы dte, партия без срока, частичное списание, границы периодов."""
from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd

from . import config
from .features import build_batch_day, compute_label, FEATURE_COLS, NUM_COLS, CAT_COLS
from .recommend import assign_action_and_discount


def _perturb_future(raw: Dict[str, pd.DataFrame], start_date: pd.Timestamp, cutoff_day: int) -> Dict[str, pd.DataFrame]:
    """Портим все данные строго после cutoff_day (признаки на D не должны измениться)."""
    cutoff_date = start_date + pd.Timedelta(days=cutoff_day - 1)
    mod = {k: v.copy() for k, v in raw.items()}
    for name in ["sales", "stock_batches", "markdowns", "promo", "writeoffs"]:
        d = mod[name]
        dates = pd.to_datetime(d["date"], errors="coerce")
        future = dates > cutoff_date
        if name == "sales":
            d.loc[future, "qty"] = d.loc[future, "qty"].fillna(0) * 1000 + 999
            d.loc[future, "revenue"] = d.loc[future, "revenue"].fillna(0) * 1000 + 999
        elif name == "stock_batches":
            d.loc[future, "qty_on_hand"] = d.loc[future, "qty_on_hand"].fillna(0) * 500 + 777
        elif name == "markdowns":
            d.loc[future, "markdown_pct"] = 50
            d.loc[future, "qty_sold"] = 999
        elif name == "promo":
            d.loc[future, "promo_flag"] = 1
        elif name == "writeoffs":
            d.loc[future, "reason"] = "expired"
            d.loc[future, "qty"] = 555
    return mod


def run_solution_checks(clean_result, tables: Dict[str, pd.DataFrame], feature_df: pd.DataFrame,
                        model_ready_df: pd.DataFrame, baseline_params, final_model_kind: str,
                        final_model, predictions_holdout: pd.DataFrame) -> pd.DataFrame:
    checks: List[dict] = []
    raw = clean_result.raw
    start = clean_result.start_date

    # 1. Тест на утечку: искажаем будущее после дня 40
    cutoff = 40
    perturbed_raw = _perturb_future(raw, start, cutoff)
    from .data import clean_data
    perturbed_clean = clean_data(perturbed_raw)
    orig_feat = build_batch_day(clean_result.tables, start)
    pert_feat = build_batch_day(perturbed_clean.tables, start)
    keys = ["store_id", "product_id", "batch_id", "day_num"]
    a = orig_feat[orig_feat["day_num"] == cutoff].sort_values(keys)[NUM_COLS].reset_index(drop=True)
    b = pert_feat[pert_feat["day_num"] == cutoff].sort_values(keys)[NUM_COLS].reset_index(drop=True)
    same_shape = a.shape == b.shape
    # сравниваем числовые признаки (NaN равны NaN)
    diffs = []
    if same_shape:
        for col in NUM_COLS:
            av = a[col].to_numpy(dtype=float)
            bv = b[col].to_numpy(dtype=float)
            if not np.allclose(av, bv, equal_nan=True):
                diffs.append(col)
    leaked = (not same_shape) or len(diffs) > 0
    checks.append({
        "group": "solution", "check": "Тест на утечку (искажение данных после D=40 не меняет признаки на D=40)",
        "passed": bool(not leaked),
        "details": "все числовые признаки совпали" if not leaked else f"изменились: {diffs}",
    })

    # 2. days_to_expiry на границах: 0, 1, срок прошёл (-1)
    tiny_raw = {
        "products": pd.DataFrame([{"product_id": 1, "category": "Тест", "shelf_life_days": 5,
                                   "cost_price": 10.0, "retail_price": 20.0}]),
        "batches": pd.DataFrame([{"store_id": 1, "product_id": 1, "batch_id": "B1",
                                   "received_at": start, "expiry_date": start + pd.Timedelta(days=5),
                                   "qty_received": 10, "cost_per_unit": 9.0}]),
        "stock_batches": pd.DataFrame([
            {"store_id": 1, "product_id": 1, "batch_id": "B1",
             "date": start + pd.Timedelta(days=d), "qty_on_hand": 5} for d in [4, 5, 6]
        ]),
        "sales": pd.DataFrame([{"store_id": 1, "product_id": 1,
                                "date": start + pd.Timedelta(days=4), "qty": 2, "revenue": 40.0}]),
        "writeoffs": pd.DataFrame(columns=["store_id", "product_id", "batch_id", "date", "qty", "reason"]),
        "markdowns": pd.DataFrame(columns=["store_id", "product_id", "date", "markdown_pct", "qty_sold"]),
        "promo": pd.DataFrame([{"store_id": 1, "product_id": 1, "date": start, "promo_flag": 0}]),
    }
    tiny_clean = clean_data(tiny_raw)
    tiny_feat = build_batch_day(tiny_clean.tables, tiny_clean.start_date)
    dte_map = dict(zip(tiny_feat["days_to_expiry"].astype(int), tiny_feat["day_num"]))
    got = sorted(tiny_feat["days_to_expiry"].dropna().astype(int).tolist())
    passed = got == [0, 1, 2]  # expiry = start+5d; дни start+4(1), +5(0), +6(-1)
    # в tiny три дня D=5,6,7 (day_num 5,6,7): dte = 1, 0, -1
    passed = sorted([1, 0, -1]) == got
    checks.append({
        "group": "solution", "check": "days_to_expiry на границах (1 день, 0 дней, срок прошёл -1)",
        "passed": bool(passed), "details": f"получено {got}",
    })

    # 3. Партия без expiry_date: срок NaN, действие никогда не «уценить»
    nodes = feature_df[feature_df["expiry_unknown"] == 1].copy()
    if len(nodes) == 0:
        # синтетическая партия без срока
        nodes = feature_df.head(3).copy()
        nodes["expiry_unknown"] = 1
        nodes["days_to_expiry"] = np.nan
        nodes["excess_units"] = np.nan
        nodes["excess_ratio"] = np.nan
    nodes["prob"] = 0.95
    nodes_act = assign_action_and_discount(nodes)
    no_md = not nodes_act["action"].str.startswith("Уценить").any()
    dte_nan = nodes_act["days_to_expiry"].isna().all()
    checks.append({
        "group": "solution", "check": "Партия без expiry_date: срок не подставляется, «уценить» не назначается",
        "passed": bool(no_md and dte_nan),
        "details": f"строк без срока: {len(nodes)}, действия: {sorted(nodes_act['action'].unique().tolist())}",
    })

    # 4. Частичное списание после частичной продажи + несколько списаний
    syn = pd.DataFrame({
        "_row_id": [0, 1, 2, 3, 4, 5],
        "store_id": 1, "product_id": 1, "batch_id": "B1",
        "day_num": [4, 5, 6, 7, 8, 9],
    })
    wo = pd.DataFrame([
        {"store_id": 1, "product_id": 1, "batch_id": "B1", "day_num": 7, "reason": "expired", "qty": 4.0},
        {"store_id": 1, "product_id": 1, "batch_id": "B1", "day_num": 8, "reason": "expired", "qty": 2.0},
        {"store_id": 1, "product_id": 1, "batch_id": "B1", "day_num": 5, "reason": "damaged", "qty": 1.0},
    ])
    lab = compute_label(syn, wo, horizon=3, max_day=None).astype(int).tolist()
    # writeoff expired на 7: D=4,5,6 -> 1; D=7 -> 1 (второе списание на 8), D=8 -> 0, D=9 -> 0
    expected = [1, 1, 1, 1, 0, 0]
    checks.append({
        "group": "solution", "check": "Частичное/множественное expired-списание: метка в окне D+1..D+3, damaged не учитывается",
        "passed": bool(lab == expected), "details": f"label={lab}, ожидалось {expected}",
    })

    # 5. Границы периодов и отсутствие ответов holdout
    tr = model_ready_df[model_ready_df["split"] == "train"]
    va = model_ready_df[model_ready_df["split"] == "validation"]
    ho = model_ready_df[model_ready_df["split"] == "holdout"]
    ok_train = tr["day_num"].max() <= config.TRAIN_END and tr["label"].notna().all()
    ok_val = va["day_num"].between(config.VAL_START, config.VAL_END).all() and va["label"].notna().all()
    ok_ho = ho["day_num"].min() >= config.HOLDOUT_START and ho["label"].isna().all()
    # метки train не используют списания после 60 дня: пересчёт по усечённым списаниям
    wo_trunc = tables["writeoffs"][tables["writeoffs"]["day_num"] <= 60]
    lab_trunc = compute_label(tr, wo_trunc, horizon=3, max_day=None)
    same = bool((lab_trunc.values == tr["label"].values).all())
    checks.append({
        "group": "solution", "check": "Границы периодов: train D<=57, val 61..72, holdout 76..90 без меток",
        "passed": bool(ok_train and ok_val and ok_ho and same),
        "details": (f"train max D={tr['day_num'].max()}, val D={va['day_num'].min()}..{va['day_num'].max()}, "
                    f"holdout D={ho['day_num'].min()}..{ho['day_num'].max()}, метки train не зависят от списаний >60: {same}"),
    })

    # 6. Лимит топ-20 и запрет уценки при уже идущей уценке
    return pd.DataFrame(checks)
