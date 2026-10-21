"""Store environment (SIMULATED placeholder data): store air temperature, humidity and CO2, plus the temperature
incidents of fixtures (fridges, vending, bakery). Pure Python - no omni / pxr imports (tests/test_store_env.py).

Values are functions of a clock `t` in seconds (time.monotonic() in Kit) and are evaluated lazily, so readers
(info panels, dashboard bridge, 3D markers) all see the same numbers without a shared update loop.

Normal operation (no incident):
  * CO2 = outdoor air + the CO2 people breathe out, removed by ventilation (steady state of a well-mixed room):
    co2 = OUTDOOR_CO2 + people * CO2_L_PER_S_PERSON / ventilation (L/s) * 1e6, ventilation = air volume * ACH.
    30 customers + staff -> about 480 ppm. Plus slow drift.
  * air temperature / humidity: base value + a little per person + slow drift.
  * fixture temperatures drift inside their safe range (the panels clamp the drift; see TEMP_RANGE).
Incidents (started from the dashboard / extension window, demo speed - minutes compressed into about a minute):
  values move linearly (constant rate) away from normal until a limit; Reset brings every offset back to 0
  over RESET_S seconds. Several incidents can run at the same time.
Real sensors later: replace EnvModel.values() / fixture_temp() with the measured numbers - the state format,
thresholds and alerts stay the same.
"""

import math
import random

# ------------------------------------------------------------------ thresholds (same numbers as dashboard/src/twin/types.ts ALERTS)
# Fixture temperatures (deg C): normal drift stays inside, an incident takes it out -> alert.
TEMP_RANGE = {"wall_fridge": (2.0, 5.0), "fridge": (2.0, 5.0), "meat_fridge": (-2.0, 2.0), "vending": (4.0, 8.0),
              "bakery": (18.0, 24.0)}
# Store-wide readings: (warning low, warning high), (critical low, critical high); None = no limit on that side
ENV_LIMITS = {
    "air_temp_c": {"warning": (18.0, 26.0), "critical": (16.0, 28.0)},
    "humidity_pct": {"warning": (30.0, 60.0), "critical": (20.0, 70.0)},
    "co2_ppm": {"warning": (None, 1000.0), "critical": (None, 1500.0)},
}
# Low stock: shelf / produce stock_percent below this -> red frame in the 3D scene (dt_environment) and a low-stock
# alert on the dashboard (ALERTS.lowStockPercent - keep both the same).
LOW_STOCK_PERCENT = 30.0
LOW_STOCK_TYPES = ("shelf", "produce")

# ------------------------------------------------------------------ normal store (placeholder physics)
OUTDOOR_CO2 = 420.0           # ppm, fresh outdoor air
CO2_L_PER_S_PERSON = 0.0052   # CO2 breathed out by one adult walking / shopping (L/s)
STAFF = 8                     # people in the store besides the simulated customers
FLOOR_M2 = 1255.0             # customer floor (heatmap.customer_area in dt_data.json: 40 x 30.3 m + 13 x 3.3 m)
CEILING_M = 5.0               # average room height
AIR_CHANGES_PER_H = 2.0       # ventilation: fresh air volume per hour / store air volume
AIR_BASE_C = 21.4             # air temperature with nobody inside (AC set point)
AIR_PER_PERSON_C = 0.02       # people warm the air a little
HUMIDITY_BASE = 42.0
HUMIDITY_PER_PERSON = 0.1
DRIFT = {"air_temp_c": (0.6, 900.0), "humidity_pct": (3.0, 1100.0), "co2_ppm": (15.0, 700.0)}  # (amplitude, period s)

# ------------------------------------------------------------------ incidents (demo speed)
RESET_S = 30.0                # Reset: every offset back to 0 in this many seconds
FRIDGE_FAIL_C, FRIDGE_FAIL_RATE = 7.0, 0.05       # cooling fails: +7 deg C at 0.05 deg C/s (past 5 deg C in ~30-50 s)
DOOR_OPEN_C, DOOR_OPEN_RATE = 5.0, 0.04           # door left open: +5 deg C at 0.04 deg C/s (~40-60 s)
VENT_CO2, VENT_CO2_RATE = 1500.0, 14.0            # ventilation fails: CO2 +1500 ppm at 14 ppm/s (1000 ~40 s, 1500 ~75 s)
VENT_HUM, VENT_HUM_RATE = 10.0, 0.1               # ... and humidity +10 %
AC_AIR, AC_AIR_RATE = 8.0, 0.06                   # AC fails: air +8 deg C at 0.06 deg C/s (26 ~70 s, 28 ~100 s)
AC_HUM, AC_HUM_RATE = 18.0, 0.15                  # ... humidity +18 % (above 60 % after ~100 s)
FOLLOW_AIR = ("bakery", "produce")                # open counters / stands warm with the store air (AC incident)

