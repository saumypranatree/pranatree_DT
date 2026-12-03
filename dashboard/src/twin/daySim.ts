/** Simulated store day for the `?demo` twin - the same model as store_day.py in the extension (keep both in step):
 *  one day 6 AM .. 11 PM plays in 3 real minutes; the hour only drives how many shoppers are in the store. SIMULATED:
 *  the crowd curve is an ASSUMED typical supermarket day, not measured footfall. */
export const DAY_START_H = 6;
export const DAY_END_H = 23;
export const DAY_REAL_S = 180;
export const HOUR_REAL_S = DAY_REAL_S / (DAY_END_H - DAY_START_H);
export const MAX_SHOPPERS = 40;

const CROWD_CURVE: [number, number][] = [[6, 0], [7, 0], [9, 0.15], [12, 0.6], [15, 0.7], [18, 1], [21, 0.75], [23, 0.1]];

export function crowdShare(hour: number): number {
  const p = CROWD_CURVE;
  if (hour <= p[0][0]) return p[0][1];
  for (let i = 1; i < p.length; i++) {
    if (hour <= p[i][0]) {
      const [h0, v0] = p[i - 1];
      const [h1, v1] = p[i];
      return v0 + ((v1 - v0) * (hour - h0)) / (h1 - h0);
    }
  }
  return p[p.length - 1][1];
}

export function targetShoppers(hour: number, max = MAX_SHOPPERS): number {
  return Math.max(0, Math.min(max, Math.round(crowdShare(hour) * max)));
}

/** 6.5 -> '6:30 AM', 12 -> '12:00 PM', 23 -> '11:00 PM'. */
export function formatHour(hour: number): string {
  const minutes = Math.round(hour * 60) % (24 * 60);
  const h24 = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `${h24 % 12 || 12}:${String(m).padStart(2, '0')} ${h24 < 12 ? 'AM' : 'PM'}`;
}
