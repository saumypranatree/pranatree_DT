import { ALERTS, type EnvKey, type IncidentKind } from '../twin/types';
import type { IconName } from '../components/Icon';

export type EnvLevel = 'ok' | 'warning' | 'critical';

/** Display info of the three store-wide readings. */
export const ENV_META: Record<EnvKey, { label: string; short: string; unit: string; decimals: number; color: string }> = {
  air_temp_c: { label: 'Air temperature', short: 'Air', unit: '°C', decimals: 1, color: '#ffc001' },
  humidity_pct: { label: 'Humidity', short: 'Humidity', unit: '%', decimals: 0, color: '#6aa9ff' },
  co2_ppm: { label: 'CO₂', short: 'CO₂', unit: 'ppm', decimals: 0, color: '#5cc337' },
};
export const ENV_KEYS: EnvKey[] = ['air_temp_c', 'humidity_pct', 'co2_ppm'];

/** Icon of each simulated incident (menu, running list, Environment page). */
export const INCIDENT_ICON: Record<IncidentKind, IconName> = {
  fridge_failure: 'fridgeFail', door_open: 'doorOpen', ventilation_failure: 'ventFail', ac_failure: 'acFail',
};

export const INCIDENTS: { kind: IncidentKind; label: string; hint: string; fridge?: boolean }[] = [
  { kind: 'fridge_failure', label: 'Fridge failure', hint: 'Cooling fails: a cabinet warms past 5 °C in ~30-50 s', fridge: true },
  { kind: 'door_open', label: 'Door left open', hint: 'A fridge door stays open and warms (~40-60 s)', fridge: true },
  { kind: 'ventilation_failure', label: 'Ventilation failure', hint: 'CO₂ rises: warning ~40 s, critical ~75 s' },
  { kind: 'ac_failure', label: 'AC failure', hint: 'Store air + bakery warm up: alert after ~60-90 s' },
];

/** Level of a store-wide reading with the thresholds in ALERTS.env (same as store_env.ENV_LIMITS). */
export function envLevel(key: EnvKey, value: number | null | undefined): EnvLevel {
  if (value == null) return 'ok';
  const lim = ALERTS.env[key];
  for (const sev of ['critical', 'warning'] as const) {
    const [lo, hi] = lim[sev];
    if ((lo != null && value < lo) || (hi != null && value > hi)) return sev;
  }
  return 'ok';
}

/** "18-26 °C", "< 1000 ppm" */
export function rangeText(key: EnvKey, sev: 'warning' | 'critical' = 'warning'): string {
  const [lo, hi] = ALERTS.env[key][sev];
  const u = ENV_META[key].unit;
  if (lo == null) return `< ${hi} ${u}`;
  if (hi == null) return `> ${lo} ${u}`;
  return `${lo}-${hi} ${u}`;
}

export function fmtEnv(key: EnvKey, value: number | null | undefined): string {
  return value == null ? '-' : value.toFixed(ENV_META[key].decimals);
}

export const toneOf = (l: EnvLevel) => (l === 'critical' ? 'crit' : l === 'warning' ? 'warn' : 'good') as 'crit' | 'warn' | 'good';
