import csv
import time
import uuid
from decimal import ROUND_HALF_UP, Decimal
from io import StringIO
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase

from src import applog

from . import technical
from .management.commands.load_tables import populate


class TableTests(SimpleTestCase):
    databases = {"default"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        connection.ensure_connection()
        populate(connection.connection, settings.BASE_DIR)

    def test_notebook_results(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        catalog = page.context["catalog"]
        self.assertEqual(len(catalog), 10)
        self.assertNotIn("anomalies", catalog)
        self.assertEqual(len(catalog["data_4"]["columns"]), 23)
        for name, info in catalog.items():
            first = self.client.get(f"/api/tables/{name}/").json()
            self.assertEqual(first["total"], info["count"])
            self.assertEqual(len(first["rows"]), 10)
            self.assertEqual(len(first["rows"][0]), len(info["columns"]))
        data = self.client.get("/api/tables/data_4/").json()
        self.assertEqual(data["total"], 145962)
        self.assertEqual(data["rows"][0][20], "inf")
        self.assertEqual(data["rows"][1][20:], [21, 3, 0.25])
        last = self.client.get("/api/tables/data_4/", {"page": 14597}).json()
        self.assertEqual(len(last["rows"]), 2)
        self.assertEqual(last["rows"][-1][:5], [105, 90120, "B-105-90120-00035", "2026-06-13", 31])

    def test_search_and_filters(self):
        results = self.client.get("/api/tables/products/", {"q": "ГАСТРОНОМИЯ"}).json()
        self.assertEqual(results["rows"][0][:2], [90001, "Гастрономия"])
        params = {
            "filter.store_id": "101", "filter.product_id": "90001",
            "filter.received_at:min": "2026-03-10", "filter.qty_received:max": "13",
            "q": "10.03.2026",
        }
        result = self.client.get("/api/tables/batches/", params).json()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["rows"][0][2], "B-101-90001-00002")

    def test_export_matches_sort_filters_and_selected_columns_across_pages(self):
        params = {
            "filter.store_id": "103", "sort": "qty_received", "order": "desc",
            "column": ["batch_id", "qty_received"],
        }
        response = self.client.get("/api/tables/batches/export/", params)
        content = b"".join(response.streaming_content).decode("utf-8-sig")
        header, *rows = csv.reader(StringIO(content))
        self.assertEqual(header, params["column"])
        page = self.client.get("/api/tables/batches/", {**params, "page": 2}).json()
        self.assertEqual(len(rows), page["total"])
        self.assertEqual(rows[10:20], [list(map(str, row)) for row in page["rows"]])
        self.assertGreaterEqual(int(rows[0][1]), int(rows[-1][1]))

    def test_unknown_tables_and_bad_parameters(self):
        self.assertEqual(self.client.get("/api/tables/anomalies/").status_code, 404)
        for params in ({"sort": "missing"}, {"column": "_search"}, {"size": "5000"},
                       {"page": "-2"}, {"filter.received_at:min": "not-a-date"}):
            self.assertEqual(self.client.get("/api/tables/batches/", params).status_code, 400)


class MvpApiTests(SimpleTestCase):
    """Интерфейс MVP читает готовые артефакты из artifacts/."""

    def test_overview(self):
        response = self.client.get("/api/mvp/overview/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["kpi"]["final_model"], "hgb_cal")
        self.assertEqual(data["stores"], [101, 102, 103, 104, 105])
        self.assertEqual(len(data["days"]), 27)
        self.assertEqual(sum(d["day_num"] >= 76 for d in data["days"]), 15)
        self.assertAlmostEqual(data["kpi"]["precision_at_20"], 0.8199, places=3)

    def test_recommendations_filters_and_validation_labels(self):
        response = self.client.get("/api/mvp/recommendations/", {"store_id": "101", "day_num": "68"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertGreater(data["total"], 0)
        self.assertLessEqual(data["total"], 20)
        self.assertEqual(data["summary"]["validation_total"], data["total"])
        self.assertEqual(data["summary"]["validation_true"] + data["summary"]["validation_false"], data["total"])
        self.assertTrue(all(row["store_id"] == 101 and row["day_num"] == 68 for row in data["rows"]))
        self.assertTrue(all(row["reason"] and row["action"] != "Не трогать" for row in data["rows"]))

        holdout = self.client.get("/api/mvp/recommendations/", {"store_id": "101", "day_num": "76"}).json()
        self.assertTrue(holdout["rows"])
        self.assertTrue(holdout["summary"]["is_holdout"])
        self.assertTrue(all(row["label_validation_only"] is None for row in holdout["rows"]))

        only_shelf = self.client.get("/api/mvp/recommendations/", {"action": "shelf", "day_num": "68"}).json()
        self.assertTrue(all(row["action"] == "Проверить полку" for row in only_shelf["rows"]))

    def test_recommendations_export(self):
        response = self.client.get("/api/mvp/recommendations/export/", {"store_id": "101", "day_num": "68"})
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content).decode("utf-8-sig")
        header, *rows = csv.reader(StringIO(content))
        self.assertIn("action", header)
        self.assertIn("reason", header)
        self.assertGreater(len(rows), 0)

    def test_bad_parameters(self):
        for params in ({"store_id": "abc"}, {"action": "unknown"}, {"size": "7"}, {"page": "999"}):
            self.assertEqual(self.client.get("/api/mvp/recommendations/", params).status_code, 400)

    def test_models_scenarios_weekly_checks(self):
        models = self.client.get("/api/mvp/models/").json()
        self.assertEqual(models["selected"], "hgb_cal")
        self.assertEqual(len(models["rows"]), 5)
        self.assertEqual(sum(row["selected"] for row in models["rows"]), 1)

        scenarios = self.client.get("/api/mvp/scenarios/").json()
        self.assertEqual(len(scenarios["rows"]), 3)
        c = scenarios["rows"][-1]
        self.assertGreater(c["net_effect_vs_A"], 0)

        weekly = self.client.get("/api/mvp/weekly/", {"day_num": "83"}).json()
        self.assertEqual(len(weekly["rows"]), 30)
        self.assertTrue(all(row["fact_loss"] is None for row in weekly["rows"]))

        checks = self.client.get("/api/mvp/checks/").json()
        self.assertTrue(checks["solution_passed"])
        self.assertGreaterEqual(len(checks["data_checks"]), 6)
        self.assertGreaterEqual(len(checks["solution_checks"]), 4)

        daily = self.client.get("/api/mvp/metrics-daily/").json()
        self.assertEqual(len(daily["rows"]), 60)

    def test_future_forecast_api(self):
        response = self.client.get("/api/mvp/future/", {"store_id": "101", "day_num": "91"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["meta"]["days_range"], [91, 105])
        self.assertEqual(data["meta"]["n_days"], 15)
        self.assertEqual(data["meta"]["n_stock_rows"], 23827)
        self.assertEqual(data["meta"]["n_scored"], 21968)
        self.assertEqual(data["meta"]["n_zero_qty"], 1859)
        self.assertGreater(data["total"], 0)
        self.assertLessEqual(data["total"], 20)
        self.assertTrue(all(row["day_num"] == 91 and row["store_id"] == 101 for row in data["rows"]))
        self.assertTrue(all(row["action"].startswith("Уценить") or row["action"] == "Проверить полку"
                            for row in data["rows"]))
        self.assertTrue(all(row["reason"] for row in data["rows"]))
        exported = self.client.get("/api/mvp/future/export/", {"day_num": "91"})
        self.assertEqual(exported.status_code, 200)
        header = b"".join(exported.streaming_content).decode("utf-8-sig").splitlines()[0]
        self.assertIn("risk_prob", header)
        for params in ({"store_id": "abc"}, {"action": "unknown"}, {"size": "7"}, {"page": "999"}):
            self.assertEqual(self.client.get("/api/mvp/future/", params).status_code, 400)


class TechnicalApiTests(SimpleTestCase):
    """Рабочее место продавца, загрузка CSV и файловый журнал."""

    def test_seller_defaults_and_price_tags(self):
        response = self.client.get("/api/mvp/seller/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["stores"], [101, 102, 103, 104, 105])
        self.assertEqual(len(data["days"]), 15)
        self.assertEqual(data["day_num"], data["days"][0]["day_num"])
        self.assertEqual(data["store_id"], data["stores"][0])
        self.assertEqual(data["summary"]["total"], len(data["rows"]))
        self.assertEqual(data["summary"]["markdown"] + data["summary"]["shelf"], len(data["rows"]))
        self.assertGreater(data["summary"]["total"], 0)
        self.assertLessEqual(data["summary"]["total"], 20)
        markdown = [row for row in data["rows"] if row["is_markdown_rec"] == 1]
        self.assertTrue(markdown)
        for row in markdown:
            self.assertIn(row["discount_pct"], (20, 30, 50))
            expected_new = float((
                Decimal(str(row["retail_price"])) * Decimal(100 - row["discount_pct"]) / Decimal(100)
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            self.assertEqual(row["new_price"], expected_new)
            self.assertLess(row["new_price"], row["retail_price"])
        for row in data["rows"]:
            # продавцу не отдаём вероятности и денежные оценки потерь
            self.assertNotIn("risk_prob", row)
            self.assertNotIn("expected_loss", row)
            self.assertNotIn("reason", row)

    def test_seller_filters_and_validation(self):
        data = self.client.get("/api/mvp/seller/", {"store_id": "103", "day_num": "92"}).json()
        self.assertEqual(data["store_id"], 103)
        self.assertEqual(data["day_num"], 92)
        self.assertTrue(all(row["is_markdown_rec"] + row["is_shelf_rec"] == 1 for row in data["rows"]))
        for params in ({"store_id": "999"}, {"day_num": "1"}, {"store_id": "abc"}):
            self.assertEqual(self.client.get("/api/mvp/seller/", params).status_code, 400)

    def test_logs_api_reads_file(self):
        token = f"log-token-{uuid.uuid4().hex[:10]}"
        applog.info("test.event", "проверка журнала", token=token)
        applog.error("test.error", "тестовая ошибка", token=token)

        response = self.client.get("/api/mvp/logs/", {"q": token})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["entries"]), 2)
        self.assertEqual(data["entries"][0]["level"], "ERROR")  # новые сверху
        self.assertTrue(data["log_file"]["exists"])
        self.assertTrue(data["log_file"]["path"].endswith("app.log"))

        only_errors = self.client.get("/api/mvp/logs/", {"q": token, "level": "ERROR"}).json()
        self.assertEqual(len(only_errors["entries"]), 1)
        self.assertEqual(only_errors["entries"][0]["event"], "test.error")

        exported = self.client.get("/api/mvp/logs/export/", {"q": token})
        self.assertEqual(exported.status_code, 200)
        lines = exported.content.decode("utf-8").strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("test.event", lines[0])  # экспорт в хронологическом порядке

        for params in ({"limit": "0"}, {"limit": "5000"}, {"level": "TRACE"}):
            self.assertEqual(self.client.get("/api/mvp/logs/", params).status_code, 400)

    def test_upload_validation(self):
        empty = self.client.post("/api/mvp/upload/", {})
        self.assertEqual(empty.status_code, 400)
        self.assertIn("CSV", empty.json()["error"])

        unknown = SimpleUploadedFile("unknown.csv", b"a,b\n1,2\n", content_type="text/csv")
        response = self.client.post("/api/mvp/upload/", {"files": [unknown]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Неизвестный файл", response.json()["error"])

        broken = SimpleUploadedFile("stock.csv", b"store_id,product_id\n101,90001\n", content_type="text/csv")
        response = self.client.post("/api/mvp/upload/", {"files": [broken]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("batch_id", response.json()["error"])

        duplicate = SimpleUploadedFile("md.csv", b"store_id,product_id,date,markdown_pct,qty_sold\n", content_type="text/csv")
        md = SimpleUploadedFile("markdowns.csv", b"store_id,product_id,date,markdown_pct,qty_sold\n", content_type="text/csv")
        response = self.client.post("/api/mvp/upload/", {"files": [duplicate, md]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("несколько раз", response.json()["error"])

        self.assertEqual(self.client.get("/api/mvp/upload/").status_code, 405)
        self.assertEqual(self.client.post("/api/mvp/upload/").status_code, 400)

    def test_upload_job_runs_steps(self):
        content = b"store_id,product_id,batch_id,date,qty_on_hand\n101,90001,B-TEST,2026-06-14,5\n"
        uploaded = SimpleUploadedFile("stock.csv", content, content_type="text/csv")
        with mock.patch.object(technical, "_run_command", return_value=(0, "[ok]", "")) as runner:
            response = self.client.post("/api/mvp/upload/", {"files": [uploaded]})
            self.assertEqual(response.status_code, 202)
            job = response.json()
            self.assertIn(job["state"], ("queued", "running", "done"))
            self.assertEqual(job["files"][0]["table"], "stock_batches")
            self.assertEqual(job["files"][0]["saved_as"], "stock.csv")
            self.assertEqual(job["files"][0]["rows"], 1)

            status = job
            for _ in range(200):
                status = self.client.get(f"/api/mvp/upload/status/{job['id']}/").json()
                if status["state"] in ("done", "failed"):
                    break
                time.sleep(0.02)

        self.assertEqual(status["state"], "done", status)
        self.assertEqual([step["step"] for step in status["steps"]],
                         ["ingest", "pipeline", "forecast", "tables"])
        self.assertTrue(all(step["exit_code"] == 0 for step in status["steps"]))
        self.assertEqual(runner.call_count, 4)
        commands = " ".join(" ".join(call.args[0]) for call in runner.call_args_list)
        for expected in ("src.ingest", "src.pipeline", "src.forecast", "load_tables"):
            self.assertIn(expected, commands)
        self.assertFalse(technical.Path(status["folder"]).exists())  # временная папка убрана

        import shutil
        for folder in (job.get("folder"),):
            if folder:
                shutil.rmtree(folder, ignore_errors=True)

        self.assertEqual(self.client.get("/api/mvp/upload/status/unknown-id/").status_code, 404)

    def test_upload_job_reports_failed_step(self):
        content = b"store_id,product_id,date,markdown_pct,qty_sold\n101,90001,2026-06-14,20,1\n"
        uploaded = SimpleUploadedFile("md.csv", content, content_type="text/csv")
        failing = [(1, "", "ValueError: конфликт")]  # падает уже первый шаг
        with mock.patch.object(technical, "_run_command", side_effect=failing):
            job = self.client.post("/api/mvp/upload/", {"files": [uploaded]}).json()
            status = job
            for _ in range(200):
                status = self.client.get(f"/api/mvp/upload/status/{job['id']}/").json()
                if status["state"] in ("done", "failed"):
                    break
                time.sleep(0.02)
        self.assertEqual(status["state"], "failed")
        self.assertEqual(status["step"], "ingest")
        self.assertIn("кодом 1", status["error"])
        self.assertEqual(len(status["steps"]), 1)
        self.assertIn("конфликт", status["steps"][0]["output"])
        import shutil
        shutil.rmtree(status["folder"], ignore_errors=True)
