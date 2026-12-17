import { useEffect, useRef, useState } from "react";
import { Input, InputClear, InputGroup } from "@ui-sdk/react/input";
import { Button } from "@ui-sdk/react/button";
import {
  ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, ChevronLeft, ChevronRight,
  Columns3, Download, Search, SearchX, SlidersHorizontal, X,
} from "lucide-react";
import { EvaProgress } from "./components/evangelion/progress";
import { Dialog } from "./Dialog";
import { ColumnDialog, FilterDialog } from "./Options";
import {
  catalog, count, format, isPrice, tableURL, titleFor,
  type TableId, type Filters, type Sort, type Page, type Value,
} from "./data";

const gauges = ["qty_received", "qty_on_hand", "qty", "qty_sold", "ostatok"];

function Cell({ field, value, max }: { field: string; value: Value; max: number }) {
  const display = format(field, value);
  if (value === null) return <span className="missing">{display}</span>;
  if (field === "store_id") return <span className="store">{display}</span>;
  if (field === "batch_id") return <span className="batch">{display}</span>;
  if (field === "promo_flag" || field === "reason") {
    return <span className="flag" data-flag={value}>{display}</span>;
  }
  if (max > 0 && typeof value === "number" && value >= 0) {
    return (
      <span className="quantity" title={`Максимум на странице — ${max} шт.`}>
        {display}
        <EvaProgress size="sm" tone="mint" value={value} max={max} aria-label={titleFor(field)} />
      </span>
    );
  }
  return <span className={typeof value === "number" && value < 0 ? "negative" : ""}>{display}</span>;
}

function pagination(page: number, last: number) {
  if (last < 6) return Array.from({ length: last }, (_, i) => i + 1);
  if (page < 4) return [1, 2, 3, 4, 0, last];
  if (page > last - 3) return [1, 0, last - 3, last - 2, last - 1, last];
  return [1, 0, page - 1, page, page + 1, 0, last];
}

