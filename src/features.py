"""Сборка таблицы «партия-день», признаки (строго <= D) и метка."""
from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd

from . import config


CAT_COLS = ["category", "store_id"]
NUM_COLS = [
    "qty_on_hand", "qty_received", "unit_cost", "retail_price", "shelf_life_days",
    "days_to_expiry", "days_since_received", "batch_age_ratio", "sales_7d", "sales_14d",
    "sales_rate", "sales_rate_7d", "stock_coverage_days", "promo_flag", "promo_days_7d",
    "md_flag", "md_count_7d", "md_count_14d", "md_avg_pct_14d", "md_days_since_last",
    "expired_wo_qty_14d", "product_stock_total", "share_of_product_stock",
    "share_sold_from_received", "expected_sold_until_expiry", "excess_units", "excess_ratio",
    "unit_margin", "margin_pct", "no_sales_7d", "has_expiry", "expiry_invalid",
    "received_missing", "is_overdue", "horizon_days", "older_stock",
    "day_of_week", "is_weekend",
]
FEATURE_COLS = NUM_COLS + CAT_COLS


def build_product_day(tables: Dict[str, pd.DataFrame], start_date: pd.Timestamp,
                      n_days: int = config.N_DAYS) -> pd.DataFrame:
    """Полная сетка store x product x day с продажами, промо, уценками и историей списаний."""
    end_date = start_date + pd.Timedelta(days=n_days - 1)
    sb = tables["stock_batches"]
    sb = sb[(sb["date"] >= start_date) & (sb["date"] <= end_date)]
    pairs = sb[["store_id", "product_id"]].drop_duplicates()
    dates = pd.DataFrame({"date": pd.date_range(start_date, periods=n_days, freq="D")})
    dates["day_num"] = np.arange(1, n_days + 1)
    grid = pairs.merge(dates, how="cross")

    sales = tables["sales"].groupby(["store_id", "product_id", "date"], as_index=False)["qty"].sum()
    sales = sales.rename(columns={"qty": "sales_qty"})
    grid = grid.merge(sales, on=["store_id", "product_id", "date"], how="left")
    grid["sales_qty"] = grid["sales_qty"].fillna(0.0)

    promo = tables["promo"][["store_id", "product_id", "date", "promo_flag"]]
    grid = grid.merge(promo, on=["store_id", "product_id", "date"], how="left")
    grid["promo_flag"] = grid["promo_flag"].fillna(0).astype(int)

    md = tables["markdowns"][["store_id", "product_id", "date", "markdown_pct", "qty_sold"]].copy()
    md["md_flag"] = 1
    grid = grid.merge(md, on=["store_id", "product_id", "date"], how="left")
    grid["md_flag"] = grid["md_flag"].fillna(0).astype(int)
    grid["markdown_pct"] = grid["markdown_pct"].fillna(0.0)
    grid["qty_sold_md"] = grid["qty_sold"].fillna(0.0)

    wo = tables["writeoffs"]
    wo_exp = wo[wo["reason"] == "expired"].groupby(
        ["store_id", "product_id", "date"], as_index=False)["qty_filled"].sum()
    wo_exp = wo_exp.rename(columns={"qty_filled": "expired_wo_qty"})
    grid = grid.merge(wo_exp, on=["store_id", "product_id", "date"], how="left")
    grid["expired_wo_qty"] = grid["expired_wo_qty"].fillna(0.0)

    grid = grid.sort_values(["store_id", "product_id", "day_num"]).reset_index(drop=True)
    g = grid.groupby(["store_id", "product_id"], sort=False)

    grid["sales_7d"] = g["sales_qty"].transform(lambda x: x.rolling(7, min_periods=1).sum())
    grid["sales_14d"] = g["sales_qty"].transform(lambda x: x.rolling(14, min_periods=1).sum())
    grid["promo_days_7d"] = g["promo_flag"].transform(lambda x: x.rolling(7, min_periods=1).sum())
    grid["md_count_7d"] = g["md_flag"].transform(lambda x: x.rolling(7, min_periods=1).sum())
    grid["md_count_14d"] = g["md_flag"].transform(lambda x: x.rolling(14, min_periods=1).sum())
    grid["md_pct_sum_14d"] = g["markdown_pct"].transform(lambda x: x.rolling(14, min_periods=1).sum())
    grid["md_avg_pct_14d"] = np.where(
        grid["md_count_14d"] > 0, grid["md_pct_sum_14d"] / grid["md_count_14d"].replace(0, np.nan), 0.0)
    grid["md_avg_pct_14d"] = grid["md_avg_pct_14d"].fillna(0.0)
    grid["expired_wo_qty_14d"] = g["expired_wo_qty"].transform(lambda x: x.rolling(14, min_periods=1).sum())

    # дней с последней уценки (только прошлое/текущее)
    last_md = grid["day_num"].where(grid["md_flag"] == 1)
    last_md = last_md.groupby([grid["store_id"], grid["product_id"]]).cummax()
    last_md = last_md.groupby([grid["store_id"], grid["product_id"]]).ffill()
    grid["md_days_since_last"] = (grid["day_num"] - last_md).fillna(-1).astype(float)
    grid["md_days_since_last"] = grid["md_days_since_last"].replace(-1, np.nan)

    grid["sales_rate"] = grid["sales_14d"] / 14.0
    grid["sales_rate_7d"] = grid["sales_7d"] / 7.0
    grid["no_sales_7d"] = (grid["sales_7d"] == 0).astype(int)

    keep = ["store_id", "product_id", "date", "day_num", "sales_qty", "sales_7d", "sales_14d",
            "sales_rate", "sales_rate_7d", "promo_flag", "promo_days_7d", "md_flag",
            "markdown_pct", "md_count_7d", "md_count_14d", "md_avg_pct_14d", "md_days_since_last",
            "expired_wo_qty_14d", "no_sales_7d"]
    return grid[keep]


