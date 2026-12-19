import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Check, ChevronLeft, ChevronRight, Download, Printer, RefreshCw, Search, Upload } from "lucide-react";
import { Warehouse } from "./Warehouse";

export type MvpId = "mvp_seller" | "mvp_overview" | "mvp_recommendations" | "mvp_models" |
  "mvp_scenarios" | "mvp_weekly" | "mvp_future" | "mvp_checks" | "mvp_upload" | "mvp_logs";

const intFmt = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const numFmt = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const pctFmt = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });
const pct2Fmt = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 2 });

type Num = number | null | undefined;

function isNum(v: Num): v is number {
  return typeof v === "number" && Number.isFinite(v);
}
const fmtInt = (v: Num) => isNum(v) ? intFmt.format(v) : "—";
const fmtNum = (v: Num) => isNum(v) ? numFmt.format(v) : "—";
const fmtPct = (v: Num) => isNum(v) ? pctFmt.format(v) : "—";
const fmtPct2 = (v: Num) => isNum(v) ? pct2Fmt.format(v) : "—";
const fmtMoney = (v: Num) => isNum(v)
  ? new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(v) + "\u00a0₽" : "—";
const fmtMoneySigned = (v: Num) => {
  if (!isNum(v)) return "—";
  const sign = v > 0 ? "+" : v < 0 ? "−" : "";
  return sign + fmtMoney(Math.abs(v));
};
const fmtDate = (s: string | null | undefined) => {
  if (!s) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  return m ? `${m[3]}.${m[2]}.${m[1]}` : s;
};

function useApi<T>(url: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetch(url, { signal: controller.signal })
      .then(async response => {
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.error || ("Ошибка " + response.status));
        return payload as T;
      })
      .then(payload => {
        if (!controller.signal.aborted) { setData(payload); setLoading(false); }
      })
      .catch(err => {
        if (!controller.signal.aborted && (err as Error).name !== "AbortError") {
          setError((err as Error).message || "Не удалось загрузить данные");
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [url]);
  return { data, error, loading };
}

function Intro({ tag, title, children }: { tag: string; title: string; children?: ReactNode }) {
  return (
    <div className="intro">
      <div className="intro-inner">
        <div className="tagline"><i />{tag}</div>
        <h1 className={title.length > 10 ? "long" : ""}>{title}</h1>
        {children && <div className="metadata">{children}</div>}
      </div>
      <Warehouse />
    </div>
  );
}

function Meta({ label, value }: { label: string; value: ReactNode }) {
  return <span><b>{label}</b> {value}</span>;
}

function Loading({ loading, error }: { loading: boolean; error: string | null }) {
  if (error) {
    return (
      <div className="mvp-panel mvp-message">
        <strong>Данные недоступны</strong>
        <p>{error}</p>
        <p>Запустите пайплайн <code>python -m src.pipeline</code> из корня проекта и обновите страницу.</p>
      </div>
    );
  }
  if (loading) return <div className="mvp-panel mvp-message">Загрузка…</div>;
  return null;
}

function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "good" | "bad" | "accent" }) {
  return (
    <div className={"mvp-stat" + (tone ? " " + tone : "")}>
      <div className="mvp-stat-label">{label}</div>
      <div className="mvp-stat-value">{value}</div>
      {hint && <div className="mvp-stat-hint">{hint}</div>}
    </div>
  );
}

/* ============================ ОБЗОР ============================ */

type Overview = {
  summary: {
    final_model: string;
    final_kind: string;
    prob_threshold: number;
    uplift: Record<string, number>;
    metrics_validation: Record<string, number>;
    baseline_params: Record<string, number>;
  };
  kpi: Record<string, number | string | null>;
  stores: number[];
  days: { day_num: number; date: string; split: string }[];
  actions: { action: string; count: number }[];
};

function OverviewPage() {
  const { data, error, loading } = useApi<Overview>("/api/mvp/overview/");
  const k = data?.kpi;
  return (
    <main>
      <Intro tag="mvp · обзор" title="Прогноз списаний">
        <Meta label="Магазинов" value={data ? data.stores.length : "—"} />
        <Meta label="Дней с рекомендациями" value={data ? data.days.length : "—"} />
        <Meta label="Финальная модель" value={data ? String(data.summary.final_model) : "—"} />
      </Intro>
      <Loading loading={loading} error={error} />
      {data && k && (
        <div className="mvp-scroll">
          <section className="mvp-kpis">
            <Stat label="Precision@20" value={fmtPct(k.precision_at_20 as Num)} hint="валидация, дни 61–72" tone="accent" />
            <Stat label="Recall@20" value={fmtPct(k.recall_at_20 as Num)} hint={"положительных классов: " + fmtInt(k.n_positive_validation as Num)} />
            <Stat label="F1@20" value={fmtPct(k.f1_at_20 as Num)} />
            <Stat label="Нетто-маржа топ-20" value={fmtMoney(k.saved_margin_top20 as Num)} hint="валовая маржа минус потери от ложных" tone={(k.saved_margin_top20 as number) >= 0 ? "good" : "bad"} />
            <Stat label="Эффект сценария C" value={fmtMoneySigned(k.net_effect_c as Num)} hint="против «ничего не делаем»" tone={(k.net_effect_c as number) >= 0 ? "good" : "bad"} />
            <Stat label="Рекомендаций" value={fmtInt(k.total_recommendations as Num)} hint={`валидация: ${fmtInt(k.n_recommended_validation as Num)}, holdout: ${fmtInt(k.holdout_recommendations as Num)}`} />
          </section>

          <div className="mvp-grid-2">
            <section className="mvp-panel">
              <h2>Что делает продукт</h2>
              <ol className="mvp-steps">
                <li><b>Читает данные до дня D.</b> Остатки партий, продажи, промо, уценки, списания и сроки годности.</li>
                <li><b>Оценивает риск.</b> Модель {String(k.final_model)} с калибровкой и порогом p ≥ {fmtNum(data.summary.prob_threshold)} считает вероятность списания партии в окне D+1…D+3.</li>
                <li><b>Выдаёт до 20 действий на магазин-день.</b> «Уценить на 20/30/50%», «Проверить полку» или «Не трогать»; сортировка по ожидаемым потерям.</li>
                <li><b>Объясняет решение.</b> Причина одним предложением: срок, скорость продаж, покрытие остатка и излишек.</li>
              </ol>
              <div className="mvp-links">
                <a className="eu-btn" data-variant="primary" href="#mvp_recommendations">Открыть рекомендации</a>
                <a className="eu-btn" href="#mvp_models">Сравнение моделей</a>
                <a className="eu-btn" href="#mvp_scenarios">Сценарии A/B/C</a>
                <a className="eu-btn" href="#mvp_future">Прогноз 91–105</a>
              </div>
            </section>

            <section className="mvp-panel">
              <h2>Ключевые допущения</h2>
              <ul className="mvp-list">
                <li>Train — дни ≤ 57, валидация — 61–72, holdout — 76–90 (ответы не используются).</li>
                <li>Метка — <code>expired</code>-списание в окне D+1…D+3; <code>damaged</code>/<code>other</code> не входят.</li>
                <li>Продажи в <code>sales.csv</code> даны по товару; распределение по партиям — FIFO/FEFO.</li>
                <li>Партии без срока или с недостоверным сроком никогда не получают «Уценить».</li>
                <li>Повторная уценка той же/большей глубины не рекомендуется; более глубокая — эскалация.</li>
                <li>Эффект уценки оценён по истории: 20% → ×{fmtNum(data.summary.uplift["20"])}, 30% → ×{fmtNum(data.summary.uplift["30"])}, 50% → ×{fmtNum(data.summary.uplift["50"])}.</li>
              </ul>
              <div className="mvp-links">
                <a className="eu-btn" href="#mvp_checks">Проверки качества</a>
                <a className="eu-btn" href="#mvp_weekly">Недельный прогноз</a>
              </div>
            </section>
          </div>

          <section className="mvp-panel">
            <h2>Структура рекомендаций</h2>
            <div className="mvp-chips">
              {data.actions.map(item => (
                <div className="mvp-chip" key={item.action}>
                  <span className={"mvp-action " + (item.action === "Проверить полку" ? "shelf" : "markdown")}>{item.action}</span>
                  <b>{fmtInt(item.count)}</b>
                </div>
              ))}
            </div>
            <p className="mvp-note">
              Периоды: валидация — дни {data.days.filter(d => d.split === "validation")[0]?.day_num}–{data.days.filter(d => d.split === "validation").slice(-1)[0]?.day_num},
              holdout — дни {data.days.filter(d => d.split === "holdout")[0]?.day_num}–{data.days.filter(d => d.split === "holdout").slice(-1)[0]?.day_num}.
              Для holdout метки не раскрываются и не использовались при настройке.
            </p>
          </section>
        </div>
      )}
    </main>
  );
}

