"""Оценка эффекта скидки по markdowns.csv и финансовые сценарии A/B/C."""
from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd

from . import config


def estimate_markdown_uplift(tables: Dict[str, pd.DataFrame], train_end: int = 60) -> Dict[str, float]:
    """Оценка множителя продаж при уценке 20/30/50% по истории (только дни <= train_end).

    Метод: внутри каждой пары магазин-товар сравниваем средние продажи в дни уценки
    ступени pct и в обычные дни без промо; берём медиану отношений по парам
    (устойчиво к выбросам и разному базовому спросу точек). Промо-множитель
    оценивается аналогично по дням без уценки. Альтернативная (регрессионная)
    оценка сильно смещена, т.к. уценка применяется именно к залежавшемуся товару.
    """
    sales = tables["sales"].copy()
    sales = sales[sales["day_num"] <= train_end]
    promo = tables["promo"][["store_id", "product_id", "date", "promo_flag"]]
    md = tables["markdowns"][["store_id", "product_id", "date", "markdown_pct"]]

    pairs = sales[["store_id", "product_id"]].drop_duplicates()
    dates = pd.DataFrame({"date": sorted(sales["date"].unique())})
    panel = pairs.merge(dates, how="cross")
    panel = panel.merge(sales[["store_id", "product_id", "date", "qty"]],
                        on=["store_id", "product_id", "date"], how="left")
    panel["qty"] = panel["qty"].fillna(0.0)
    panel = panel.merge(promo, on=["store_id", "product_id", "date"], how="left")
    panel["promo_flag"] = panel["promo_flag"].fillna(0).astype(int)
    panel = panel.merge(md, on=["store_id", "product_id", "date"], how="left")
    panel["markdown_pct"] = panel["markdown_pct"].fillna(0).astype(int)

    uplift: Dict[str, float] = {}
    for pct in config.MAX_DISCOUNT:
        ratios = []
        for _, grp in panel.groupby(["store_id", "product_id"], sort=False):
            a = grp[grp["markdown_pct"] == pct]["qty"]
            b = grp[(grp["markdown_pct"] == 0) & (grp["promo_flag"] == 0)]["qty"]
            if len(a) >= 3 and len(b) >= 5 and b.mean() > 0:
                ratios.append(float(a.mean() / b.mean()))
        uplift[str(pct)] = float(np.median(ratios)) if ratios else 1.0
        uplift[f"n_pairs_{pct}"] = float(len(ratios))
    # промо без уценки
    pr_ratios = []
    for _, grp in panel.groupby(["store_id", "product_id"], sort=False):
        a = grp[(grp["markdown_pct"] == 0) & (grp["promo_flag"] == 1)]["qty"]
        b = grp[(grp["markdown_pct"] == 0) & (grp["promo_flag"] == 0)]["qty"]
        if len(a) >= 3 and len(b) >= 5 and b.mean() > 0:
            pr_ratios.append(float(a.mean() / b.mean()))
    uplift["promo_multiplier"] = float(np.median(pr_ratios)) if pr_ratios else 1.0
    return uplift


def saved_margin_per_row(row: pd.Series, uplift: Dict[str, float]) -> float:
    """Сохранённая маржа (доп. выручка) либо потеря от ложного срабатывания для одной позиции.

    Прогноз спроса без скидки на оставшийся срок: sales_rate * horizon_days.
    При скидке pct спрос умножается на uplift[pct]; дополнительные штуки,
    которые удаётся спасти от списания, ограничены избытком остатка (excess_units).
    Для ложного срабатывания (label=0) теряем скидку на штуках, которые продались бы и так.
    """
    pct = int(row.get("discount_pct", 0))
    if pct <= 0 or row.get("action", "") == "Не трогать":
        return 0.0
    mult = uplift.get(str(pct), 1.0)
    qty = float(row["qty_on_hand"])
    rate = float(row.get("sales_rate", 0.0) or 0.0)
    horizon = float(row.get("horizon_days", 0.0) or 0.0)
    demand = max(0.0, rate * horizon)
    retail = float(row["retail_price"])
    label = row.get("label", np.nan)
    if label == 1:
        excess = row.get("excess_units", np.nan)
        excess = float(excess) if np.isfinite(excess) else qty
        extra_units = min(max(0.0, excess), demand * (mult - 1.0), qty)
        return extra_units * retail * (1.0 - pct / 100.0)
    if label == 0:
        # товар продался бы и без скидки: скидка отдана зря на штуках, которые продались бы и так
        sold_without_md = min(qty, demand)
        return -sold_without_md * retail * (pct / 100.0)
    return 0.0


