import csv
from io import StringIO

from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase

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
        self.assertEqual(data["total"], 122135)
        self.assertEqual(data["rows"][0][20], "inf")
        self.assertEqual(data["rows"][1][20:], [21, 3, 0.25])
        last = self.client.get("/api/tables/data_4/", {"page": 12214}).json()
        self.assertEqual(len(last["rows"]), 5)
        self.assertEqual(last["rows"][-1][:5], [105, 90120, "B-105-90120-00030", "2026-05-29", 26])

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
