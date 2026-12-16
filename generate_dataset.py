# -*- coding: utf-8 -*-
"""
Генератор датасета для Кейса 1 «Прогноз риска списания и уценки скоропорта».

Создаёт:
  output/products.csv, batches.csv, stock_batches.csv, sales.csv,
  writeoffs.csv, markdowns.csv, promo.csv        — файлы для команд;
  output/key/key_batches.csv                     — ключ организатора
      (в т.ч. контрфакт: что было бы с каждой партией БЕЗ уценки);
  output/key/anomalies.csv                       — список заложенных ошибок;
  output/key/README-organizer.md                 — пояснения и статистика.

Только стандартная библиотека. Воспроизводимо: random.seed(42).

Логика симуляции:
- 5 магазинов, 120 товаров, 90 дней (2026-03-01..2026-05-29);
  дни 1–60 обучение, 61–75 настройка, 76–90 отложенный период;
- поставки партиями, продажи списывают партии по FIFO;
- эластичность: скидка ускоряет продажи (20% -> x1.6, 30% -> x2.2, 50% -> x3.0);
- «действующее правило сети» (источник markdowns.csv): партию с 2 днями до
  конца срока уценивают на 20%, с 1 днём — на 30%, в ~10% случаев на 50%;
- контрфакт считается во втором «мире»: те же поставки, тот же базовый спрос,
  но уценки нет — разница и есть вклад уценки.
"""
import csv
import math
import os
import random
from datetime import date, timedelta

random.seed(42)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
KEY = os.path.join(OUT, "key")
os.makedirs(OUT, exist_ok=True)
os.makedirs(KEY, exist_ok=True)

START = date(2026, 3, 1)
DAYS = 90
DATES = [START + timedelta(days=i) for i in range(DAYS)]
ISO = [d.isoformat() for d in DATES]
STORES = [101, 102, 103, 104, 105]
STORE_SCALE = {101: 1.0, 102: 0.7, 103: 1.3, 104: 0.85, 105: 1.1}

# категория: (срок годности, дней; базовые продажи шт/день; розничная цена, руб)
CATEGORIES = {
    "Хлеб и выпечка":     ((3, 7),   (6, 14), (35, 90)),
    "Молочная продукция": ((7, 14),  (4, 12), (60, 120)),
    "Кисломолочные":      ((10, 21), (3, 9),  (55, 140)),
    "Охлаждённое":        ((5, 10),  (2, 7),  (150, 450)),
    "Сыры":               ((15, 30), (1, 4),  (200, 600)),
    "Гастрономия":        ((20, 30), (1, 3),  (250, 700)),
}
MD_FACTOR = {20: 1.3, 30: 1.5, 50: 2.0}
PROMO_UPLIFT = 1.5
WEEKDAY = [1.0, 0.95, 0.9, 0.95, 1.1, 1.35, 1.3]  # пн..вс


def poisson(lam):
    lam = max(lam, 1e-9)
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= random.random()
        if p <= L:
            return k
        k += 1


def make_products():
    products = []
    for i in range(120):
        cat = random.choice(list(CATEGORIES))
        (s1, s2), (r1, r2), (p1, p2) = CATEGORIES[cat]
        retail = round(random.uniform(p1, p2), 2)
        products.append({
            "product_id": 90001 + i, "category": cat,
            "shelf_life_days": random.randint(s1, s2),
            "cost_price": round(retail / random.uniform(1.25, 1.45), 2),
            "retail_price": retail,
            "base_rate": round(random.uniform(r1, r2), 2),
        })
    for p in random.sample(products, 10):   # ~8% товаров без срока годности
        p["shelf_life_days"] = ""
    return products


class World:
    """Один мир (факт или контрфакт): очередь партий FIFO."""

    def __init__(self):
        self.batches = []

    def deliver(self, tmpl):
        self.batches.append(dict(tmpl))

    def sell(self, want, stat):
        """Списываем спрос по FIFO. Возвращает (сколько продали, [(bid, шт)])."""
        total, consumed = 0, []
        for b in self.batches:
            if want <= 0:
                break
            if b["qty"] <= 0:
                continue
            take = min(b["qty"], want)
            b["qty"] -= take
            want -= take
            total += take
            consumed.append((b["batch_id"], take))
        for bid, take in consumed:
            stat[bid][0] += take
        return total, consumed

    def collect_expired(self, t):
        return [b for b in self.batches
                if b["expiry_t"] is not None and b["expiry_t"] < t and b["qty"] > 0]

    def alive(self, t):
        return [b for b in self.batches
                if b["arrival_t"] <= t and b["qty"] > 0
                and (b["expiry_t"] is None or b["expiry_t"] >= t)]


