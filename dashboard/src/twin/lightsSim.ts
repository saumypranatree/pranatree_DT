/**
 * Demo-mode copy of the twin's store-lights model (exts/.../store_lights.py) - same constants and formulas, so the
 * dashboard demo (?demo) shows what the live twin shows. Keep in step with store_lights.py.
 *   power = lamps x rated x (standby + (1 - standby) x level / 100) while level > 0, else 0
 *   lumen = lamps x lumen_per_lamp x level / 100
 * History: one sample every 5 s for 30 minutes (lighting W = store lights, total W = other fixtures + store lights +
 * outdoor lights). Outdoor lights (outside the building): on / off only, lamps x rated W when on.
 */
import { STORE_LIGHTS, type TwinOutdoorLights, type TwinStoreLights } from './types';

const HISTORY_STEP_S = 5, HISTORY_LEN = 360;
/** The store stage: 18 indoor USD lamps + the light grid /Root/SM_Light02 (store lights), 8 lamps outside the building
 * (outdoor lights); /Root/CinematicLight1 has intensity 0 and counts nowhere. */
export const DEMO_LAMPS = 19;
export const DEMO_OUTDOOR_LAMPS = 8;

export const clampLevel = (v: number) => Math.min(100, Math.max(0, Number.isFinite(v) ? v : 0));
export const powerFactor = (level: number) =>
  (clampLevel(level) <= 0 ? 0 : STORE_LIGHTS.standbyFraction + (1 - STORE_LIGHTS.standbyFraction) * clampLevel(level) / 100);

export class LightsSim {
  level = 100;
  history: [number, number, number][] = [];   // [t, lighting_w, total_w]
  private lastSample: number | null = null;

  constructor(public lamps = DEMO_LAMPS, public ratedW: number = STORE_LIGHTS.ratedWPerLamp,
    public lumenPerLamp: number = STORE_LIGHTS.lumenPerLamp) {}

  setLevel(v: number) { this.level = clampLevel(v); return this.level; }
  get lampPowerW() { return this.ratedW * powerFactor(this.level); }
  get powerW() { return this.lamps * this.lampPowerW; }
  get lumen() { return this.lamps * this.lumenPerLamp * this.level / 100; }

  /** One sample when due (every 5 s); otherW = power of every fixture that is not a light, outdoorW = outdoor lights. */
  sample(t: number, otherW: number, outdoorW = 0) {
    if (this.lastSample != null && t - this.lastSample < HISTORY_STEP_S) return;
    this.lastSample = t;
    const light = this.powerW;
    this.history.push([t, light, Math.max(0, otherW) + light + Math.max(0, outdoorW)]);
    if (this.history.length > HISTORY_LEN) this.history.splice(0, this.history.length - HISTORY_LEN);
  }

  /** 30 minutes of samples before `t`; otherW(t) gives the other fixtures' power at that time. */
  prefill(t: number, seconds: number, otherW: (t: number) => number, outdoorW = 0) {
    for (let s = t - seconds; s < t; s += HISTORY_STEP_S) this.sample(s, otherW(s), outdoorW);
  }

  state(t: number, withHistory: boolean): TwinStoreLights {
    const r1 = (v: number) => Math.round(v * 10) / 10;
    const out: TwinStoreLights = {
      level_pct: r1(this.level),
      lamps: this.lamps,
      lamps_on: this.level > 0 ? this.lamps : 0,
      rated_w_per_lamp: r1(this.ratedW),
      power_w: r1(this.powerW),
      lumen: Math.round(this.lumen),
    };
    if (withHistory) {
      out.history = {
        t_s: this.history.map((h) => r1(h[0] - t)),
        lighting_w: this.history.map((h) => r1(h[1])),
        total_w: this.history.map((h) => r1(h[2])),
      };
    }
    return out;
  }
}

/** Outdoor lamps: on / off together (same per-lamp placeholders). */
export class OutdoorSim {
  on = true;
  constructor(public lamps = DEMO_OUTDOOR_LAMPS, public ratedW: number = STORE_LIGHTS.ratedWPerLamp,
    public lumenPerLamp: number = STORE_LIGHTS.lumenPerLamp) {}

  get powerW() { return this.on ? this.lamps * this.ratedW : 0; }
  state(): TwinOutdoorLights {
    return { on: this.on, lamps: this.lamps, power_w: Math.round(this.powerW * 10) / 10,
      lumen: this.on ? Math.round(this.lamps * this.lumenPerLamp) : 0 };
  }
}
