import { Button } from "@ui-sdk/react/button";
import { catalog, format, isDate, isNumeric, titleFor, type Filters, type TableId } from "./data";
import { Dialog } from "./Dialog";

interface Props<T> {
  id: TableId;
  value: T;
  apply: (next: T) => void;
  close: () => void;
}

export function FilterDialog({ id, value, apply, close }: Props<Filters>) {
  const { columns, choices } = catalog[id];
  return (
    <Dialog title="Фильтры" close={close}>
      <form onSubmit={event => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const filters: Filters = {};
        data.forEach((v, k) => { if (v) filters[k] = String(v); });
        apply(filters);
        close();
      }}>
        <div className="dialog-content filters">
          {Object.entries(choices).map(([field, options]) =>
            <label key={field}>{titleFor(field)}
              <select name={field} defaultValue={value[field]}>
                <option value="">Все</option>
                {options.map(opt => <option key={opt} value={opt}>{format(field, opt)}</option>)}
              </select>
            </label>
          )}
          {columns.filter(key => !choices[key] && (isDate(key) || isNumeric(key))).map(key =>
            <fieldset key={key}>
              <legend>{titleFor(key)}{key === "share_sold_products" && ", %"}</legend>
              <div>
                {["min", "max"].map((bound, i) => {
                  const name = key + ":" + bound;
                  const caption = i ? "До" : "От";
                  return (
                    <input key={name} type={isDate(key) ? "date" : "number"} step="any"
                      name={name} aria-label={titleFor(key) + " " + caption.toLowerCase()}
                      placeholder={caption} defaultValue={value[name]} />
                  );
                })}
              </div>
            </fieldset>
          )}
        </div>
        <footer>
          <button type="button" className="text-button" onClick={() => { apply({}); close(); }}>Сбросить</button>
          <Button type="submit" className="eu-btn" data-variant="primary">Применить</Button>
        </footer>
      </form>
    </Dialog>
  );
}

export function ColumnDialog({ id, value, apply, close }: Props<string[]>) {
  const { columns } = catalog[id];
  return (
    <Dialog title="Столбцы" close={close}>
      <form onSubmit={event => {
        event.preventDefault();
        const visible = new FormData(event.currentTarget).getAll("field").map(String);
        if (!visible.length) {
          const first = event.currentTarget.querySelector("input")!;
          first.setCustomValidity("Выберите хотя бы один столбец");
          first.reportValidity();
          return;
        }
        apply(visible);
        close();
      }} onChange={event => event.currentTarget.querySelector("input")!.setCustomValidity("")}>
        <div className="dialog-content column-options">
          {columns.map(field =>
            <label key={field}>
              <input type="checkbox" name="field" value={field} defaultChecked={value.includes(field)} />
              <span>{titleFor(field)}</span>
              <code>{field}</code>
            </label>
          )}
        </div>
        <footer>
          <button type="button" className="text-button" onClick={() => { apply(columns); close(); }}>Показать все</button>
          <Button type="submit" className="eu-btn" data-variant="primary">Применить</Button>
        </footer>
      </form>
    </Dialog>
  );
}
