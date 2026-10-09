import { useEffect, useRef, useState } from 'react';
import type { TwinState } from '../twin/types';
import { lightingPower, totalPower } from '../lib/derived';
import { HISTORY_WINDOW_MS } from './useEnvHistory';

export interface PowerSample { ts: number; lighting_w: number; total_w: number; }

/**
 * Last 30 minutes of lighting power and total power (Fridges & energy page). Same pattern as useEnvHistory: the twin
 * sends its own 30-minute history once (store_lights.history in the first state after connecting; t_s = seconds
 * relative to that state, <= 0); after that every state adds one sample. Kept in App, so switching pages keeps it.
 */
export function usePowerHistory(state: TwinState | null): PowerSample[] {
  const buf = useRef<PowerSample[]>([]);
  const [samples, setSamples] = useState<PowerSample[]>([]);

  useEffect(() => {
    if (!state?.store_lights) return;
    const now = Date.now();
    const h = state.store_lights.history;
    if (h) {
      buf.current = h.t_s.map((t, i) => ({ ts: now + t * 1000, lighting_w: h.lighting_w[i], total_w: h.total_w[i] }));
    }
    const last = buf.current[buf.current.length - 1];
    if (!last || now - last.ts >= 900) {
      buf.current.push({ ts: now, lighting_w: lightingPower(state), total_w: totalPower(state) });
    }
    const cut = now - HISTORY_WINDOW_MS;
    let k = 0;
    while (k < buf.current.length && buf.current[k].ts < cut) k++;
    if (k) buf.current = buf.current.slice(k);
    setSamples(buf.current.slice());
  }, [state]);

  return samples;
}
