import { ALERTS, type DtData, type FixtureLive, type TwinState } from '../twin/types';
import { prettyName } from './names';

export type Health = 'ok' | 'warn' | 'crit';

/** true / false = temperature inside / outside the type's safe range, null = no range or no temperature. */
export function tempInRange(f: FixtureLive): boolean | null {
  const r = ALERTS.tempRangeC[f.type];
  if (!r || f.temperature_c == null) return null;
  return f.temperature_c >= r[0] && f.temperature_c <= r[1];
}

export function stockHealth(p: number): Health {
  if (p < ALERTS.lowStockPercent / 2) return 'crit';
  if (p < ALERTS.lowStockPercent) return 'warn';
  return 'ok';
}

/* ------------------------------------------------------------------ shelves */
export interface ShelfRow {
  path: string;
  name: string;
  aisle: string;
  aisleOrder: number;
  stock: number;
  products: number | null;
  maxPickup: number | null;
  items: string[];
  health: Health;
}

/** "SM_Shelf_3A" -> Aisle 3, bread shelves -> Bakery, produce stands -> Produce. */
export function aisleOf(path: string, type: string): { aisle: string; order: number } {
  const m = /SM_Shelf_(\d+)[A-Za-z]*$/.exec(path);
  if (m) return { aisle: `Aisle ${Number(m[1])}`, order: Number(m[1]) };
  if (type === 'produce') return { aisle: 'Produce', order: 1001 };
  if (/Bread/i.test(path)) return { aisle: 'Bakery', order: 1000 };
  return { aisle: 'Other', order: 1002 };
}

/** Shelves + produce stands with live stock and their items from dt_data.json. */
export function shelfRows(state: TwinState | null, data: DtData | null): ShelfRow[] {
  if (!state) return [];
  return Object.entries(state.fixtures)
    .filter(([, f]) => (f.type === 'shelf' || f.type === 'produce') && f.stock_percent != null)
    .map(([path, f]) => {
      const stat = data?.objects?.[path];
      const { aisle, order } = aisleOf(path, f.type);
      return {
        path,
        name: prettyName(path),
        aisle,
        aisleOrder: order,
        stock: f.stock_percent!,
        products: f.num_products ?? stat?.num_products ?? null,
        maxPickup: f.max_product_pickup ?? stat?.max_product_pickup ?? null,
        items: stat?.items ?? [],
        health: stockHealth(f.stock_percent!),
      };
    });
}

/* ------------------------------------------------------------------ wall-fridge cabinets */
export interface DoorInfo { path: string; n: number; f: FixtureLive; inRange: boolean | null; open: boolean; }

export interface Cabinet {
  path: string;
  index: number;
  name: string;
  live: FixtureLive | undefined;   // the cabinet prim's own values
  doors: DoorInfo[];
  avg: number | null;
  min: number | null;
  max: number | null;
  open: number;
  power: number;                   // cabinet + its doors
  issues: string[];                // human-readable problems (temperature, open doors)
  health: Health;
}

const DOOR_RE = /WallRefrigerator_Door(\d*)$/;
const CAB_RE = /WallRefrigerator(\d*)$/;
export const DOORS_PER_CABINET = 5;

export function cabinetIndex(path: string): number {
  const m = CAB_RE.exec(path);
  return m ? Number(m[1] || 1) : 0;
}

/** Groups the wall-fridge doors under their cabinets (dt_data.json "cabinet"; else door number / 5). */
export function wallCabinets(state: TwinState | null, data: DtData | null): Cabinet[] {
  if (!state) return [];
  const range = ALERTS.tempRangeC.wall_fridge;
  const cabs = new Map<string, Cabinet>();
  const get = (path: string): Cabinet => {
    let c = cabs.get(path);
    if (!c) {
      const index = cabinetIndex(path);
      c = {
        path, index, name: `Wall Fridge ${index || '?'}`, live: state.fixtures[path], doors: [],
        avg: null, min: null, max: null, open: 0, power: 0, issues: [], health: 'ok',
      };
      cabs.set(path, c);
    }
    return c;
  };
  for (const [path, f] of Object.entries(state.fixtures)) {
    if (f.type !== 'wall_fridge') continue;
    const d = DOOR_RE.exec(path);
    if (!d) { get(path); continue; }
    const n = Number(d[1] || 1);
    const stated = data?.objects?.[path] as { cabinet?: unknown } | undefined;
    const idx = Math.ceil(n / DOORS_PER_CABINET);
    const cabPath = typeof stated?.cabinet === 'string' ? stated.cabinet : `/Root/SM_WallRefrigerator${idx === 1 ? '' : idx}`;
    get(cabPath).doors.push({ path, n, f, inRange: tempInRange(f), open: f.door_status === ALERTS.doorOpen });
  }
  for (const c of cabs.values()) {
    c.doors.sort((a, b) => a.n - b.n);
    const temps = c.doors.map((d) => d.f.temperature_c).filter((t): t is number => t != null);
    if (temps.length) {
      c.avg = temps.reduce((a, b) => a + b, 0) / temps.length;
      c.min = Math.min(...temps);
      c.max = Math.max(...temps);
    } else if (c.live?.temperature_c != null) {
      c.avg = c.min = c.max = c.live.temperature_c;
    }
    c.open = c.doors.filter((d) => d.open).length;
    c.power = (c.live?.power_w ?? 0) + c.doors.reduce((s, d) => s + (d.f.power_w ?? 0), 0);
    let crit = false;
    if (c.live && tempInRange(c.live) === false) {
      crit = true;
      c.issues.push(`Cabinet ${c.live.temperature_c! > range[1] ? 'too warm' : 'too cold'} ${c.live.temperature_c!.toFixed(1)} °C`);
    }
    if (c.live?.door_status === ALERTS.doorOpen) c.issues.push('Cabinet door open');
    for (const d of c.doors) {
      if (d.inRange === false) {
        crit = true;
        c.issues.push(`Door ${d.n} ${d.f.temperature_c! > range[1] ? 'too warm' : 'too cold'} ${d.f.temperature_c!.toFixed(1)} °C`);
      }
      if (d.open) c.issues.push(`Door ${d.n} open`);
    }
    c.health = crit ? 'crit' : c.issues.length ? 'warn' : 'ok';
  }
  return [...cabs.values()].sort((a, b) => a.index - b.index);
}
