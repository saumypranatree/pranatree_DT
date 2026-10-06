import { ALERTS, type TwinState } from '../twin/types';
import { fmt } from '../lib/names';
import { Stat } from '../components/Stat';

interface Props { state: TwinState | null; selectedPath: string | null; onFocus: (path: string) => void; }

const MAX_DOTS = 6;

/** Tills (queue, wait, served, basket) and the shopper mix. */
export function CheckoutsPage({ state, selectedPath, onFocus }: Props) {
  const s = state?.store;
  const checkouts = state?.checkouts ?? [];
  const open = checkouts.filter((c) => c.open);
  const waiting = open.reduce((n, c) => n + c.queue, 0);
  const served = checkouts.reduce((n, c) => n + c.served, 0);
  const avgWait = open.length ? open.reduce((n, c) => n + c.avg_wait_s, 0) / open.length : null;
  const long = open.filter((c) => c.queue >= ALERTS.longQueue).length;
  const cartPct = s && s.customers > 0 ? (s.carts / s.customers) * 100 : 0;

  return (
    <section className="panel page-panel">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Checkouts</h2>
          <div className="panel-sub">
            {open.length} of {checkouts.length} open · {waiting} waiting ·{' '}
            <span className={long ? 'tone-text-warn' : 'tone-text-good'}>{long ? `${long} long queue${long > 1 ? 's' : ''} (${ALERTS.longQueue}+)` : 'no long queues'}</span>
          </div>
        </div>
      </header>

      <div className="page-scroll">
        <div className="stat-grid stat-grid-4">
          <Stat label="People waiting" value={fmt.int(waiting)} tone={long ? 'warn' : undefined} />
          <Stat label="Avg wait" value={fmt.secs(avgWait)} />
          <Stat label="Served today" value={fmt.int(served)} />
          <Stat label="Open tills" value={state ? `${open.length}/${checkouts.length}` : '-'} />
        </div>

        <div className="table-scroll">
          <table className="data-table checkout-table">
            <thead>
              <tr>
                <th>Counter</th><th>Status</th><th>Queue</th><th className="num">Avg wait</th><th className="num">Served</th><th className="num">Avg basket</th>
              </tr>
            </thead>
            <tbody>
              {!state && <tr><td colSpan={6} className="muted">Waiting for twin data ...</td></tr>}
              {checkouts.map((c) => {
                const isLong = c.open && c.queue >= ALERTS.longQueue;
                const basket = state?.fixtures[c.path]?.avg_basket_inr;
                return (
                  <tr
                    key={c.path}
                    className={`row-click ${c.open ? '' : 'row-dim'} ${selectedPath === c.path ? 'row-active' : ''}`}
                    onClick={() => onFocus(c.path)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onFocus(c.path); } }}
                    tabIndex={0}
                    title={`${c.label} - show in twin`}
                  >
                    <td><span className="cell-strong">{c.label}</span></td>
                    <td><span className={`status-tag ${c.open ? 'tag-ok' : 'tag-muted'}`}>{c.open ? 'Open' : 'Closed'}</span></td>
                    <td>
                      {c.open ? (
                        <span className={`queue ${isLong ? 'queue-long' : ''}`}>
                          {Array.from({ length: Math.min(c.queue, MAX_DOTS) }, (_, i) => <i key={i} className="qdot" />)}
                          <b>{c.queue}</b>
                        </span>
                      ) : <span className="muted-inline">-</span>}
                    </td>
                    <td className="num">{c.open ? fmt.secs(c.avg_wait_s) : '-'}</td>
                    <td className="num">{fmt.int(c.served)}</td>
                    <td className="num">{basket ? `₹ ${fmt.int(basket)}` : '-'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <h3 className="subhead">Shoppers right now</h3>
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
      </div>
    </section>
  );
}