INCIDENTS = {
    "fridge_failure": "Fridge cooling failure",
    "door_open": "Fridge door left open",
    "ventilation_failure": "Ventilation failure",
    "ac_failure": "AC failure",
}
COOLING_TYPES = ("wall_fridge", "fridge", "meat_fridge", "vending")
DOOR_TYPES = ("wall_fridge", "fridge", "meat_fridge")
HISTORY_STEP_S = 5.0          # one history sample every 5 s ...
HISTORY_LEN = 360             # ... for 30 minutes


def level(key, value):
    """'ok' | 'warning' | 'critical' for a store-wide reading (ENV_LIMITS)."""
    limits = ENV_LIMITS.get(key)
    if limits is None or value is None:
        return "ok"
    for name in ("critical", "warning"):
        lo, hi = limits[name]
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            return name
    return "ok"


def temp_out_of_range(kind, value):
    """True when a fixture temperature is outside its safe range (TEMP_RANGE)."""
    rng = TEMP_RANGE.get(kind)
    return rng is not None and value is not None and not (rng[0] <= value <= rng[1])


def is_low_stock(kind, stock_percent):
    """True for a shelf / produce stand whose stock is below LOW_STOCK_PERCENT (same rule as the dashboard)."""
    return kind in LOW_STOCK_TYPES and stock_percent is not None and stock_percent < LOW_STOCK_PERCENT


def low_stock_paths(objects, stock_of):
    """Fixtures with low stock. objects: {path: entry}; stock_of(path, entry) -> live stock_percent or None."""
    return frozenset(p for p, e in objects.items()
                     if e.get("type") in LOW_STOCK_TYPES and "stock_percent" in e and is_low_stock(e["type"], stock_of(p, e)))


def marker_changes(shown, wanted):
    """Show / hide plan for markers that are created once and then only shown or hidden.
    shown: {path: visible now} of the markers that exist; wanted: paths that should be visible.
    -> (create, show, hide): new markers to build (visible), existing hidden ones to show, visible ones to hide."""
    create = sorted(p for p in wanted if p not in shown)
    show = sorted(p for p in wanted if p in shown and not shown[p])
    hide = sorted(p for p, vis in shown.items() if vis and p not in wanted)
    return create, show, hide


def steady_co2(people):
    """CO2 (ppm) of the well-mixed store with `people` inside and normal ventilation."""
    vent_l_per_s = FLOOR_M2 * CEILING_M * AIR_CHANGES_PER_H * 1000.0 / 3600.0
    return OUTDOOR_CO2 + max(0, people) * CO2_L_PER_S_PERSON / vent_l_per_s * 1e6


def _drift(key, t):
    amp, period = DRIFT[key]
    phase = (sum(map(ord, key)) % 100) / 100.0 * 2.0 * math.pi
    return amp * (0.7 * math.sin(2 * math.pi * t / period + phase) + 0.3 * math.sin(2 * math.pi * t / (period * 2.3)))


class Ramp:
    """An offset moving linearly from its value at t0 towards `target` at `rate` per second, then staying there."""
    __slots__ = ("v0", "target", "rate", "t0")

    def __init__(self):
        self.v0 = self.target = 0.0
        self.rate = 1.0
        self.t0 = 0.0

    def value(self, t):
        d = self.target - self.v0
        step = self.rate * max(0.0, t - self.t0)
        return self.target if step >= abs(d) else self.v0 + math.copysign(step, d)

    def go(self, t, target, rate=None, seconds=None):
        v = self.value(t)
        self.v0, self.t0, self.target = v, t, float(target)
        if seconds:
            self.rate = max(abs(target - v) / seconds, 1e-6)
        elif rate:
            self.rate = float(rate)

    def idle(self, t):
        return self.target == 0.0 and self.value(t) == 0.0


