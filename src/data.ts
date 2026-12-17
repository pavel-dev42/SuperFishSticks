interface TableInfo {
  columns: string[];
  count: number;
  choices: Record<string, string[]>;
}

export type TableId = "batches" | "markdowns" | "products" | "promo" | "sales" |
  "stock_batches" | "writeoffs" | "data_4" | "key_batches" | "phantom_episodes";
export const catalog: Record<TableId, TableInfo> =
  JSON.parse(document.getElementById("catalog")!.textContent!);
export type Value = string | number | null;
export type Row = Value[];
export type Page = { rows: Row[]; total: number };

const labels: Record<string, string> = {
  store_id: "Магазин",
  product_id: "Товар",
  batch_id: "Номер партии",
  received_at: "Поступление",
  expiry_date: "Годен до",
  qty_received: "Принято, шт.",
  cost_per_unit: "Себест., ₽/шт.",
  date: "Дата",
  markdown_pct: "Уценка",
  qty_sold: "Продано, шт.",
  category: "Категория",
  shelf_life_days: "Срок годности, дн.",
  cost_price: "Себестоимость, ₽",
  retail_price: "Цена на полке, ₽",
  promo_flag: "Акция",
  qty: "Количество, шт.",
  revenue: "Выручка, ₽",
  qty_on_hand: "Остаток, шт.",
  reason: "Причина",
  sold_qty: "Продано, шт.",
  writeoff_qty: "Списано, шт.",
  cf_writeoff_qty_no_markdown: "Списано без уценки, шт.",
  cf_sold_qty: "Продано без уценки, шт.",
  date_from: "Начало",
  date_to: "Конец",
  ostatok: "Остаток, шт.",
  total_quantity: "Продажи за день, шт.",
  sales_7d: "Продажи за 7 дн.",
  sales_14d: "Продажи за 14 дн.",
  srok_godnosti: "Срок годности, дн.",
  days_to_expiry: "До истечения, дн.",
  diff_to_received: "С поступления, дн.",
  sales_rate: "Темп продаж, шт./дн.",
  stock_have_day: "Запас, дн.",
  sold_products: "Продано, шт.",
  share_sold_products: "Доля проданного",
};

const reasons: Record<string, string> = {
  expired: "Истёк срок",
  damaged: "Повреждение",
  other: "Другое",
};
export const titleFor = (field: string) => labels[field] ?? field;
export const isPrice = (key: string) =>
  ["cost_per_unit", "cost_price", "retail_price", "revenue"].includes(key);
export const isDate = (key: string) =>
  ["date", "received_at", "expiry_date", "date_from", "date_to"].includes(key);
export const isNumeric = (key: string) =>
  !isDate(key) && !["category", "batch_id", "reason", "promo_flag"].includes(key);

const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const currency = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 2 });
export const count = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");

export function format(field: string, value: Value): string {
  if (value === null) return "—";
  if (value === "inf" || value === "-inf") return value === "inf" ? "∞" : "−∞";
  if (isDate(field) && typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value))
    return value.split("-").reverse().join(".");
  if (field === "reason") return reasons[value] ?? String(value);
  if (field === "promo_flag") return Number(value) ? "Да" : "Нет";
  if (typeof value !== "number" || field.endsWith("_id")) return String(value);

  if (field === "markdown_pct") return value + "%";
  if (field === "share_sold_products") return percent.format(value);
  if (isPrice(field)) return currency.format(value);
  return decimal.format(value);
}

export type Sort = { index: number; ascending: boolean };
export type Filters = Record<string, string>;

export function tableURL(id: TableId, filters: Filters, search: string, sort: Sort | null,
  options: { page: number; size: number } | { columns: string[] }) {
  const params = new URLSearchParams();
  if (search.trim()) params.set("q", search.trim());
  if (sort) {
    params.set("sort", catalog[id].columns[sort.index]);
    params.set("order", sort.ascending ? "asc" : "desc");
  }
  for (const [field, value] of Object.entries(filters)) {
    if (value) {
      const raw = field.startsWith("share_sold_products:") ? String(Number(value) / 100) : value;
      params.set("filter." + field, raw);
    }
  }
  const base = "/api/tables/" + id + "/";
  if ("columns" in options) {
    for (const field of options.columns) params.append("column", field);
    return base + "export/?" + params;
  }
  params.set("page", String(options.page));
  params.set("size", String(options.size));
  return base + "?" + params;
}
