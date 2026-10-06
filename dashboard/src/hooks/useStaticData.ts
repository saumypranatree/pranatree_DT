import { useEffect, useState } from 'react';
import type { DtData } from '../twin/types';

/** Static fixture data (items, nominal values) from /data/dt_data.json, loaded once. */
export function useStaticData(url = '/data/dt_data.json'): DtData | null {
  const [data, setData] = useState<DtData | null>(null);
  useEffect(() => {
    let alive = true;
    fetch(url, { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d: DtData) => alive && setData(d))
      .catch((err) => console.warn(`cannot load ${url}`, err));
    return () => { alive = false; };
  }, [url]);
  return data;
}
