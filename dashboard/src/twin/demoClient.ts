/**
 * Demo TwinClient: no Isaac Sim needed. Loads /data/dt_data.json and emits a plausible TwinState every second
 * (slow drift like the twin's placeholder values, a simple shopper / checkout model). Seeded -> repeatable.
 * Commands update TwinState.layers / camera; focus / select emit a TwinSelection. Store air + fixture temperature
 * incidents come from envSim.ts (same model as the twin): nothing goes out of range until an incident is started.
 * Store lights dimmer + lighting power history come from lightsSim.ts (same model as store_lights.py); cameras:
 * Camera 1 / 2 / 3, save_camera just marks that camera as shown.
 */
import type { TwinClient, Unsubscribe } from './TwinClient';
import { AISLE_RANK_WEIGHTS, ALERTS, LIGHT_LIMITS } from './types';
import { EnvSim } from './envSim';
import { LightsSim, OutdoorSim } from './lightsSim';
import { DAY_END_H, DAY_START_H, HOUR_REAL_S, MAX_SHOPPERS, formatHour, targetShoppers } from './daySim';
import { demoGaps } from './gapsDemo';
import { CCTV_CAMERAS, CCTV_PLAN_BOUNDS_M, CCTV_RANGE_M } from '../data/cctvCameras';
import type {
  TwinLighting,
  AisleStat, CheckoutStat, DtData, FixtureLive, TwinCommand, TwinSelection, TwinState, TwinStatus,
} from './types';

const TICK_MS = 1000;
const SIM_S_PER_TICK = 1;           // the twin's simulation runs in real time
const START_SIM_S = 2.5 * 3600;     // as if the store has been open for a while (like the twin's prewarm)

/** mulberry32 - small seeded PRNG. */
function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const round1 = (v: number) => Math.round(v * 10) / 10;

interface FixtureSim {
  live: FixtureLive;
  baseTemp?: number;
  basePower?: number;
  baseDoor?: string;
  maxProducts?: number;
  phase: number;       // temperature drift phase
}

interface CheckoutSim { stat: CheckoutStat; }
interface AisleSim { name: string; fixtures: string[]; items: string[]; rate: number; units: number; }

/** Same ranking as the twin (store_sim.rank_aisles): score = w_footfall x visits / max visits + w_sales x units /
 *  max units across the aisles (0 when nothing yet); ties -> more visits, then more units, then given order. */
export function rankAisles<T extends { visits_per_hour: number; sales_units?: number }>(
  aisles: T[], weights = AISLE_RANK_WEIGHTS,
): (T & { score: number })[] {
  const maxV = Math.max(0, ...aisles.map((a) => a.visits_per_hour));
  const maxS = Math.max(0, ...aisles.map((a) => a.sales_units ?? 0));
  return aisles
    .map((a) => {
      const fn = maxV > 0 ? a.visits_per_hour / maxV : 0;
      const sn = maxS > 0 ? (a.sales_units ?? 0) / maxS : 0;
      return { ...a, score: Math.round((weights.footfall * fn + weights.sales * sn) * 1000) / 1000 };
    })
    .sort((x, y) => y.score - x.score || y.visits_per_hour - x.visits_per_hour || (y.sales_units ?? 0) - (x.sales_units ?? 0));
}

const ZONES: { zone: string; title: string; rate: number }[] = [
  { zone: 'aisle', title: 'Shelf aisles', rate: 210 },
  { zone: 'fridge', title: 'Fridges', rate: 95 },
  { zone: 'produce', title: 'Produce', rate: 70 },
  { zone: 'bakery', title: 'Bakery', rate: 55 },
  { zone: 'vending', title: 'Vending', rate: 22 },
  { zone: 'checkout', title: 'Checkout', rate: 120 },
];

