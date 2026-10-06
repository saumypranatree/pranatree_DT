import { useState } from 'react';
import { ALERTS, type DtData, type TwinCommand, type TwinSelection, type TwinState } from '../twin/types';
import { fmt, prettyName, TYPE_LABEL } from '../lib/names';
import { Icon } from './Icon';

interface Props {
  selection: TwinSelection | null;
  state: TwinState | null;
  data: DtData | null;
  send: (cmd: TwinCommand) => void;
}

const MAX_CHIPS = 4;

/** Compact card of the object selected in the twin: static values (dt_data.json) + live values (TwinState). */
export function SelectedCard({ selection, state, data, send }: Props) {
  const [collapsed, setCollapsed] = useState(false);
  if (!selection?.path) return null;
  const path = selection.path;
  const stat = data?.objects?.[path];
  const live = state?.fixtures[path];
  const type = selection.type ?? live?.type ?? stat?.type ?? null;
  const range = type ? ALERTS.tempRangeC[type] : undefined;
  const v = { ...stat, ...live };
  const rows: [string, string, string?][] = [];
  if (v.stock_percent != null) rows.push(['Stock', fmt.pct(v.stock_percent), v.stock_percent < ALERTS.lowStockPercent ? 'warn' : 'good']);
  if (v.num_products != null) rows.push(['Products', fmt.int(v.num_products)]);
  if (v.max_product_pickup != null) rows.push(['Max pickup', fmt.int(v.max_product_pickup)]);
  if (v.freshness_percent != null) rows.push(['Freshness', fmt.pct(v.freshness_percent)]);
  if (v.temperature_c != null) {
    const bad = range && (v.temperature_c < range[0] || v.temperature_c > range[1]);
    rows.push(['Temperature', fmt.temp(v.temperature_c), range ? (bad ? 'crit' : 'good') : undefined]);
  }
  if (range) rows.push(['Safe range', `${range[0]}..${range[1]} °C`]);
  if (v.door_status != null) rows.push(['Door', v.door_status === 'OPEN' ? 'Open' : 'Closed', v.door_status === 'OPEN' ? 'warn' : 'good']);
  if (v.power_w != null) rows.push(['Power', fmt.watts(v.power_w)]);
  if (stat?.intensity_lm != null) rows.push(['Intensity', `${fmt.int(stat.intensity_lm)} lm`]);
  if (v.status != null) rows.push(['Status', v.status === 'OPEN' ? 'Open' : 'Closed', v.status === 'OPEN' ? 'good' : undefined]);
  if (v.transactions_today != null) rows.push(['Served today', fmt.int(v.transactions_today)]);
  if (v.avg_basket_inr != null && v.avg_basket_inr > 0) rows.push(['Avg basket', `₹ ${fmt.int(v.avg_basket_inr)}`]);
  const items = stat?.items ?? [];

  return (
    <section className={`selected ${collapsed ? 'collapsed' : ''}`} aria-label="Selected object">
      <div className="selected-head">
        <button type="button" className="selected-toggle" onClick={() => setCollapsed((c) => !c)} title={collapsed ? 'Show details' : 'Hide details'}>
          <span className="selected-kicker">Selected · {type ? TYPE_LABEL[type] : 'Object'}</span>
          <span className="selected-title">{prettyName(path)}</span>
        </button>
        <div className="selected-actions">
          <button type="button" className="icon-btn" onClick={() => send({ cmd: 'focus', path })} title="Fly the camera to it">
            <Icon name="target" size={16} />
          </button>
          <button type="button" className="icon-btn" onClick={() => send({ cmd: 'select', path: null })} title="Clear selection" aria-label="Clear selection">
            <Icon name="close" size={16} />
          </button>
        </div>
      </div>
      {!collapsed && (
        <>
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
          {items.length > 0 && (
            <div className="chips" title={items.join(', ')}>
              {items.slice(0, MAX_CHIPS).map((it) => <span key={it} className="chip">{it}</span>)}
              {items.length > MAX_CHIPS && <span className="chip chip-more">+{items.length - MAX_CHIPS}</span>}
            </div>
          )}
          {!stat && !live && <p className="muted">No data for this object.</p>}
        </>
      )}
    </section>
  );
}
