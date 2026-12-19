import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  BadgePercent, Boxes, ChartNoAxesCombined, CircleHelp, Database, FileMinus2, FileSpreadsheet,
  Fullscreen, Ghost, Layers3, Menu, Minimize, Package, PanelLeft, ScanBarcode, ScrollText, Shield,
  TableProperties, Tags, Upload, User, Warehouse as WarehouseIcon, X,
} from "lucide-react";
import { EvaShell } from "./components/evangelion/shell";
import { catalog, count, type TableId } from "./data";
import { TableView } from "./TableView";
import { Warehouse } from "./Warehouse";
import { Dialog } from "./Dialog";
import { MvpView, type MvpId } from "./Mvp";
import "@fontsource-variable/golos-text";
import "@fontsource/russo-one/400.css";
import "@fontsource/ibm-plex-mono/400.css";
import "./app.css";

const tables = {
  batches: { name: "Партии", icon: Boxes },
  markdowns: { name: "Уценки", icon: Tags },
  products: { name: "Товары", icon: Package },
  promo: { name: "Акции", icon: BadgePercent },
  sales: { name: "Продажи", icon: ChartNoAxesCombined },
  stock_batches: { name: "Остатки", icon: WarehouseIcon },
  writeoffs: { name: "Списания", icon: FileMinus2 },
  key_batches: { name: "Ключ партий", icon: ScanBarcode },
  phantom_episodes: { name: "Фантомные остатки", icon: Ghost },
  data_4: { name: "Сводная таблица", icon: Layers3 },
};

const mvp = {
  mvp_seller: { name: "Ценники к замене", icon: Tags, badge: "продавец" },
  mvp_overview: { name: "Обзор MVP", icon: ChartNoAxesCombined, badge: "MVP" },
  mvp_recommendations: { name: "Рекомендации", icon: Tags, badge: "20/день" },
  mvp_models: { name: "Модели", icon: Layers3, badge: "P@20" },
  mvp_scenarios: { name: "Сценарии A/B/C", icon: BadgePercent, badge: "₽" },
  mvp_weekly: { name: "Недельный прогноз", icon: Boxes, badge: "7 дн." },
  mvp_future: { name: "Прогноз 91–105", icon: ScanBarcode, badge: "15 дн." },
  mvp_checks: { name: "Проверки", icon: Database, badge: "OK" },
  mvp_upload: { name: "Загрузка данных", icon: Upload, badge: "CSV" },
  mvp_logs: { name: "Журнал приложения", icon: ScrollText, badge: "log" },
} satisfies Record<MvpId, { name: string; icon: typeof Boxes; badge: string }>;

type ViewId = TableId | MvpId;
type Role = "seller" | "director";
const ROLE_KEY = "magnit.role";

const directorGroups: [string, ViewId[]][] = [
  ["Рабочее место продавца", ["mvp_seller"]],
  ["MVP: прогноз и уценка", ["mvp_overview", "mvp_recommendations", "mvp_models", "mvp_scenarios", "mvp_weekly", "mvp_future", "mvp_checks"]],
  ["Исходные таблицы", ["batches", "markdowns", "products", "promo", "sales", "stock_batches", "writeoffs"]],
  ["Расчёты", ["data_4"]],
  ["Сервис", ["mvp_upload", "mvp_logs"]],
  ["Ключ организатора", ["key_batches", "phantom_episodes"]],
];
const sellerGroups: [string, ViewId[]][] = [
  ["Рабочее место продавца", ["mvp_seller"]],
];

function Brand() {
  return (
    <div className="brand">
      <svg width="37" height="32" viewBox="0 0 42 36" aria-hidden="true" fill="currentColor">
        <path d="M1 34V2h9l11 15L32 2h9v32h-8V14L21 30 9 14v20Z" />
        <path d="M14 2h14l-7 10Z" />
      </svg>
      МАГНИТ
    </div>
  );
}

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  return <time title="Местное время">{now.toLocaleTimeString("ru-RU")}</time>;
}

