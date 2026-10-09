/**
 * Demo-mode copy of the twin's environment model (exts/.../store_env.py) - same constants and behaviour, so the
 * dashboard demo (?demo) shows what the live twin shows: store air / humidity / CO2 that drift normally and
 * fixture temperatures that leave their range only during a simulated incident. Keep in step with store_env.py.
 */
import type { DtData, IncidentKind, TwinEnvironment, TwinIncident } from './types';

const OUTDOOR_CO2 = 420, CO2_L_PER_S_PERSON = 0.0052, STAFF = 8, FLOOR_M2 = 1255, CEILING_M = 5, ACH = 2;
const AIR_BASE_C = 21.4, AIR_PER_PERSON_C = 0.02, HUMIDITY_BASE = 42, HUMIDITY_PER_PERSON = 0.1;
const DRIFT: Record<string, [number, number]> = { air_temp_c: [0.6, 900], humidity_pct: [3, 1100], co2_ppm: [15, 700] };
const RESET_S = 30;
const FRIDGE_FAIL: [number, number] = [7, 0.05], DOOR_OPEN: [number, number] = [5, 0.04];
const VENT_CO2: [number, number] = [1500, 14], VENT_HUM: [number, number] = [10, 0.1];
const AC_AIR: [number, number] = [8, 0.06], AC_HUM: [number, number] = [18, 0.15];
const FOLLOW_AIR = ['bakery', 'produce'];
const COOLING = ['wall_fridge', 'fridge', 'meat_fridge', 'vending'];
const DOORS = ['wall_fridge', 'fridge', 'meat_fridge'];
const HISTORY_STEP_S = 5, HISTORY_LEN = 360;
const LABEL: Record<IncidentKind, string> = {
  fridge_failure: 'Fridge cooling failure', door_open: 'Fridge door left open',
  ventilation_failure: 'Ventilation failure', ac_failure: 'AC failure',
};

function drift(key: string, t: number) {
  const [amp, period] = DRIFT[key];
  const phase = ([...key].reduce((s, c) => s + c.charCodeAt(0), 0) % 100) / 100 * 2 * Math.PI;
  return amp * (0.7 * Math.sin(2 * Math.PI * t / period + phase) + 0.3 * Math.sin(2 * Math.PI * t / (period * 2.3)));
}

export function steadyCo2(people: number) {
  const vent = FLOOR_M2 * CEILING_M * ACH * 1000 / 3600;
  return OUTDOOR_CO2 + Math.max(0, people) * CO2_L_PER_S_PERSON / vent * 1e6;
}

/** Offset moving linearly towards `target` at `rate` per second. */
class Ramp {
  v0 = 0; target = 0; rate = 1; t0 = 0;
  value(t: number) {
    const d = this.target - this.v0;
    const step = this.rate * Math.max(0, t - this.t0);
    return step >= Math.abs(d) ? this.target : this.v0 + Math.sign(d) * step;
  }
  go(t: number, target: number, rate?: number, seconds?: number) {
    const v = this.value(t);
    this.v0 = v; this.t0 = t; this.target = target;
    if (seconds) this.rate = Math.max(Math.abs(target - v) / seconds, 1e-6);
    else if (rate) this.rate = rate;
  }
}

type Obj = DtData['objects'][string] & { cabinet?: string };

export class EnvSim {
  customers = 30;
  private objects: Record<string, Obj> = {};
  private air = new Ramp(); private hum = new Ramp(); private co2 = new Ramp();
  private fail = new Map<string, Ramp>();
  private door = new Map<string, Ramp>();
  private doorsOpen = new Set<string>();
  private forcedOpen = new Set<string>();
  private incidents: (TwinIncident & { since: number })[] = [];
  private history: [number, number, number, number][] = [];
  private lastSample: number | null = null;

  constructor(objects: DtData['objects'], private rand: () => number) { this.objects = objects as Record<string, Obj>; }

  normal(t: number) {
    const people = this.customers + STAFF;
    return {
      air_temp_c: AIR_BASE_C + AIR_PER_PERSON_C * people + drift('air_temp_c', t),
      humidity_pct: HUMIDITY_BASE + HUMIDITY_PER_PERSON * people + drift('humidity_pct', t),
      co2_ppm: steadyCo2(people) + drift('co2_ppm', t),
    };
  }

  values(t: number) {
    const n = this.normal(t);
    return {
      air_temp_c: n.air_temp_c + this.air.value(t),
      humidity_pct: Math.min(100, Math.max(0, n.humidity_pct + this.hum.value(t))),
      co2_ppm: n.co2_ppm + this.co2.value(t),
    };
  }

  fixtureOffset(path: string, type: string, t: number) {
    let off = (this.fail.get(path)?.value(t) ?? 0) + (this.door.get(path)?.value(t) ?? 0);
    if (FOLLOW_AIR.includes(type)) off += this.air.value(t);
    return off;
  }

  doorStatus(path: string, dataStatus: string | undefined) {
    return this.forcedOpen.has(path) ? 'OPEN' : dataStatus;
  }

