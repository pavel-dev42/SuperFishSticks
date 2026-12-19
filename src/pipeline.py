"""Полный пайплайн MVP: очистка -> признаки -> метка -> baseline/ML -> рекомендации ->
метрики -> сценарии -> проверки -> артефакты."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .checks import run_solution_checks
from .data import clean_data, load_raw
from .evaluation import compute_top20_metrics, score_and_recommend
from .features import FEATURE_COLS, build_batch_day, compute_label
from .metrics import estimate_markdown_uplift, scenario_comparison
from .model import (apply_baseline, baseline_trigger, fit_ml, predict_ml, probability_metrics,
                    tune_baseline)
from .recommend import REC_COLS, build_recommendations


def _save(df: pd.DataFrame, name: str, index: bool = False) -> None:
    df.to_csv(config.ARTIFACTS_DIR / name, index=index, encoding="utf-8-sig")


def run_pipeline(verbose: bool = True) -> dict:
    A = config.ARTIFACTS_DIR

    # 1. Данные и очистка
    raw = load_raw()
    clean = clean_data(raw)
    tables = clean.tables
    start = clean.start_date
    _save(pd.DataFrame(clean.log), "cleaning_log.csv")
    _save(pd.DataFrame(clean.checks), "checks_data.csv")
    if verbose:
        print(f"[data] start={start.date()}, log rows={len(clean.log)}, data checks={len(clean.checks)}")

    # 2. Признаки и метки
    df = build_batch_day(tables, start)
    df["label"] = compute_label(df, tables["writeoffs"], horizon=config.LABEL_HORIZON,
                                max_day=config.VAL_END)
    df["label_week"] = compute_label(df, tables["writeoffs"], horizon=config.WEEK_HORIZON,
                                     max_day=config.VAL_END + 3)
    df["split"] = np.select(
        [df["day_num"] <= config.TRAIN_END,
         df["day_num"].between(config.VAL_START, config.VAL_END),
         df["day_num"].between(config.HOLDOUT_START, config.HOLDOUT_END)],
        ["train", "validation", "holdout"], default="unused")
    if verbose:
        print(f"[features] rows={len(df)}, positive rate={df['label'].mean():.4f}, "
              f"splits={df['split'].value_counts().to_dict()}")

    # 3. Оценка эффекта уценки по истории (только train-период)
    uplift = estimate_markdown_uplift(tables, train_end=60)
    if verbose:
        print("[uplift]", {k: round(v, 3) for k, v in uplift.items()})

    train = df[df["split"] == "train"].copy()
    val = df[df["split"] == "validation"].copy()
    holdout = df[df["split"] == "holdout"].copy()
    eval_rows = df[df["split"].isin(["validation", "holdout"])].copy()

    # 4. Baseline: подбор порогов на train, оценка на val
    b_params, b_grid = tune_baseline(train, uplift)
    _save(b_grid, "baseline_grid_train.csv")
    baseline_val = apply_baseline(val, b_params)
    _, top_b_val = score_and_recommend(baseline_val)
    per_b, macro_b = compute_top20_metrics(baseline_val, top_b_val, uplift)
    metrics_rows = [{
        "model": "baseline_rule",
        "params": f"dte<={b_params.max_dte}, qty>{b_params.mult}*rate*max(dte,1), p={b_params.prob:.3f}",
        **{k: macro_b[k] for k in ["precision_at_20", "precision_at_fixed20", "recall_at_20",
                                    "recall_all_actions", "false_rec_share", "saved_margin_top20",
                                    "saved_gross_top20", "false_loss_top20",
                                    "coverage_short_expiry_md", "coverage_short_expiry_all",
                                    "f1_at_20", "n_markdown", "n_recommended", "n_positives", "tp_markdown"]},
    }]
    if verbose:
        print(f"[baseline] dte<={b_params.max_dte}, mult={b_params.mult}, p={b_params.prob:.3f}, "
              f"P@20={macro_b['precision_at_20']:.3f}, R@20={macro_b['recall_at_20']:.3f}, "
              f"saved={macro_b['saved_margin_top20']:.0f}")

    # 5. ML-кандидаты (обучение только на train <= 57)
    #    Порог вероятности для действия «уценить» подбирается на валидации (61-72)
    #    по F1 метрик top-20, при равенстве — по сохранённой марже.
    models = {}
    thresholds = {}
    grid_thr = [0.0, 0.05, 0.075, 0.10, 0.125, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50]
    for kind in ["logreg", "hgb"]:
        for cal in [False, True]:
            name = f"{kind}_{'cal' if cal else 'raw'}"
            m = fit_ml(train, kind=kind, calibrate=cal)
            p = predict_ml(m, val)
            scored = val.copy()
            scored["prob"] = p
            best_thr, best_key, best_macro, best_per = 0.0, None, None, None
            for thr in grid_thr:
                _, top = score_and_recommend(scored, prob_threshold=thr)
                per, macro = compute_top20_metrics(scored, top, uplift)
                key = (macro["f1_at_20"] if np.isfinite(macro["f1_at_20"]) else -1,
                       macro["saved_margin_top20"])
                if best_key is None or key > best_key:
                    best_thr, best_key, best_macro, best_per = thr, key, macro, per
            macro, per = best_macro, best_per
            pm = probability_metrics(scored)
            models[name] = m
            thresholds[name] = best_thr
            metrics_rows.append({
                "model": name, "params": kind + (" + isotonic" if cal else "") + f", pmin={best_thr}",
                "prob_threshold": best_thr,
                **{k: macro[k] for k in ["precision_at_20", "precision_at_fixed20", "recall_at_20",
                                          "recall_all_actions", "false_rec_share", "saved_margin_top20",
                                          "saved_gross_top20", "false_loss_top20",
                                          "coverage_short_expiry_md", "coverage_short_expiry_all",
                                          "f1_at_20", "n_markdown", "n_recommended", "n_positives",
                                          "tp_markdown"]},
                **pm,
            })
            if verbose:
                print(f"[{name}] thr={best_thr}: P@20={macro['precision_at_20']:.3f}, "
                      f"R@20={macro['recall_at_20']:.3f}, F1={macro['f1_at_20']:.3f}, "
                      f"saved={macro['saved_margin_top20']:.0f}, brier={pm['brier']:.4f}")

    metrics_df = pd.DataFrame(metrics_rows)
    _save(metrics_df, "model_comparison_validation.csv")

    # 6. Выбор финальной модели по валидации:
    #    recall@20 не ниже 85% от лучшего, среди них максимальный precision@20,
    #    при равенстве — сохранённая маржа.
    max_recall = metrics_df["recall_at_20"].max()
    ok = metrics_df[metrics_df["recall_at_20"] >= 0.85 * max_recall].copy()
    best_row = ok.sort_values(["precision_at_20", "saved_margin_top20"], ascending=[False, False]).iloc[0]
    final_name = best_row["model"]
    if final_name == "baseline_rule":
        final_kind = "baseline"
        final_model = None
        final_threshold = 0.0
    else:
        final_kind = "ml"
        final_model = models[final_name]
        final_threshold = thresholds.get(final_name, 0.0)
    if verbose:
        print(f"[select] final={final_name} (kind={final_kind})")

    # 7. Предсказания и рекомендации на val + holdout (дни 61..90)
    eval_scored = eval_rows.copy()
    if final_kind == "baseline":
        eval_scored = apply_baseline(eval_scored, b_params)
    else:
        eval_scored["prob"] = predict_ml(final_model, eval_scored)
    # действия и ожидаемые потери
    from .recommend import assign_action_and_discount
    eval_scored = assign_action_and_discount(eval_scored, prob_threshold=final_threshold)
    eval_scored["risk_prob"] = eval_scored["prob"].clip(0, 1)
    eval_scored["expected_loss"] = eval_scored["risk_prob"] * eval_scored["qty_on_hand"] * eval_scored["unit_cost"]
    recs = build_recommendations(eval_scored, prob_threshold=final_threshold)
    recs_out = recs[[c for c in REC_COLS if c in recs.columns] +
                    (["label"] if False else [])].copy()
    # для валидации сохраняем label отдельно (диагностика), holdout — NaN
    recs_out["label_validation_only"] = recs["label"].where(recs["day_num"] <= config.VAL_END, np.nan)
    _save(recs_out, "recommendations_top20.csv")

    # пример: один магазин, один день (первый магазин, последний валидационный день)
    example_store = int(eval_scored["store_id"].min())
    example_day = 68
    example = recs[(recs["store_id"] == example_store) & (recs["day_num"] == example_day)].copy()
    _save(example[[c for c in REC_COLS if c in example.columns]], f"recommendations_example_store{example_store}_day{example_day}.csv")

    # 8. Метрики финальной модели на валидации (по магазино-дням + сводка)
    val_final = eval_scored[eval_scored["day_num"] <= config.VAL_END].copy()
    _, top_final = score_and_recommend(val_final, prob_threshold=final_threshold)
    per_final, macro_final = compute_top20_metrics(val_final, top_final, uplift)
    _save(per_final, "metrics_validation_by_store_day.csv")
    final_summary = {
        "final_model": final_name, "final_kind": final_kind,
        "prob_threshold": final_threshold,
        "selection_rule": "recall@20 >= 0.85*max_recall, then max precision@20, then saved_margin; "
                          "prob_threshold tuned on validation by F1@20",
        "baseline_params": {"max_dte": b_params.max_dte, "mult": b_params.mult, "prob": b_params.prob},
        "metrics_validation": {k: (float(v) if isinstance(v, (int, float, np.floating)) else v)
                               for k, v in macro_final.items()},
        "uplift": uplift,
        "n_recommendations_holdout": int((recs["day_num"] >= config.HOLDOUT_START).sum()),
        "n_recommendations_validation": int((recs["day_num"] <= config.VAL_END).sum()),
    }
    (A / "final_summary.json").write_text(json.dumps(final_summary, ensure_ascii=False, indent=2),
                                          encoding="utf-8")

    # 9. Сценарии A/B/C на валидационном периоде
    scen = scenario_comparison(df, recs, uplift, tables)
    _save(scen, "scenarios_validation.csv")
    if verbose:
        print("[scenarios]\n", scen.to_string(index=False))

    # 10. Бонус: недельный прогноз для руководителя (отдельная модель на горизонт 7 дней)
    weekly = _weekly_forecast(df, tables, uplift, verbose=verbose)
    _save(weekly["forecast"], "weekly_forecast.csv")
    _save(weekly["by_store_category"], "weekly_forecast_store_category.csv")
    _save(weekly["summary"], "weekly_forecast_summary.csv")

    # 11. Проверки решения
    sol_checks = run_solution_checks(clean, tables, df, df, b_params, final_kind, final_model, eval_scored)
    _save(sol_checks, "checks_solution.csv")
    if verbose:
        print("[solution checks]\n", sol_checks.to_string(index=False))

    # 12. Сохраняем таблицу признаков (сжато) и очищенные таблицы
    feature_cols = ["store_id", "product_id", "batch_id", "date", "day_num", "split", "label",
                    "label_week"] + [c for c in FEATURE_COLS if c not in ("store_id",)]
    feature_cols = list(dict.fromkeys(feature_cols))
    df[feature_cols].to_csv(A / "features_batch_day.csv.gz", index=False, compression="gzip",
                            encoding="utf-8-sig")
    for name, tb in tables.items():
        tb.to_csv(A / f"clean_{name}.csv", index=False, encoding="utf-8-sig")

    return {"final_summary": final_summary, "metrics": metrics_df, "scenarios": scen,
            "checks_solution": sol_checks, "weekly": weekly, "uplift": uplift,
            "baseline_params": b_params, "final_model": final_model, "final_name": final_name}


def _weekly_forecast(df: pd.DataFrame, tables: dict, uplift: dict, verbose: bool = True) -> dict:
    """7-дневный управленческий прогноз: отдельная модель на label_week (D+1..D+7)."""
    train7 = df[df["day_num"] <= config.WEEK_TRAIN_END].copy()
    train7["label"] = train7["label_week"]
    m7 = fit_ml(train7, kind="hgb", calibrate=True)
    pred_df = df[df["day_num"].isin(list(range(config.VAL_START, config.WEEK_VAL_END + 1)) +
                                   [config.HOLDOUT_END - 7])].copy()
    pred_df["prob_week"] = predict_ml(m7, pred_df)
    # при горизонте 7 дней списывается не весь остаток, а та часть, что не успеет продаться
    pred_df["qty_at_risk"] = pred_df["excess_units"].fillna(0.0).clip(lower=0.0)
    pred_df["expected_loss_week"] = pred_df["prob_week"] * pred_df["qty_at_risk"] * pred_df["unit_cost"]
    agg = pred_df.groupby(["store_id", "category", "day_num"], as_index=False).agg(
        expected_loss_week=("expected_loss_week", "sum"),
        n_batches=("batch_id", "count"))
    # ожидаемые штуки под риском = prob * ожидаемый остаток к сроку
    pred_df["exp_units"] = pred_df["prob_week"] * pred_df["qty_at_risk"]
    agg_units = pred_df.groupby(["store_id", "category", "day_num"], as_index=False)[
        "exp_units"].sum().rename(columns={"exp_units": "expected_units_week"})
    agg = agg.merge(agg_units, on=["store_id", "category", "day_num"])

    # факт: expired-списания в окне D+1..D+7 по store x category
    w = tables["writeoffs"]
    w_exp = w[w["reason"] == "expired"].merge(
        tables["batches"][["store_id", "product_id", "batch_id", "cost_per_unit"]],
        on=["store_id", "product_id", "batch_id"], how="left").merge(
        tables["products"][["product_id", "category", "cost_price"]], on="product_id", how="left")
    w_exp["unit_cost"] = w_exp["cost_per_unit"].fillna(w_exp["cost_price"])
    w_exp["fact_loss"] = w_exp["qty_filled"] * w_exp["unit_cost"]
    fact_rows = []
    for d in sorted(pred_df["day_num"].unique()):
        if d > config.WEEK_VAL_END:
            # holdout: факт не раскрываем и не используем
            continue
        fw = w_exp[(w_exp["day_num"] > d) & (w_exp["day_num"] <= d + 7)]
        if len(fw) == 0:
            continue
        g = fw.groupby(["store_id", "category"], as_index=False)["fact_loss"].sum()
        g["day_num"] = d
        fact_rows.append(g)
    fact = pd.concat(fact_rows, ignore_index=True) if fact_rows else pd.DataFrame(
        columns=["store_id", "category", "fact_loss", "day_num"])
    fc = agg.merge(fact, on=["store_id", "category", "day_num"], how="left")
    val_mask = fc["day_num"] <= config.WEEK_VAL_END
    # факт заполняем нулём только для проверочного периода; для holdout остаётся NaN
    fc.loc[val_mask, "fact_loss"] = fc.loc[val_mask, "fact_loss"].fillna(0.0)
    fv = fc[val_mask]
    summary = pd.DataFrame([{
        "n_store_category_days": int(len(fv)),
        "forecast_total": float(fv["expected_loss_week"].sum()),
        "fact_total": float(fv["fact_loss"].sum()),
        "mae": float((fv["expected_loss_week"] - fv["fact_loss"]).abs().mean()) if len(fv) else np.nan,
        "corr": float(fv["expected_loss_week"].corr(fv["fact_loss"])) if len(fv) > 1 else np.nan,
        "note": "модель обучена на D<=53 (окно 7 дней до 60), проверка на D 61..68 (факт до 75); holdout D=83 без факта",
    }])
    if verbose:
        print("[weekly]", summary.to_dict(orient="records"))
    return {"forecast": fc, "by_store_category": agg, "summary": summary}


if __name__ == "__main__":
    from time import perf_counter
    import traceback

    from . import applog

    _started = perf_counter()
    applog.info("pipeline.start", "Запуск пересчёта MVP-артефактов")
    try:
        run_pipeline()
    except Exception as exc:  # noqa: BLE001 - журналируем и пробрасываем
        applog.error("pipeline.failed", f"{type(exc).__name__}: {exc}",
                     traceback=traceback.format_exc())
        raise
    applog.info("pipeline.done", f"MVP-артефакты обновлены за {perf_counter() - _started:.1f} с")