export function TableView({ id, title }: { id: TableId; title: string }) {
  const { columns, count: total } = catalog[id];
  const [visible, setVisible] = useState(columns);
  const [filters, setFilters] = useState<Filters>({});
  const [sort, setSort] = useState<Sort | null>(null);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [result, setResult] = useState<Page>({ rows: [], total });
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [modal, setModal] = useState<"filters" | "columns" | number | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const url = tableURL(id, filters, search, sort, { page, size });
  const csv = tableURL(id, filters, search, sort, { columns: visible });
  const last = Math.max(1, Math.ceil(result.total / size));
  const start = (page - 1) * size;
  const filterCount = Object.keys(filters).length;
  const fields = visible.map(key => {
    const index = columns.indexOf(key);
    const max = gauges.includes(key) ? Math.max(...result.rows.map(row => Number(row[index]))) : 0;
    return { key, index, max };
  });

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(url, { signal: controller.signal });
        if (!response.ok) throw new Error(String(response.status));
        const data = await response.json();
        if (!controller.signal.aborted) {
          setResult(data);
          if (scroller.current) scroller.current.scrollTop = 0;
        }
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, search ? 180 : 0);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [url, retry, search]);

  useEffect(() => {
    function focusSearch(e: KeyboardEvent) {
      if (e.key !== "/" || e.target instanceof HTMLInputElement || document.querySelector("dialog[open]")) return;
      e.preventDefault();
      document.getElementById("search")?.focus();
    }
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, []);

  function sortBy(index: number) {
    setSort(sort?.index !== index ? { index, ascending: true }
      : sort.ascending ? { index, ascending: false } : null);
    setPage(1);
  }
  const reset = () => { setFilters({}); setSearch(""); setPage(1); };
  const close = () => setModal(null);
  const empty = !result.rows.length || failed;
  return (
    <section className="data-panel" aria-label={title} aria-busy={loading}>
      <div className="tools">
        <InputGroup className="eu-input-group search">
          <Search size={17} />
          <Input className="eu-input" id="search" value={search} aria-label="Поиск по таблице"
            onValueChange={text => { setPage(1); setSearch(text); }}
            placeholder="Поиск по таблице..." autoComplete="off" maxLength={150}
            onKeyDown={e => { if (e.key === "Escape") { setSearch(""); setPage(1); } }} />
          {search ? <InputClear className="eu-input-clear" aria-label="Очистить поиск"><X size={15} /></InputClear> : <kbd>/</kbd>}
        </InputGroup>
        <div className="actions">
          <Button className="eu-btn" aria-label="Фильтры" data-selected={filterCount > 0} onClick={() => setModal("filters")}>
            <SlidersHorizontal size={16} /><span>Фильтры</span>{filterCount > 0 && <b>{filterCount}</b>}
          </Button>
          <Button className="eu-btn" aria-label="Столбцы" data-selected={visible.length !== columns.length} onClick={() => setModal("columns")}>
            <Columns3 size={16} /><span>Столбцы</span>
          </Button>
          <a className="eu-btn export" data-variant="primary" href={csv} download title="Скачать все найденные строки">
            <Download size={17} /><span>Экспорт CSV</span>
          </a>
        </div>
      </div>
      <div ref={scroller} className="eu-table-wrap">
        <table className="eu-table" aria-label={title}>
          <thead>
            <tr>
              <th className="number" scope="col">№</th>
              {fields.map(({ key, index }) => {
                const active = sort?.index === index;
                const Icon = active ? (sort.ascending ? ArrowUp : ArrowDown) : ArrowUpDown;
                return (
                  <th key={key} scope="col" className={isPrice(key) ? "price" : ""}
                    aria-sort={active ? (sort.ascending ? "ascending" : "descending") : "none"}>
                    <button onClick={() => sortBy(index)} title={key}>
                      {titleFor(key)}<Icon size={13} />
                    </button>
                  </th>
                );
              })}
              <th aria-label="Детали" />
            </tr>
          </thead>
          {!empty && (
            <tbody>
              {result.rows.map((row, i) =>
                <tr key={i} onClick={() => { if (!window.getSelection()?.toString() && !loading) setModal(i); }}>
                  <td className="number">{start + i + 1}</td>
                  {fields.map(({ key, index, max }) => (
                    <td key={key} className={isPrice(key) ? "eu-td-mono price" : "eu-td-mono"}>
                      <Cell field={key} value={row[index]} max={max} />
                    </td>
                  ))}
                  <td className="more">
                    <button className="icon-btn" aria-label={`Открыть строку ${start + i + 1}`}
                      disabled={loading} onClick={() => setModal(i)}><ChevronRight size={16} /></button>
                  </td>
                </tr>
              )}
            </tbody>
          )}
        </table>
        {empty && (
          <div className="empty" role="status">
            {loading ? "Загрузка…" : failed ? <>
              Не удалось загрузить таблицу
              <button onClick={() => setRetry(retry + 1)}>Повторить</button>
            </> : <>
              <SearchX size={30} />Ничего не найдено
              <button onClick={reset}>Сбросить поиск и фильтры</button>
            </>}
          </div>
        )}
      </div>
      <footer className="pagination">
        <span className="range" aria-live="polite">
          <b>{count(result.total ? start + 1 : 0)}–{count(Math.min(start + size, result.total))}</b> из <b>{count(result.total)}</b>
        </span>
        <label className="page-size"><span>Строк на странице</span>
          <span className="select-wrap">
            <select aria-label="Строк на странице" value={size} onChange={event => {
              setSize(Number(event.target.value)); setPage(1);
            }}>
              {[10, 25, 50, 100].map(n => <option key={n}>{n}</option>)}
            </select>
            <ChevronDown size={14} />
          </span>
        </label>
        <div className="pages">
          <button aria-label="Предыдущая страница" disabled={page === 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></button>
          {pagination(page, last).map((num, i) => num ?
            <button key={num} aria-current={num === page ? "page" : undefined} onClick={() => setPage(num)}>{num}</button> :
            <span key={-i}>…</span>)}
          <button aria-label="Следующая страница" disabled={page >= last} onClick={() => setPage(page + 1)}><ChevronRight size={16} /></button>
        </div>
      </footer>
      {modal === "filters" && <FilterDialog id={id} close={close} value={filters}
        apply={next => { setFilters(next); setPage(1); }} />}
      {modal === "columns" && <ColumnDialog id={id} close={close} value={visible}
        apply={next => {
          setVisible(next);
          if (sort && !next.includes(columns[sort.index])) { setSort(null); setPage(1); }
          if (scroller.current) scroller.current.scrollLeft = 0;
        }} />}
      {typeof modal === "number" && (
        <Dialog title={`Строка № ${count(start + modal + 1)}`} close={close}>
          <dl className="dialog-content row-details">
            {columns.map((key, index) => {
              const item = result.rows[modal][index];
              return (
                <div key={key}>
                  <dt>{titleFor(key)}<code>{key}</code></dt>
                  <dd title={String(item)}>{format(key, item)}</dd>
                </div>
              );
            })}
          </dl>
        </Dialog>
      )}
    </section>
  );
}
