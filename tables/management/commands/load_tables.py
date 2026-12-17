"""Build a local SQLite snapshot from trusted project sources, never on a request."""
from contextlib import closing
import json
from pathlib import PureWindowsPath
import re
import sqlite3

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
import numpy as np
import pandas as pd

READ_CSV = re.compile(r'(\w+)\s*=\s*pd\.read_csv\(r?"([^"]+\.csv)"\)')
CHOICES = {"store_id", "product_id", "category", "promo_flag", "reason"}
CALCULATIONS = ("989d7ff6", "d2dcb84a", "9f02eb52")
REASONS = {"expired": "истёк срок", "damaged": "повреждение", "other": "другое"}


def save_table(db, name, frame):
    choices = {
        key: sorted(frame[key].dropna().astype(str).unique().tolist())
        for key in frame if key in CHOICES
    }
    meta = {"columns": list(frame.columns), "count": len(frame), "choices": choices}
    db.execute("INSERT INTO catalog VALUES (?, ?)", (name, json.dumps(meta)))

    # Prepare a case-insensitive search string once, including Russian labels.
    text = frame.astype("string").fillna("")
    if "reason" in frame:
        text["reason"] += " " + frame["reason"].map(REASONS).fillna("")
    if "promo_flag" in frame:
        text["promo_flag"] += " " + frame["promo_flag"].map({1: "да", 0: "нет"}).fillna("")
    search = text.iloc[:, 0].str.cat([text[c] for c in text.columns[1:]], sep=" ").str.casefold()
    frame.assign(_search=search).to_sql(name, db, index=False, chunksize=5000)


def populate(db, folder):
    notebook = folder / "Практика_магнит.ipynb"
    cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
    scope = {"pd": pd, "np": np}
    db.execute("CREATE TABLE catalog (name TEXT PRIMARY KEY, metadata TEXT NOT NULL)")
    for cell in cells:
        match = READ_CSV.match("".join(cell["source"]))
        if not match:
            continue
        variable, original = match.groups()
        path = PureWindowsPath(original)
        local = folder / "output" / ("key" if path.parent.name == "key" else "") / path.name
        scope[variable] = pd.read_csv(local)
        save_table(db, path.stem, scope[variable])

    # The notebook is project source code. Reuse its transformations, with
    # local CSVs already loaded instead of the author's absolute file paths.
    code = {cell.get("id"): "".join(cell["source"]) for cell in cells if cell["cell_type"] == "code"}
    for cell_id in CALCULATIONS:
        if cell_id not in code:
            raise CommandError(f"В ноутбуке нет расчётной ячейки {cell_id}")
        exec(compile(code[cell_id], f"{notebook.name}#{cell_id}", "exec"), scope)
    result = scope["data_4"]
    for field in result.select_dtypes(include=["datetime"]):
        result[field] = result[field].dt.strftime("%Y-%m-%d")
    save_table(db, "data_4", result)
    return len(result)


class Command(BaseCommand):
    help = "Пересобрать таблицы из локальных CSV и ячеек 18–20 ноутбука"

    def handle(self, *args, **options):
        dest = settings.DATABASES["default"]["NAME"]
        temp = dest.with_suffix(".tmp.sqlite3")
        if temp.exists():
            raise CommandError(f"Temporary file already exists: {temp}")
        try:
            with closing(sqlite3.connect(temp)) as db:
                rows = populate(db, settings.BASE_DIR)
            temp.replace(dest)
        finally:
            temp.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS(f"data_4: {rows} rows. Saved {dest.name}"))