def scenario_comparison(val_rows: pd.DataFrame, recommendations: pd.DataFrame,
                        uplift: Dict[str, float], tables: Dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Сценарии A/B/C на одном периоде (валидационные дни 61-72, уникальные партии).

    A — ничего не делаем: потери = себестоимость expired-списанных штук.
    B — фиксированная скидка 20% для всех партий с days_to_expiry <= 2 (первый день срабатывания).
    C — рекомендации продукта «уценить» (топ-20, первая рекомендация по партии).
    """
    w = tables["writeoffs"]
    w_exp = w[(w["reason"] == "expired") & (w["day_num"] >= config.VAL_START + 1) &
              (w["day_num"] <= config.VAL_END + 3)]
    b = tables["batches"][["store_id", "product_id", "batch_id", "cost_per_unit"]]
    p = tables["products"][["product_id", "cost_price"]]
    w_exp = w_exp.merge(b, on=["store_id", "product_id", "batch_id"], how="left").merge(
        p, on="product_id", how="left")
    w_exp["unit_cost"] = w_exp["cost_per_unit"].fillna(w_exp["cost_price"])
    loss_a = float((w_exp["qty_filled"] * w_exp["unit_cost"]).sum())

    # уникальные партии: первая рекомендация «уценить» в валидационном периоде
    rec_c = recommendations[(recommendations["is_markdown_rec"] == 1) &
                            (recommendations["day_num"].between(config.VAL_START, config.VAL_END))].copy()
    rec_c = rec_c.sort_values(["store_id", "product_id", "batch_id", "day_num"])
    rec_c_uniq = rec_c.drop_duplicates(subset=["store_id", "product_id", "batch_id"], keep="first")

    # B: все партии с dte<=2, остаток>0, срок достоверен; 20% (только валидационный период)
    val_rows = val_rows[val_rows["day_num"].between(config.VAL_START, config.VAL_END) &
                        val_rows["label"].notna()].copy()
    b_rows = val_rows[val_rows["days_to_expiry"].notna() & (val_rows["days_to_expiry"] >= 0) &
                      (val_rows["days_to_expiry"] <= 2) & (val_rows["qty_on_hand"] > 0)].copy()
    b_rows = b_rows.sort_values(["store_id", "product_id", "batch_id", "day_num"])
    b_rows_uniq = b_rows.drop_duplicates(subset=["store_id", "product_id", "batch_id"], keep="first")
    b_rows_uniq = b_rows_uniq.copy()
    b_rows_uniq["discount_pct"] = 20
    b_rows_uniq["action"] = "Уценить на 20%"

    def summarize(rows: pd.DataFrame, name: str) -> dict:
        if len(rows) == 0:
            return {"scenario": name, "n_batches_recommended": 0, "n_true_risk": 0, "n_false": 0,
                    "saved_margin": 0.0, "false_loss": 0.0, "net_effect_vs_A": 0.0,
                    "loss_A_if_no_action": round(loss_a, 2)}
        sm = rows.apply(lambda r: saved_margin_per_row(r, uplift), axis=1)
        saved = float(sm[sm > 0].sum())
        false_loss = float(-sm[sm < 0].sum())
        return {
            "scenario": name,
            "n_batches_recommended": int(len(rows)),
            "n_true_risk": int((rows["label"] == 1).sum()),
            "n_false": int((rows["label"] == 0).sum()),
            "saved_margin": round(saved, 2),
            "false_loss": round(false_loss, 2),
            "net_effect_vs_A": round(saved - false_loss, 2),
            "loss_A_if_no_action": round(loss_a, 2),
        }

    rows_a = pd.DataFrame([{"scenario": "A. Ничего не делаем", "n_batches_recommended": len(w_exp),
                            "n_true_risk": 0, "n_false": 0, "saved_margin": 0.0, "false_loss": 0.0,
                            "net_effect_vs_A": 0.0, "loss_A_if_no_action": round(loss_a, 2)}])
    sb_b = summarize(b_rows_uniq, "B. Фиксированная скидка 20% (dte<=2)")
    sb_c = summarize(rec_c_uniq, "C. Продукт: ML + ступени 20/30/50%")
    res = pd.concat([rows_a, pd.DataFrame([sb_b, sb_c])], ignore_index=True)
    return res