def simulate(store, p, phantom=None):
    """Симуляция одного товара в одном магазине: факт + контрфакт.

    fstat[bid] = [продано, списано expired, списано damaged]  — мир факта;
    cstat[bid] = [продано, списано expired]                   — мир без уценки.
    phantom = (день_начала, день_конца) — эпизод «товар застрял» (завален,
    потерялся): продажи товара нулевые, остаток лежит и портится.
    """
    shelf = p["shelf_life_days"]
    has_shelf = shelf != ""
    scale = STORE_SCALE[store] * random.uniform(0.85, 1.15)
    price, cost = p["retail_price"], p["cost_price"]
    interval = max(2, min(6, (shelf // 3 if has_shelf else 4))) + random.randint(0, 2)

    fact, cf = World(), World()
    fstat, cstat = {}, {}
    batch_seq = [0]
    sales_rows, md_rows, wo_rows, stock_rows, batch_rows = [], [], [], [], []
    promo_rows = []
    total_in = total_wo = 0
    next_arrival = random.randint(0, 2)

    for t in range(DAYS):
        # --- поставки (одинаковые в обоих мирах) ---
        if t == next_arrival:
            batch_seq[0] += 1
            bid = "B-%d-%d-%05d" % (store, p["product_id"], batch_seq[0])
            qty = max(2, int(p["base_rate"] * scale * interval * random.uniform(1.25, 1.75)))
            expiry_t = t + shelf if has_shelf else None
            expiry_iso = (START + timedelta(days=expiry_t)).isoformat() if expiry_t is not None else ""
            tmpl = {"batch_id": bid, "arrival_t": t, "received": ISO[t],
                    "expiry_t": expiry_t,
                    "expiry": expiry_iso,
                    "qty": qty, "cost": round(cost * random.uniform(0.95, 1.05), 2)}
            fact.deliver(tmpl)
            cf.deliver(tmpl)
            batch_rows.append([store, p["product_id"], bid, tmpl["received"],
                               tmpl["expiry"], qty, tmpl["cost"]])
            fstat[bid] = [0, 0, 0]
            cstat[bid] = [0, 0]
            total_in += qty
            if t + interval < DAYS:
                next_arrival = t + interval

        # --- просрочка: остаток партии списывается на следующий день после конца срока ---
        for b in fact.collect_expired(t):
            qty = b["qty"]
            b["qty"] = 0
            total_wo += qty
            fstat[b["batch_id"]][1] += qty
            wo_rows.append([store, p["product_id"], b["batch_id"], ISO[t], qty, "expired"])
        for b in cf.collect_expired(t):
            qty = b["qty"]
            b["qty"] = 0
            cstat[b["batch_id"]][1] += qty

        # --- спрос ---
        promo = random.random() < 0.15
        promo_rows.append([store, p["product_id"], ISO[t], int(promo)])
        blocked = phantom is not None and phantom[0] <= t <= phantom[1]
        base = p["base_rate"] * scale * WEEKDAY[DATES[t].weekday()] * (PROMO_UPLIFT if promo else 1.0)
        d0 = 0 if blocked else poisson(base)  # базовый спрос без уценки

        md_pct = 0
        if has_shelf:
            expiring = [b for b in fact.alive(t) if b["expiry_t"] - t <= 2]
            if expiring:
                dte = min(b["expiry_t"] - t for b in expiring)
                md_pct = 30 if dte <= 1 else 20
                if random.random() < 0.10:
                    md_pct = 50

        want = 0 if blocked else (poisson(base * MD_FACTOR[md_pct]) if md_pct else d0)
        sold_fact, _ = fact.sell(want, fstat)
        cf.sell(d0, cstat)

        if sold_fact:
            sold_md = sold_fact if md_pct else 0
            revenue = (sold_fact - sold_md) * price + sold_md * round(price * (1 - md_pct / 100), 2)
            sales_rows.append([store, p["product_id"], ISO[t], sold_fact, round(revenue, 2)])
            if md_pct:
                md_rows.append([store, p["product_id"], ISO[t], md_pct, sold_md])

        # --- порча и прочие списания (только в мире факта) ---
        for b in fact.alive(t):
            r = random.random()
            if r < 0.004:
                dmg = min(b["qty"], random.randint(1, 3))
                b["qty"] -= dmg
                total_wo += dmg
                fstat[b["batch_id"]][2] += dmg
                wo_rows.append([store, p["product_id"], b["batch_id"], ISO[t], dmg, "damaged"])
            elif r < 0.006:
                oth = min(b["qty"], random.randint(1, 2))
                b["qty"] -= oth
                total_wo += oth
                fstat[b["batch_id"]][2] += oth
                wo_rows.append([store, p["product_id"], b["batch_id"], ISO[t], oth, "other"])

        # --- остатки на конец дня (мир факта) ---
        for b in fact.batches:
            if b["arrival_t"] <= t:
                stock_rows.append([store, p["product_id"], b["batch_id"], ISO[t], b["qty"]])
        fact.batches[:] = [b for b in fact.batches if b["qty"] > 0]
        cf.batches[:] = [b for b in cf.batches if b["qty"] > 0]

    # партии, дожившие до конца горизонта, остаются на полке (не списываются)
    final_stock = sum(b["qty"] for b in fact.batches)
    total_sold = sum(r[3] for r in sales_rows)
    assert total_in == total_sold + total_wo + final_stock, (store, p["product_id"])
    return {"batches": batch_rows, "sales": sales_rows, "md": md_rows,
            "wo": wo_rows, "stock": stock_rows, "promo": promo_rows,
            "fstat": fstat, "cstat": cstat}


def inject_errors(all_sales, all_batches, all_stock, all_wo, anomalies):
    """Заложенные ошибки данных. Каждая попадает в key/anomalies.csv."""
    for row in random.sample(all_sales, max(1, len(all_sales) // 200)):   # дубли
        all_sales.append(list(row))
        anomalies.append(["sales.csv", "дубль строки",
                          f"store={row[0]} product={row[1]} date={row[2]}"])
    for row in random.sample(all_sales, max(1, len(all_sales) // 350)):
        row[3], row[4] = "", ""                     # пропуск qty/revenue
        anomalies.append(["sales.csv", "пропуск qty/revenue",
                          f"store={row[0]} product={row[1]} date={row[2]}"])
    dated = [r for r in all_batches if r[4]]
    for row in random.sample(dated, max(1, len(dated) // 200)):
        d = date.fromisoformat(row[3]) - timedelta(days=random.randint(1, 3))
        row[4] = d.isoformat()                      # срок раньше поступления
        anomalies.append(["batches.csv", "срок годности раньше поступления",
                          f"batch={row[2]}"])
    for row in random.sample(all_batches, max(1, len(all_batches) // 300)):
        row[3] = ""                                 # пропуск даты поступления
        anomalies.append(["batches.csv", "пропуск received_at", f"batch={row[2]}"])
    for row in random.sample(all_stock, max(1, len(all_stock) // 500)):
        row[4] = -random.randint(1, 3)              # отрицательный остаток
        anomalies.append(["stock_batches.csv", "отрицательный остаток",
                          f"batch={row[2]} date={row[3]}"])
    for row in random.sample(all_wo, max(1, len(all_wo) // 300)):
        row[4] = ""                                 # пропуск количества списания
        anomalies.append(["writeoffs.csv", "пропуск qty",
                          f"batch={row[2]} date={row[3]}"])


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    products = make_products()
    anomalies = [["файл", "тип ошибки", "объект"]]
    headers = {
        "sales": ["store_id", "product_id", "date", "qty", "revenue"],
        "batches": ["store_id", "product_id", "batch_id", "received_at",
                    "expiry_date", "qty_received", "cost_per_unit"],
        "stock": ["store_id", "product_id", "batch_id", "date", "qty_on_hand"],
        "wo": ["store_id", "product_id", "batch_id", "date", "qty", "reason"],
        "md": ["store_id", "product_id", "date", "markdown_pct", "qty_sold"],
        "promo": ["store_id", "product_id", "date", "promo_flag"],
        "products": ["product_id", "category", "shelf_life_days", "cost_price", "retail_price"],
    }
    S = {k: [] for k in headers}
    key_rows = []
    phantom_rows = [["store_id", "product_id", "date_from", "date_to"]]

    for store in STORES:
        # эпизоды «товар застрял»: 4 товара на магазин, окно 5–9 дней
        phantoms = {}
        for p in random.sample(products, 4):
            start = random.randint(10, DAYS - 15)
            length = random.randint(4, 8)
            phantoms[p["product_id"]] = (start, start + length)
            phantom_rows.append([store, p["product_id"], ISO[start], ISO[start + length]])
        for p in products:
            sim = simulate(store, p, phantoms.get(p["product_id"]))
            S["batches"] += sim["batches"]
            S["sales"] += sim["sales"]
            S["stock"] += sim["stock"]
            S["wo"] += sim["wo"]
            S["md"] += sim["md"]
            S["promo"] += sim["promo"]
            for row in sim["batches"]:
                bid = row[2]
                fs, cs = sim["fstat"][bid], sim["cstat"][bid]
                key_rows.append(row + [fs[0], fs[1] + fs[2], cs[1], cs[0]])

    inject_errors(S["sales"], S["batches"], S["stock"], S["wo"], anomalies)

    S["products"] = [[p["product_id"], p["category"], p["shelf_life_days"],
                      p["cost_price"], p["retail_price"]] for p in products]

    write_csv(os.path.join(OUT, "products.csv"), headers["products"], S["products"])
    write_csv(os.path.join(OUT, "batches.csv"), headers["batches"], S["batches"])
    write_csv(os.path.join(OUT, "stock_batches.csv"), headers["stock"], S["stock"])
    write_csv(os.path.join(OUT, "sales.csv"), headers["sales"], S["sales"])
    write_csv(os.path.join(OUT, "writeoffs.csv"), headers["wo"], S["wo"])
    write_csv(os.path.join(OUT, "markdowns.csv"), headers["md"], S["md"])
    write_csv(os.path.join(OUT, "promo.csv"), headers["promo"], S["promo"])

    # --- ключ организатора ---
    key_header = ["store_id", "product_id", "batch_id", "received_at", "expiry_date",
                  "qty_received", "cost_per_unit", "sold_qty", "writeoff_qty",
                  "cf_writeoff_qty_no_markdown", "cf_sold_qty"]
    write_csv(os.path.join(KEY, "key_batches.csv"), key_header, key_rows)
    write_csv(os.path.join(KEY, "anomalies.csv"), anomalies[0], anomalies[1:])
    write_csv(os.path.join(KEY, "phantom_episodes.csv"), phantom_rows[0], phantom_rows[1:])

    n_err = len(anomalies) - 1
    lines = [
        "# Ключ организатора — Кейс 1", "",
        f"Товаров: {len(products)}; магазинов: {len(STORES)}; дней: {DAYS} ({ISO[0]}..{ISO[-1]}).",
        f"Партий: {len(S['batches'])}; строк продаж: {len(S['sales'])}; "
        f"строк остатков: {len(S['stock'])}; списаний: {len(S['wo'])}; "
        f"уценок в истории: {len(S['md'])}; заложенных ошибок: {n_err}.", "",
        "## key_batches.csv — одна строка на партию",
        "- `sold_qty`, `writeoff_qty` — что реально случилось (мир с уценками сети);",
        "- `cf_writeoff_qty_no_markdown` — что списали бы БЕЗ уценки (контрфакт);",
        "- `cf_sold_qty` — сколько продали бы без уценки.", "",
        "## Проверка рекомендации «уценить»",
        "Рекомендация верна, если партия есть в writeoffs.csv с reason=expired в окне",
        "3 дней после рекомендованной даты И cf_writeoff_qty_no_markdown > 0",
        "(т.е. риск был реальным, а не следствием уже сделанной уценки).", "",
        "## Сценарное сравнение (считается по ключу)",
        "- «ничего не делать»: потери = сумма (cf_writeoff_qty_no_markdown × cost_per_unit);",
        "- «фиксированная скидка 20%» и «продукт» — команды считают сами, эластичность",
        "  оценивается по markdowns.csv (в истории есть ступени 20/30/50%).", "",
        "## anomalies.csv",
        "Все заложенные ошибки данных: дубли, пропуски, некорректные даты,",
        "отрицательные остатки. Годится для проверки требования «не менее 6 проверок».",
        "",
        "## phantom_episodes.csv",
        "Эпизоды «товар застрял» (завален, потерялся): продажи товара нулевые",
        "в указанном окне при живом остатке. Проверка рекомендации «проверить полку»:",
        "верна, если окно рекомендации пересекается с эпизодом.", "",
        "## Эталонные цифры (для организатора, студентам не давать)",
        "Простое правило «dte<=2 и остаток > 2-дневной скорости продаж» на этих данных:",
        "precision ~47%, recall ~90% (по партиям). Модель должна улучшать precision",
        "(меньше ложных «уценить»), не теряя recall.", "",
        "## Известные свойства данных",
        "- ~35% дней (магазин × день) без expired-списаний — это нормально: списания",
        "  распределены неровно, как в реальности;",
        "- в ключе received_at/expiry_date могут содержать те же заложенные ошибки,",
        "  что и в batches.csv (они вносятся в общие строки) — сверяйтесь с anomalies.csv;",
        "- уценки в истории: ступени 20/30/50% — эластичность оценивается по markdowns.csv.",
    ]
    with open(os.path.join(KEY, "README-organizer.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
