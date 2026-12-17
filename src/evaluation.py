"""Метрики top-20 по магазино-дням."""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import pandas as pd

from . import config
from .metrics import saved_margin_per_row
from .recommend import assign_action_and_discount


def score_and_recommend(df_scored: pd.DataFrame, top_n: int = config.TOP_N,
                        prob_threshold: float = 0.0) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Из вероятностей делает действия, ожидаемые потери и топ-20 (без сортировки по label)."""
    d = assign_action_and_discount(df_scored, prob_threshold=prob_threshold)
    d["risk_prob"] = d["prob"].clip(0, 1)
    d["expected_loss"] = d["risk_prob"] * d["qty_on_hand"] * d["unit_cost"]
    cand = d[d["action"] != "Не трогать"].copy()
    cand = cand.sort_values(
        ["store_id", "day_num", "expected_loss", "risk_prob", "qty_on_hand"],
        ascending=[True, True, False, False, False])
    cand["rank_in_store_day"] = cand.groupby(["store_id", "day_num"]).cumcount() + 1
    top = cand[cand["rank_in_store_day"] <= top_n].copy()
    return d, top


def compute_top20_metrics(rows: pd.DataFrame, top: pd.DataFrame, uplift: Dict[str, float],
                          label_col: str = "label") -> Tuple[pd.DataFrame, Dict[str, float]]:
    """Метрики по каждому магазино-дню и сводно (макро по магазино-дням + микро)."""
    rows = rows[rows[label_col].notna()].copy()
    top = top.copy()
    top["saved_margin"] = top.apply(lambda r: saved_margin_per_row(r, uplift), axis=1)
    top["saved_gross"] = top["saved_margin"].clip(lower=0)
    top["false_loss"] = (-top["saved_margin"]).clip(lower=0)

    per = []
    for (store_id, day_num), grp_rows in rows.groupby(["store_id", "day_num"], sort=True):
        g_top = top[(top["store_id"] == store_id) & (top["day_num"] == day_num)]
        md = g_top[g_top["is_markdown_rec"] == 1]
        n_md = len(md)
        tp_md = int(md[label_col].fillna(0).sum())
        positives = int((grp_rows[label_col] == 1).sum())
        caught_md = int(md[label_col].eq(1).sum())
        caught_all = int((g_top[label_col] == 1).sum())
        per.append({
            "store_id": store_id, "day_num": day_num,
            "n_positives": positives,
            "n_recommended": len(g_top),
            "n_markdown": n_md,
            "n_shelf_check": int((g_top["is_shelf_rec"] == 1).sum()),
            "tp_markdown": tp_md,
            "precision_at_20": (tp_md / n_md) if n_md > 0 else np.nan,
            "precision_at_fixed20": tp_md / 20.0,
            "recall_at_20": (caught_md / positives) if positives > 0 else np.nan,
            "recall_all_actions": (caught_all / positives) if positives > 0 else np.nan,
            "false_rec_share": (1.0 - tp_md / n_md) if n_md > 0 else np.nan,
            "saved_margin_top20": float(md["saved_margin"].sum()),
            "saved_gross_top20": float(md["saved_gross"].sum()),
            "false_loss_top20": float(md["false_loss"].sum()),
            "saved_margin_all_recommended": float(g_top["saved_margin"].sum()),
            "covered_positives_md": caught_md,
            "covered_positives_all": caught_all,
        })
    per_df = pd.DataFrame(per)

    def _mean(s):
        return float(s.mean()) if len(s.dropna()) else np.nan

    total_pos = int(per_df["n_positives"].sum())
    total_md = int(per_df["n_markdown"].sum())
    total_tp = int(per_df["tp_markdown"].sum())
    macro = {
        "precision_at_20": _mean(per_df["precision_at_20"]),
        "precision_at_fixed20": float(per_df["precision_at_fixed20"].mean()) if len(per_df) else np.nan,
        "recall_at_20": _mean(per_df["recall_at_20"]),
        "recall_all_actions": _mean(per_df["recall_all_actions"]),
        "false_rec_share": _mean(per_df["false_rec_share"]),
        "saved_margin_top20": float(per_df["saved_margin_top20"].sum()),
        "saved_gross_top20": float(per_df["saved_gross_top20"].sum()),
        "false_loss_top20": float(per_df["false_loss_top20"].sum()),
        "coverage_short_expiry_md": (total_tp / total_pos) if total_pos else np.nan,
        "coverage_short_expiry_all": (
            int(per_df["covered_positives_all"].sum()) / total_pos) if total_pos else np.nan,
        "precision_micro": (total_tp / total_md) if total_md else np.nan,
        "recall_micro": (total_tp / total_pos) if total_pos else np.nan,
        "n_store_days": int(len(per_df)),
        "n_store_days_with_markdown": int((per_df["n_markdown"] > 0).sum()),
        "n_recommended": int(per_df["n_recommended"].sum()),
        "n_markdown": total_md,
        "n_shelf_check": int(per_df["n_shelf_check"].sum()),
        "n_positives": total_pos,
        "tp_markdown": total_tp,
    }
    macro["f1_at_20"] = (
        2 * macro["precision_at_20"] * macro["recall_at_20"] /
        (macro["precision_at_20"] + macro["recall_at_20"])
        if np.isfinite(macro["precision_at_20"]) and np.isfinite(macro["recall_at_20"])
        and (macro["precision_at_20"] + macro["recall_at_20"]) > 0 else np.nan)
    return per_df, macro
