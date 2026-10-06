import { useMemo } from 'react';
import { ALERTS, type DtData, type TwinState } from '../twin/types';
import { fmt, prettyName } from '../lib/names';
import { BarRow, type Tone } from './BarRow';
import { Panel, SubHead } from './Panel';

interface Props { state: TwinState | null; data: DtData | null; onFocus: (path: string) => void; }

function stockTone(p: number): Tone {
  if (p < ALERTS.lowStockPercent / 2) return 'crit';
  if (p < ALERTS.lowStockPercent) return 'warn';
  return 'good';
}

/** (b) Stock per shelf / produce stand (lowest first) with items, low-stock list, best sellers. */
export function StockPanel({ state, data, onFocus }: Props) {
  const rows = useMemo(() => {
    if (!state) return [];
    return Object.entries(state.fixtures)
      .filter(([, f]) => (f.type === 'shelf' || f.type === 'produce') && f.stock_percent != null)
      .map(([path, f]) => ({ path, f, items: data?.objects?.[path]?.items ?? [] }))
      .sort((a, b) => a.f.stock_percent! - b.f.stock_percent!);
  }, [state, data]);
  const low = rows.filter((r) => r.f.stock_percent! < ALERTS.lowStockPercent);
  const products = state?.products.slice(0, 8) ?? [];
  const maxUnits = products[0]?.units ?? 1;

  return (
    <Panel
      title="Shelves & stock"
      subtitle={`Stock per fixture, lowest first · alert below ${ALERTS.lowStockPercent}%`}
      aside={state ? <span className={`count-badge ${low.length ? 'warn' : 'good'}`}>{low.length} low</span> : undefined}
    >
      {low.length > 0 && (
        <div className="low-list">
          <SubHead>Restock now</SubHead>
          {low.map(({ path, f }) => (
            <button key={path} type="button" className="low-item" onClick={() => onFocus(path)} title="Show in twin">
              <span className="low-name">▼ {prettyName(path)}</span>
              <span className="low-val">{fmt.pct(f.stock_percent)}</span>
              <span className="low-sub">{fmt.int(f.num_products)} products left</span>
            </button>
          ))}
        </div>
      )}

      <SubHead>Stock per fixture</SubHead>
      <div className="bars">
        {rows.map(({ path, f, items }) => (
          <BarRow
            key={path}
            label={prettyName(path)}
            value={f.stock_percent!}
            max={100}
            display={fmt.pct(f.stock_percent)}
            tone={stockTone(f.stock_percent!)}
            note={items.length ? items.join(' · ') : undefined}
            onClick={() => onFocus(path)}
            title={`${prettyName(path)} - show in twin`}
          />
        ))}
      </div>

      <SubHead>Best-selling products</SubHead>
      <div className="bars">
        {products.length === 0 && <div className="muted">{state ? 'No sales yet.' : 'Waiting for twin data ...'}</div>}
        {products.map((p, i) => (
          <BarRow key={p.name} badge={`${i + 1}`} label={p.name} value={p.units} max={maxUnits} display={`${fmt.int(p.units)} units`} />
        ))}
      </div>
    </Panel>
  );
}
