import type { TwinState } from '../twin/types';
import type { TwinAlert } from '../lib/alerts';
import { fmt } from '../lib/names';
import { totalPower, avgStock } from '../lib/derived';

interface Props { state: TwinState | null; alerts: TwinAlert[]; }

interface Kpi { label: string; value: string; unit?: string; sub: string; tone?: 'good' | 'warn' | 'crit'; }

export function KpiRow({ state, alerts }: Props) {
  const s = state?.store;
  const hours = state ? Math.max(state.sim_time_s / 3600, 1e-6) : 0;
  const open = state?.checkouts.filter((c) => c.open) ?? [];
  const queued = open.reduce((n, c) => n + c.queue, 0);
  const crit = alerts.filter((a) => a.severity === 'critical').length;
  const stock = state ? avgStock(state) : null;
  const kpis: Kpi[] = [
    { label: 'Customers in store', value: fmt.int(s?.customers), sub: s ? `${s.carts} carts · ${s.baskets} baskets` : '-' },
    { label: 'Avg time in store', value: fmt.dec(s?.avg_time_in_store_min), unit: 'min', sub: 'per visit' },
    { label: 'Visits per hour', value: s ? fmt.int(s.visits_total / hours) : '-', sub: s ? `${fmt.int(s.visits_total)} zone visits` : '-' },
    { label: 'Avg stop time', value: fmt.int(s?.avg_stop_s), unit: 's', sub: 'at a shelf / fridge' },
    { label: 'Checkouts open', value: state ? `${open.length}/${state.checkouts.length}` : '-', sub: `${queued} waiting`, tone: queued >= 10 ? 'warn' : undefined },
    { label: 'Avg stock', value: stock == null ? '-' : fmt.int(stock), unit: '%', sub: 'shelves + produce', tone: stock != null && stock < 40 ? 'warn' : undefined },
    { label: 'Total power', value: state ? fmt.dec(totalPower(state) / 1000, 1) : '-', unit: 'kW', sub: 'fridges, vending, lights' },
    {
      label: 'Active alerts', value: state ? String(alerts.length) : '-', sub: state ? `${crit} critical` : '-',
      tone: !state ? undefined : crit > 0 ? 'crit' : alerts.length > 0 ? 'warn' : 'good',
    },
  ];
  return (
    <div className="kpi-row">
      {kpis.map((k) => (
        <div key={k.label} className={`kpi ${k.tone ? `kpi-${k.tone}` : ''}`}>
          <div className="kpi-label">{k.label}</div>
          <div className="kpi-value">
            {k.value}
            {k.unit && <span className="kpi-unit">{k.unit}</span>}
          </div>
          <div className="kpi-sub">{k.sub}</div>
        </div>
      ))}
    </div>
  );
}
