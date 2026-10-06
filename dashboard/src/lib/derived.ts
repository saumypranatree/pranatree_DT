import type { FixtureLive, FixtureType, TwinState } from '../twin/types';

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

export function totalPower(state: TwinState): number {
  return Object.values(state.fixtures).reduce((s, f) => s + (f.power_w ?? 0), 0);
}

export function avgStock(state: TwinState): number | null {
  const v = Object.values(state.fixtures)
    .filter((f) => (f.type === 'shelf' || f.type === 'produce') && f.stock_percent != null)
    .map((f) => f.stock_percent!);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}