/* ============================ РЕКОМЕНДАЦИИ ============================ */

type RecRow = {
  store_id: number;
  product_id: number;
  batch_id: string;
  category: string;
  date: string;
  day_num: number;
  qty_on_hand: number;
  risk_prob: number;
  expected_loss: number;
  action: string;
  discount_pct: number;
  reason: string;
  rank_in_store_day: number;
  days_to_expiry: number | null;
  sales_rate: number | null;
  excess_units: number | null;
  unit_cost: number | null;
  label_validation_only: number | null;
  is_markdown_rec: number;
  is_shelf_rec: number;
};

type RecResponse = {
  rows: RecRow[];
  total: number;
  page: number;
  size: number;
  last_page: number;
  summary: {
    markdown: number;
    shelf: number;
    validation_total: number;
    validation_true: number;
    validation_false: number;
    expected_loss_sum: number;
    qty_on_hand_sum: number;
    is_holdout: boolean;
  };
};

function RecommendationsPage() {
  const overview = useApi<Overview>("/api/mvp/overview/");
  const [store, setStore] = useState("101");
  const [day, setDay] = useState("68");
  const [action, setAction] = useState("");
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), 220);
    return () => clearTimeout(timer);
  }, [query]);

  const params = new URLSearchParams();
  if (store) params.set("store_id", store);
  if (day) params.set("day_num", day);
  if (action) params.set("action", action);
  if (debounced) params.set("q", debounced);
  params.set("page", String(page));
  params.set("size", String(size));
  const api = "/api/mvp/recommendations/?" + params.toString();
  const exportParams = new URLSearchParams(params);
  exportParams.delete("page");
  exportParams.delete("size");
  const exportUrl = "/api/mvp/recommendations/export/?" + exportParams.toString();
  const { data, error, loading } = useApi<RecResponse>(api);

  useEffect(() => { setPage(1); }, [store, day, action, debounced, size]);

  const days = overview.data?.days ?? [];
  const stores = overview.data?.stores ?? [];
  const selectedDay = days.find(d => String(d.day_num) === day);
  const s = data?.summary;
  const isValidation = selectedDay ? selectedDay.split === "validation" : !(Number(day) >= 76);

  return (
    <main>
      <Intro tag="mvp · рекомендации" title="Рекомендации">
        <Meta label="Магазин" value={store || "все"} />
        <Meta label="День" value={day ? `${day} · ${fmtDate(selectedDay?.date)}` : "все"} />
        <Meta label="Режим" value={isValidation ? "валидация" : "holdout"} />
      </Intro>

      <div className="mvp-panel data-panel">
        <div className="tools mvp-tools">
          <div className="mvp-filters">
            <label>Магазин
              <span className="select-wrap">
                <select value={store} onChange={e => setStore(e.target.value)} aria-label="Магазин">
                  <option value="">Все</option>
                  {stores.map(id => <option key={id} value={id}>{id}</option>)}
                </select>
              </span>
            </label>
            <label>День
              <span className="select-wrap">
                <select value={day} onChange={e => setDay(e.target.value)} aria-label="День">
                  <option value="">Все</option>
                  {days.map(d => (
                    <option key={d.day_num} value={d.day_num}>
                      {d.day_num} · {fmtDate(d.date)}{d.split === "holdout" ? " (holdout)" : ""}
                    </option>
                  ))}
                </select>
              </span>
            </label>
            <label>Действие
              <span className="select-wrap">
                <select value={action} onChange={e => setAction(e.target.value)} aria-label="Действие">
                  <option value="">Все</option>
                  <option value="markdown">Уценить</option>
                  <option value="shelf">Проверить полку</option>
                </select>
              </span>
            </label>
          </div>
          <div className="actions">
            <label className="mvp-search">
              <Search size={16} />
              <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Партия, категория, причина…" aria-label="Поиск по рекомендациям" />
            </label>
            <a className="eu-btn export" href={exportUrl} title="Скачать отфильтрованный CSV">
              <Download size={16} /><span>CSV</span>
            </a>
          </div>
        </div>

        {s && (
          <div className="mvp-rec-summary">
            <span><b>{fmtInt(data?.total)}</b> позиций</span>
            <span className="mvp-sep">Уценить: <b>{fmtInt(s.markdown)}</b></span>
            <span>Проверить полку: <b>{fmtInt(s.shelf)}</b></span>
            <span>Остаток: <b>{fmtInt(s.qty_on_hand_sum)} шт.</b></span>
            <span>Ожидаемые потери: <b>{fmtMoney(s.expected_loss_sum)}</b></span>
            {s.validation_total > 0 && (
              <span className="mvp-sep">Факт валидации: <b className="good-text">{fmtInt(s.validation_true)} верных</b>, <b className="bad-text">{fmtInt(s.validation_false)} ложных</b></span>
            )}
            {s.is_holdout && <span className="mvp-holdout">Holdout: ответы не раскрываются</span>}
          </div>
        )}

        <div className="mvp-table-wrap">
          {error && <div className="mvp-message"><strong>Данные недоступны</strong><p>{error}</p></div>}
          {!error && loading && !data && <div className="mvp-message">Загрузка…</div>}
          {data && (
            <table className="mvp-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Магазин</th>
                  <th>День / дата</th>
                  <th>Товар</th>
                  <th>Партия</th>
                  <th>Категория</th>
                  <th className="num">Остаток</th>
                  <th className="num">Срок, дн.</th>
                  <th className="num">Риск</th>
                  <th className="num">Ожид. потери</th>
                  <th>Действие</th>
                  <th>Причина</th>
                  <th>Факт</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map(row => (
                  <tr key={row.batch_id + row.day_num}>
                    <td className="muted">{row.rank_in_store_day}</td>
                    <td><span className="store">{row.store_id}</span></td>
                    <td className="nowrap">{row.day_num}<br /><small className="muted">{fmtDate(row.date)}</small></td>
                    <td className="mono">{row.product_id}</td>
                    <td><span className="batch mono">{row.batch_id}</span></td>
                    <td>{row.category}</td>
                    <td className="num mono">{fmtInt(row.qty_on_hand)}</td>
                    <td className="num mono">{row.days_to_expiry === null ? "—" : fmtInt(row.days_to_expiry)}</td>
                    <td className="num">
                      <span className="mvp-risk" title={`Вероятность списания: ${fmtPct(row.risk_prob)}`}>
                        <span className="mvp-risk-track"><span className="mvp-risk-fill" style={{ width: `${Math.round(Math.max(0, Math.min(1, row.risk_prob)) * 100)}%` }} /></span>
                        <b>{fmtPct(row.risk_prob)}</b>
                      </span>
                    </td>
                    <td className="num mono">{fmtMoney(row.expected_loss)}</td>
                    <td>
                      <span className={"mvp-action " + (row.is_shelf_rec ? "shelf" : "markdown")}>
                        {row.action}
                      </span>
                    </td>
                    <td className="reason">{row.reason}</td>
                    <td>
                      {row.label_validation_only === null || row.label_validation_only === undefined
                        ? <span className="muted">—</span>
                        : row.label_validation_only === 1
                          ? <span className="mvp-fact true">Списано</span>
                          : <span className="mvp-fact false">Продано</span>}
                    </td>
                  </tr>
                ))}
                {!data.rows.length && (
                  <tr><td colSpan={13} className="mvp-empty">Нет рекомендаций по выбранным фильтрам</td></tr>
                )}
              </tbody>
            </table>
          )}
        </div>

        {data && (
          <div className="pagination mvp-pagination">
            <span className="range">
              Показано <b>{data.total ? (data.page - 1) * data.size + 1 : 0}–{Math.min(data.page * data.size, data.total)}</b> из <b>{fmtInt(data.total)}</b>
            </span>
            <span className="page-size">
              <span>На странице</span>
              <span className="select-wrap">
                <select value={size} onChange={e => setSize(Number(e.target.value))} aria-label="Размер страницы">
                  {[10, 25, 50, 100].map(n => <option key={n} value={n}>{n}</option>)}
                </select>
              </span>
            </span>
            <span className="pages">
              <button type="button" disabled={data.page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))} aria-label="Предыдущая страница"><ChevronLeft size={16} /></button>
              <span>{data.page} / {data.last_page}</span>
              <button type="button" disabled={data.page >= data.last_page} onClick={() => setPage(p => Math.min(data.last_page, p + 1))} aria-label="Следующая страница"><ChevronRight size={16} /></button>
            </span>
          </div>
        )}
      </div>
    </main>
  );
}