export class DemoClient implements TwinClient {
  private stateCbs = new Set<(s: TwinState) => void>();
  private selCbs = new Set<(s: TwinSelection) => void>();
  private statusCbs = new Set<(s: TwinStatus, d?: string) => void>();
  private timer: number | null = null;
  private rand = rng(20240607);
  private tick = 0;
  private simTime = START_SIM_S;
  private fixtures = new Map<string, FixtureSim>();
  private checkouts: CheckoutSim[] = [];
  private aisles: AisleSim[] = [];
  private zoneRates = ZONES.map((z) => z.rate);
  private sales = new Map<string, number>();
  private visitsTotal = 0;
  private customers = 30;
  private dayHour = DAY_START_H;     // simulated store day (same model as store_day.py)
  private dayPlaying = true;
  private camera: TwinState['camera'] = { current: 'Camera 1', moving: false };
  // CCTV cameras: the plan + list only; there is no Isaac Sim to switch the stream, so the active camera stays null
  private cctvCones = false;
  private cctvBodies = true;
  private gapsOn = false;               // empty-shelf gap detection
  private selectedPath: string | null = null;
  private moveTicks = 0;
  private layers: TwinState['layers'] = { heatmap: true, trail: true, customers: true, aisles: false, in_scene: true, glow: 400, roof: false };
  private lighting: TwinLighting = { sun: true, intensity: 3500, elevation_deg: 40, azimuth_deg: 240, shadows: true };
  private lastState: TwinState | null = null;
  private env: EnvSim | null = null;
  private envHistory = true;     // first state carries the environment history (as the twin does on connect)
  private lights = new LightsSim();
  private outdoor = new OutdoorSim();
  private lightsHistory = true;  // same for the store-lights power history
  private stopped = false;

  constructor(private dataUrl = '/data/dt_data.json') {}

