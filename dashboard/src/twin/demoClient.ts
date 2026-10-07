/**
 * Demo TwinClient: no Isaac Sim needed. Loads /data/dt_data.json and emits a plausible TwinState every second
 * (slow drift like the twin's placeholder values, a simple shopper / checkout model). Seeded -> repeatable.
 * Commands update TwinState.layers / camera; focus / select emit a TwinSelection.
 */
import type { TwinClient, Unsubscribe } from './TwinClient';
import { ALERTS, LIGHT_LIMITS } from './types';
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
  maxProducts?: number;
  excursion: number;   // ticks left of a temperature excursion
  doorOpen: number;    // ticks left with the door OPEN
}

interface CheckoutSim { stat: CheckoutStat; }
interface AisleSim { name: string; fixtures: string[]; items: string[]; rate: number; }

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
  private camera: TwinState['camera'] = { current: 'Camera 1', moving: false };
  private moveTicks = 0;
  private layers: TwinState['layers'] = { heatmap: true, customers: true, aisles: false, in_scene: true, glow: 400, roof: false };
  private lighting: TwinLighting = { sun: true, intensity: 3500, elevation_deg: 40, azimuth_deg: 240, shadows: true };
  private lastState: TwinState | null = null;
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
        if (command.cmd === 'focus') { this.camera = { current: null, moving: true }; this.moveTicks = 2; }
        // the twin answers asynchronously after its camera glide / pick
        window.setTimeout(() => this.selCbs.forEach((cb) => cb({ path, type })), 250);
        break;
      }
      case 'camera':
        this.camera = { current: command.name, moving: true };
        this.moveTicks = 2;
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
        live, baseTemp: o.temperature_c, basePower: o.power_w, maxProducts, excursion: 0, doorOpen: 0,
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
      const g = groups.get(name) ?? { name, fixtures: [], items: [], rate: 0 };
      g.fixtures.push(path);
      g.items.push(...(o.items ?? []));
      groups.set(name, g);
    }
    this.aisles = [...groups.values()];
    this.aisles.forEach((a, i) => (a.rate = 25 + ((i * 37) % 60) + this.rand() * 15));
    for (const a of this.aisles) for (const it of a.items) this.sales.set(it, Math.floor(this.rand() * 40));
    this.visitsTotal = Math.round((ZONES.reduce((s, z) => s + z.rate, 0) * START_SIM_S) / 3600);
  }

  private step() {
    const r = this.rand;
    this.tick += 1;
    this.simTime += SIM_S_PER_TICK;

    // fixtures
    const fridgePaths: string[] = [];
    for (const [path, f] of this.fixtures) {
      const L = f.live;
      const range = ALERTS.tempRangeC[L.type];
      if (range) fridgePaths.push(path);
      if (L.temperature_c != null && f.baseTemp != null) {
        let target = f.baseTemp;
        if (f.excursion > 0) { target = (range ? range[1] : f.baseTemp) + 0.9; f.excursion -= 1; }
        if (f.doorOpen > 0) target += 1.2;
        L.temperature_c = round1(L.temperature_c + (target - L.temperature_c) * 0.15 + (r() - 0.5) * 0.12);
      }
      if (L.door_status != null) {
        if (f.doorOpen > 0) { f.doorOpen -= 1; L.door_status = f.doorOpen > 0 ? 'OPEN' : 'CLOSED'; }
      }
      if (L.power_w != null && f.basePower != null) {
        const boost = f.doorOpen > 0 || f.excursion > 0 ? 1.18 : 1;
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

    // occasional events: one fridge door open, one temperature excursion
    if (fridgePaths.length) {
      const anyOpen = fridgePaths.some((p) => this.fixtures.get(p)!.doorOpen > 0);
      if (!anyOpen && (this.tick === 3 || r() < 0.04)) {
        const f = this.fixtures.get(fridgePaths[Math.floor(r() * fridgePaths.length)])!;
        if (f.live.door_status != null) { f.doorOpen = 6 + Math.floor(r() * 8); f.live.door_status = 'OPEN'; }
      }
      const anyHot = fridgePaths.some((p) => this.fixtures.get(p)!.excursion > 0);
      if (!anyHot && (this.tick === 5 || r() < 0.02)) {
        this.fixtures.get(fridgePaths[Math.floor(r() * fridgePaths.length)])!.excursion = 15 + Math.floor(r() * 15);
      }
    }

    // customers + zones
    this.customers = clamp(Math.round(this.customers + (r() - 0.5) * 3 + (30 - this.customers) * 0.2), 22, 38);
    this.zoneRates = this.zoneRates.map((v, i) => clamp(v + (r() - 0.5) * 6 + (ZONES[i].rate - v) * 0.1, 5, 400));
    this.visitsTotal += (this.zoneRates.reduce((a, b) => a + b, 0) / 3600) * SIM_S_PER_TICK * (0.6 + r() * 0.8);

    // aisles + sales
    for (const a of this.aisles) {
      a.rate = clamp(a.rate + (r() - 0.5) * 4, 8, 140);
      if (a.items.length && r() < a.rate / 120) {
        const item = a.items[Math.floor(r() * Math.min(a.items.length, 3 + Math.floor(r() * a.items.length)))];
        this.sales.set(item, (this.sales.get(item) ?? 0) + 1 + Math.floor(r() * 2));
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

    this.emitState(this.buildState());
  }

  private buildState(): TwinState {
    const carts = Math.round(this.customers * 0.42);
    const zones = ZONES.map((z, i) => ({ zone: z.zone, title: z.title, visits_per_hour: Math.round(this.zoneRates[i]) }));
    const aisles: AisleStat[] = this.aisles
      .map((a) => ({
        name: a.name,
        fixtures: [...a.fixtures],
        visits_per_hour: Math.round(a.rate),
        top_item: a.items.reduce((best, it) => ((this.sales.get(it) ?? 0) > (this.sales.get(best) ?? -1) ? it : best), a.items[0] ?? '-'),
      }))
      .sort((x, y) => y.visits_per_hour - x.visits_per_hour);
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
    };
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
