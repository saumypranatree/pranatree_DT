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
  layers: { heatmap: boolean; trail?: boolean; customers: boolean; aisles: boolean; in_scene: boolean; glow: number; roof?: boolean };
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
  /** The 12 virtual CCTV cameras as real USD cameras in the twin (extension >= 1.19; missing from older twins). */
  cctv?: TwinCctv;
  /** Simulated store day (extension >= 1.20; missing from older twins): time of day 6 AM .. 11 PM, plays in 3 minutes.
   *  The hour drives the number of shoppers in the store and the static heat (about the last store hour). */
  day?: TwinDay;
  /** Empty-shelf gap detection (extension >= 1.21; missing from older twins). */
  gaps?: TwinGaps;
  /** People detection in the CCTV camera views (extension >= 1.22; missing from older twins). */
  people?: TwinPeople;
}

export interface TwinDay {
  hour: number;          // 6.0 .. 23.0
  label: string;         // '6:00 AM'
  playing: boolean;
  start_h: number;
  end_h: number;
  people: number;        // shoppers in the store now
  discs?: number;        // of them drawn as discs (0 when only the animated people are drawn)
  figures?: number;      // of them drawn as animated people (the rest are discs); experiment branch, missing otherwise
}

/** online / degraded / offline = the simulated CCTV chain's Fusion.camera_state (live / holding+fading / offline);
 *  simulated = the twin has no chain running (cameras still exist as USD cameras); demo = ?demo, no Isaac Sim. */
export type CctvStatus = 'online' | 'degraded' | 'offline' | 'simulated' | 'demo';

/** One virtual CCTV camera (cctv_layout.CAMERAS). Store frame: metres, X east / Y north, Z up. yaw = compass direction
 *  of the optical axis seen from above, counter-clockwise from +X; pitch = degrees down. */
export interface CctvCamera {
  id: string;                    // 'C3' = prim /DT_Cctv/C3
  name: string;                  // 'C3 north-west wall'
  x_m: number; y_m: number; height_m: number;
  yaw_deg: number; pitch_deg: number; hfov_deg: number;
  status: CctvStatus;
  /** View cone seen from above: closed floor / max-range outline [x_m, y_m][] (what the 3D cone covers). */
  cone: [number, number][];
}

export interface TwinCctv {
  active: string | null;         // id of the camera the stream shows now (null = a normal camera)
  cones: boolean;                // view cones shown in the 3D twin
  bodies: boolean;               // camera bodies shown in the 3D twin (default true)
  range_m: number;               // cone length (cctv_layout.MAX_RANGE_M)
  cameras: CctvCamera[];
  /** Grid extent [x0, y0, x1, y1] metres of the store (walkable-grid bounds) - the plan frame. */
  bounds_m?: [number, number, number, number];
}

/** One empty stretch on a shelf board (empty-shelf gap detection, shelf_gaps.py). */
export interface TwinGapItem {
  id: number;
  side: number;                     // 0 / 1 = the two faces of a gondola
  row: number;                      // 1 = bottom board
  kind: 'gap' | 'row_empty';
  length_cm: number;
  items: number;                    // how many items fit (one per facing along the front)
  product: string;                  // type of the neighbouring products ('' unknown)
  basis: 'row' | 'shelf';           // item width measured on the row or taken from the whole shelf
}
/** One 2D bounding box of an empty space in the image of the camera that was inspected (like a detector's output):
 *  x / y / w / h are fractions of the rendered frame, (0, 0) = top-left. */
export interface TwinGapBox {
  shelf: string; id: number; x: number; y: number; w: number; h: number;
  kind: 'gap' | 'row_empty'; items: number; product: string; row: number; length_cm: number;
}
export interface TwinGapShelf { count: number; missing: number; row_empty: number; gaps?: TwinGapItem[]; }
/** Empty space detection (extension >= 1.21; SIMULATED from the stage geometry; command name gap_detection). 2D boxes of the
 *  empty spaces are drawn over the video, for the camera view that was inspected. */
export interface TwinGaps {
  on: boolean;
  shelves?: Record<string, TwinGapShelf>;                // per shelf path (no gap list)
  total?: { gaps: number; missing: number; shelves: number };
  skipped?: string[];                                    // shelves of another type, not scanned
  selected?: TwinGapShelf & { path: string };            // gap list of the selected shelf
  /** The camera view that was inspected when the switch was pressed (pending = waiting for the camera to stand still). The
   *  boxes belong to the ONE shelf the camera was sent to; when the camera moves the twin switches the detection off. */
  view?: { inspected: boolean; pending?: boolean; visible: boolean; camera: string | null; shelf?: string | null; boxes: TwinGapBox[] };
}

/** One detected person in the image of the CCTV camera the stream shows (people detection, SIMULATED): x / y / w / h are
 *  fractions of the rendered frame, (0, 0) = top-left. occ = body partly hidden by a fixture, d = distance to the camera (m). */
export interface PersonBox { id: number; x: number; y: number; w: number; h: number; occ: boolean; d: number; }
/** Twin -> web, ~10 x per second ("dtDetections"). camera = id of the CCTV camera ('C3') the boxes belong to, null = the stream does
 *  not show a CCTV camera (no detections). The list is the COMPLETE current set: a person that is not in it is not detected. */
export interface DetectionsMsg { seq: number; camera: string | null; t: number; people: PersonBox[]; }
/** People detection state (extension >= 1.22): switch, the camera the last detections belong to, how many people it found. */
export interface TwinPeople { on: boolean; camera: string | null; count: number; }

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
  | { cmd: 'profile'; name: 'fast' | 'showcase' }  // render profile at runtime (used for film capture)
  | { cmd: 'save_camera'; name: CameraName }       // store the view on screen as this camera (confirm in the UI)
  | { cmd: 'store_lights'; level_pct: number }       // dimmer 0..100, clamped - indoor lamps + light grid
  | { cmd: 'outdoor_lights'; on: boolean }           // outdoor lamps on / off
  | { cmd: 'reset_cameras' }
  | { cmd: 'layer'; layer: 'heatmap' | 'trail' | 'customers' | 'aisles' | 'roof'; on: boolean }
  | { cmd: 'glow'; value: number }
  // sun / shadows; every field optional - only the given ones change
  | { cmd: 'light'; sun?: boolean; intensity?: number; elevation_deg?: number; azimuth_deg?: number; shadows?: boolean }
  // simulated incident for demos; target = fridge / door path (null = selected-free: the twin picks one at random)
  | { cmd: 'incident'; kind: IncidentKind | 'reset'; target?: string | null }
  // the stream shows this CCTV camera ('C3' or 'C3 north-west wall'; null = back to the previous camera)
  | { cmd: 'cctv_view'; camera: string | null }
  | { cmd: 'cctv_cones'; on: boolean }                // view cones of all 12 cameras in the 3D twin
  | { cmd: 'cctv_bodies'; on: boolean }               // camera bodies in the 3D twin (default on)
  | { cmd: 'day_time'; hour: number }                 // jump to this time of the simulated store day (6 .. 23)
  | { cmd: 'day_play'; on: boolean }                  // play / pause the store day
  | { cmd: 'people_detection'; on: boolean }          // person boxes in the CCTV camera views (default on)
  | { cmd: 'gap_detection'; on: boolean };           // inspect the camera view for empty shelf space (2D boxes over the video)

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
