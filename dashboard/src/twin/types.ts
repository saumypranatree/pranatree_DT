/**
 * SHARED CONTRACT between the dashboard (dashboard/) and the Isaac Sim extension (twin bridge).
 * See docs/DASHBOARD_CONTRACT.md. Change only together with the Python side (twin_bridge.py).
 *
 * Envelope on the wire (both directions): { event_type: string, payload: object }
 *   Kit -> web: "dtState" (TwinState, ~1 per second), "dtSelection" (TwinSelection, on change)
 *   web -> Kit: "dtCommand" (TwinCommand)
 * Stage units are centimetres; prim paths are USD paths such as "/Root/SM_Shelf_1A".
 */

export type FixtureType =
  | 'shelf' | 'wall_fridge' | 'fridge' | 'meat_fridge' | 'vending' | 'light' | 'checkout' | 'bakery' | 'produce';

/** One object from data/dt_data.json "objects" (static placeholder values). */
export interface FixtureData {
  type: FixtureType;
  items?: string[];
  max_product_pickup?: number;
  num_products?: number;
  stock_percent?: number;        // 0..100
  freshness_percent?: number;    // 0..100
  door_status?: 'OPEN' | 'CLOSED' | string;
  temperature_c?: number;
  power_w?: number;
  intensity_lm?: number;
  status?: 'OPEN' | 'CLOSED' | string;   // checkouts
  transactions_today?: number;
  avg_basket_inr?: number;
}

/** data/dt_data.json as served at /data/dt_data.json */
export interface DtData {
  objects: Record<string, FixtureData>;
  heatmap?: unknown;
  [key: string]: unknown;
}

/** Live values of one fixture as currently shown in the twin (placeholder values drift slowly). */
export interface FixtureLive {
  type: FixtureType;
  stock_percent?: number;
  num_products?: number;
  max_product_pickup?: number;
  freshness_percent?: number;
  door_status?: string;
  temperature_c?: number;
  power_w?: number;
  status?: string;
  transactions_today?: number;
  avg_basket_inr?: number;
}

export interface ZoneStat { zone: string; title: string; visits_per_hour: number; }
export interface CheckoutStat {
  path: string; label: string; open: boolean; queue: number; avg_wait_s: number; served: number;
}
export interface AisleStat { name: string; fixtures: string[]; visits_per_hour: number; top_item: string; }
export interface ProductStat { name: string; units: number; }

/** Kit -> web, about once per second. */
export interface TwinState {
  sim_time_s: number;
  store: {
    customers: number; carts: number; baskets: number;
    avg_time_in_store_min: number; visits_total: number; avg_stop_s: number;
  };
  zones: ZoneStat[];
  checkouts: CheckoutStat[];
  aisles: AisleStat[];             // ranked, most visited first
  products: ProductStat[];         // best sellers, most units first
  fixtures: Record<string, FixtureLive>;   // keyed by prim path
  camera: { current: string | null; moving: boolean };
  /** roof: the store's glass ceiling shown (missing from extensions before 1.14). */
  layers: { heatmap: boolean; customers: boolean; aisles: boolean; in_scene: boolean; glow: number; roof?: boolean };
  perf: { render_fps: number | null; longest_stall_ms: number | null; profile: string };
  /** Daylight + shadows (twin_bridge >= 1.13; missing from older extensions). */
  lighting?: TwinLighting;
}

/** Sun (session-layer distant light) and renderer shadows. Direction: elevation above the horizon, azimuth =
 * compass direction OF the sun, clockwise from the store's north (+Y): 90 = east, 180 = south (entrance), 270 = west. */
export interface TwinLighting {
  sun: boolean;
  intensity: number;
  elevation_deg: number;
  azimuth_deg: number;
  shadows: boolean;
}

/** Ranges the twin accepts for the light command (values outside are clamped). */
export const LIGHT_LIMITS = {
  intensity: [0, 20000],
  elevation_deg: [5, 90],
  azimuth_deg: [0, 360],
} as const;

/** Kit -> web when the selection in the twin changes (click in the viewport). null = nothing selected. */
export interface TwinSelection { path: string | null; type: FixtureType | null; }

/** web -> Kit */
export type TwinCommand =
  | { cmd: 'focus'; path: string }                 // glide camera to the object and select it
  | { cmd: 'select'; path: string | null }         // select (pins its info panel) / clear selection
  | { cmd: 'camera'; name: 'Camera 1' | 'Camera 2' }
  | { cmd: 'reset_cameras' }
  | { cmd: 'layer'; layer: 'heatmap' | 'customers' | 'aisles' | 'roof'; on: boolean }
  | { cmd: 'glow'; value: number }
  // sun / shadows; every field optional - only the given ones change
  | { cmd: 'light'; sun?: boolean; intensity?: number; elevation_deg?: number; azimuth_deg?: number; shadows?: boolean };

export type TwinStatus = 'connecting' | 'connected' | 'busy' | 'offline' | 'error';

/** Alert thresholds (dashboard computes alerts from TwinState.fixtures / checkouts). */
export const ALERTS = {
  lowStockPercent: 30,                              // shelf / produce stock_percent below this
  tempRangeC: {                                     // same ranges as the twin's info panels
    wall_fridge: [2, 5], fridge: [2, 5], meat_fridge: [-2, 2], vending: [4, 8],
  } as Record<string, [number, number]>,
  doorOpen: 'OPEN',
  longQueue: 4,                                     // customers waiting at one checkout
} as const;
