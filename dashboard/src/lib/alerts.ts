import { ALERTS, type TwinState } from '../twin/types';
import { prettyName } from './names';
import { ENV_KEYS, ENV_META, envLevel, fmtEnv, rangeText } from './environment';

export type AlertKind = 'stock' | 'temp' | 'door' | 'queue' | 'env';
export type AlertSeverity = 'critical' | 'warning';

export interface TwinAlert {
  id: string;
  kind: AlertKind;
  severity: AlertSeverity;
  path: string;                  // fixture to show in the twin ('' = store-wide reading)
  title: string;
  detail: string;
}

const SEVERITY_ORDER: Record<AlertSeverity, number> = { critical: 0, warning: 1 };

/** Alerts that pop up as a toast with a sound when they start (stock / queues only show in the lists). */
export const NOTIFY_KINDS: AlertKind[] = ['temp', 'door', 'env'];

/** All current alerts, computed from TwinState.fixtures + checkouts + environment with the thresholds in ALERTS. */
export function computeAlerts(state: TwinState | null): TwinAlert[] {
  if (!state) return [];
  const out: TwinAlert[] = [];
  for (const [path, f] of Object.entries(state.fixtures)) {
    const name = prettyName(path);
    if ((f.type === 'shelf' || f.type === 'produce') && f.stock_percent != null && f.stock_percent < ALERTS.lowStockPercent) {
      out.push({
        id: `stock:${path}`, kind: 'stock', path,
        severity: f.stock_percent < ALERTS.lowStockPercent / 2 ? 'critical' : 'warning',
        title: `Low stock - ${name}`,
        detail: `${Math.round(f.stock_percent)}% left (below ${ALERTS.lowStockPercent}%)`,
      });
    }
    const range = ALERTS.tempRangeC[f.type];
    if (range && f.temperature_c != null && (f.temperature_c < range[0] || f.temperature_c > range[1])) {
      const hot = f.temperature_c > range[1];
      out.push({
        id: `temp:${path}`, kind: 'temp', path, severity: 'critical',
        title: `${hot ? 'Too warm' : 'Too cold'} - ${name}`,
        detail: `${f.temperature_c.toFixed(1)} °C (safe ${range[0]}..${range[1]} °C)`,
      });
    }
    if (f.door_status === ALERTS.doorOpen) {
      out.push({
        id: `door:${path}`, kind: 'door', path, severity: 'warning',
        title: `Door open - ${name}`, detail: 'Close the door to keep the cold chain',
      });
    }
  }
  const env = state.environment;
  if (env) {
    for (const key of ENV_KEYS) {
      const lvl = envLevel(key, env[key]);
      if (lvl === 'ok') continue;
      const m = ENV_META[key];
      const high = key === 'co2_ppm' || env[key] > (ALERTS.env[key].warning[1] ?? Infinity);
      out.push({
        id: `env:${key}`, kind: 'env', path: '', severity: lvl,
        title: `${key === 'co2_ppm' ? 'CO₂ high' : `${m.label} too ${high ? 'high' : 'low'}`} - store`,
        detail: `${fmtEnv(key, env[key])} ${m.unit} (normal ${rangeText(key)})`,
      });
    }
  }
  for (const c of state.checkouts) {
    if (c.open && c.queue >= ALERTS.longQueue) {
      out.push({
        id: `queue:${c.path}`, kind: 'queue', path: c.path,
        severity: c.queue >= ALERTS.longQueue + 2 ? 'critical' : 'warning',
        title: `Long queue - ${c.label}`,
        detail: `${c.queue} waiting, ~${Math.round(c.avg_wait_s)} s wait`,
      });
    }
  }
  return out.sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] || a.title.localeCompare(b.title));
}
