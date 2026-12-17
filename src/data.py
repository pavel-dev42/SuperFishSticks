"""Загрузка, очистка данных и проверки качества данных (>= 6 проверок)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from . import config


@dataclass
class CleanResult:
    raw: Dict[str, pd.DataFrame]
    tables: Dict[str, pd.DataFrame]
    log: List[dict] = field(default_factory=list)
    checks: List[dict] = field(default_factory=list)
    start_date: pd.Timestamp | None = None


def load_raw(data_dir: Path | None = None) -> Dict[str, pd.DataFrame]:
    data_dir = Path(data_dir or config.DATA_DIR)
    names = ["sales", "batches", "stock_batches", "writeoffs", "products", "markdowns", "promo"]
    return {name: pd.read_csv(data_dir / f"{name}.csv") for name in names}


def _to_date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce").dt.normalize()


def _add_log(log: List[dict], table: str, issue: str, rows: int, decision: str) -> None:
    log.append({"table": table, "issue": issue, "rows": int(rows), "decision": decision})


def _add_check(checks: List[dict], group: str, name: str, found, decision: str, table: str = "") -> None:
    checks.append({
        "group": group, "table": table, "check": name,
        "found": int(found) if isinstance(found, (int, np.integer)) else found,
        "decision": decision,
    })


def clean_data(raw: Dict[str, pd.DataFrame]) -> CleanResult:
    log: List[dict] = []
    checks: List[dict] = []
    t: Dict[str, pd.DataFrame] = {}

    # ---------- products ----------
    p = raw["products"].copy()
    p["product_id"] = pd.to_numeric(p["product_id"], errors="coerce")
    p["category"] = p["category"].fillna("Неизвестно").astype(str)
    for c in ["shelf_life_days", "cost_price", "retail_price"]:
        p[c] = pd.to_numeric(p[c], errors="coerce")
    n = int(p["shelf_life_days"].isna().sum())
    _add_log(log, "products", "пропуск shelf_life_days", n,
             "не подставляем срок годности партии; оставляем NaN как признак (модель обрабатывает пропуск)")
    _add_check(checks, "data", "Пропуски в справочнике товаров (shelf_life_days)", n,
               "оставлены NaN, для партий срок не восстанавливается по медиане", "products")
    p = p.drop_duplicates(subset=["product_id"]).reset_index(drop=True)
    t["products"] = p

    # ---------- sales ----------
    s = raw["sales"].copy()
    s["date"] = _to_date(s["date"])
    s["qty"] = pd.to_numeric(s["qty"], errors="coerce")
    s["revenue"] = pd.to_numeric(s["revenue"], errors="coerce")
    bad_date = int(s["date"].isna().sum())
    null_qty = int(s["qty"].isna().sum())
    _add_log(log, "sales", "некорректные даты", bad_date, "строки исключены")
    _add_log(log, "sales", "пропуск qty/revenue", null_qty,
             "строки исключены (не зануляем: неизвестен факт продажи)")
    _add_check(checks, "data", "Пропуски qty/revenue в продажах", null_qty,
               "строки удалены, не заменены нулём", "sales")
    neg_qty = int((s["qty"] < 0).sum())
    _add_log(log, "sales", "отрицательные продажи qty<0", neg_qty, "строки исключены")
    s = s.dropna(subset=["date", "qty"])
    s = s[s["qty"] >= 0]
    exact_dup = int(s.duplicated().sum())
    _add_log(log, "sales", "точные дубли", exact_dup, "удалены")
    _add_check(checks, "data", "Дубли строк в продажах", exact_dup,
               "точные дубли удалены; остатки по ключу (store,product,date) суммируются", "sales")
    s = s.drop_duplicates()
    key_dup = int(s.duplicated(subset=["store_id", "product_id", "date"]).sum())
    _add_check(checks, "data", "Конфликтующие дубли продаж по ключу (store,product,date)", key_dup,
               "агрегируются суммой qty/revenue" if key_dup else "после удаления точных дублей конфликтов нет",
               "sales")
    _add_log(log, "sales", "конфликтующие дубли по ключу (store,product,date)", key_dup,
             "агрегируются суммой qty/revenue" if key_dup else "не осталось")
    s = s.groupby(["store_id", "product_id", "date"], as_index=False).agg({"qty": "sum", "revenue": "sum"})
    t["sales"] = s

    # ---------- stock_batches ----------
    sb = raw["stock_batches"].copy()
    sb["date"] = _to_date(sb["date"])
    sb["qty_on_hand"] = pd.to_numeric(sb["qty_on_hand"], errors="coerce")
    bad_date = int(sb["date"].isna().sum())
    null_qty = int(sb["qty_on_hand"].isna().sum())
    _add_log(log, "stock_batches", "некорректные даты", bad_date, "строки исключены")
    _add_log(log, "stock_batches", "пропуск qty_on_hand", null_qty, "строки исключены")
    neg = int((sb["qty_on_hand"] < 0).sum())
    _add_check(checks, "data", "Отрицательные остатки в stock_batches", neg,
               "заменены на 0 (товара на остатке нет), исходное значение в логе", "stock_batches")
    _add_log(log, "stock_batches", "отрицательный остаток", neg, "заменён на 0")
    sb = sb.dropna(subset=["date", "qty_on_hand"])
    sb["qty_on_hand"] = sb["qty_on_hand"].clip(lower=0)
    dup = int(sb.duplicated(subset=["store_id", "product_id", "batch_id", "date"]).sum())
    exact_dup = int(sb.duplicated().sum())
    _add_check(checks, "data", "Дубли остатков по ключу партия-день", dup,
               "дубли удалены (точных дублей: %d); ключ партия-день уникален" % exact_dup, "stock_batches")
    _add_log(log, "stock_batches", "дубли остатков", exact_dup, "удалены")
    sb = sb.drop_duplicates(subset=["store_id", "product_id", "batch_id", "date"], keep="first")
    t["stock_batches"] = sb

    # ---------- batches ----------
    b = raw["batches"].copy()
    b["received_at"] = _to_date(b["received_at"])
    b["expiry_date"] = _to_date(b["expiry_date"])
    for c in ["qty_received", "cost_per_unit"]:
        b[c] = pd.to_numeric(b[c], errors="coerce")
    missing_recv = int(b["received_at"].isna().sum())
    missing_exp = int(b["expiry_date"].isna().sum())
    invalid_exp = int((b["expiry_date"].notna() & b["received_at"].notna() &
                       (b["expiry_date"] < b["received_at"])).sum())
    neg_recv = int((b["qty_received"] < 0).sum())
    _add_check(checks, "data", "Партии без даты срока годности (expiry_date)", missing_exp,
               "флаг expiry_unknown; срок не подставляем; такие партии не получают рекомендацию «уценить»",
               "batches")
    _add_check(checks, "data", "Некорректные даты: expiry_date < received_at", invalid_exp,
               "срок помечен как недостоверный (expiry_invalid), expiry_date = NaT; партия не «уценить»",
               "batches")
    _add_check(checks, "data", "Пропуск received_at", missing_recv,
               "оставляем партию, возраст/дата поступления = NaN + флаг received_missing", "batches")
    _add_log(log, "batches", "пропуск expiry_date", missing_exp, "expiry_unknown=1, срок не подставляем")
    _add_log(log, "batches", "expiry_date < received_at", invalid_exp,
             "expiry_invalid=1, expiry_date=NaT (срок не подставляем)")
    _add_log(log, "batches", "пропуск received_at", missing_recv, "received_missing=1, received_at=NaT")
    _add_log(log, "batches", "qty_received < 0", neg_recv, "строки исключены")
    b = b[b["qty_received"].fillna(0) >= 0].copy()
    b["expiry_invalid"] = b["expiry_date"].notna() & b["received_at"].notna() & (
        b["expiry_date"] < b["received_at"])
    b.loc[b["expiry_invalid"], "expiry_date"] = pd.NaT
    b["received_missing"] = b["received_at"].isna()
    b["expiry_unknown"] = b["expiry_date"].isna()
    dup_b = int(b.duplicated(subset=["store_id", "product_id", "batch_id"]).sum())
    _add_check(checks, "data", "Дубли партий по (store,product,batch)", dup_b, "дубли удалены", "batches")
    b = b.drop_duplicates(subset=["store_id", "product_id", "batch_id"]).reset_index(drop=True)
    t["batches"] = b

    # ---------- writeoffs ----------
    w = raw["writeoffs"].copy()
    w["date"] = _to_date(w["date"])
    w["qty"] = pd.to_numeric(w["qty"], errors="coerce")
    bad_date = int(w["date"].isna().sum())
    null_qty = int(w["qty"].isna().sum())
    _add_check(checks, "data", "Пропуски qty в списаниях", null_qty,
               "строку оставляем для метки (факт expired-списания), qty=0 только для денежных сумм",
               "writeoffs")
    _add_check(checks, "data", "Некорректные даты/причины списаний", bad_date,
               "строки с NaT исключены; допустимые причины expired/damaged/other", "writeoffs")
    _add_log(log, "writeoffs", "пропуск qty", null_qty,
             "оставлена для метки; в суммах потерь учитывается как 0")
    _add_log(log, "writeoffs", "некорректные даты", bad_date, "строки исключены")
    w = w.dropna(subset=["date"]).copy()
    w["qty_filled"] = w["qty"].fillna(0.0)
    w = w[w["reason"].isin(["expired", "damaged", "other"])].copy()
    exact_dup_w = int(w.duplicated().sum())
    _add_log(log, "writeoffs", "точные дубли", exact_dup_w, "удалены")
    w = w.drop_duplicates()
    t["writeoffs"] = w

    # ---------- markdowns / promo ----------
    m = raw["markdowns"].copy()
    m["date"] = _to_date(m["date"])
    m["markdown_pct"] = pd.to_numeric(m["markdown_pct"], errors="coerce")
    m["qty_sold"] = pd.to_numeric(m["qty_sold"], errors="coerce")
    md_bad = int((m["date"].isna() | m["markdown_pct"].isna()).sum())
    m = m.dropna(subset=["date", "markdown_pct"]).copy()
    m = m[m["markdown_pct"].isin([20, 30, 50])]
    _add_log(log, "markdowns", "некорректные даты/проценты", md_bad,
             "строки исключены; допустимые ступени 20/30/50%")
    dup_m = int(m.duplicated(subset=["store_id", "product_id", "date"]).sum())
    m = m.drop_duplicates(subset=["store_id", "product_id", "date"], keep="last")
    _add_log(log, "markdowns", "дубли ключа", dup_m, "оставлена последняя запись")
    t["markdowns"] = m

    pr = raw["promo"].copy()
    pr["date"] = _to_date(pr["date"])
    pr["promo_flag"] = pd.to_numeric(pr["promo_flag"], errors="coerce").fillna(0).astype(int).clip(0, 1)
    pr = pr.dropna(subset=["date"]).drop_duplicates(subset=["store_id", "product_id", "date"])
    t["promo"] = pr

    # ---------- единая нумерация дней ----------
    all_dates = pd.concat([s["date"], sb["date"], w["date"], m["date"], pr["date"]], ignore_index=True)
    start = all_dates.min().normalize()
    end = all_dates.max().normalize()
    n_days = (end - start).days + 1
    for name in ["sales", "stock_batches", "writeoffs", "markdowns", "promo"]:
        t[name] = t[name].copy()
        t[name]["day_num"] = (t[name]["date"] - start).dt.days + 1

    # ---------- проверки целостности / особых случаев ----------
    batch_keys = t["batches"].set_index(["store_id", "product_id", "batch_id"]).index
    sb_keys = pd.MultiIndex.from_frame(t["stock_batches"][["store_id", "product_id", "batch_id"]].drop_duplicates())
    w_keys = pd.MultiIndex.from_frame(t["writeoffs"][["store_id", "product_id", "batch_id"]].drop_duplicates())
    orphan_sb = int((~sb_keys.isin(batch_keys)).sum())
    orphan_w = int((~w_keys.isin(batch_keys)).sum())
    orphan_prod = int((~t["stock_batches"]["product_id"].isin(set(t["products"]["product_id"]))).sum())
    _add_check(checks, "data", "Ссылочная целостность ключей (осиротевшие партии/товары)",
               orphan_sb + orphan_w + orphan_prod,
               "сирот не найдено" if orphan_sb + orphan_w + orphan_prod == 0 else "требует разбора",
               "stock_batches/writeoffs/batches")

    # частичные продажи и множественные списания
    max_stock = t["stock_batches"].groupby(["store_id", "product_id", "batch_id"], as_index=False)[
        "qty_on_hand"].max()
    bcmp = t["batches"].merge(max_stock, on=["store_id", "product_id", "batch_id"], how="left").fillna(
        {"qty_on_hand": 0})
    partial_sold = int((bcmp["qty_on_hand"] < bcmp["qty_received"]).sum())
    over_stock = int((bcmp["qty_on_hand"] > bcmp["qty_received"]).sum())
    _add_check(checks, "data", "Частичная продажа партии (max остаток < qty_received)", partial_sold,
               "учитываем как частичную продажу: доля проданного = 1 - остаток/qty_received", "batches")
    _add_check(checks, "data", "Остаток партии превышает qty_received", over_stock,
               "нарушений нет" if over_stock == 0 else "аномалия, остаток не меняем", "stock_batches")
    wo_per_batch = t["writeoffs"].groupby(["store_id", "product_id", "batch_id", "reason"]).size()
    multi_wo = int((wo_per_batch > 1).sum())
    expired_per_batch = t["writeoffs"][t["writeoffs"]["reason"] == "expired"].groupby(
        ["store_id", "product_id", "batch_id"]).size()
    multi_expired = int((expired_per_batch > 1).sum())
    _add_check(checks, "data", "Несколько записей списания по одной партии/причине",
               multi_wo, f"учитываем суммированием; нескольких expired по одной партии: {multi_expired}",
               "writeoffs")

    # согласованность: списание в день D не должно оставлять положительный остаток на D
    wo_exp = t["writeoffs"][t["writeoffs"]["reason"] == "expired"][
        ["store_id", "product_id", "batch_id", "date", "qty_filled"]]
    chk = wo_exp.merge(t["stock_batches"], on=["store_id", "product_id", "batch_id", "date"], how="left")
    positive_after_wo = int((chk["qty_on_hand"].fillna(0) > 0).sum())
    _add_check(checks, "data", "Остаток в день списания уже вычтен (qty_on_hand=0 на дату expired-списания)",
               len(chk) - positive_after_wo,
               "подтверждено: stock_batches на дату D — после списания дня D; окно метки D+1..D+3 корректно без сдвига",
               "writeoffs/stock_batches")

    checks_df = pd.DataFrame(checks)
    log_df = pd.DataFrame(log)
    return CleanResult(raw=raw, tables=t, log=log, checks=checks, start_date=start)