  async connect(_video: HTMLVideoElement | null): Promise<void> {
    this.stopped = false;
    this.emitStatus('connecting', 'Loading demo data');
    let data: DtData;
    try {
      const res = await fetch(this.dataUrl, { cache: 'no-store' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = (await res.json()) as DtData;
    } catch (err) {
      this.emitStatus('error', `cannot load ${this.dataUrl}: ${String(err)}`);
      throw err;
    }
    if (this.stopped) return;
    this.init(data);
    this.emitStatus('connected', 'Demo data');
    this.step();
    this.timer = window.setInterval(() => this.step(), TICK_MS);
  }

  disconnect(): void {
    this.stopped = true;
    if (this.timer != null) window.clearInterval(this.timer);
    this.timer = null;
    this.emitStatus('offline', 'Disconnected');
  }

  onState(cb: (state: TwinState) => void): Unsubscribe {
    this.stateCbs.add(cb);
    if (this.lastState) cb(this.lastState);
    return () => this.stateCbs.delete(cb);
  }

  onSelection(cb: (selection: TwinSelection) => void): Unsubscribe {
    this.selCbs.add(cb);
    return () => this.selCbs.delete(cb);
  }

  onDetections(): Unsubscribe {
    return () => {};     // no video in ?demo: nothing to draw boxes on
  }

  onStatus(cb: (status: TwinStatus, detail?: string) => void): Unsubscribe {
    this.statusCbs.add(cb);
    return () => this.statusCbs.delete(cb);
  }

  send(command: TwinCommand): void {
    switch (command.cmd) {
      case 'focus':
      case 'select': {
        const path = command.path;
        const type = path ? this.fixtures.get(path)?.live.type ?? null : null;
        this.selectedPath = path;
        if (command.cmd === 'focus') { this.camera = { current: null, moving: true }; this.moveTicks = 2; }
        // the twin answers asynchronously after its camera glide / pick
        window.setTimeout(() => this.selCbs.forEach((cb) => cb({ path, type })), 250);
        break;
      }
      case 'camera':
        this.camera = { current: command.name, moving: true };
        this.moveTicks = 2;
        break;
      case 'save_camera':
        // the twin stores the view on screen as this camera; nothing moves
        this.camera = { current: command.name, moving: false };
        this.moveTicks = 0;
        break;
      case 'store_lights':
        this.lights.setLevel(command.level_pct);
        this.syncLightFixtures();
        break;
      case 'outdoor_lights':
        this.outdoor.on = command.on;
        break;
      case 'reset_cameras':
        this.camera = { current: 'Camera 1', moving: true };
        this.moveTicks = 2;
        break;
      case 'layer':
        this.layers = { ...this.layers, [command.layer]: command.on };
        break;
      case 'light': {
        const L = LIGHT_LIMITS;
        const next = { ...this.lighting };
        if (command.sun !== undefined) next.sun = command.sun;
        if (command.shadows !== undefined) next.shadows = command.shadows;
        if (command.intensity !== undefined) next.intensity = clamp(command.intensity, L.intensity[0], L.intensity[1]);
        if (command.elevation_deg !== undefined) next.elevation_deg = clamp(command.elevation_deg, L.elevation_deg[0], L.elevation_deg[1]);
        if (command.azimuth_deg !== undefined) next.azimuth_deg = ((command.azimuth_deg % 360) + 360) % 360;
        this.lighting = next;
        break;
      }
      case 'glow':
        this.layers = { ...this.layers, glow: clamp(command.value, 0, 1000) };
        break;
      case 'incident':
        this.env?.trigger(this.tick, command.kind, command.target ?? null);
        break;
      case 'day_time':
        this.dayHour = clamp(command.hour, DAY_START_H, DAY_END_H);
        this.customers = targetShoppers(this.dayHour);
        break;
      case 'day_play':
        this.dayPlaying = command.on;
        break;
      case 'gap_detection':
        this.gapsOn = command.on;
        break;
      case 'cctv_cones':
        this.cctvCones = command.on;
        break;
      case 'cctv_bodies':
        this.cctvBodies = command.on;
        break;
      case 'cctv_view':
        break;   // no video in ?demo: nothing to switch
    }
  }

  // ------------------------------------------------------------------ simulation
  private init(data: DtData) {
    for (const [path, o] of Object.entries(data.objects ?? {})) {
      const live: FixtureLive = { type: o.type };
      for (const k of ['stock_percent', 'num_products', 'max_product_pickup', 'freshness_percent', 'door_status',
        'temperature_c', 'power_w', 'status', 'transactions_today', 'avg_basket_inr'] as const) {
        if (o[k] !== undefined) (live as unknown as Record<string, unknown>)[k] = o[k];
      }
      const maxProducts = o.num_products != null && o.stock_percent
        ? Math.round(o.num_products / (o.stock_percent / 100)) : undefined;
      this.fixtures.set(path, {
        live, baseTemp: o.temperature_c, basePower: o.power_w, baseDoor: o.door_status, maxProducts, phase: this.rand() * 6.28,
      });
      if (o.type === 'checkout') {
        const m = /CheckoutCounter_?0*(\d+)$/.exec(path);
        const open = o.status === 'OPEN';
        this.checkouts.push({
          stat: {
            path, label: m ? `Checkout ${m[1]}` : path.split('/').pop()!, open,
            queue: open ? Math.floor(this.rand() * 3) : 0, avg_wait_s: open ? 40 : 0,
            served: o.transactions_today ?? 0,
          },
        });
      }
    }
    this.checkouts.sort((a, b) => a.stat.label.localeCompare(b.stat.label));

    // aisles: SM_Shelf_3A + SM_Shelf_3B -> "Aisle 3" (same grouping as store_sim.py); other shelves / stands one each
    const groups = new Map<string, AisleSim>();
    for (const [path, o] of Object.entries(data.objects ?? {})) {
      if (o.type !== 'shelf' && o.type !== 'produce') continue;
      const m = /SM_Shelf_(\d+)[A-Za-z]*$/.exec(path);
      const name = m ? `Aisle ${m[1]}` : o.type === 'produce' ? 'Produce stands' : 'Bread shelves';
      const g = groups.get(name) ?? { name, fixtures: [], items: [], rate: 0, units: 0 };
      g.fixtures.push(path);
      g.items.push(...(o.items ?? []));
      groups.set(name, g);
    }
    this.aisles = [...groups.values()];
    this.aisles.forEach((a, i) => (a.rate = 25 + ((i * 37) % 60) + this.rand() * 15));
    for (const a of this.aisles) {
      for (const it of a.items) {
        const n = Math.floor(this.rand() * 40);
        this.sales.set(it, n);
        a.units += n;
      }
    }
    this.visitsTotal = Math.round((ZONES.reduce((s, z) => s + z.rate, 0) * START_SIM_S) / 3600);
    this.env = new EnvSim(data.objects ?? {}, this.rand);
    this.env.prefill(0, 1800);   // 30 minutes of history for the chart

    // store lights: ratings from dt_data.json light_defaults (as the twin), 30 minutes of power history
    const defaults = (data as { light_defaults?: { power_w?: number; intensity_lm?: number } }).light_defaults;
    for (const sim of [this.lights, this.outdoor]) {
      if (defaults?.power_w != null && Number.isFinite(defaults.power_w)) sim.ratedW = defaults.power_w;
      if (defaults?.intensity_lm != null && Number.isFinite(defaults.intensity_lm)) sim.lumenPerLamp = defaults.intensity_lm;
    }
    const base = this.otherPowerW();
    this.lights.prefill(0, 1800, (t) => base * (1 + 0.012 * Math.sin(t / 97) + 0.006 * Math.sin(t / 23)), this.outdoor.powerW);
    this.syncLightFixtures();
  }

  /** Power of every fixture that is not a light (Total power = this + store_lights.power_w + outdoor_lights.power_w). */
  private otherPowerW() {
    let w = 0;
    for (const f of this.fixtures.values()) if (f.live.type !== 'light' && f.live.power_w != null) w += f.live.power_w;
    return w;
  }

  /** The light-grid fixture's power follows the dimmer (one lamp's power now), as in the twin. */
  private syncLightFixtures() {
    for (const f of this.fixtures.values()) {
      if (f.live.type === 'light' && f.live.power_w != null) f.live.power_w = Math.round(this.lights.lampPowerW * 10) / 10;
    }
  }

  private step() {
    const r = this.rand;
    this.tick += 1;
    this.simTime += SIM_S_PER_TICK;

    // fixtures: temperatures drift inside their range; incidents (envSim) add an offset / open a door
    const env = this.env!;
    const t = this.tick;
    for (const [path, f] of this.fixtures) {
      const L = f.live;
      const range = ALERTS.tempRangeC[L.type];
      let hot = 0;
      if (L.temperature_c != null && f.baseTemp != null) {
        const drifted = f.baseTemp + 0.4 * Math.sin(t / 40 * 6.28 + f.phase);
        hot = env.fixtureOffset(path, L.type, t);
        L.temperature_c = Math.round(((range ? clamp(drifted, range[0], range[1]) : drifted) + hot) * 100) / 100;
      }
      if (L.door_status != null) L.door_status = env.doorStatus(path, f.baseDoor) ?? L.door_status;
      if (L.power_w != null && f.basePower != null && L.type !== 'light') {
        const boost = hot > 0.5 && L.type !== 'bakery' ? 1.18 : 1;   // compressor working hard
        L.power_w = Math.round(f.basePower * boost * (0.96 + r() * 0.08));
      }
      if (L.stock_percent != null) {
        let s = L.stock_percent - (0.04 + r() * 0.16);
        if (s < 12 && r() < 0.05) s = 92 + r() * 6;   // restocked
        L.stock_percent = round1(clamp(s, 0, 100));
        if (f.maxProducts) L.num_products = Math.round((f.maxProducts * L.stock_percent) / 100);
      }
      if (L.freshness_percent != null) L.freshness_percent = round1(clamp(L.freshness_percent - r() * 0.03, 50, 100));
    }

    // customers + zones
    if (this.dayPlaying) {
      this.dayHour += TICK_MS / 1000 / HOUR_REAL_S;
      if (this.dayHour > DAY_END_H) this.dayHour = DAY_START_H;
    }
    const want = targetShoppers(this.dayHour);
    this.customers = clamp(this.customers + Math.sign(want - this.customers) * Math.min(Math.abs(want - this.customers), 2), 0, MAX_SHOPPERS);
    env.customers = this.customers;
    env.update(t);
    this.zoneRates = this.zoneRates.map((v, i) => clamp(v + (r() - 0.5) * 6 + (ZONES[i].rate - v) * 0.1, 5, 400));
    this.visitsTotal += (this.zoneRates.reduce((a, b) => a + b, 0) / 3600) * SIM_S_PER_TICK * (0.6 + r() * 0.8);

    // aisles + sales
    for (const a of this.aisles) {
      a.rate = clamp(a.rate + (r() - 0.5) * 4, 8, 140);
      if (a.items.length && r() < a.rate / 120) {
        const item = a.items[Math.floor(r() * Math.min(a.items.length, 3 + Math.floor(r() * a.items.length)))];
        const units = 1 + Math.floor(r() * 2);
        this.sales.set(item, (this.sales.get(item) ?? 0) + units);
        a.units += units;
      }
    }

    // checkouts
    for (const { stat } of this.checkouts) {
      if (!stat.open) continue;
      const delta = r() < 0.32 ? 1 : r() < 0.38 ? -1 : 0;
      stat.queue = clamp(stat.queue + delta, 0, 5);
      if (delta < 0 || (stat.queue > 0 && r() < 0.1)) stat.served += 1;
      stat.avg_wait_s = Math.round(clamp(stat.avg_wait_s + (stat.queue * 32 + 20 - stat.avg_wait_s) * 0.2 + (r() - 0.5) * 6, 5, 400));
      const live = this.fixtures.get(stat.path)?.live;
      if (live) live.transactions_today = stat.served;
    }

    if (this.moveTicks > 0 && --this.moveTicks === 0) this.camera = { ...this.camera, moving: false };
    this.syncLightFixtures();
    this.lights.sample(t, this.otherPowerW(), this.outdoor.powerW);

    this.emitState(this.buildState());
  }

  private buildState(): TwinState {
    const carts = Math.round(this.customers * 0.42);
    const zones = ZONES.map((z, i) => ({ zone: z.zone, title: z.title, visits_per_hour: Math.round(this.zoneRates[i]) }));
    const aisles: AisleStat[] = rankAisles(this.aisles.map((a) => ({
      name: a.name,
      fixtures: [...a.fixtures],
      visits_per_hour: Math.round(a.rate),
      top_item: a.items.reduce((best, it) => ((this.sales.get(it) ?? 0) > (this.sales.get(best) ?? -1) ? it : best), a.items[0] ?? '-'),
      sales_units: a.units,
    })));
    const products = [...this.sales.entries()]
      .map(([name, units]) => ({ name, units }))
      .sort((a, b) => b.units - a.units)
      .slice(0, 10);
    const fixtures: Record<string, FixtureLive> = {};
    for (const [p, f] of this.fixtures) fixtures[p] = { ...f.live };
    return {
      sim_time_s: this.simTime,
      store: {
        customers: this.customers, carts, baskets: this.customers - carts,
        avg_time_in_store_min: round1(17.5 + Math.sin(this.tick / 40) * 1.8),
        visits_total: Math.round(this.visitsTotal),
        avg_stop_s: Math.round(42 + Math.sin(this.tick / 25) * 6),
      },
      zones,
      checkouts: this.checkouts.map((c) => ({ ...c.stat })),
      aisles,
      products,
      fixtures,
      camera: { ...this.camera },
      layers: { ...this.layers },
      lighting: { ...this.lighting },
      perf: { render_fps: null, longest_stall_ms: null, profile: 'demo' },
      environment: this.envState(),
      store_lights: this.lightsState(),
      outdoor_lights: this.outdoor.state(),
      day: {
        hour: Math.round(this.dayHour * 1000) / 1000, label: formatHour(this.dayHour), playing: this.dayPlaying,
        start_h: DAY_START_H, end_h: DAY_END_H, people: this.customers, figures: Math.min(40, this.customers), discs: 0,
      },
      gaps: demoGaps(this.gapsOn, this.selectedPath),
      cctv: {
        active: null, cones: this.cctvCones, bodies: this.cctvBodies, range_m: CCTV_RANGE_M,
        cameras: CCTV_CAMERAS.map((c) => ({ ...c })), bounds_m: [...CCTV_PLAN_BOUNDS_M],
      },
    };
  }

  private envState() {
    if (!this.env) return undefined;
    const st = this.env.state(this.tick, this.envHistory);
    this.envHistory = false;
    return st;
  }

  private lightsState() {
    const st = this.lights.state(this.tick, this.lightsHistory);
    this.lightsHistory = false;
    return st;
  }

  private emitState(s: TwinState) {
    this.lastState = s;
    this.stateCbs.forEach((cb) => cb(s));
  }

  private emitStatus(s: TwinStatus, d?: string) {
    this.statusCbs.forEach((cb) => cb(s, d));
  }
}

export function createDemoClient(): TwinClient {
  return new DemoClient();
}
