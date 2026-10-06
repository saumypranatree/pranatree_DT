import type { FixtureType } from '../twin/types';

/** "/Root/SM_WallRefrigerator_Door15" -> "Wall Fridge Door 15", "/Root/SM_CheckoutCounter_02" -> "Checkout 2". */
export function prettyName(path: string): string {
  let n = path.split('/').pop() ?? path;
  n = n.replace(/^SM_/, '');
  const checkout = /^CheckoutCounter_?0*(\d+)$/.exec(n);
  if (checkout) return `Checkout ${checkout[1]}`;
  const shelf = /^Shelf_(\d+[A-Za-z]*)$/.exec(n);
  if (shelf) return `Shelf ${shelf[1]}`;
  // wall-fridge cabinet / door without a number is #1 ("SM_WallRefrigerator", "SM_WallRefrigerator_Door")
  const wall = /^WallRefrigerator(_Door)?(\d*)$/.exec(n);
  if (wall) return `Wall Fridge ${wall[1] ? 'Door ' : ''}${Number(wall[2] || 1)}`;
  n = n
    .replace('WallRefrigerator', 'Wall Fridge ')
    .replace('MeatRefrigerator', 'Meat Fridge ')
    .replace('Refrigerator', 'Fridge ')
    .replace('RFVending', 'Vending ')
    .replace('WoodStand', 'Produce Stand ')
    .replace('BakeryCounter', 'Bakery Counter ');
  n = n
    .replace(/_/g, ' ')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/([A-Za-z])(\d)/g, '$1 $2')
    .replace(/\s+/g, ' ')
    .replace(/\b0+(\d)/g, '$1')      // "Meat Fridge 01" -> "Meat Fridge 1"
    .trim();
  return n || path;
}

export const TYPE_LABEL: Record<FixtureType, string> = {
  shelf: 'Shelf',
  wall_fridge: 'Wall fridge',
  fridge: 'Fridge',
  meat_fridge: 'Meat fridge',
  vending: 'Vending',
  light: 'Light',
  checkout: 'Checkout',
  bakery: 'Bakery',
  produce: 'Produce',
};

export const fmt = {
  int: (v: number | undefined | null) => (v == null || !isFinite(v) ? '-' : Math.round(v).toLocaleString('en-IN')),
  dec: (v: number | undefined | null, d = 1) => (v == null || !isFinite(v) ? '-' : v.toFixed(d)),
  pct: (v: number | undefined | null) => (v == null || !isFinite(v) ? '-' : `${Math.round(v)}%`),
  temp: (v: number | undefined | null) => (v == null || !isFinite(v) ? '-' : `${v.toFixed(1)} °C`),
  watts: (v: number | undefined | null) =>
    v == null || !isFinite(v) ? '-' : v >= 1000 ? `${(v / 1000).toFixed(2)} kW` : `${Math.round(v)} W`,
  secs: (v: number | undefined | null) => (v == null || !isFinite(v) ? '-' : `${Math.round(v)} s`),
};