def build_batch_day(tables: Dict[str, pd.DataFrame], start_date: pd.Timestamp,
                    n_days: int = config.N_DAYS) -> pd.DataFrame:
    """Таблица наблюдений: store + product + batch + date, qty_on_hand > 0, все признаки <= D."""
    product_day = build_product_day(tables, start_date, n_days=n_days)
    end_date = start_date + pd.Timedelta(days=n_days - 1)
    sb = tables["stock_batches"]
    sb = sb[(sb["date"] >= start_date) & (sb["date"] <= end_date)]
    sb = sb[sb["qty_on_hand"] > 0].copy()

    b = tables["batches"][
        ["store_id", "product_id", "batch_id", "received_at", "expiry_date", "qty_received",
         "cost_per_unit", "expiry_invalid", "received_missing", "expiry_unknown"]]
    p = tables["products"][["product_id", "category", "shelf_life_days", "cost_price", "retail_price"]]

    df = sb.merge(b, on=["store_id", "product_id", "batch_id"], how="left")
    df = df.merge(p, on="product_id", how="left")
    df = df.merge(product_day.drop(columns=["day_num"]), on=["store_id", "product_id", "date"], how="left")
    df = df.sort_values(["store_id", "product_id", "date", "batch_id"]).reset_index(drop=True)
    df["_row_id"] = np.arange(len(df))

    # себестоимость: batches.cost_per_unit, иначе products.cost_price, иначе медиана категории
    cost_fallback = df.groupby("category")["cost_price"].transform("median")
    df["unit_cost"] = df["cost_per_unit"].fillna(df["cost_price"]).fillna(cost_fallback)
    retail_fallback = df.groupby("category")["retail_price"].transform("median")
    df["retail_price"] = df["retail_price"].fillna(retail_fallback)
    df["unit_cost"] = df["unit_cost"].fillna(df["retail_price"] * 0.7)
    df["unit_margin"] = df["retail_price"] - df["unit_cost"]
    df["margin_pct"] = df["unit_margin"] / df["retail_price"].replace(0, np.nan)

    df["days_to_expiry"] = (df["expiry_date"] - df["date"]).dt.days
    df["days_since_received"] = (df["date"] - df["received_at"]).dt.days
    df["has_expiry"] = df["days_to_expiry"].notna().astype(int)
    df["expiry_invalid"] = df["expiry_invalid"].fillna(False).astype(int)
    df["received_missing"] = df["received_missing"].fillna(False).astype(int)
    df["is_overdue"] = (df["days_to_expiry"] < 0).fillna(False).astype(int)
    df["batch_age_ratio"] = df["days_since_received"] / df["shelf_life_days"].replace(0, np.nan)
    df["batch_age_ratio"] = df["batch_age_ratio"].replace([np.inf, -np.inf], np.nan)
    df["batch_age_ratio"] = df["batch_age_ratio"].fillna(-1.0).where(df["days_since_received"].notna(), np.nan)

    rate = df["sales_rate"]
    df["stock_coverage_days"] = np.where(
        rate > 0, np.minimum(df["qty_on_hand"] / rate.replace(0, np.nan), config.COVERAGE_CAP),
        config.COVERAGE_CAP)
    df["product_stock_total"] = df.groupby(["store_id", "product_id", "date"])["qty_on_hand"].transform("sum")
    df["share_of_product_stock"] = df["qty_on_hand"] / df["product_stock_total"].replace(0, np.nan)
    df["share_sold_from_received"] = np.where(
        df["qty_received"] > 0, 1.0 - df["qty_on_hand"] / df["qty_received"], np.nan).clip(0, 1)

    # FIFO/FEFO: продажи товара распределяются между партиями с более ранним сроком
    valid = df["days_to_expiry"].notna()
    v = df[valid].sort_values(["store_id", "product_id", "date", "expiry_date", "batch_id"]).copy()
    grp = v.groupby(["store_id", "product_id", "date"], sort=False)
    v["older_stock"] = grp["qty_on_hand"].cumsum() - v["qty_on_hand"]
    v["horizon_days"] = v["days_to_expiry"].clip(lower=0)
    v["demand_until_expiry"] = v["sales_rate"] * v["horizon_days"]
    v["expected_sold_until_expiry"] = np.minimum(
        v["qty_on_hand"], np.maximum(0.0, v["demand_until_expiry"] - v["older_stock"]))
    v["excess_units"] = v["qty_on_hand"] - v["expected_sold_until_expiry"]
    v["excess_ratio"] = v["excess_units"] / v["qty_on_hand"]

    for col in ["older_stock", "horizon_days", "expected_sold_until_expiry", "excess_units",
                "excess_ratio"]:
        df[col] = np.nan
        df.loc[v.index, col] = v[col].values
    # для партий без срока избыток неизвестен -> не считаем, что они «успевают продаться»
    df["horizon_days"] = df["horizon_days"].fillna(0.0)

    df["day_of_week"] = df["date"].dt.dayofweek
    df["is_weekend"] = (df["day_of_week"] >= 5).astype(int)
    df["category"] = df["category"].astype(str)
    df["store_id"] = df["store_id"].astype(int)

    return df


def compute_label(df: pd.DataFrame, writeoffs: pd.DataFrame, horizon: int = 3,
                  max_day: int | None = 72) -> pd.Series:
    """label=1, если есть expired-списание этой партии в окне D+1..D+horizon (включительно)."""
    exp = writeoffs[writeoffs["reason"] == "expired"][
        ["store_id", "product_id", "batch_id", "day_num"]].drop_duplicates()
    exp = exp.rename(columns={"day_num": "wo_day"})
    keys = ["store_id", "product_id", "batch_id"]
    left = df[["_row_id", *keys, "day_num"]].copy()
    merged = left.merge(exp, on=keys, how="inner")
    merged["diff"] = merged["wo_day"] - merged["day_num"]
    hit = merged[(merged["diff"] >= 1) & (merged["diff"] <= horizon)]["_row_id"].unique()
    label = pd.Series(0, index=df.index, dtype="float")
    label.loc[df["_row_id"].isin(hit)] = 1.0
    if max_day is not None:
        label.loc[df["day_num"] > max_day] = np.nan
    return label
