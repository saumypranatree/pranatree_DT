import { ALERTS, type TwinState } from '../twin/types';
import { fmt } from '../lib/names';
import { Panel, SubHead } from './Panel';

interface Props { state: TwinState | null; onFocus: (path: string) => void; }

const MAX_DOTS = 5;

/** (a) Store KPIs + checkouts. */
export function StorePanel({ state, onFocus }: Props) {
  const s = state?.store;
  const cartPct = s && s.customers > 0 ? (s.carts / s.customers) * 100 : 0;
  const served = state?.checkouts.reduce((n, c) => n + c.served, 0) ?? 0;
  return (
    <Panel title="Store & checkouts" subtitle="Shoppers right now and the tills">
      <SubHead>Customer mix</SubHead>
      <div className="mix">
        <div className="mix-bar" aria-hidden>
          <div className="mix-a" style={{ width: `${cartPct}%` }} />
          <div className="mix-b" style={{ width: `${100 - cartPct}%` }} />
        </div>
        <div className="mix-legend">
          <span><i className="sw sw-a" />Carts <b>{fmt.int(s?.carts)}</b></span>
          <span><i className="sw sw-b" />Baskets <b>{fmt.int(s?.baskets)}</b></span>
        </div>
      </div>
      <div className="stat-grid">
        <Stat label="In store" value={fmt.int(s?.customers)} />
        <Stat label="Avg time" value={s ? `${fmt.dec(s.avg_time_in_store_min)} min` : '-'} />
        <Stat label="Avg stop" value={fmt.secs(s?.avg_stop_s)} />
      </div>

      <SubHead>Checkouts <span className="subhead-note">{fmt.int(served)} served today</span></SubHead>
      <div className="table checkout-table" role="table">
        <div className="tr th" role="row">
          <span>Counter</span><span>Queue</span><span className="num">Wait</span><span className="num">Served</span>
        </div>
        {state?.checkouts.map((c) => {
          const long = c.open && c.queue >= ALERTS.longQueue;
          return (
            <button key={c.path} type="button" className={`tr clickable ${c.open ? '' : 'closed'}`} onClick={() => onFocus(c.path)} title="Show in twin">
              <span className="co-name">
                <i className={`co-dot ${c.open ? 'open' : 'closed'}`} aria-label={c.open ? 'open' : 'closed'} />
                {c.label}
              </span>
              <span className={`queue ${long ? 'queue-long' : ''}`}>
                {c.open ? (
                  <>
                    {Array.from({ length: Math.min(c.queue, MAX_DOTS) }, (_, i) => <i key={i} className="qdot" />)}
                    <b>{c.queue}</b>
                  </>
                ) : <span className="co-closed">Closed</span>}
              </span>
              <span className="num">{c.open ? fmt.secs(c.avg_wait_s) : '-'}</span>
              <span className="num">{fmt.int(c.served)}</span>
            </button>
          );
        })}
      </div>
    </Panel>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
    </div>
  );
}
