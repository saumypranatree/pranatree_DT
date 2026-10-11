import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { TwinState } from '../twin/types';
import { alertIcon, severityTone, type AlertKind, type TwinAlert } from '../lib/alerts';
import { fmt } from '../lib/names';
import { avgStock, totalPower } from '../lib/derived';
import type { Route } from '../hooks/useHashRoute';
import { Icon } from '../components/Icon';
import { ENV_KEYS, ENV_META, envLevel, fmtEnv, toneOf } from '../lib/environment';

interface Props {
  state: TwinState | null;
  alerts: TwinAlert[];
  onShowAlert: (a: TwinAlert) => void;
  navigate: (r: Route) => void;
}

type Tone = 'good' | 'warn' | 'crit' | undefined;

/** Overview: headline numbers above the big live twin. Each card links to its page; alerts open a list. */
export function OverviewPage({ state, alerts, onShowAlert, navigate }: Props) {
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
      <Kpi
        label="Total power" value={state ? fmt.dec(totalPower(state) / 1000, 1) : '-'} unit="kW"
        sub={state?.store_lights
          ? `lights ${fmt.watts(state.store_lights.power_w + (state.outdoor_lights?.power_w ?? 0))} · ${state.store_lights.level_pct ? `${Math.round(state.store_lights.level_pct)} %` : 'off'}`
          : 'fridges, vending, lights'}
        onClick={() => navigate('fridges')}
      />
      <ClimateKpi state={state} onClick={() => navigate('environment')} />
      <AlertsKpi alerts={alerts} ready={state != null} crit={crit} onShow={onShowAlert} />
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

/** Wide card: store air temperature, humidity and CO2, each coloured by its level. */
function ClimateKpi({ state, onClick }: { state: TwinState | null; onClick: () => void }) {
  const env = state?.environment;
  if (state && !env) return null;   // older twin without the environment model
  const levels = ENV_KEYS.map((k) => envLevel(k, env?.[k]));
  const tone: Tone = !env ? undefined : levels.includes('critical') ? 'crit' : levels.includes('warning') ? 'warn' : undefined;
  return (
    <button type="button" className={`kpi kpi-climate ${tone ? `kpi-${tone}` : ''}`} onClick={onClick} title="Store climate - open the Environment page">
      <span className="kpi-label">Store climate{env?.simulated ? ' (simulated)' : ''}<Icon name="chevron" size={14} className="kpi-go" /></span>
      <span className="climate-vals">
        {ENV_KEYS.map((k, i) => (
          <span key={k} className={`climate-val ${env && levels[i] !== 'ok' ? `tone-text-${toneOf(levels[i])}` : ''}`}>
            <span className="kpi-value">{fmtEnv(k, env?.[k])}<span className="kpi-unit">{ENV_META[k].unit}</span></span>
            <span className="kpi-sub">{ENV_META[k].short}</span>
          </span>
        ))}
      </span>
    </button>
  );
}

const KIND: Record<AlertKind, string> = { stock: 'Stock', temp: 'Temperature', door: 'Door', queue: 'Queue', env: 'Store air' };

function AlertsKpi({ alerts, ready, crit, onShow }: { alerts: TwinAlert[]; ready: boolean; crit: number; onShow: (a: TwinAlert) => void }) {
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
          {alerts.length === 0 && <div className="alert-ok">All fixtures and store air in range, no long queues.</div>}
          <div className="alerts-pop-list">
            {alerts.map((a) => (
              <button
                key={a.id}
                type="button"
                className={`alert alert-${a.severity}`}
                onClick={() => { onShow(a); setOpen(false); }}
                title={a.path ? 'Show in twin' : 'Open the Environment page'}
              >
                <Icon name={alertIcon(a)} size={20} tone={severityTone(a.severity)} className="alert-icon" />
                <span className="alert-body">
                  <span className="alert-title">{a.title}</span>
                  <span className="alert-detail">
                    <span className="alert-sev">{a.severity === 'critical' ? 'Critical' : 'Warning'} · {KIND[a.kind]}</span> {a.detail}
                  </span>
                </span>
                <span className="alert-go"><Icon name="target" size={15} /> {a.path ? 'Show' : 'Open'}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
