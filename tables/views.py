import csv
from datetime import date
import json
import math
import re

from django.db import connection
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

DATES = {"date", "received_at", "expiry_date", "date_from", "date_to"}


@require_GET
def index(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT name, metadata FROM catalog")
        catalog = {name: json.loads(data) for name, data in cursor}
    return render(request, "tables/index.html", {"catalog": catalog})


def quote(name):
    return connection.ops.quote_name(name)


class Query:
    """Only column and table identifiers from the imported catalog enter SQL."""

    def __init__(self, name, params):
        with connection.cursor() as cursor:
            cursor.execute("SELECT name, metadata FROM catalog WHERE name = %s", [name])
            entry = cursor.fetchone()
        if not entry:
            raise Http404
        self.name = entry[0]
        self.meta = json.loads(entry[1])
        fields = self.meta["columns"]
        self.columns = params.getlist("column") or fields
        if not set(self.columns) <= set(fields) or len(set(self.columns)) != len(self.columns):
            raise ValueError

        conditions = []
        self.args = []
        text = params.get("q", "").strip().casefold().replace(",", ".")
        if text:
            text = re.sub(r"(\d{2})\.(\d{2})\.(\d{4})", r"\3-\2-\1", text)
            conditions.append("instr(_search, %s) > 0")
            self.args.append(text)
        for key, value in params.items():
            if not key.startswith("filter.") or not value:
                continue
            field, _, bound = key[7:].partition(":")
            if field not in fields:
                raise ValueError
            if field in self.meta["choices"] and not bound:
                operator = "="
            elif bound in {"min", "max"}:
                operator = ">=" if bound == "min" else "<="
                if field in DATES:
                    value = date.fromisoformat(value).isoformat()
                else:
                    value = float(value)
                    if not math.isfinite(value):
                        raise ValueError
            else:
                raise ValueError
            conditions.append(f"{quote(field)} {operator} %s")
            self.args.append(value)
        self.source = " FROM " + quote(self.name)
        if conditions:
            self.source += " WHERE " + " AND ".join(conditions)

        self.order = " ORDER BY rowid"
        sort = params.get("sort")
        if sort:
            if sort not in fields:
                raise ValueError
            direction = "DESC" if params.get("order") == "desc" else "ASC"
            self.order = f" ORDER BY {quote(sort)} {direction} NULLS LAST, rowid"
        self.sql = "SELECT " + ", ".join(map(quote, self.columns)) + self.source + self.order

    def page(self, page, size):
        if not 1 <= page <= max(1, self.meta["count"]) or size not in {10, 25, 50, 100}:
            raise ValueError
        with connection.cursor() as cursor:
            total = self.meta["count"]
            if self.args:
                cursor.execute("SELECT count(*)" + self.source, self.args)
                total = cursor.fetchone()[0]
            cursor.execute(self.sql + " LIMIT %s OFFSET %s", [*self.args, size, (page - 1) * size])
            # Division by zero in stock_have_day yields infinity, outside JSON.
            rows = [[str(x) if isinstance(x, float) and not math.isfinite(x) else x
                     for x in row] for row in cursor.fetchall()]
        return {"rows": rows, "total": total}


@require_GET
def rows(request, name):
    try:
        query = Query(name, request.GET)
        result = query.page(int(request.GET.get("page", 1)), int(request.GET.get("size", 10)))
    except ValueError:
        return JsonResponse({"error": "Некорректные параметры запроса"}, status=400)
    return JsonResponse(result)


class Echo:
    def write(self, text):
        return text


def csv_rows(query):
    writer = csv.writer(Echo())
    yield "\ufeff" + writer.writerow(query.columns)
    with connection.cursor() as cursor:
        cursor.execute(query.sql, query.args)
        while chunk := cursor.fetchmany(1000):
            yield "".join(writer.writerow(row) for row in chunk)


@require_GET
def export(request, name):
    try:
        query = Query(name, request.GET)
    except ValueError:
        return JsonResponse({"error": "Некорректные параметры экспорта"}, status=400)
    response = StreamingHttpResponse(csv_rows(query), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{query.name}.csv"'
    return response
