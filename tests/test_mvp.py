"""Юнит-тесты ключевых проверок решения и функций очистки/меток."""
import unittest

import numpy as np
import pandas as pd

from src import config
from src.data import clean_data, load_raw
from src.features import build_batch_day, compute_label
from src.recommend import assign_action_and_discount


class TestMVP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = load_raw()
        cls.clean = clean_data(cls.raw)
        cls.start = cls.clean.start_date

    def test_01_days_mapping(self):
        self.assertEqual(self.start.strftime("%Y-%m-%d"), "2026-03-01")
        self.assertEqual(self.clean.tables["sales"]["day_num"].max(), 105)  # + дни 91..105
        self.assertEqual(self.clean.tables["sales"]["day_num"].min(), 1)
        self.assertEqual(self.clean.tables["writeoffs"]["day_num"].max(), 90)
        self.assertEqual(self.clean.tables["stock_batches"]["day_num"].max(), 105)

    def test_02_cleaning_decisions(self):
        t = self.clean.tables
        self.assertFalse((t["stock_batches"]["qty_on_hand"] < 0).any())
        self.assertFalse(t["sales"].duplicated(subset=["store_id", "product_id", "date"]).any())
        self.assertTrue(t["sales"]["qty"].notna().all())
        self.assertTrue(t["batches"]["expiry_unknown"].sum() >= 900)
        self.assertTrue((t["batches"].loc[t["batches"]["expiry_invalid"], "expiry_date"].isna()).all())
        self.assertTrue(t["writeoffs"]["qty_filled"].notna().all())

    def test_03_label_window_and_partial_writeoff(self):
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
        self.assertEqual(lab, [1, 1, 1, 1, 0, 0])

    def test_04_days_to_expiry_boundaries(self):
        raw = {
            "products": pd.DataFrame([{"product_id": 1, "category": "Тест", "shelf_life_days": 5,
                                       "cost_price": 10.0, "retail_price": 20.0}]),
            "batches": pd.DataFrame([{"store_id": 1, "product_id": 1, "batch_id": "B1",
                                       "received_at": self.start,
                                       "expiry_date": self.start + pd.Timedelta(days=5),
                                       "qty_received": 10, "cost_per_unit": 9.0}]),
            "stock_batches": pd.DataFrame([
                {"store_id": 1, "product_id": 1, "batch_id": "B1",
                 "date": self.start + pd.Timedelta(days=d), "qty_on_hand": 5} for d in [4, 5, 6]
            ]),
            "sales": pd.DataFrame([{"store_id": 1, "product_id": 1,
                                    "date": self.start + pd.Timedelta(days=4), "qty": 2, "revenue": 40.0}]),
            "writeoffs": pd.DataFrame(columns=["store_id", "product_id", "batch_id", "date", "qty", "reason"]),
            "markdowns": pd.DataFrame(columns=["store_id", "product_id", "date", "markdown_pct", "qty_sold"]),
            "promo": pd.DataFrame([{"store_id": 1, "product_id": 1, "date": self.start, "promo_flag": 0}]),
        }
        c = clean_data(raw)
        f = build_batch_day(c.tables, c.start_date)
        self.assertEqual(sorted(f["days_to_expiry"].astype(int).tolist()), [-1, 0, 1])

    def test_05_missing_expiry_never_markdown(self):
        df = build_batch_day(self.clean.tables, self.start)
        nodes = df[(df["expiry_unknown"] == 1) | (df["expiry_invalid"] == 1)].head(200).copy()
        self.assertGreater(len(nodes), 0)
        nodes["prob"] = 0.99
        res = assign_action_and_discount(nodes)
        self.assertFalse(res["action"].str.startswith("Уценить").any())
        self.assertTrue(res.loc[res["expiry_unknown"] == 1, "days_to_expiry"].isna().all())

    def test_06_already_discounted_not_repeated(self):
        row = pd.DataFrame([{
            "qty_on_hand": 10, "days_to_expiry": 1, "excess_units": 8, "excess_ratio": 0.8,
            "sales_rate": 2.0, "stock_coverage_days": 5.0, "md_flag": 1, "markdown_pct": 50,
            "no_sales_7d": 0, "expiry_unknown": 0, "prob": 0.9,
        }])
        res = assign_action_and_discount(row)
        self.assertEqual(res.loc[0, "action"], "Не трогать")
        # более глубокая ступень, чем действующая, разрешена (эскалация)
        row2 = row.copy(); row2["markdown_pct"] = 20
        res2 = assign_action_and_discount(row2)
        self.assertEqual(res2.loc[0, "action"], "Уценить на 50%")
        self.assertIn("углубить", res2.loc[0, "reason"])

    def test_07_shelf_check_priority(self):
        row = pd.DataFrame([{
            "qty_on_hand": 10, "days_to_expiry": 1, "excess_units": 8, "excess_ratio": 0.8,
            "sales_rate": 0.0, "stock_coverage_days": 999.0, "md_flag": 0, "markdown_pct": 0,
            "no_sales_7d": 1, "expiry_unknown": 0, "prob": 0.9,
        }])
        res = assign_action_and_discount(row)
        self.assertEqual(res.loc[0, "action"], "Проверить полку")

    def test_08_no_future_leakage(self):
        from src.checks import _perturb_future
        from src.features import NUM_COLS
        cutoff = 40
        pert = clean_data(_perturb_future(self.raw, self.start, cutoff))
        f0 = build_batch_day(self.clean.tables, self.start)
        f1 = build_batch_day(pert.tables, self.start)
        keys = ["store_id", "product_id", "batch_id", "day_num"]
        a = f0[f0.day_num == cutoff].sort_values(keys)[NUM_COLS].reset_index(drop=True)
        b = f1[f1.day_num == cutoff].sort_values(keys)[NUM_COLS].reset_index(drop=True)
        self.assertEqual(a.shape, b.shape)
        for col in NUM_COLS:
            self.assertTrue(np.allclose(a[col].to_numpy(float), b[col].to_numpy(float), equal_nan=True),
                            f"признак {col} изменился при искажении будущего")


if __name__ == "__main__":
    unittest.main()