function FullScreen() {
  const [full, setFull] = useState(Boolean(document.fullscreenElement));
  useEffect(() => {
    const sync = () => setFull(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  if (!document.fullscreenEnabled) return null;
  const title = full ? "Выйти из полноэкранного режима" : "На весь экран";
  return (
    <button className="icon-btn fullscreen" title={title} aria-label={title} onClick={() =>
      full ? document.exitFullscreen() : document.documentElement.requestFullscreen()}>
      {full ? <Minimize size={19} /> : <Fullscreen size={21} />}
    </button>
  );
}

function SourceInfo() {
  return (
    <div className="source-info">
      <p>Данные из <strong>Практика_магнит.ipynb</strong> за период с 1 марта по 29 мая 2026 года. В наборе 5 магазинов и 120 товаров.</p>
      <h3>Таблицы</h3>
      <p>Семь исходных CSV сохранены до очистки. В них встречаются дубли, пропуски и некорректные значения. Прочерк означает пропуск.</p>
      <p>Зелёные шкалы показывают количество относительно максимума в том же столбце на текущей странице.</p>
      <p>Сводная таблица <code>data_4</code> рассчитана в ноутбуке по партиям и дням. Знак ∞ означает, что при нулевом темпе продаж запаса хватит на неопределённый срок.</p>
      <p>Ключ организатора содержит результаты моделирования по партиям и периоды без продаж при наличии остатка.</p>
      <h3>Как работать с данными</h3>
      <ul>
        <li>Клавиша <kbd>/</kbd> переводит фокус в поиск. Он охватывает все поля, включая скрытые.</li>
        <li>Нажмите на заголовок для сортировки, на строку — для просмотра её полей.</li>
        <li>Экспорт сохраняет видимые столбцы всех найденных строк с исходными именами полей.</li>
      </ul>
      <h3>MVP: прогноз и рекомендации</h3>
      <p>Раздел «MVP: прогноз и уценка» показывает результат пайплайна <code>python -m src.pipeline</code>: обзор, до 20 рекомендаций на магазин-день, сравнение моделей, сценарии A/B/C, недельный прогноз, прогноз на дни 91–105 и проверки. Данные читаются из каталога <code>artifacts/</code>; после перезапуска пайплайна достаточно обновить страницу.</p>
      <h3>Роли: продавец и директор</h3>
      <p>Переключатель «Продавец / Директор» находится вверху бокового меню. Продавец видит только своё рабочее место «Ценники к замене»: товар, партию, старую и новую цену, скидку и остаток. Директору доступны аналитика, загрузка новых CSV и технический журнал.</p>
      <h3>Загрузка данных и журнал</h3>
      <p>Директор может добавить новые CSV через страницу «Загрузка данных»: файлы сохраняются во временную папку, затем выполняются <code>src.ingest</code>, <code>src.pipeline</code>, <code>src.forecast</code> и обновление <code>data_4</code>. Технические события пишутся в <code>logs/app.log</code> (JSON Lines) и видны на странице «Журнал приложения».</p>
      <p>Продавец и директор видят разные интерфейсы: продавцу доступно только рабочее место «Ценники к замене», директору — аналитика, загрузка данных и технический журнал.</p>
    </div>
  );
}

function loadRole(): Role {
  try {
    return localStorage.getItem(ROLE_KEY) === "director" ? "director" : "seller";
  } catch {
    return "seller";
  }
}

function hashView(role: Role): ViewId {
  const key = location.hash.slice(1);
  if (role === "seller") return "mvp_seller";
  if (Object.hasOwn(tables, key) || Object.hasOwn(mvp, key)) return key as ViewId;
  return "mvp_overview";
}

function plural(n: number, one: string, few: string, many: string) {
  if (n % 100 >= 11 && n % 100 <= 14) return many;
  if (n % 10 === 1) return one;
  return n % 10 >= 2 && n % 10 <= 4 ? few : many;
}

function App() {
  const [role, setRole] = useState<Role>(loadRole);
  const [id, setId] = useState<ViewId>(() => hashView(loadRole()));
  const [collapsed, setCollapsed] = useState(false);
  const [source, setSource] = useState(false);
  const mobile = useRef<HTMLDialogElement>(null);
  const isMvp = Object.hasOwn(mvp, id);
  const mvpInfo = isMvp ? mvp[id as MvpId] : null;
  const tableId = id as TableId;
  const { columns, count: size } = isMvp ? { columns: [], count: 0 } : catalog[tableId];
  const name = isMvp ? mvpInfo!.name : tables[tableId].name;

  useEffect(() => {
    const navigate = () => {
      const next = hashView(role);
      if (role === "seller" && location.hash !== "#mvp_seller") {
        history.replaceState(null, "", "#mvp_seller");
      }
      setId(next);
    };
    window.addEventListener("hashchange", navigate);
    navigate();
    return () => window.removeEventListener("hashchange", navigate);
  }, [role]);
  useEffect(() => { document.title = name + " · Магнит"; }, [name]);

  const changeRole = (next: Role) => {
    if (next === role) return;
    try { localStorage.setItem(ROLE_KEY, next); } catch { /* localStorage недоступен */ }
    const target: ViewId = next === "seller" ? "mvp_seller" : "mvp_overview";
    history.replaceState(null, "", "#" + target);
    mobile.current?.close();
    setRole(next);
    setId(target);
  };

  const visibleGroups = role === "seller" ? sellerGroups : directorGroups;
  const navigation: ReactNode = (
    <>
      <nav aria-label="Выбор таблицы">
        <div className="role-switch" role="group" aria-label="Роль интерфейса">
          <span className="role-switch-label">Интерфейс</span>
          <div className="role-switch-buttons">
            <button type="button" className={role === "seller" ? "active" : ""} aria-pressed={role === "seller"}
              onClick={() => changeRole("seller")} title="Рабочее место продавца: только ценники к замене">
              <User size={16} /><span>Продавец</span>
            </button>
            <button type="button" className={role === "director" ? "active" : ""} aria-pressed={role === "director"}
              onClick={() => changeRole("director")} title="Аналитика, загрузка данных и журнал для директора">
              <Shield size={16} /><span>Директор</span>
            </button>
          </div>
        </div>
        {role === "seller" && (
          <p className="role-hint">Вам доступны только ценники, которые нужно заменить или проверить на полке.</p>
        )}
        {visibleGroups.map(([group, entries]) => (
          <section key={group}>
            <h2>{group}</h2>
            {entries.map(key => {
              const entry = Object.hasOwn(tables, key)
                ? { ...tables[key as TableId], badge: count(catalog[key as TableId].count) }
                : mvp[key as MvpId];
              const { icon: Icon, name: label, badge } = entry;
              return (
                <a key={key} href={"#" + key} aria-current={key === id ? "page" : undefined}
                  title={label} aria-label={label} onClick={() => mobile.current?.close()}>
                  <Icon size={18} />
                  <span>{label}</span>
                  <small>{badge}</small>
                </a>
              );
            })}
          </section>
        ))}
      </nav>
      <div className="side-bottom">
        {role === "director" && (
          <button title="О данных" onClick={() => { mobile.current?.close(); setSource(true); }}>
            <CircleHelp size={18} /><span>О данных</span>
          </button>
        )}
        <div className="stripes" />
      </div>
    </>
  );

  return (
    <EvaShell theme="original" postProcessing={false} className={collapsed ? "app compact" : "app"}>
      <header className="top">
        <button className="icon-btn hamburger" aria-label="Открыть таблицы" onClick={() => mobile.current?.showModal()}>
          <Menu size={21} />
        </button>
        <Brand />
        <button className="icon-btn collapse" aria-label="Переключить боковую панель"
          aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)} title="Боковая панель">
          <PanelLeft size={18} />
        </button>
        <div className="file">
          <FileSpreadsheet size={16} />
          {role === "seller" ? "ценники · продавец" : isMvp ? "artifacts · директор" : "Практика_магнит.ipynb"}
        </div>
        <div className="status"><i />{role === "seller" ? "Режим продавца" : "Система активна"}</div>
        <Clock />
        <FullScreen />
      </header>
      <div className="frame">
        <aside>{navigation}</aside>
        <dialog ref={mobile} className="drawer" aria-label="Таблицы" onClick={e => {
          if (e.target === e.currentTarget && e.clientX > e.currentTarget.offsetWidth) mobile.current?.close();
        }}>
          <div className="drawer-head">
            <Brand />
            <button className="icon-btn" onClick={() => mobile.current?.close()} aria-label="Закрыть меню">
              <X size={21} />
            </button>
          </div>
          {navigation}
        </dialog>
        {isMvp
          ? <MvpView key={id} id={id as MvpId} />
          : (
            <main>
              <div className="intro">
                <div className="intro-inner">
                  <div className="tagline"><i />{id === "data_4" ? "data_4" : id + ".csv"}</div>
                  <h1 className={name.length > 10 ? "long" : ""}>{name}</h1>
                  <div className="metadata">
                    <span><Database size={15} /><b>{count(size)}</b>{plural(size, "строка", "строки", "строк")}</span>
                    <span><TableProperties size={15} /><b>{columns.length}</b>{plural(columns.length, "столбец", "столбца", "столбцов")}</span>
                  </div>
                </div>
                <Warehouse />
              </div>
              <TableView key={id} id={tableId} title={name} />
            </main>
          )}
      </div>
      {source && <Dialog title="О данных" close={() => setSource(false)}><SourceInfo /></Dialog>}
    </EvaShell>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
