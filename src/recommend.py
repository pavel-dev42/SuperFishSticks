"""Ежедневные рекомендации: действие, скидка, причина, топ-20 на магазин-день."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def assign_action_and_discount(df: pd.DataFrame, prob_threshold: float = 0.0) -> pd.DataFrame:
    """Действие и глубина скидки по правилам раздела 7 ТЗ.

    Приоритет: «Проверить полку» (нет продаж за 7 дней) важнее «уценить».
    Партии без достоверного срока (expiry_unknown/expiry_invalid) не уцениваются.
    Повторная уценка той же/большей глубины не рекомендуется; более глубокая — эскалация.
    prob_threshold отсекает «уценить» с вероятностью ниже порога (порог подбирается на валидации).
    """
    out = df.copy()
    dte = out["days_to_expiry"]
    excess = out["excess_units"]
    ratio = out["excess_ratio"]

    check_shelf = out["no_sales_7d"] == 1

    can_markdown_base = (
        dte.notna() & (dte >= 0) & excess.notna() & (excess > 0)
        & (out["qty_on_hand"] > 0)
        & (ratio.fillna(0) > 0)
    )

    # ступени скидки: чем меньше дней до срока и больше избыток, тем глубже
    discount = pd.Series(0, index=out.index, dtype=int)
    d50 = (dte <= 1) | (ratio >= 0.80)
    d30 = ((dte <= 3) | (ratio >= 0.50)) & ~d50
    d20 = can_markdown_base & ~d50 & ~d30
    discount.loc[can_markdown_base & d50] = 50
    discount.loc[can_markdown_base & d30] = 30
    discount.loc[d20] = 20

    # «Повторно не рекомендуем»: если на товар в день D уже действует уценка
    # той же или большей глубины, рекомендация не выдаётся. Если наша ступень
    # глубже уже действующей — это углубление скидки, а не повтор.
    existing_pct = out["markdown_pct"].fillna(0)
    already_same_or_deeper = (out["md_flag"] == 1) & (existing_pct >= discount)
    can_markdown = can_markdown_base & ~already_same_or_deeper

    action = pd.Series("Не трогать", index=out.index, dtype=object)
    md = can_markdown & ~check_shelf
    if prob_threshold > 0 and "prob" in out.columns:
        md = md & (out["prob"].fillna(0) >= prob_threshold)
    action.loc[md] = "Уценить на " + discount.loc[md].astype(str) + "%"
    action.loc[check_shelf] = "Проверить полку"

    out["action"] = action
    out["discount_pct"] = np.where(md, discount, 0)
    out["is_markdown_rec"] = (action.str.startswith("Уценить")).astype(int)
    out["is_shelf_rec"] = (action == "Проверить полку").astype(int)

    reasons = pd.Series("", index=out.index, dtype=object)
    rate = out["sales_rate"].fillna(0)
    cov = out["stock_coverage_days"].fillna(config.COVERAGE_CAP)
    dte_txt = dte.fillna(-999).astype(int)
    md_reason = (
        "До конца срока " + dte_txt.astype(str) + " дн., продаётся ~"
        + rate.round(1).astype(str) + " шт./дн., остатка хватит на "
        + cov.round(0).astype(int).astype(str) + " дн., излишек "
        + excess.fillna(0).round(0).astype(int).astype(str) + " шт."
    )
    # углубление уже действующей уценки
    escalate = md & (out["md_flag"] == 1) & (existing_pct > 0)
    md_reason = pd.Series(md_reason, index=out.index, dtype=object)
    md_reason.loc[escalate] = (
        "Уже действует уценка " + existing_pct.loc[escalate].astype(int).astype(str)
        + "% — углубить до " + discount.loc[escalate].astype(str) + "%: "
        + md_reason.loc[escalate].str[0].str.lower() + md_reason.loc[escalate].str[1:]
    )
    shelf_reason = (
        "На остатке " + out["qty_on_hand"].round(0).astype(int).astype(str)
        + " шт., продаж за 7 дней не было — проверить наличие и видимость на полке."
    )
    reasons.loc[md] = md_reason.loc[md]
    reasons.loc[check_shelf] = shelf_reason.loc[check_shelf]
    out["reason"] = reasons
    return out


def build_recommendations(df_scored: pd.DataFrame, top_n: int = config.TOP_N,
                          prob_threshold: float = 0.0) -> pd.DataFrame:
    """Скоринг -> действия -> топ-20 на магазин-день по ожидаемым потерям."""
    d = assign_action_and_discount(df_scored, prob_threshold=prob_threshold)
    d["risk_prob"] = d["prob"].clip(0, 1)
    d["expected_loss"] = d["risk_prob"] * d["qty_on_hand"] * d["unit_cost"]
    cand = d[d["action"] != "Не трогать"].copy()
    cand = cand.sort_values(
        ["store_id", "day_num", "expected_loss", "risk_prob", "qty_on_hand"],
        ascending=[True, True, False, False, False])
    cand["rank_in_store_day"] = cand.groupby(["store_id", "day_num"]).cumcount() + 1
    top = cand[cand["rank_in_store_day"] <= top_n].copy()
    return top


REC_COLS = [
    "store_id", "product_id", "batch_id", "category", "date", "day_num", "qty_on_hand",
    "risk_prob", "expected_loss", "action", "discount_pct", "reason",
    "rank_in_store_day", "days_to_expiry", "sales_7d", "sales_rate", "excess_units",
    "md_flag", "no_sales_7d", "unit_cost", "retail_price",
    "is_markdown_rec", "is_shelf_rec",
]