/* ============================ МОДЕЛИ ============================ */

type ModelRow = {
  model: string;
  params: string;
  prob_threshold: number | null;
  precision_at_20: number | null;
  precision_at_fixed20: number | null;
  recall_at_20: number | null;
  f1_at_20: number | null;
  false_rec_share: number | null;
  saved_margin_top20: number | null;
  saved_gross_top20: number | null;
  false_loss_top20: number | null;
  coverage_short_expiry_all: number | null;
  n_recommended: number | null;
  n_markdown: number | null;
  brier: number | null;
  selected: boolean;
};

const MODEL_NAMES: Record<string, string> = {
  baseline_rule: "Baseline: правило",
  logreg_raw: "LogReg, raw",
  logreg_cal: "LogReg + isotonic",
  hgb_raw: "HGB, raw",
  hgb_cal: "HGB + isotonic",
};

function ModelsPage() {
  const { data, error, loading } = useApi<{ rows: ModelRow[]; selected: string; threshold: number; selection_rule: string }>("/api/mvp/models/");
  const best = data?.rows.find(r => r.selected);
  return (
    <main>
      <Intro tag="mvp · модели" title="Сравнение моделей">
        <Meta label="Выбрана" value={data ? MODEL_NAMES[data.selected] ?? data.selected : "—"} />
        <Meta label="Порог" value={data ? fmtNum(data.threshold) : "—"} />
        <Meta label="Период" value="валидация, дни 61–72" />
      </Intro>
      <Loading loading={loading} error={error} />
      {data && (
        <div className="mvp-scroll">
          <section className="mvp-kpis">
            <Stat label="Финальная модель" value={MODEL_NAMES[data.selected] ?? data.selected} hint={data.selected} tone="accent" />
            <Stat label="Порог вероятности" value={fmtNum(data.threshold)} hint="действие «уценить» при p ≥ порога" />
            <Stat label="Precision@20" value={fmtPct(best?.precision_at_20)} />
            <Stat label="Recall@20" value={fmtPct(best?.recall_at_20)} />
            <Stat label="F1@20" value={fmtPct(best?.f1_at_20)} />
            <Stat label="Нетто-маржа" value={fmtMoney(best?.saved_margin_top20)} tone={(best?.saved_margin_top20 ?? 0) >= 0 ? "good" : "bad"} />
          </section>

          <section className="mvp-panel">
            <h2>Precision@20 и Recall@20</h2>
            <div className="mvp-bars">
              {data.rows.map(row => (
                <div className={"mvp-bar-row" + (row.selected ? " selected" : "")} key={row.model}>
                  <div className="mvp-bar-name">
                    {MODEL_NAMES[row.model] ?? row.model}
                    {row.selected && <span className="mvp-badge">выбрана</span>}
                  </div>
                  <div className="mvp-bar-group">
                    <div className="mvp-bar-line">
                      <span className="mvp-bar-label">P@20</span>
                      <span className="mvp-bar-track"><span className="mvp-bar-fill precision" style={{ width: `${Math.round((row.precision_at_20 ?? 0) * 100)}%` }} /></span>
                      <b>{fmtPct(row.precision_at_20)}</b>
                    </div>
                    <div className="mvp-bar-line">
                      <span className="mvp-bar-label">R@20</span>
                      <span className="mvp-bar-track"><span className="mvp-bar-fill recall" style={{ width: `${Math.round((row.recall_at_20 ?? 0) * 100)}%` }} /></span>
                      <b>{fmtPct(row.recall_at_20)}</b>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="mvp-panel">
            <h2>Все метрики на валидации</h2>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr>
                    <th>Модель</th>
                    <th>Параметры</th>
                    <th className="num">Порог</th>
                    <th className="num">P@20</th>
                    <th className="num">P@20 ÷20</th>
                    <th className="num">R@20</th>
                    <th className="num">F1@20</th>
                    <th className="num">Доля ложных</th>
                    <th className="num">Валовая маржа</th>
                    <th className="num">Потери от ложных</th>
                    <th className="num">Нетто-маржа</th>
                    <th className="num">Покрытие</th>
                    <th className="num">Brier</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map(row => (
                    <tr key={row.model} className={row.selected ? "selected-row" : ""}>
                      <td>{MODEL_NAMES[row.model] ?? row.model}{row.selected && <span className="mvp-badge">выбрана</span>}</td>
                      <td className="mono small">{row.params}</td>
                      <td className="num mono">{row.prob_threshold === null ? "—" : fmtNum(row.prob_threshold)}</td>
                      <td className="num mono">{fmtPct2(row.precision_at_20)}</td>
                      <td className="num mono">{fmtPct2(row.precision_at_fixed20)}</td>
                      <td className="num mono">{fmtPct2(row.recall_at_20)}</td>
                      <td className="num mono">{fmtPct2(row.f1_at_20)}</td>
                      <td className="num mono">{fmtPct2(row.false_rec_share)}</td>
                      <td className="num mono">{fmtMoney(row.saved_gross_top20)}</td>
                      <td className="num mono">{fmtMoney(row.false_loss_top20)}</td>
                      <td className={"num mono " + ((row.saved_margin_top20 ?? 0) >= 0 ? "good-text" : "bad-text")}>{fmtMoney(row.saved_margin_top20)}</td>
                      <td className="num mono">{fmtPct2(row.coverage_short_expiry_all)}</td>
                      <td className="num mono">{fmtNum(row.brier)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mvp-note">
              Правило выбора: recall@20 ≥ 85% от лучшего, затем максимальный precision@20, затем сохранённая маржа.
              Порог действия «уценить» подбирается на валидации по F1@20. {data.selection_rule}
            </p>
          </section>
        </div>
      )}
    </main>
  );
}

/* ============================ СЦЕНАРИИ ============================ */

type ScenarioRow = {
  scenario: string;
  n_batches_recommended: number;
  n_true_risk: number | null;
  n_false: number | null;
  saved_margin: number;
  false_loss: number;
  net_effect_vs_A: number;
  loss_A_if_no_action: number | null;
};

function ScenariosPage() {
  const { data, error, loading } = useApi<{ rows: ScenarioRow[]; uplift: Record<string, number> }>("/api/mvp/scenarios/");
  return (
    <main>
      <Intro tag="mvp · сценарии" title="Сценарии A/B/C">
        <Meta label="Период" value="валидация, дни 61–72" />
        <Meta label="Единица" value="уникальные партии" />
      </Intro>
      <Loading loading={loading} error={error} />
      {data && (
        <div className="mvp-scroll">
          <section className="mvp-scenario-cards">
            {data.rows.map(row => {
              const letter = row.scenario.slice(0, 1);
              const isA = letter === "A";
              return (
                <div className={"mvp-scenario-card" + (row.net_effect_vs_A > 0 ? " good" : isA ? "" : " bad")} key={row.scenario}>
                  <div className="mvp-scenario-letter">{letter}</div>
                  <h3>{row.scenario.replace(/^[A-C]\.\s*/, "")}</h3>
                  <div className="mvp-scenario-main">
                    {isA ? fmtMoney(row.loss_A_if_no_action) : fmtMoneySigned(row.net_effect_vs_A)}
                  </div>
                  <div className="mvp-scenario-caption">
                    {isA ? "потери, если ничего не делать" : "чистый эффект против A"}
                  </div>
                  {!isA && (
                    <dl className="mvp-dl">
                      <div><dt>Партий</dt><dd>{fmtInt(row.n_batches_recommended)}</dd></div>
                      <div><dt>В риске</dt><dd>{fmtInt(row.n_true_risk)}</dd></div>
                      <div><dt>Ложных</dt><dd>{fmtInt(row.n_false)}</dd></div>
                      <div><dt>Сохранённая маржа</dt><dd>{fmtMoney(row.saved_margin)}</dd></div>
                      <div><dt>Потери от ложных</dt><dd>{fmtMoney(row.false_loss)}</dd></div>
                    </dl>
                  )}
                </div>
              );
            })}
          </section>

          <section className="mvp-panel">
            <h2>Детализация сценариев</h2>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr>
                    <th>Сценарий</th>
                    <th className="num">Партий</th>
                    <th className="num">В риске</th>
                    <th className="num">Ложных</th>
                    <th className="num">Сохранённая маржа</th>
                    <th className="num">Потери от ложных</th>
                    <th className="num">Чистый эффект vs A</th>
                    <th className="num">Потери A</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map(row => (
                    <tr key={row.scenario}>
                      <td>{row.scenario}</td>
                      <td className="num mono">{fmtInt(row.n_batches_recommended)}</td>
                      <td className="num mono">{fmtInt(row.n_true_risk)}</td>
                      <td className="num mono">{fmtInt(row.n_false)}</td>
                      <td className="num mono">{fmtMoney(row.saved_margin)}</td>
                      <td className="num mono">{fmtMoney(row.false_loss)}</td>
                      <td className={"num mono " + (row.net_effect_vs_A > 0 ? "good-text" : row.net_effect_vs_A < 0 ? "bad-text" : "")}>{fmtMoneySigned(row.net_effect_vs_A)}</td>
                      <td className="num mono">{fmtMoney(row.loss_A_if_no_action)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="mvp-grid-2">
            <section className="mvp-panel">
              <h2>Эластичность спроса по истории</h2>
              <div className="mvp-chips">
                {["20", "30", "50"].map(p => (
                  <div className="mvp-chip" key={p}>
                    <span>Уценка {p}%</span><b>×{fmtNum(data.uplift[p])}</b>
                  </div>
                ))}
                <div className="mvp-chip"><span>Промо без уценки</span><b>×{fmtNum(data.uplift.promo_multiplier)}</b></div>
              </div>
              <p className="mvp-note">
                Медиана отношений средних продаж в дни уценки к обычным дням внутри пары «магазин–товар», только дни ≤ 60.
                Пар для оценки: 20% — {fmtInt(data.uplift.n_pairs_20)}, 30% — {fmtInt(data.uplift.n_pairs_30)}, 50% — {fmtInt(data.uplift.n_pairs_50)}.
              </p>
            </section>
            <section className="mvp-panel">
              <h2>Допущения расчёта</h2>
              <ul className="mvp-list">
                <li>Спрос без скидки на остаток срока = темп продаж × дни до конца срока.</li>
                <li>При скидке спрос умножается на множитель из истории; дополнительные штуки ограничены избытком остатка.</li>
                <li>Сохранённая маржа = дополнительные штуки × цена × (1 − скидка).</li>
                <li>Ложное срабатывание: скидка отдана на штуках, которые продались бы и без неё.</li>
                <li>Сценарий — оценка «что было бы, если»; реальная уценка изменила бы исход, эффект взят из истории, а не из эксперимента.</li>
              </ul>
            </section>
          </div>
        </div>
      )}
    </main>
  );
}

/* ============================ НЕДЕЛЬНЫЙ ПРОГНОЗ ============================ */

type WeeklySummary = {
  n_store_category_days: number;
  forecast_total: number;
  fact_total: number;
  mae: number;
  corr: number;
  note: string;
};
type WeeklyRow = {
  store_id: number;
  category: string;
  day_num: number;
  expected_loss_week: number;
  n_batches: number;
  expected_units_week: number;
  fact_loss: number | null;
};
type WeeklyResponse = {
  summary: WeeklySummary[];
  rows: WeeklyRow[];
  stores: number[];
  categories: string[];
  days: number[];
};

function WeeklyPage() {
  const [store, setStore] = useState("");
  const [day, setDay] = useState("68");
  const [category, setCategory] = useState("");
  const params = new URLSearchParams();
  if (store) params.set("store_id", store);
  if (day) params.set("day_num", day);
  if (category) params.set("category", category);
  const { data, error, loading } = useApi<WeeklyResponse>("/api/mvp/weekly/?" + params.toString());
  const summary = data?.summary[0];
  return (
    <main>
      <Intro tag="mvp · недельный прогноз" title="Недельный прогноз">
        <Meta label="Горизонт" value="D+1…D+7" />
        <Meta label="Проверка" value="дни 61–68, факт до 75" />
        <Meta label="День выбран" value={day || "все"} />
      </Intro>
      <Loading loading={loading} error={error} />
      {data && summary && (
        <div className="mvp-scroll">
          <section className="mvp-kpis">
            <Stat label="Прогноз потерь" value={fmtMoney(summary.forecast_total)} hint={`${fmtInt(summary.n_store_category_days)} магазино-категорио-дней`} tone="accent" />
            <Stat label="Факт потерь" value={fmtMoney(summary.fact_total)} hint="expired-списания за окно 7 дней" />
            <Stat label="MAE" value={fmtMoney(summary.mae)} hint="средняя абсолютная ошибка" />
            <Stat label="Корреляция" value={fmtNum(summary.corr)} hint="прогноз vs факт" />
            <Stat label="Позиций в выборке" value={fmtInt(data.rows.length)} hint="по фильтрам ниже" />
          </section>

          <div className="mvp-panel data-panel">
            <div className="tools mvp-tools">
              <div className="mvp-filters">
                <label>Магазин
                  <span className="select-wrap">
                    <select value={store} onChange={e => setStore(e.target.value)} aria-label="Магазин">
                      <option value="">Все</option>
                      {data.stores.map(id => <option key={id} value={id}>{id}</option>)}
                    </select>
                  </span>
                </label>
                <label>День
                  <span className="select-wrap">
                    <select value={day} onChange={e => setDay(e.target.value)} aria-label="День">
                      <option value="">Все</option>
                      {data.days.map(d => (
                        <option key={d} value={d}>{d}{d >= 76 ? " (holdout)" : ""}</option>
                      ))}
                    </select>
                  </span>
                </label>
                <label>Категория
                  <span className="select-wrap">
                    <select value={category} onChange={e => setCategory(e.target.value)} aria-label="Категория">
                      <option value="">Все</option>
                      {data.categories.map(c => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </span>
                </label>
              </div>
              <span className="mvp-note inline">{summary.note}</span>
            </div>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr>
                    <th>Магазин</th>
                    <th>Категория</th>
                    <th className="num">День</th>
                    <th className="num">Партий</th>
                    <th className="num">Ожид. штук</th>
                    <th className="num">Прогноз потерь</th>
                    <th className="num">Факт</th>
                    <th className="num">Отклонение</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row, i) => {
                    const diff = row.fact_loss === null || row.fact_loss === undefined ? null : row.expected_loss_week - row.fact_loss;
                    return (
                      <tr key={row.store_id + row.category + row.day_num + i}>
                        <td><span className="store">{row.store_id}</span></td>
                        <td>{row.category}</td>
                        <td className="num mono">{row.day_num}</td>
                        <td className="num mono">{fmtInt(row.n_batches)}</td>
                        <td className="num mono">{fmtNum(row.expected_units_week)}</td>
                        <td className="num mono">{fmtMoney(row.expected_loss_week)}</td>
                        <td className="num mono">{row.fact_loss === null ? <span className="muted">—</span> : fmtMoney(row.fact_loss)}</td>
                        <td className={"num mono " + (diff === null ? "muted" : diff <= 0 ? "good-text" : "bad-text")}>
                          {diff === null ? "—" : fmtMoneySigned(diff)}
                        </td>
                      </tr>
                    );
                  })}
                  {!data.rows.length && <tr><td colSpan={8} className="mvp-empty">Нет строк по выбранным фильтрам</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

/* ============================ ПРОВЕРКИ ============================ */

type DataCheck = { group: string; table: string; check: string; found: number | string; decision: string };
type SolutionCheck = { group: string; check: string; passed: boolean; details: string | null };
type LogRow = Record<string, string | number | null>;

function ChecksPage() {
  const { data, error, loading } = useApi<{
    data_checks: DataCheck[];
    solution_checks: SolutionCheck[];
    cleaning_log: LogRow[];
    solution_passed: boolean;
  }>("/api/mvp/checks/");
  return (
    <main>
      <Intro tag="mvp · проверки" title="Проверки качества">
        <Meta label="Проверок данных" value={data ? data.data_checks.length : "—"} />
        <Meta label="Проверок решения" value={data ? data.solution_checks.length : "—"} />
        <Meta label="Статус" value={data ? (data.solution_passed ? "все пройдены" : "есть ошибки") : "—"} />
      </Intro>
      <Loading loading={loading} error={error} />
      {data && (
        <div className="mvp-scroll">
          <section className={"mvp-panel mvp-status-banner " + (data.solution_passed ? "good" : "bad")}>
            <strong>{data.solution_passed ? "Все проверки решения пройдены" : "Есть непройденные проверки решения"}</strong>
            <span>Тест на утечку, границы срока, партии без срока, частичные списания, границы периодов.</span>
          </section>

          <section className="mvp-panel">
            <h2>Проверки решения</h2>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr><th>Проверка</th><th>Детали</th><th>Статус</th></tr>
                </thead>
                <tbody>
                  {data.solution_checks.map((row, i) => (
                    <tr key={i}>
                      <td>{row.check}</td>
                      <td className="muted">{row.details ?? "—"}</td>
                      <td><span className={"mvp-fact " + (row.passed ? "true" : "false")}>{row.passed ? "Пройдено" : "Ошибка"}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="mvp-panel">
            <h2>Проверки данных ({data.data_checks.length})</h2>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr><th>Таблица</th><th>Проверка</th><th className="num">Найдено</th><th>Решение</th></tr>
                </thead>
                <tbody>
                  {data.data_checks.map((row, i) => (
                    <tr key={i}>
                      <td><span className="store">{row.table}</span></td>
                      <td>{row.check}</td>
                      <td className="num mono">{fmtInt(Number(row.found))}</td>
                      <td className="muted">{row.decision}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <details className="mvp-panel mvp-details">
            <summary>Журнал очистки ({data.cleaning_log.length} записей)</summary>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr>
                    {(Object.keys(data.cleaning_log[0] ?? {})).map(k => <th key={k}>{k}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {data.cleaning_log.map((row, i) => (
                    <tr key={i}>
                      {Object.keys(data.cleaning_log[0] ?? {}).map(k => (
                        <td key={k} className={k === "count" ? "num mono" : ""}>{row[k] === null ? "—" : String(row[k])}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      )}
    </main>
  );
}

/* ============================ ПРОГНОЗ 91–105 ============================ */

type FutureDay = {
  day_num: number;
  date: string;
  n_stock_rows: number;
  n_zero_qty: number;
  n_high_risk: number;
  n_recommendations: number;
  expected_loss_sum: number;
};
type FutureMeta = {
  model: string;
  validated_model: string;
  train_days: [number, number];
  train_rows: number;
  prob_threshold: number;
  days_range: [number, number];
  n_days: number;
  stores: number[];
  n_stock_rows: number;
  n_scored: number;
  n_zero_qty: number;
  n_high_risk: number;
  mean_probability: number;
  n_recommendations: number;
  n_markdown: number;
  n_shelf: number;
  expected_loss_sum: number;
  days: FutureDay[];
  submission_file: string;
  note: string;
};
type FutureResponse = {
  meta: FutureMeta;
  rows: RecRow[];
  total: number;
  page: number;
  size: number;
  last_page: number;
  summary: {
    markdown: number;
    shelf: number;
    expected_loss_sum: number;
    qty_on_hand_sum: number;
    mean_risk: number | null;
  };
};

function FuturePage() {
  const [store, setStore] = useState("");
  const [day, setDay] = useState("");
  const [action, setAction] = useState("");
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), 220);
    return () => clearTimeout(timer);
  }, [query]);

  const params = new URLSearchParams();
  if (store) params.set("store_id", store);
  if (day) params.set("day_num", day);
  if (action) params.set("action", action);
  if (debounced) params.set("q", debounced);
  params.set("page", String(page));
  params.set("size", String(size));
  const api = "/api/mvp/future/?" + params.toString();
  const exportParams = new URLSearchParams(params);
  exportParams.delete("page");
  exportParams.delete("size");
  const exportUrl = "/api/mvp/future/export/?" + exportParams.toString();
  const { data, error, loading } = useApi<FutureResponse>(api);

  useEffect(() => { setPage(1); }, [store, day, action, debounced, size]);

  const meta = data?.meta;
  const s = data?.summary;
  const selectedDay = meta?.days.find(d => String(d.day_num) === day);

  return (
    <main>
      <Intro tag="mvp · прогноз 91–105" title="Прогноз 91–105">
        <Meta label="Горизонт" value={meta ? `${meta.days_range[0]}–${meta.days_range[1]} (15 дней)` : "—"} />
        <Meta label="Модель" value={meta ? "HGB + isotonic" : "—"} />
        <Meta label="Обучение" value={meta ? `дни 1–${meta.train_days[1]}` : "—"} />
      </Intro>

      <Loading loading={loading} error={error} />

      {data && meta && (
        <div className="mvp-scroll">
          <section className="mvp-kpis">
            <Stat label="Дней в прогнозе" value={fmtInt(meta.n_days)} hint={`${fmtDate(meta.days[0]?.date)} — ${fmtDate(meta.days.slice(-1)[0]?.date)}`} tone="accent" />
            <Stat label="Строк в файле" value={fmtInt(meta.n_stock_rows)} hint={`stock.csv: ${fmtInt(meta.n_scored)} с остатком, ${fmtInt(meta.n_zero_qty)} с нулём`} />
            <Stat label={`Риск p ≥ ${fmtNum(meta.prob_threshold)}`} value={fmtInt(meta.n_high_risk)} hint={`средняя вероятность ${fmtPct(meta.mean_probability)}`} tone="bad" />
            <Stat label="Рекомендаций топ-20" value={fmtInt(meta.n_recommendations)} hint={`уценить: ${fmtInt(meta.n_markdown)}, проверить полку: ${fmtInt(meta.n_shelf)}`} tone="good" />
            <Stat label="Ожидаемые потери топ-20" value={fmtMoney(meta.expected_loss_sum)} hint="сумма risk_prob × остаток × себестоимость" />
            <Stat label="Модель" value="HGB + isotonic" hint={`дообучена на ${fmtInt(meta.train_rows)} строках дней 1–${meta.train_days[1]}`} />
          </section>

          <section className="mvp-panel mvp-status-banner good">
            <strong>Файл предсказаний готов: {meta.submission_file}</strong>
            <span>Вероятность списания в окне D+1…D+3 для каждой строки stock.csv за дни 91–105; для qty_on_hand ≤ 0 — 0. Метки будущих дней не использовались: обучение только на истории до дня 87.</span>
          </section>

          <div className="mvp-panel data-panel">
            <div className="tools mvp-tools">
              <div className="mvp-filters">
                <label>Магазин
                  <span className="select-wrap">
                    <select value={store} onChange={e => setStore(e.target.value)} aria-label="Магазин">
                      <option value="">Все</option>
                      {meta.stores.map(id => <option key={id} value={id}>{id}</option>)}
                    </select>
                  </span>
                </label>
                <label>День
                  <span className="select-wrap">
                    <select value={day} onChange={e => setDay(e.target.value)} aria-label="День">
                      <option value="">Все</option>
                      {meta.days.map(d => (
                        <option key={d.day_num} value={d.day_num}>{d.day_num} · {fmtDate(d.date)}</option>
                      ))}
                    </select>
                  </span>
                </label>
                <label>Действие
                  <span className="select-wrap">
                    <select value={action} onChange={e => setAction(e.target.value)} aria-label="Действие">
                      <option value="">Все</option>
                      <option value="markdown">Уценить</option>
                      <option value="shelf">Проверить полку</option>
                    </select>
                  </span>
                </label>
              </div>
              <div className="actions">
                <label className="mvp-search">
                  <Search size={16} />
                  <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Партия, категория, причина…" aria-label="Поиск по прогнозу" />
                </label>
                <a className="eu-btn export" href={exportUrl} title="Скачать отфильтрованный CSV рекомендаций">
                  <Download size={16} /><span>CSV</span>
                </a>
              </div>
            </div>

            {s && (
              <div className="mvp-rec-summary">
                <span><b>{fmtInt(data.total)}</b> рекомендаций</span>
                <span className="mvp-sep">Уценить: <b>{fmtInt(s.markdown)}</b></span>
                <span>Проверить полку: <b>{fmtInt(s.shelf)}</b></span>
                <span>Остаток: <b>{fmtInt(s.qty_on_hand_sum)} шт.</b></span>
                <span>Ожидаемые потери: <b>{fmtMoney(s.expected_loss_sum)}</b></span>
                {selectedDay && (
                  <span className="mvp-sep">День {selectedDay.day_num}: высокий риск у <b>{fmtInt(selectedDay.n_high_risk)}</b> партий</span>
                )}
                <span className="mvp-holdout">без фактических меток</span>
              </div>
            )}

            <div className="mvp-table-wrap">
              {error && <div className="mvp-message"><strong>Данные недоступны</strong><p>{error}</p></div>}
              {!error && loading && !data && <div className="mvp-message">Загрузка…</div>}
              {data && (
                <table className="mvp-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Магазин</th>
                      <th>День / дата</th>
                      <th>Товар</th>
                      <th>Партия</th>
                      <th>Категория</th>
                      <th className="num">Остаток</th>
                      <th className="num">Срок, дн.</th>
                      <th className="num">Риск</th>
                      <th className="num">Ожид. потери</th>
                      <th>Действие</th>
                      <th>Причина</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.rows.map(row => (
                      <tr key={row.batch_id + row.day_num}>
                        <td className="muted">{row.rank_in_store_day}</td>
                        <td><span className="store">{row.store_id}</span></td>
                        <td className="nowrap">{row.day_num}<br /><small className="muted">{fmtDate(row.date)}</small></td>
                        <td className="mono">{row.product_id}</td>
                        <td><span className="batch mono">{row.batch_id}</span></td>
                        <td>{row.category}</td>
                        <td className="num mono">{fmtInt(row.qty_on_hand)}</td>
                        <td className="num mono">{row.days_to_expiry === null ? "—" : fmtInt(row.days_to_expiry)}</td>
                        <td className="num">
                          <span className="mvp-risk" title={`Вероятность списания: ${fmtPct(row.risk_prob)}`}>
                            <span className="mvp-risk-track"><span className="mvp-risk-fill" style={{ width: `${Math.round(Math.max(0, Math.min(1, row.risk_prob)) * 100)}%` }} /></span>
                            <b>{fmtPct(row.risk_prob)}</b>
                          </span>
                        </td>
                        <td className="num mono">{fmtMoney(row.expected_loss)}</td>
                        <td>
                          <span className={"mvp-action " + (row.is_shelf_rec ? "shelf" : "markdown")}>
                            {row.action}
                          </span>
                        </td>
                        <td className="reason">{row.reason}</td>
                      </tr>
                    ))}
                    {!data.rows.length && (
                      <tr><td colSpan={12} className="mvp-empty">Нет рекомендаций по выбранным фильтрам</td></tr>
                    )}
                  </tbody>
                </table>
              )}
            </div>

            {data && (
              <div className="pagination mvp-pagination">
                <span className="range">
                  Показано <b>{data.total ? (data.page - 1) * data.size + 1 : 0}–{Math.min(data.page * data.size, data.total)}</b> из <b>{fmtInt(data.total)}</b>
                </span>
                <span className="page-size">
                  <span>На странице</span>
                  <span className="select-wrap">
                    <select value={size} onChange={e => setSize(Number(e.target.value))} aria-label="Размер страницы">
                      {[10, 25, 50, 100].map(n => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </span>
                </span>
                <span className="pages">
                  <button type="button" disabled={data.page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))} aria-label="Предыдущая страница"><ChevronLeft size={16} /></button>
                  <span>{data.page} / {data.last_page}</span>
                  <button type="button" disabled={data.page >= data.last_page} onClick={() => setPage(p => Math.min(data.last_page, p + 1))} aria-label="Следующая страница"><ChevronRight size={16} /></button>
                </span>
              </div>
            )}
          </div>

          <details className="mvp-panel mvp-details">
            <summary>Сводка по дням ({meta.days.length} дн.)</summary>
            <div className="mvp-table-wrap">
              <table className="mvp-table">
                <thead>
                  <tr>
                    <th className="num">День</th>
                    <th>Дата</th>
                    <th className="num">Строк stock</th>
                    <th className="num">С остатком</th>
                    <th className="num">Высокий риск</th>
                    <th className="num">Рекомендаций</th>
                    <th className="num">Ожид. потери</th>
                  </tr>
                </thead>
                <tbody>
                  {meta.days.map(d => (
                    <tr key={d.day_num}>
                      <td className="num mono">{d.day_num}</td>
                      <td>{fmtDate(d.date)}</td>
                      <td className="num mono">{fmtInt(d.n_stock_rows)}</td>
                      <td className="num mono">{fmtInt(d.n_stock_rows - d.n_zero_qty)}</td>
                      <td className="num mono">{fmtInt(d.n_high_risk)}</td>
                      <td className="num mono">{fmtInt(d.n_recommendations)}</td>
                      <td className="num mono">{fmtMoney(d.expected_loss_sum)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mvp-note">{meta.note}</p>
          </details>
        </div>
      )}
    </main>
  );
}

/* ===================== Рабочее место продавца ===================== */

const fmtPrice = (v: Num) => isNum(v) ? numFmt.format(v) + "\u00a0₽" : "—";

type SellerRow = {
  rank_in_store_day: number;
  product_id: string;
  category: string;
  batch_id: string;
  action: string;
  is_markdown_rec: number;
  is_shelf_rec: number;
  discount_pct: number | null;
  retail_price: number | null;
  new_price: number | null;
  qty_on_hand: number;
  days_to_expiry: number | null;
};
type SellerResponse = {
  store_id: number;
  day_num: number;
  date: string;
  stores: number[];
  days: { day_num: number; date: string }[];
  rows: SellerRow[];
  summary: { total: number; markdown: number; shelf: number };
};

function SellerCard({ row, done, onToggle }: { row: SellerRow; done: boolean; onToggle: () => void }) {
  const markdown = row.is_markdown_rec === 1;
  return (
    <article className={"seller-card" + (done ? " done" : "") + (markdown ? "" : " shelf")}>
      <div className="seller-card-top">
        <span className={"seller-badge" + (markdown ? "" : " shelf")}>
          {markdown ? `−${fmtInt(row.discount_pct)}%` : "Проверить полку"}
        </span>
        <span className="seller-cat">{row.category}</span>
        <span className="seller-rank">#{row.rank_in_store_day}</span>
      </div>
      <div className="seller-product">
        <span className="mono">Товар {row.product_id}</span>
        <span className="seller-batch">партия <b className="mono">{row.batch_id}</b></span>
      </div>
      {markdown ? (
        <div className="seller-prices" aria-label="Старая и новая цена">
          <span className="seller-old">{fmtPrice(row.retail_price)}</span>
          <span className="seller-arrow">→</span>
          <span className="seller-new">{fmtPrice(row.new_price)}</span>
        </div>
      ) : (
        <div className="seller-shelf-note">Цену не меняем — проверить наличие и срок на полке</div>
      )}
      <div className="seller-meta">
        <span>Остаток <b>{fmtInt(row.qty_on_hand)} шт.</b></span>
        <span>До конца срока <b>{row.days_to_expiry === null ? "—" : fmtInt(row.days_to_expiry) + " дн."}</b></span>
      </div>
      <button type="button" className={"seller-check" + (done ? " on" : "")} aria-pressed={done} onClick={onToggle}>
        <Check size={16} />{done ? (markdown ? "Ценник заменён" : "Полка проверена") : (markdown ? "Отметить замену" : "Отметить проверку")}
      </button>
    </article>
  );
}

function SellerPage() {
  const [store, setStore] = useState("");
  const [day, setDay] = useState("");
  const params = new URLSearchParams();
  if (store) params.set("store_id", store);
  if (day) params.set("day_num", day);
  const qs = params.toString();
  const { data, error, loading } = useApi<SellerResponse>("/api/mvp/seller/" + (qs ? "?" + qs : ""));

  const doneKey = data ? `magnit.seller.done.${data.store_id}.${data.day_num}` : "";
  const [done, setDone] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (!doneKey) return;
    try {
      const saved = JSON.parse(localStorage.getItem(doneKey) || "[]");
      setDone(new Set(Array.isArray(saved) ? saved.map(String) : []));
    } catch {
      setDone(new Set());
    }
  }, [doneKey]);

  const toggle = (batchId: string) => {
    if (!doneKey) return;
    setDone(prev => {
      const next = new Set(prev);
      if (next.has(batchId)) next.delete(batchId);
      else next.add(batchId);
      try { localStorage.setItem(doneKey, JSON.stringify([...next])); } catch { /* localStorage недоступен */ }
      return next;
    });
  };

  const markdown = data ? data.rows.filter(row => row.is_markdown_rec === 1) : [];
  const shelf = data ? data.rows.filter(row => row.is_shelf_rec === 1) : [];
  const doneMarkdown = markdown.filter(row => done.has(row.batch_id)).length;
  const storeValue = store || (data ? String(data.store_id) : "");
  const dayValue = day || (data ? String(data.day_num) : "");

  return (
    <main>
      <Intro tag="рабочее место · продавец" title="Ценники к замене">
        <Meta label="Магазин" value={data ? data.store_id : "—"} />
        <Meta label="Дата" value={data ? fmtDate(data.date) : "—"} />
        <Meta label="Смена" value={data ? `день ${data.day_num}` : "—"} />
      </Intro>

      <Loading loading={loading} error={error} />

      {data && (
        <div className="mvp-scroll seller-scroll">
          <section className="mvp-panel seller-controls">
            <div className="mvp-filters">
              <label>Магазин
                <span className="select-wrap">
                  <select value={storeValue} onChange={e => setStore(e.target.value)} aria-label="Магазин">
                    {data.stores.map(id => <option key={id} value={id}>{id}</option>)}
                  </select>
                </span>
              </label>
              <label>День смены
                <span className="select-wrap">
                  <select value={dayValue} onChange={e => setDay(e.target.value)} aria-label="День смены">
                    {data.days.map(item => (
                      <option key={item.day_num} value={item.day_num}>{fmtDate(item.date)} · день {item.day_num}</option>
                    ))}
                  </select>
                </span>
              </label>
            </div>
            <div className="actions seller-actions">
              <button type="button" className="eu-btn" onClick={() => window.print()} title="Распечатать список ценников">
                <Printer size={16} /><span>Печать</span>
              </button>
            </div>
          </section>

          <section className="seller-totals">
            <div className="seller-total accent">
              <span>Заменить ценники</span>
              <b>{fmtInt(markdown.length - doneMarkdown)}</b>
              <small>{doneMarkdown ? `готово ${doneMarkdown} из ${markdown.length}` : `всего ${markdown.length}`}</small>
            </div>
            <div className="seller-total warn">
              <span>Проверить полку</span>
              <b>{fmtInt(shelf.length)}</b>
              <small>{shelf.length ? "проверить наличие и срок" : "задач нет"}</small>
            </div>
            <div className="seller-total">
              <span>Смена</span>
              <b className="seller-total-date">{fmtDate(data.date)}</b>
              <small>магазин {data.store_id} · день {data.day_num}</small>
            </div>
          </section>

          {data.rows.length === 0 && (
            <section className="mvp-panel seller-empty">На этот день задач нет — менять ценники не нужно.</section>
          )}

          {markdown.length > 0 && (
            <section>
              <h2 className="seller-heading">Заменить ценники <small>{markdown.length} шт.</small></h2>
              <div className="seller-grid">
                {markdown.map(row => (
                  <SellerCard key={row.batch_id} row={row} done={done.has(row.batch_id)} onToggle={() => toggle(row.batch_id)} />
                ))}
              </div>
            </section>
          )}

          {shelf.length > 0 && (
            <section>
              <h2 className="seller-heading">Проверить полку <small>{shelf.length} шт.</small></h2>
              <div className="seller-grid">
                {shelf.map(row => (
                  <SellerCard key={row.batch_id} row={row} done={done.has(row.batch_id)} onToggle={() => toggle(row.batch_id)} />
                ))}
              </div>
            </section>
          )}

          <p className="mvp-note">
            Показаны только задачи на смену: товар, партия, старая и новая цена, скидка и остаток.
            Вероятности и финансовые оценки скрыты — продавцу они не нужны.
          </p>
        </div>
      )}
    </main>
  );
}

/* ===================== Загрузка новых данных ===================== */

type UploadFileInfo = { name: string; saved_as: string; table: string; size: number; rows: number };
type UploadStepInfo = { step: string; title: string; exit_code: number; output: string };
type UploadJob = {
  id: string;
  state: "queued" | "running" | "done" | "failed";
  step: string;
  files: UploadFileInfo[];
  steps: UploadStepInfo[];
  error: string | null;
  started_at: string;
  finished_at: string | null;
  log_tail?: string;
};

const UPLOAD_STEPS: [string, string][] = [
  ["ingest", "Добавить строки в output/"],
  ["pipeline", "Пересчитать рекомендации и метрики MVP"],
  ["forecast", "Построить прогноз 91–105"],
  ["tables", "Обновить сводную таблицу data_4"],
];

const fmtBytes = (bytes: number) => {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return numFmt.format(bytes / 1024) + " КБ";
  return numFmt.format(bytes / (1024 * 1024)) + " МБ";
};

function UploadPage() {
  const [files, setFiles] = useState<FileList | null>(null);
  const [job, setJob] = useState<UploadJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [inputKey, setInputKey] = useState(0);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (!files || !files.length) {
      setError("Выберите хотя бы один CSV-файл.");
      return;
    }
    setError(null);
    setBusy(true);
    setJob(null);
    const form = new FormData();
    Array.from(files).forEach(file => form.append("files", file));
    try {
      const response = await fetch("/api/mvp/upload/", { method: "POST", body: form });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || `Ошибка ${response.status}`);
      setJob(payload as UploadJob);
      setFiles(null);
      setInputKey(key => key + 1);
    } catch (err) {
      setError((err as Error).message || "Не удалось отправить файлы");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!job || job.state === "done" || job.state === "failed") return;
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(`/api/mvp/upload/status/${job.id}/`);
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.error || `Ошибка ${response.status}`);
        setJob(payload as UploadJob);
      } catch (err) {
        setJob(prev => prev ? { ...prev, state: "failed", error: (err as Error).message } : prev);
      }
    }, 800);
    return () => clearTimeout(timer);
  }, [job]);

  const activeIndex = job ? UPLOAD_STEPS.findIndex(([key]) => key === job.step) : -1;
  const running = Boolean(job && (job.state === "queued" || job.state === "running"));

  return (
    <main>
      <Intro tag="сервис · загрузка данных" title="Загрузка новых данных">
        <Meta label="Формат" value="CSV · до 200 МБ" />
        <Meta label="Файлы" value="5 таблиц CSV" />
        <Meta label="Режим" value="фоновый пересчёт" />
      </Intro>

      <div className="mvp-scroll upload-scroll">
        <section className="mvp-panel upload-intro">
          <h2>Как добавить новые данные</h2>
          <ol className="mvp-steps">
            <li>Выберите один или несколько CSV с новыми строками. Имя файла должно совпадать с таблицей:{" "}
              <code>stock.csv</code> (или <code>stock_batches.csv</code>), <code>batches.csv</code>, <code>md.csv</code>,{" "}
              <code>promo.csv</code>, <code>sales.csv</code>.</li>
            <li>Колонки должны быть как в исходных таблицах. Сервер проверит обязательный набор колонок до запуска.</li>
            <li>Файлы сохраняются во временную папку, затем автоматически выполняются{" "}
              <code>src.ingest</code>, <code>src.pipeline</code>, <code>src.forecast</code> и обновление <code>data_4</code>.</li>
            <li>Повторная загрузка идемпотентна: уже существующие строки пропускаются, конфликт значений — ошибка с текстом в журнале.</li>
          </ol>
        </section>

        <form className="mvp-panel upload-form" onSubmit={submit}>
          <h2>Файлы для загрузки</h2>
          <label className="upload-drop">
            <Upload size={22} />
            <span>{files && files.length ? `Выбрано файлов: ${files.length}` : "Выберите CSV-файлы"}</span>
            <input key={inputKey} type="file" multiple accept=".csv,text/csv"
              onChange={event => { setError(null); setFiles(event.target.files); }} />
          </label>
          {files && files.length > 0 && (
            <ul className="upload-files">
              {Array.from(files).map(file => (
                <li key={file.name}><b className="mono">{file.name}</b><span>{fmtBytes(file.size)}</span></li>
              ))}
            </ul>
          )}
          {error && <p className="upload-error" role="alert">{error}</p>}
          <div className="upload-actions">
            <button type="submit" className="eu-btn" disabled={busy || running}
              data-variant={!busy && !running ? "primary" : undefined} data-selected={!busy && !running ? "true" : undefined}>
              <Upload size={16} /><span>{running ? "Идёт загрузка…" : "Загрузить и пересчитать"}</span>
            </button>
            <span className="mvp-note inline">Пересчёт занимает несколько минут; страницу можно не закрывать.</span>
          </div>
        </form>

        {job && (
          <section className={"mvp-panel upload-job " + job.state} aria-live="polite">
            <h2>Задача {job.id}</h2>
            <ul className="upload-files">
              {job.files.map(file => (
                <li key={file.saved_as}>
                  <b className="mono">{file.name}</b>
                  <span>{file.table} · {fmtInt(file.rows)} строк · {fmtBytes(file.size)}</span>
                </li>
              ))}
            </ul>
            <p className={"mvp-status-banner " + (job.state === "failed" ? "bad" : job.state === "done" ? "good" : "")}>
              <strong>
                {job.state === "done" && "Готово: данные добавлены, артефакты обновлены"}
                {job.state === "failed" && "Ошибка загрузки"}
                {(job.state === "queued" || job.state === "running") && "Идёт обработка файлов…"}
              </strong>
              {job.error && <span>{job.error}</span>}
            </p>
            <ol className="upload-steps">
              {UPLOAD_STEPS.map(([key, title], index) => {
                const done = job.steps.find(step => step.step === key);
                const isActive = running && (key === job.step || (job.step === "queued" && index === 0));
                const state = done ? (done.exit_code === 0 ? "done" : "failed") : isActive ? "active" : job.state === "failed" ? "skipped" : "pending";
                return (
                  <li key={key} className={"upload-step " + state}>
                    <span className="upload-step-mark">{done?.exit_code === 0 ? <Check size={15} /> : isActive ? <RefreshCw size={15} className="spin" /> : index + 1}</span>
                    <div>
                      <b>{title}</b>
                      <code>{key}</code>
                      {done && done.output && (
                        <details>
                          <summary>{done.exit_code === 0 ? "Вывод команды" : "Вывод ошибки"}</summary>
                          <pre>{done.output}</pre>
                        </details>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>
            {job.state === "done" && (
              <div className="upload-result">
                <div className="mvp-links">
                  <a className="eu-btn" href="#mvp_seller" data-variant="primary" data-selected="true">Открыть ценники продавца</a>
                  <a className="eu-btn" href="#mvp_future">Прогноз 91–105</a>
                  <a className="eu-btn" href="#mvp_logs">Журнал операций</a>
                </div>
              </div>
            )}
            {job.state === "failed" && job.log_tail && (
              <details className="upload-log" open>
                <summary>Последние строки вывода</summary>
                <pre>{job.log_tail}</pre>
              </details>
            )}
          </section>
        )}
      </div>
    </main>
  );
}

/* ===================== Технический журнал ===================== */

type LogEntry = {
  ts: string;
  level: string;
  event: string;
  message: string;
  [key: string]: unknown;
};
type LogsResponse = {
  entries: LogEntry[];
  log_file: { path: string; exists: boolean; size: number; lines: number; updated_at: string | null };
  filter: { limit: number; level: string; q: string };
};

function fmtLogTs(ts: string) {
  if (!ts) return "—";
  const date = new Date(ts);
  return Number.isNaN(date.getTime())
    ? ts
    : date.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function LogsPage() {
  const [level, setLevel] = useState("");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(200);
  const [debounced, setDebounced] = useState("");
  const [auto, setAuto] = useState(true);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), 250);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    if (!auto) return;
    const timer = setInterval(() => setTick(value => value + 1), 5000);
    return () => clearInterval(timer);
  }, [auto]);

  const params = new URLSearchParams();
  params.set("limit", String(limit));
  if (level) params.set("level", level);
  if (debounced) params.set("q", debounced);
  const exportParams = new URLSearchParams();
  if (level) exportParams.set("level", level);
  if (debounced) exportParams.set("q", debounced);
  exportParams.set("limit", "1000");
  const { data, error, loading } = useApi<LogsResponse>(`/api/mvp/logs/?${params.toString()}&_=${tick}`);
  const exportUrl = "/api/mvp/logs/export/?" + exportParams.toString();
  const info = data?.log_file;

  return (
    <main>
      <Intro tag="сервис · технический специалист" title="Журнал приложения">
        <Meta label="Файл" value="logs/app.log" />
        <Meta label="Записей" value={info?.exists ? fmtInt(info.lines) : "0"} />
        <Meta label="Обновлён" value={info?.updated_at ? fmtLogTs(info.updated_at) : "—"} />
      </Intro>

      <div className="mvp-scroll logs-scroll">
        <section className="mvp-panel logs-controls">
          <div className="mvp-filters">
            <label>Уровень
              <span className="select-wrap">
                <select value={level} onChange={e => setLevel(e.target.value)} aria-label="Уровень">
                  <option value="">Все</option>
                  <option value="INFO">INFO</option>
                  <option value="WARNING">WARNING</option>
                  <option value="ERROR">ERROR</option>
                  <option value="DEBUG">DEBUG</option>
                </select>
              </span>
            </label>
            <label>Записей
              <span className="select-wrap">
                <select value={limit} onChange={e => setLimit(Number(e.target.value))} aria-label="Сколько записей">
                  {[50, 100, 200, 500, 1000].map(n => <option key={n} value={n}>{n}</option>)}
                </select>
              </span>
            </label>
            <label className="logs-auto">
              <input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} />
              Обновлять каждые 5 с
            </label>
          </div>
          <div className="actions">
            <label className="mvp-search">
              <Search size={16} />
              <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Событие, сообщение, job_id…" aria-label="Поиск по журналу" />
            </label>
            <button type="button" className="eu-btn" onClick={() => setTick(value => value + 1)} title="Обновить журнал">
              <RefreshCw size={16} /><span>Обновить</span>
            </button>
            <a className="eu-btn export" href={exportUrl} title="Скачать отфильтрованные записи">
              <Download size={16} /><span>Журнал</span>
            </a>
          </div>
        </section>

        {data && info && (
          <section className="mvp-panel logs-source">
            <span>Файл: <code>{info.path}</code></span>
            <span>Размер: <b>{fmtBytes(info.size)}</b></span>
            <span>Строк: <b>{fmtInt(info.lines)}</b></span>
            <span>Показано: <b>{fmtInt(data.entries.length)}</b> из последних {fmtInt(limit)}</span>
            <span>Формат: JSON Lines, новые записи сверху</span>
          </section>
        )}

        <section className="mvp-panel logs-panel">
          {error && (
            <div className="mvp-message">
              <strong>Журнал недоступен</strong>
              <p>{error}</p>
            </div>
          )}
          {!error && loading && !data && <div className="mvp-message">Загрузка журнала…</div>}
          {data && data.entries.length === 0 && (
            <div className="mvp-message">Записей нет. Журнал появится после загрузки данных или пересчёта пайплайна.</div>
          )}
          {data && data.entries.length > 0 && (
            <ol className="log-list">
              {data.entries.map((entry, index) => {
                const { ts, level: entryLevel, event, message, ...rest } = entry;
                const extra = Object.keys(rest).length ? JSON.stringify(rest) : "";
                const lvl = String(entryLevel || "INFO").toUpperCase();
                return (
                  <li key={`${ts}-${index}`} className={"log-row " + lvl.toLowerCase()}>
                    <div className="log-head">
                      <time>{fmtLogTs(String(ts || ""))}</time>
                      <span className={"log-level " + lvl.toLowerCase()}>{lvl}</span>
                      <code className="log-event">{String(event || "")}</code>
                    </div>
                    {message && <p className="log-message">{String(message)}</p>}
                    {extra && (
                      <code className="log-extra" title={extra}>
                        {extra.length > 700 ? extra.slice(0, 700) + "…" : extra}
                      </code>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </section>
      </div>
    </main>
  );
}

export function MvpView({ id }: { id: MvpId }) {
  switch (id) {
    case "mvp_seller": return <SellerPage />;
    case "mvp_upload": return <UploadPage />;
    case "mvp_logs": return <LogsPage />;
    case "mvp_recommendations": return <RecommendationsPage />;
    case "mvp_models": return <ModelsPage />;
    case "mvp_scenarios": return <ScenariosPage />;
    case "mvp_weekly": return <WeeklyPage />;
    case "mvp_future": return <FuturePage />;
    case "mvp_checks": return <ChecksPage />;
    default: return <OverviewPage />;
  }
}
