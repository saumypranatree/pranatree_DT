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
export interface AisleStat {
  name: string; fixtures: string[]; visits_per_hour: number; top_item: string;
  /** Units sold of the aisle's items (simulated period). Optional: twins before 1.18.0 do not send it. */
  sales_units?: number;
  /** Rank score 0..1 = footfall weight x visits / best aisle's visits + sales weight x units / best aisle's units
   *  (AISLE_RANK_WEIGHTS, store_sim.rank_aisles). Optional: older twins rank by visits only. */
  score?: number;
}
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
  aisles: AisleStat[];             // ranked by score (footfall + sales), best first
  products: ProductStat[];         // best sellers, most units first
  fixtures: Record<string, FixtureLive>;   // keyed by prim path
  camera: { current: string | null; moving: boolean };
  /** roof: the store's glass ceiling shown (missing from extensions before 1.14). */
  layers: { heatmap: boolean; customers: boolean; aisles: boolean; in_scene: boolean; glow: number; roof?: boolean };
  perf: { render_fps: number | null; longest_stall_ms: number | null; profile: string };
  /** Daylight + shadows (twin_bridge >= 1.13; missing from older extensions). */
  lighting?: TwinLighting;
  /** Store lamps (indoor USD lamps - 18 in the store stage - + light grid) - dimmer, power, lumen (extension >= 1.16).
   * Total power = sum of fixtures[*].power_w for types other than 'light' + store_lights.power_w
   * + outdoor_lights.power_w (no double counting). */
  store_lights?: TwinStoreLights;
  /** Lamps outside the building (parking lot posts, facade) - on/off only, own power line (extension >= 1.16). */
  outdoor_lights?: TwinOutdoorLights;
  /** Store-wide air readings + running incidents (extension >= 1.15; SIMULATED until real sensors exist). */
  environment?: TwinEnvironment;
}

export type CameraName = 'Camera 1' | 'Camera 2' | 'Camera 3';

export type IncidentKind = 'fridge_failure' | 'door_open' | 'ventilation_failure' | 'ac_failure';

/** A running simulated incident (demo). target = fixture prim path for fridge incidents, else null. */
export interface TwinIncident { kind: IncidentKind; label: string; target: string | null; since_s: number; }

/** Store air (one sensor for the whole sales floor). CO2 follows the number of people in the store. */
export interface TwinEnvironment {
  simulated: boolean;
  air_temp_c: number;
  humidity_pct: number;
  co2_ppm: number;
  people: number;                 // customers + staff used for the CO2 / heat model
  incidents: TwinIncident[];
  /** Last 30 minutes, oldest first - only in the first state after the dashboard connects. */
  history?: {
    step_s: number;
    age_s: number[];              // seconds before this state
    air_temp_c: number[];
    humidity_pct: number[];
    co2_ppm: number[];
  };
}

export type EnvKey = 'air_temp_c' | 'humidity_pct' | 'co2_ppm';

/** Sun (session-layer distant light) and renderer shadows. Direction: elevation above the horizon, azimuth =
 * compass direction OF the sun, clockwise from the store's north (+Y): 90 = east, 180 = south (entrance), 270 = west. */
export interface TwinLighting {
  sun: boolean;
  intensity: number;
  elevation_deg: number;
  azimuth_deg: number;
  shadows: boolean;
}

/** Store lamps (placeholder ratings until real lamp data exists; see docs/DASHBOARD_CONTRACT.md). */
export interface TwinStoreLights {
  level_pct: number;          // dimmer 0..100 (remembered across restarts)
  lamps: number;              // number of lamps driven by the dimmer (indoor USD lamps + light grid)
  lamps_on: number;           // lamps with level > 0
  rated_w_per_lamp: number;   // 60 W placeholder
  power_w: number;            // now: lamps * rated * (STANDBY_FRACTION + (1 - STANDBY_FRACTION) * level) when on
  lumen: number;              // now: lamps * lumen_per_lamp * level (1200 lm per lamp placeholder)
  /** Last 30 min of power, 5 s steps: total = non-light fixtures + store_lights +
   * outdoor_lights. Only in the first state after a viewer
   * connects (like environment.history); afterwards the dashboard appends from each state. */
  history?: { t_s: number[]; lighting_w: number[]; total_w: number[] };
}

/** Outdoor lamps (outside the building footprint): switched on / off together, same per-lamp placeholders. */
export interface TwinOutdoorLights {
  on: boolean;
  lamps: number;              // lamps outside the building with authored intensity > 0
  power_w: number;            // on: lamps * rated_w_per_lamp, off: 0
  lumen: number;
}

/** Lighting power model: dimmable LED, standby share of the rated power while the dimmer is above 0. */
export const STORE_LIGHTS = { standbyFraction: 0.05, ratedWPerLamp: 60, lumenPerLamp: 1200 } as const;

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
  | { cmd: 'camera'; name: CameraName }
  | { cmd: 'save_camera'; name: CameraName }       // store the view on screen as this camera (confirm in the UI)
  | { cmd: 'store_lights'; level_pct: number }       // dimmer 0..100, clamped - indoor lamps + light grid
  | { cmd: 'outdoor_lights'; on: boolean }           // outdoor lamps on / off
  | { cmd: 'reset_cameras' }
  | { cmd: 'layer'; layer: 'heatmap' | 'customers' | 'aisles' | 'roof'; on: boolean }
  | { cmd: 'glow'; value: number }
  // sun / shadows; every field optional - only the given ones change
  | { cmd: 'light'; sun?: boolean; intensity?: number; elevation_deg?: number; azimuth_deg?: number; shadows?: boolean }
  // simulated incident for demos; target = fridge / door path (null = selected-free: the twin picks one at random)
  | { cmd: 'incident'; kind: IncidentKind | 'reset'; target?: string | null };

export type TwinStatus = 'connecting' | 'connected' | 'busy' | 'offline' | 'error';

/** Aisle ranking weights (same as store_sim.AISLE_RANK_WEIGHTS / setting aisle_rank_weights): the twin sends the
 *  ranked list; the ?demo client ranks its aisles with these. */
export const AISLE_RANK_WEIGHTS = { footfall: 0.5, sales: 0.5 };

/** Alert thresholds (dashboard computes alerts from TwinState.fixtures / checkouts). */
export const ALERTS = {
  lowStockPercent: 30,                              // shelf / produce stock_percent below this (= store_env.LOW_STOCK_PERCENT, red frame in the twin)
  tempRangeC: {                                     // same ranges as the twin (store_env.TEMP_RANGE)
    wall_fridge: [2, 5], fridge: [2, 5], meat_fridge: [-2, 2], vending: [4, 8], bakery: [18, 24],
  } as Record<string, [number, number]>,
  /** Store air (store_env.ENV_LIMITS): outside `warning` -> warning, outside `critical` -> critical; null = no limit. */
  env: {
    air_temp_c: { warning: [18, 26], critical: [16, 28] },
    humidity_pct: { warning: [30, 60], critical: [20, 70] },
    co2_ppm: { warning: [null, 1000], critical: [null, 1500] },
  } as Record<EnvKey, Record<'warning' | 'critical', [number | null, number | null]>>,
  doorOpen: 'OPEN',
  longQueue: 4,                                     // customers waiting at one checkout
} as const;