  private syncDoors(t: number) {
    const open = new Set(this.forcedOpen);
    for (const [p, e] of Object.entries(this.objects)) {
      if (DOORS.includes(e.type) && e.temperature_c != null && String(e.door_status ?? '').toUpperCase() === 'OPEN') open.add(p);
    }
    for (const p of open) if (!this.doorsOpen.has(p)) this.rampOf(this.door, p).go(t, DOOR_OPEN[0], DOOR_OPEN[1]);
    for (const p of this.doorsOpen) if (!open.has(p)) this.door.get(p)?.go(t, 0, undefined, RESET_S);
    this.doorsOpen = open;
  }

  private rampOf(m: Map<string, Ramp>, p: string) {
    let r = m.get(p);
    if (!r) { r = new Ramp(); m.set(p, r); }
    return r;
  }

  private cabinets() { return new Set(Object.values(this.objects).map((e) => e.cabinet).filter(Boolean) as string[]); }
  private pick<T>(xs: T[]) { return xs[Math.floor(this.rand() * xs.length)]; }

  trigger(t: number, kind: IncidentKind | 'reset', target?: string | null) {
    if (kind === 'reset') { this.reset(t); return; }
    let tgt: string | null = null;
    if (kind === 'fridge_failure') {
      const e = target ? this.objects[target] : undefined;
      tgt = e && COOLING.includes(e.type) && e.temperature_c != null ? target! : null;
      if (!tgt) {
        const units = Object.keys(this.objects).filter((p) => {
          const o = this.objects[p];
          return COOLING.includes(o.type) && o.temperature_c != null && !o.cabinet;
        });
        if (!units.length) return;
        tgt = this.pick(units.sort());
      }
      tgt = this.objects[tgt].cabinet ?? tgt;
      const group = [tgt, ...Object.keys(this.objects).filter((p) => this.objects[p].cabinet === tgt)];
      for (const p of group) if (this.objects[p]?.temperature_c != null) this.rampOf(this.fail, p).go(t, FRIDGE_FAIL[0], FRIDGE_FAIL[1]);
    } else if (kind === 'door_open') {
      const cabs = this.cabinets();
      const doors = Object.keys(this.objects).filter((p) => DOORS.includes(this.objects[p].type) && this.objects[p].door_status != null && !cabs.has(p));
      tgt = target && doors.includes(target) ? target : null;
      if (!tgt) {
        const closed = doors.filter((p) => !this.doorsOpen.has(p));
        if (!closed.length) return;
        tgt = this.pick(closed.sort());
      }
      this.forcedOpen.add(tgt);
      this.syncDoors(t);
    }
    if (this.incidents.some((i) => i.kind === kind && i.target === tgt)) return;
    this.incidents.push({ kind, label: LABEL[kind], target: tgt, since_s: 0, since: t });
    if (kind === 'ventilation_failure' || kind === 'ac_failure') this.retargetAir(t);
  }

  private retargetAir(t: number) {
    const vent = this.incidents.some((i) => i.kind === 'ventilation_failure');
    const ac = this.incidents.some((i) => i.kind === 'ac_failure');
    if (vent && this.co2.target !== VENT_CO2[0]) this.co2.go(t, VENT_CO2[0], VENT_CO2[1]);
    if (ac && this.air.target !== AC_AIR[0]) this.air.go(t, AC_AIR[0], AC_AIR[1]);
    const hum = (vent ? VENT_HUM[0] : 0) + (ac ? AC_HUM[0] : 0);
    if (this.hum.target !== hum) this.hum.go(t, hum, ac ? AC_HUM[1] : VENT_HUM[1]);
  }

  reset(t: number) {
    this.incidents = [];
    this.forcedOpen.clear();
    for (const r of [this.air, this.hum, this.co2, ...this.fail.values()]) r.go(t, 0, undefined, RESET_S);
    this.syncDoors(t);
  }

  update(t: number) {
    this.syncDoors(t);
    if (this.lastSample == null || t - this.lastSample >= HISTORY_STEP_S) {
      this.lastSample = t;
      const v = this.values(t);
      this.history.push([t, v.air_temp_c, v.humidity_pct, v.co2_ppm]);
      if (this.history.length > HISTORY_LEN) this.history.splice(0, this.history.length - HISTORY_LEN);
    }
  }

  /** Fills the history as if the store had been running for `seconds` (demo start). */
  prefill(t: number, seconds: number) {
    for (let s = t - seconds; s < t; s += HISTORY_STEP_S) this.update(s);
  }

  state(t: number, withHistory: boolean): TwinEnvironment {
    const v = this.values(t);
    const out: TwinEnvironment = {
      simulated: true,
      air_temp_c: Math.round(v.air_temp_c * 100) / 100,
      humidity_pct: Math.round(v.humidity_pct * 10) / 10,
      co2_ppm: Math.round(v.co2_ppm),
      people: this.customers + STAFF,
      incidents: this.incidents.map(({ since, ...i }) => ({ ...i, since_s: Math.round((t - since) * 10) / 10 })),
    };
    if (withHistory) {
      out.history = {
        step_s: HISTORY_STEP_S,
        age_s: this.history.map((h) => Math.round((t - h[0]) * 10) / 10),
        air_temp_c: this.history.map((h) => Math.round(h[1] * 100) / 100),
        humidity_pct: this.history.map((h) => Math.round(h[2] * 10) / 10),
        co2_ppm: this.history.map((h) => Math.round(h[3])),
      };
    }
    return out;
  }
}
