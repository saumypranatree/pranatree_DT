import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { TwinState } from '../twin/types';
import type { AlertKind, TwinAlert } from '../lib/alerts';
import { fmt } from '../lib/names';
import { avgStock, totalPower } from '../lib/derived';
import type { Route } from '../hooks/useHashRoute';
import { Icon } from '../components/Icon';

interface Props {
  state: TwinState | null;
  alerts: TwinAlert[];
  onFocus: (path: string) => void;
  navigate: (r: Route) => void;
}

type Tone = 'good' | 'warn' | 'crit' | undefined;

/** Overview: six headline numbers above the big live twin. Each card links to its page; alerts open a list. */
export function OverviewPage({ state, alerts, onFocus, navigate }: Props) {
  const s = state?.store;
  const open = state?.checkouts.filter((c) => c.open) ?? [];
  const queued = open.reduce((n, c) => n + c.queue, 0);
  const crit = alerts.filter((a) => a.severity === 'critical').length;
  const stock = state ? avgStock(state) : null;
  const low = alerts.filter((a) => a.kind === 'stock').length;

  return (
    <div className="kpi-row">
      <Kpi label="Customers in store" value={fmt.int(s?.customers)} sub={s ? `${s.carts} carts · ${s.baskets} baskets` : '-'} onClick={() => navigate('zones')} />
      <Kpi
        label="Checkouts open" value={state ? `${open.length}/${state.checkouts.length}` : '-'}
        sub={state ? `${queued} people waiting` : '-'} tone={queued >= 10 ? 'warn' : undefined} onClick={() => navigate('checkouts')}
      />
      <Kpi
        label="Average stock" value={stock == null ? '-' : fmt.int(stock)} unit="%"
        sub={state ? (low ? `${low} shel${low > 1 ? 'ves' : 'f'} low` : 'no shelf low') : '-'} tone={stock != null && stock < 40 ? 'warn' : undefined}
        onClick={() => navigate('shelves')}
      />
      <Kpi label="Total power" value={state ? fmt.dec(totalPower(state) / 1000, 1) : '-'} unit="kW" sub="fridges, vending, lights" onClick={() => navigate('fridges')} />
      <AlertsKpi alerts={alerts} ready={state != null} crit={crit} onFocus={onFocus} />
      <Kpi label="Avg time in store" value={fmt.dec(s?.avg_time_in_store_min)} unit="min" sub="per visit" onClick={() => navigate('zones')} />
    </div>
  );
}

interface KpiProps { label: string; value: string; unit?: string; sub: ReactNode; tone?: Tone; onClick?: () => void; }

function Kpi({ label, value, unit, sub, tone, onClick }: KpiProps) {
  return (
    <button type="button" className={`kpi ${tone ? `kpi-${tone}` : ''}`} onClick={onClick} title={`${label} - open details`}>
      <span className="kpi-label">{label}<Icon name="chevron" size={14} className="kpi-go" /></span>
      <span className="kpi-value">
        {value}
        {unit && <span className="kpi-unit">{unit}</span>}
      </span>
      <span className="kpi-sub">{sub}</span>
    </button>
  );
}

const KIND: Record<AlertKind, string> = { stock: 'Stock', temp: 'Temperature', door: 'Door', queue: 'Queue' };

function AlertsKpi({ alerts, ready, crit, onFocus }: { alerts: TwinAlert[]; ready: boolean; crit: number; onFocus: (p: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);
  const tone: Tone = !ready ? undefined : crit > 0 ? 'crit' : alerts.length > 0 ? 'warn' : 'good';
  return (
    <div className="kpi-wrap" ref={ref}>
      <button
        type="button"
        className={`kpi ${tone ? `kpi-${tone}` : ''} ${open ? 'open' : ''}`}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="dialog"
        title="Show the active alerts"
      >
        <span className="kpi-label">Active alerts<Icon name="chevron" size={14} className="kpi-go kpi-go-down" /></span>
        <span className="kpi-value">{ready ? alerts.length : '-'}</span>
        <span className="kpi-sub">{ready ? (alerts.length ? `${crit} critical · click to list` : 'all clear') : '-'}</span>
      </button>
      {open && (
        <div className="alerts-pop" role="dialog" aria-label="Active alerts">
          <div className="alerts-pop-head">
            <span>Active alerts</span>
            <span className="muted">click one to show it in the twin</span>
          </div>
          {alerts.length === 0 && <div className="alert-ok">All fixtures in range, no long queues.</div>}
          <div className="alerts-pop-list">
            {alerts.map((a) => (
              <button
                key={a.id}
                type="button"
                className={`alert alert-${a.severity}`}
                onClick={() => { onFocus(a.path); setOpen(false); }}
                title="Show in twin"
              >
                <Icon name="alert" size={16} className="alert-icon" />
                <span className="alert-body">
                  <span className="alert-title">{a.title}</span>
                  <span className="alert-detail">
                    <span className="alert-sev">{a.severity === 'critical' ? 'Critical' : 'Warning'} · {KIND[a.kind]}</span> {a.detail}
                  </span>
                </span>
                <span className="alert-go"><Icon name="target" size={15} /> Show</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
