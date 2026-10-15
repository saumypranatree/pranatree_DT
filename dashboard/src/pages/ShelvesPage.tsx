import { useMemo, useState } from 'react';
import { ALERTS, type DtData, type TwinState } from '../twin/types';
import { fmt } from '../lib/names';
import { shelfRows, type ShelfRow } from '../lib/fixtures';
import { Icon } from '../components/Icon';

interface Props {
  state: TwinState | null;
  data: DtData | null;
  selectedPath: string | null;
  onFocus: (path: string) => void;
}

type Col = 'name' | 'aisle' | 'stock' | 'products' | 'maxPickup' | 'status';
type Dir = 1 | -1;

const COLS: { key: Col; label: string; num?: boolean; sortable: boolean }[] = [
  { key: 'name', label: 'Shelf', sortable: true },
  { key: 'aisle', label: 'Aisle', sortable: true },
  { key: 'stock', label: 'Stock', sortable: true },
  { key: 'products', label: 'Products', num: true, sortable: true },
  { key: 'maxPickup', label: 'Max pickup', num: true, sortable: true },
  { key: 'status', label: 'Status', sortable: true },
];

const MAX_ITEMS = 3; // items shown under the shelf name (all of them in the tooltip)

function compare(a: ShelfRow, b: ShelfRow, col: Col): number {
  switch (col) {
    case 'name': return a.name.localeCompare(b.name, undefined, { numeric: true });
    case 'aisle': return a.aisleOrder - b.aisleOrder || a.name.localeCompare(b.name, undefined, { numeric: true });
    case 'products': return (a.products ?? -1) - (b.products ?? -1);
    case 'maxPickup': return (a.maxPickup ?? -1) - (b.maxPickup ?? -1);
    case 'status': return rank(a) - rank(b) || a.stock - b.stock;
    default: return a.stock - b.stock;
  }
}
const rank = (r: ShelfRow) => (r.health === 'crit' ? 0 : r.health === 'warn' ? 1 : 2);

/** Shelves + produce stands as one sortable, searchable table. Click a row (shelf) to fly the twin camera there: the
 * 'focus' command glides the camera and selects the shelf, so its info panel (stock, items) stays pinned in the twin. */
export function ShelvesPage({ state, data, selectedPath, onFocus }: Props) {
  const [sort, setSort] = useState<{ col: Col; dir: Dir }>({ col: 'stock', dir: 1 });
  const [query, setQuery] = useState('');
  const [clicked, setClicked] = useState<string | null>(null);
  const all = useMemo(() => shelfRows(state, data), [state, data]);
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const hit = (r: ShelfRow) => !q || r.name.toLowerCase().includes(q) || r.aisle.toLowerCase().includes(q)
      || r.items.some((it) => it.toLowerCase().includes(q));
    return all.filter(hit).sort((a, b) => sort.dir * compare(a, b, sort.col));
  }, [all, query, sort]);
  const low = all.filter((r) => r.health !== 'ok').length;
  const avg = all.length ? all.reduce((s, r) => s + r.stock, 0) / all.length : null;
  const products = state?.products.slice(0, 6) ?? [];
  const active = selectedPath ?? clicked;

  const onSort = (col: Col) =>
    setSort((s) => (s.col === col ? { col, dir: (s.dir * -1) as Dir } : { col, dir: 1 }));

  return (
    <section className="panel page-panel">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Shelves & stock</h2>
          <div className="panel-sub">
            {all.length} shelves and produce stands · avg stock {fmt.pct(avg)} ·{' '}
            <span className={low ? 'tone-text-warn' : 'tone-text-good'}>{low ? `${low} low (below ${ALERTS.lowStockPercent}%)` : 'none low'}</span>
          </div>
          <div className="subhead-note page-hint">click a shelf to show it in the twin - the camera flies there and its info panel stays pinned</div>
        </div>
        <label className="search">
          <Icon name="search" size={16} />
          <input
            type="search"
            placeholder="Search shelf or item"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search shelf or item"
          />
        </label>
      </header>

      <div className="table-scroll">
        <table className="data-table shelf-table">
          <thead>
            <tr>
              {COLS.map((c) => {
                const on = sort.col === c.key;
                return (
                  <th
                    key={c.key}
                    className={`col-${c.key} ${c.num ? 'num' : ''}`}
                    aria-sort={on ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}
                  >
                    {c.sortable ? (
                      <button type="button" className={`th-btn ${on ? 'on' : ''}`} onClick={() => onSort(c.key)}>
                        {c.label}
                        <span className="sort-mark">{on ? (sort.dir === 1 ? '▲' : '▼') : '↕'}</span>
                      </button>
                    ) : c.label}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {!state && <tr><td colSpan={COLS.length} className="muted">Waiting for twin data ...</td></tr>}
            {state && rows.length === 0 && <tr><td colSpan={COLS.length} className="muted">No shelf matches "{query}".</td></tr>}
            {rows.map((r) => (
              <tr
                key={r.path}
                className={`row-click ${active === r.path ? 'row-active' : ''}`}
                onClick={() => { setClicked(r.path); onFocus(r.path); }}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setClicked(r.path); onFocus(r.path); } }}
                tabIndex={0}
                title={`${r.name} - show in twin`}
              >
                <td className="col-name">
                  <span className="cell-strong">{r.name}</span>
                  <span className="items-line" title={r.items.join(', ')}>
                    {r.items.slice(0, MAX_ITEMS).join(' · ') || '-'}
                    {r.items.length > MAX_ITEMS && <span className="items-more"> +{r.items.length - MAX_ITEMS}</span>}
                  </span>
                </td>
                <td className="col-aisle">{r.aisle}</td>
                <td className="col-stock">
                  <span className="stock-cell">
                    <span className="stock-track"><span className={`stock-fill fill-${r.health}`} style={{ width: `${Math.max(2, Math.min(100, r.stock))}%` }} /></span>
                    <span className={`stock-val tone-text-${r.health === 'ok' ? 'plain' : r.health}`}>{fmt.pct(r.stock)}</span>
                  </span>
                </td>
                <td className="col-products num">{fmt.int(r.products)}</td>
                <td className="col-maxPickup num">{fmt.int(r.maxPickup)}</td>
                <td className="col-status">
                  <span className={`status-tag tag-${r.health}`}>{r.health === 'ok' ? 'OK' : 'Low'}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="best-sellers">
        <span className="best-title">Best sellers</span>
        {products.length === 0 && <span className="muted">{state ? 'No sales yet.' : '-'}</span>}
        {products.map((p, i) => (
          <span key={p.name} className="best-item">
            <b>{i + 1}</b> {p.name} <span className="best-units">{fmt.int(p.units)}</span>
          </span>
        ))}
      </div>
    </section>
  );
}