class EnvModel:
    """Simulated store environment + incidents. All methods take the clock `t` (seconds)."""

    def __init__(self, seed=None):
        self._rng = random.Random(seed)
        self.customers = 30
        self.objects = {}          # dt_data.json objects: prim path -> entry
        self._air, self._hum, self._co2 = Ramp(), Ramp(), Ramp()
        self._fail = {}            # fixture path -> Ramp (cooling failure)
        self._door = {}            # fixture path -> Ramp (door open)
        self._doors_open = set()   # doors open right now (data file OPEN or a door_open incident)
        self._forced_open = set()  # doors opened by an incident
        self.incidents = []        # [{"kind", "target", "label", "since"}]
        self.history = []          # [(t, air, humidity, co2)] every HISTORY_STEP_S
        self._last_sample = None

    # ---------------------------------------------------------------- inputs
    def set_objects(self, objects):
        self.objects = {p: e for p, e in (objects or {}).items() if isinstance(e, dict)}

    def set_customers(self, n):
        self.customers = max(0, int(n))

    # ---------------------------------------------------------------- store-wide values
    def normal(self, t):
        """Values without incidents (people + drift)."""
        people = self.customers + STAFF
        return {
            "air_temp_c": AIR_BASE_C + AIR_PER_PERSON_C * people + _drift("air_temp_c", t),
            "humidity_pct": HUMIDITY_BASE + HUMIDITY_PER_PERSON * people + _drift("humidity_pct", t),
            "co2_ppm": steady_co2(people) + _drift("co2_ppm", t),
        }

    def values(self, t):
        n = self.normal(t)
        return {
            "air_temp_c": n["air_temp_c"] + self._air.value(t),
            "humidity_pct": min(100.0, max(0.0, n["humidity_pct"] + self._hum.value(t))),
            "co2_ppm": n["co2_ppm"] + self._co2.value(t),
        }

    def air_offset(self, t):
        return self._air.value(t)

    # ---------------------------------------------------------------- fixtures
    def fixture_offset(self, path, kind, t):
        """Degrees C added to a fixture's normal (in-range) temperature by incidents."""
        off = 0.0
        r = self._fail.get(path)
        if r is not None:
            off += r.value(t)
        r = self._door.get(path)
        if r is not None:
            off += r.value(t)
        if kind in FOLLOW_AIR:
            off += self._air.value(t)
        return off

    def door_status(self, path, data_status):
        """Door status shown: OPEN while a door_open incident holds it open, else the data file value."""
        return "OPEN" if path in self._forced_open else data_status

    def sync_doors(self, t):
        """Start / stop the open-door warming when a door opens or closes (data file or incident)."""
        open_now = {p for p, e in self.objects.items()
                    if e.get("type") in DOOR_TYPES and "temperature_c" in e
                    and str(e.get("door_status", "")).upper() == "OPEN"} | self._forced_open
        for p in open_now - self._doors_open:
            self._door.setdefault(p, Ramp()).go(t, DOOR_OPEN_C, rate=DOOR_OPEN_RATE)
        for p in self._doors_open - open_now:
            if p in self._door:
                self._door[p].go(t, 0.0, seconds=RESET_S)
        self._doors_open = open_now

    # ---------------------------------------------------------------- incidents
    def cabinet_group(self, path):
        """A wall-fridge cabinet and its doors (or just the fixture itself)."""
        e = self.objects.get(path) or {}
        cab = e.get("cabinet") or path
        group = [cab] if cab in self.objects else []
        group += sorted(p for p, x in self.objects.items() if x.get("cabinet") == cab)
        return group or [path]

    def _cooling_units(self):
        """Fixtures with their own cooling: wall-fridge cabinets, fridges, meat fridges, vending."""
        return sorted(p for p, e in self.objects.items()
                      if e.get("type") in COOLING_TYPES and "temperature_c" in e and not e.get("cabinet"))

    def _doors(self):
        cabinets = {e.get("cabinet") for e in self.objects.values() if e.get("cabinet")}
        return sorted(p for p, e in self.objects.items()
                      if e.get("type") in DOOR_TYPES and "door_status" in e and p not in cabinets)

    def trigger(self, t, kind, target=None):
        """Start an incident. target: prim path (fridge incidents; None = random). Returns the incident dict,
        or None when it cannot start (unknown kind / no fitting fixture). An incident already running is kept."""
        if kind == "reset":
            self.reset(t)
            return {"kind": "reset", "target": None, "label": "Reset", "since": t}
        if kind not in INCIDENTS:
            return None
        if kind == "fridge_failure":
            e = self.objects.get(target or "") or {}
            if e.get("type") not in COOLING_TYPES or "temperature_c" not in e:
                units = self._cooling_units()
                if not units:
                    return None
                target = self._rng.choice(units)
            target = self.objects[target].get("cabinet") or target     # a door fails with its whole cabinet
            for p in self.cabinet_group(target):
                if "temperature_c" in self.objects.get(p, {}):
                    self._fail.setdefault(p, Ramp()).go(t, FRIDGE_FAIL_C, rate=FRIDGE_FAIL_RATE)
        elif kind == "door_open":
            doors = self._doors()
            if target not in doors:
                closed = [p for p in doors if p not in self._doors_open]
                if not closed:
                    return None
                target = self._rng.choice(closed)
            self._forced_open.add(target)
            self.sync_doors(t)
        else:
            target = None
        for inc in self.incidents:
            if inc["kind"] == kind and inc["target"] == target:
                return inc
        inc = {"kind": kind, "target": target, "label": INCIDENTS[kind], "since": t}
        self.incidents.append(inc)
        if kind in ("ventilation_failure", "ac_failure"):
            self._retarget_air(t)
        return inc

    def _retarget_air(self, t):
        """Store-wide offsets from the running air incidents (ventilation and AC can run together)."""
        vent, ac = self._active("ventilation_failure"), self._active("ac_failure")
        if vent and self._co2.target != VENT_CO2:
            self._co2.go(t, VENT_CO2, rate=VENT_CO2_RATE)
        if ac and self._air.target != AC_AIR:
            self._air.go(t, AC_AIR, rate=AC_AIR_RATE)
        hum = (VENT_HUM if vent else 0.0) + (AC_HUM if ac else 0.0)
        if self._hum.target != hum:
            self._hum.go(t, hum, rate=AC_HUM_RATE if ac else VENT_HUM_RATE)

    def _active(self, kind):
        return any(i["kind"] == kind for i in self.incidents)

    def reset(self, t):
        """End all incidents: every offset returns to 0 over RESET_S, incident-opened doors close."""
        self.incidents = []
        self._forced_open.clear()
        for r in [self._air, self._hum, self._co2] + list(self._fail.values()):
            r.go(t, 0.0, seconds=RESET_S)
        self.sync_doors(t)

    # ---------------------------------------------------------------- per tick (Kit: about once per second)
    def update(self, t):
        self.sync_doors(t)
        for d in (self._fail, self._door):     # forget finished ramps
            for p in [p for p, r in d.items() if r.idle(t)]:
                del d[p]
        if self._last_sample is None or t - self._last_sample >= HISTORY_STEP_S:
            self._last_sample = t
            v = self.values(t)
            self.history.append((t, v["air_temp_c"], v["humidity_pct"], v["co2_ppm"]))
            del self.history[:-HISTORY_LEN]

    # ---------------------------------------------------------------- output
    def state(self, t, with_history=False):
        """TwinState.environment (dashboard/src/twin/types.ts TwinEnvironment)."""
        v = self.values(t)
        out = {
            "simulated": True,
            "air_temp_c": round(v["air_temp_c"], 2),
            "humidity_pct": round(v["humidity_pct"], 1),
            "co2_ppm": round(v["co2_ppm"]),
            "people": self.customers + STAFF,
            "incidents": [{"kind": i["kind"], "label": i["label"], "target": i["target"],
                           "since_s": round(max(0.0, t - i["since"]), 1)} for i in self.incidents],
        }
        if with_history:
            out["history"] = {
                "step_s": HISTORY_STEP_S,
                "age_s": [round(t - h[0], 1) for h in self.history],
                "air_temp_c": [round(h[1], 2) for h in self.history],
                "humidity_pct": [round(h[2], 1) for h in self.history],
                "co2_ppm": [round(h[3]) for h in self.history],
            }
        return out

    def worst_level(self, t):
        """Worst level of the store-wide readings ('ok' / 'warning' / 'critical') - colour of the sensor marker."""
        v = self.values(t)
        levels = [level(k, v[k]) for k in ENV_LIMITS]
        return "critical" if "critical" in levels else "warning" if "warning" in levels else "ok"
