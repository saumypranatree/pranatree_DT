import { useEffect, useRef, useState } from 'react';
import type { TwinState } from '../twin/types';

export interface EnvSample { ts: number; air_temp_c: number; humidity_pct: number; co2_ppm: number; }

export const HISTORY_WINDOW_MS = 30 * 60 * 1000;

/**
 * Last 30 minutes of store air readings for the Environment chart. The twin sends its own 30-minute history once
 * (first state after connecting); after that every state adds one sample. Kept in App, so switching pages keeps it.
 */
export function useEnvHistory(state: TwinState | null): EnvSample[] {
  const buf = useRef<EnvSample[]>([]);
  const [samples, setSamples] = useState<EnvSample[]>([]);

  useEffect(() => {
    const env = state?.environment;
    if (!env) return;
    const now = Date.now();
    const h = env.history;
    if (h) {
      buf.current = h.age_s.map((age, i) => ({
        ts: now - age * 1000, air_temp_c: h.air_temp_c[i], humidity_pct: h.humidity_pct[i], co2_ppm: h.co2_ppm[i],
      }));
    }
    const last = buf.current[buf.current.length - 1];
    if (!last || now - last.ts >= 900) {
      buf.current.push({ ts: now, air_temp_c: env.air_temp_c, humidity_pct: env.humidity_pct, co2_ppm: env.co2_ppm });
    }
    const cut = now - HISTORY_WINDOW_MS;
    let k = 0;
    while (k < buf.current.length && buf.current[k].ts < cut) k++;
    if (k) buf.current = buf.current.slice(k);
    setSamples(buf.current.slice());
  }, [state]);

  return samples;
}
