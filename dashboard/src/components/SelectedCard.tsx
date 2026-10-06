import { ALERTS, type DtData, type TwinCommand, type TwinSelection, type TwinState } from '../twin/types';
import { fmt, prettyName, TYPE_LABEL } from '../lib/names';

interface Props {
  selection: TwinSelection | null;
  state: TwinState | null;
  data: DtData | null;
  send: (cmd: TwinCommand) => void;
}

/** Detail card of the object selected in the twin: static values (dt_data.json) + live values (TwinState). */
export function SelectedCard({ selection, state, data, send }: Props) {
  if (!selection?.path) {
    return (
      <section className="selected selected-empty">
        <h2 className="panel-title">Selected object</h2>
        <p className="muted">Click an object in the twin or any row in the panels to inspect it.</p>
      </section>
    );
  }
  const path = selection.path;
  const stat = data?.objects?.[path];
  const live = state?.fixtures[path];
  const type = selection.type ?? live?.type ?? stat?.type ?? null;
  const range = type ? ALERTS.tempRangeC[type] : undefined;
  const v = { ...stat, ...live };
  const rows: [string, string, string?][] = [];
  if (v.stock_percent != null) rows.push(['Stock', fmt.pct(v.stock_percent), v.stock_percent < ALERTS.lowStockPercent ? 'warn' : 'good']);
  if (v.num_products != null) rows.push(['Products on shelf', fmt.int(v.num_products)]);
  if (v.max_product_pickup != null) rows.push(['Max product pickup', fmt.int(v.max_product_pickup)]);
  if (v.freshness_percent != null) rows.push(['Freshness', fmt.pct(v.freshness_percent)]);
  if (v.temperature_c != null) {
    const bad = range && (v.temperature_c < range[0] || v.temperature_c > range[1]);
    rows.push(['Temperature', fmt.temp(v.temperature_c) + (range ? `  (safe ${range[0]}..${range[1]})` : ''), range ? (bad ? 'crit' : 'good') : undefined]);
  }
  if (v.door_status != null) rows.push(['Door', String(v.door_status), v.door_status === 'OPEN' ? 'warn' : 'good']);
  if (v.power_w != null) rows.push(['Power', fmt.watts(v.power_w)]);
  if (stat?.intensity_lm != null) rows.push(['Intensity', `${fmt.int(stat.intensity_lm)} lm`]);
  if (v.status != null) rows.push(['Status', String(v.status), v.status === 'OPEN' ? 'good' : undefined]);
  if (v.transactions_today != null) rows.push(['Transactions today', fmt.int(v.transactions_today)]);
  if (v.avg_basket_inr != null && v.avg_basket_inr > 0) rows.push(['Avg basket', `₹ ${fmt.int(v.avg_basket_inr)}`]);

  return (
    <section className="selected">
      <div className="selected-head">
        <div>
          <div className="selected-kicker">Selected · {type ? TYPE_LABEL[type] : 'Object'}</div>
          <h2 className="selected-title">{prettyName(path)}</h2>
          <div className="selected-path">{path}</div>
        </div>
        <div className="selected-actions">
          <button type="button" className="btn btn-small" onClick={() => send({ cmd: 'focus', path })}>Focus</button>
          <button type="button" className="btn btn-small btn-ghost" onClick={() => send({ cmd: 'select', path: null })} aria-label="Clear selection">✕</button>
        </div>
      </div>
      {rows.length > 0 && (
        <dl className="selected-grid">
          {rows.map(([k, val, tone]) => (
            <div key={k} className="selected-item">
              <dt>{k}</dt>
              <dd className={tone ? `tone-text-${tone}` : undefined}>{val}</dd>
            </div>
          ))}
        </dl>
      )}
      {stat?.items && stat.items.length > 0 && (
        <div className="chips">
          {stat.items.map((it) => <span key={it} className="chip">{it}</span>)}
        </div>
      )}
      {!stat && !live && <p className="muted">No data for this object.</p>}
    </section>
  );
}
