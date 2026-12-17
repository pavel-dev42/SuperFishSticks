"""Baseline на правилах и ML-модели (LogReg, HistGradientBoosting) + калибровка."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from . import config
from .evaluation import compute_top20_metrics, score_and_recommend
from .features import CAT_COLS, NUM_COLS


@dataclass
class BaselineParams:
    max_dte: int
    mult: float
    prob: float = 0.5


def baseline_trigger(df: pd.DataFrame, max_dte: int, mult: float) -> pd.Series:
    """Правило: dte <= max_dte и остаток больше ожидаемых продаж за оставшиеся дни (с запасом)."""
    dte = df["days_to_expiry"]
    expected = df["sales_rate"] * dte.clip(lower=0).clip(lower=1)
    return (
        dte.notna() & (dte >= 0) & (dte <= max_dte) & (df["qty_on_hand"] > mult * expected)
        & (df["expiry_unknown"] == 0)
    )


def tune_baseline(train_df: pd.DataFrame, uplift: Dict[str, float]) -> tuple[BaselineParams, pd.DataFrame]:
    """Подбор порогов baseline только на train (дни <= 57) по F1 метрик top-20."""
    train_labeled = train_df[train_df["label"].notna()].copy()
    grid = []
    for max_dte in range(0, 5):
        for mult in [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]:
            trig = baseline_trigger(train_labeled, max_dte, mult)
            p = float(train_labeled.loc[trig, "label"].mean()) if trig.any() else 0.5
            p = max(p, 1e-6)
            scored = train_labeled.copy()
            scored["prob"] = np.where(trig, p, 0.0)
            scored["rule_trigger"] = trig.astype(int)
            _, top = score_and_recommend(scored)
            per, macro = compute_top20_metrics(scored, top, uplift)
            grid.append({
                "max_dte": max_dte, "mult": mult,
                "n_triggered": int(trig.sum()),
                "train_positive_rate_triggered": p,
                "precision_at_20": macro["precision_at_20"],
                "recall_at_20": macro["recall_at_20"],
                "f1_at_20": macro["f1_at_20"],
                "saved_margin_top20": macro["saved_margin_top20"],
                "n_markdown": macro["n_markdown"],
            })
    gdf = pd.DataFrame(grid)
    # выбираем по F1@20, при равенстве — больше сохранённой маржи; исключаем пустые правила
    gdf_valid = gdf[gdf["n_markdown"] > 0].copy()
    best = gdf_valid.sort_values(
        ["f1_at_20", "saved_margin_top20"], ascending=[False, False]).iloc[0]
    params = BaselineParams(max_dte=int(best["max_dte"]), mult=float(best["mult"]),
                            prob=float(best["train_positive_rate_triggered"]))
    return params, gdf


def apply_baseline(df: pd.DataFrame, params: BaselineParams) -> pd.DataFrame:
    out = df.copy()
    trig = baseline_trigger(out, params.max_dte, params.mult)
    # вероятность: доля реальных expired-списаний среди сработавших правил на train
    out["prob"] = np.where(trig, params.prob, 0.0)
    out["rule_trigger"] = trig.astype(int)
    return out


def make_preprocessor() -> ColumnTransformer:
    num = Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())])
    cat = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    return ColumnTransformer([("num", num, NUM_COLS), ("cat", cat, CAT_COLS)])


def make_logreg() -> Pipeline:
    return Pipeline([
        ("prep", make_preprocessor()),
        ("clf", LogisticRegression(max_iter=3000, class_weight="balanced", C=0.5,
                                   random_state=config.RANDOM_STATE)),
    ])


def make_hgb() -> Pipeline:
    return Pipeline([
        ("prep", make_preprocessor()),
        ("clf", HistGradientBoostingClassifier(
            max_iter=350, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=40,
            l2_regularization=1.0, class_weight="balanced", random_state=config.RANDOM_STATE)),
    ])


class CalendarSplit:
    """TimeSeriesSplit по дням: гарантирует, что калибровка идёт по будущим дням train."""

    def __init__(self, n_splits: int = 3, n_days: int = config.N_DAYS, train_end: int = config.TRAIN_END):
        self.n_splits = n_splits
        self.n_days = n_days
        self.train_end = train_end

    def split(self, X, y=None, groups=None):
        days = np.asarray(groups)
        uniq = np.sort(np.unique(days))
        # последние 3 блока дней внутри train
        fold_days = np.array_split(uniq, self.n_splits + 1)[1:]
        for fd in fold_days:
            test_mask = np.isin(days, fd)
            train_mask = days < fd.min()
            yield np.where(train_mask)[0], np.where(test_mask)[0]

    def get_n_splits(self, X=None, y=None, groups=None):
        return self.n_splits


class IsotonicCalibratedModel:
    """Базовая модель + изотоническая калибровка на out-of-fold вероятностях по времени."""

    def __init__(self, base, iso):
        self.base = base
        self.iso = iso

    def predict_proba(self, X):
        p = self.base.predict_proba(X)[:, 1]
        pc = self.iso.predict(p)
        return np.column_stack([1 - pc, pc])


def fit_ml(train_df: pd.DataFrame, kind: str, calibrate: bool = True):
    tr = train_df[train_df["label"].notna()].sort_values(["day_num", "store_id", "product_id", "batch_id"])
    X = tr[NUM_COLS + CAT_COLS].copy()
    y = tr["label"].astype(int).values
    days = tr["day_num"].values
    factory = make_logreg if kind == "logreg" else make_hgb
    base = factory()
    if not calibrate:
        base.fit(X, y)
        return base

    from sklearn.base import clone
    from sklearn.isotonic import IsotonicRegression
    uniq = np.sort(np.unique(days))
    fold_days = np.array_split(uniq, 4)[1:]  # 3 временных блока внутри train
    oof = np.zeros(len(tr))
    for fd in fold_days:
        test_mask = np.isin(days, fd)
        train_mask = days < fd.min()
        m = clone(factory())
        m.fit(X.iloc[train_mask], y[train_mask])
        oof[test_mask] = m.predict_proba(X.iloc[test_mask])[:, 1]
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
    iso.fit(oof, y)
    base.fit(X, y)
    return IsotonicCalibratedModel(base, iso)


def predict_ml(model, df: pd.DataFrame) -> np.ndarray:
    X = df[NUM_COLS + CAT_COLS].copy()
    if isinstance(model, IsotonicCalibratedModel):
        return model.predict_proba(X)[:, 1]
    if hasattr(model, "predict_proba"):
        return model.predict_proba(X)[:, 1]
    raise TypeError("model has no predict_proba")


def probability_metrics(df_labeled: pd.DataFrame, prob_col: str = "prob") -> Dict[str, float]:
    d = df_labeled[df_labeled["label"].notna()]
    y = d["label"].astype(int).values
    p = np.clip(d[prob_col].values, 1e-6, 1 - 1e-6)
    return {
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, p)),
        "positive_rate": float(y.mean()),
        "mean_predicted_prob": float(p.mean()),
    }
