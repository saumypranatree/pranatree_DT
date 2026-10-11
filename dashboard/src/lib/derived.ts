import { STORE_LIGHTS, type FixtureLive, type FixtureType, type TwinState, type TwinStoreLights } from '../twin/types';

export const POWER_GROUPS: { types: FixtureType[]; title: string }[] = [
  { types: ['wall_fridge'], title: 'Wall fridges' },
  { types: ['fridge'], title: 'Fridges' },
  { types: ['meat_fridge'], title: 'Meat fridges' },
  { types: ['vending'], title: 'Vending' },
  { types: ['bakery'], title: 'Bakery counters' },
  { types: ['light'], title: 'Lights' },
];

export function fixturesOf(state: TwinState, types: FixtureType[]): [string, FixtureLive][] {
  return Object.entries(state.fixtures).filter(([, f]) => types.includes(f.type));
}

/** Power of every fixture that is not a light (fridges, vending, bakery, ...). */
export function nonLightPower(state: TwinState): number {
  return Object.values(state.fixtures).reduce((s, f) => s + (f.type === 'light' ? 0 : f.power_w ?? 0), 0);
}

/** Store lighting power: the store-lights dimmer (indoor lamps + light grid); older twins: the 'light' fixtures. */
export function lightingPower(state: TwinState): number {
  if (state.store_lights) return state.store_lights.power_w;
  return Object.values(state.fixtures).reduce((s, f) => s + (f.type === 'light' ? f.power_w ?? 0 : 0), 0);
}

/** Outdoor lights (parking lot / facade lamps, on / off); 0 for twins without them. */
export function outdoorPower(state: TwinState): number {
  return state.outdoor_lights?.power_w ?? 0;
}

/** Total power (docs/DASHBOARD_CONTRACT.md): non-light fixtures + store_lights.power_w + outdoor_lights.power_w - the
 * light-grid fixture's own power_w is already part of store_lights, so it is not counted twice. */
export function totalPower(state: TwinState): number {
  return nonLightPower(state) + lightingPower(state) + outdoorPower(state);
}

export function avgStock(state: TwinState): number | null {
  const v = Object.values(state.fixtures)
    .filter((f) => (f.type === 'shelf' || f.type === 'produce') && f.stock_percent != null)
    .map((f) => f.stock_percent!);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}

/** Store lights at another dimmer level (immediate feedback while dragging, before the twin reports back). */
export function storeLightsAt(sl: TwinStoreLights, level: number): TwinStoreLights {
  const l = Math.min(100, Math.max(0, level));
  const factor = l <= 0 ? 0 : STORE_LIGHTS.standbyFraction + (1 - STORE_LIGHTS.standbyFraction) * l / 100;
  const lumenPerLamp = sl.level_pct > 0 && sl.lamps > 0 ? sl.lumen / (sl.lamps * sl.level_pct / 100) : STORE_LIGHTS.lumenPerLamp;
  return {
    ...sl, level_pct: l, lamps_on: l > 0 ? sl.lamps : 0,
    power_w: sl.lamps * sl.rated_w_per_lamp * factor, lumen: sl.lamps * lumenPerLamp * l / 100, history: undefined,
  };
}
