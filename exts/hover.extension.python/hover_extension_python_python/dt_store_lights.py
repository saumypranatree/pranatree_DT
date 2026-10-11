"""Store lights dimmer + outdoor lights switch in the twin (model + USD helpers in store_lights.py).

* The stage's USD lamps are split by position (store_lights.split_lamps): inside the footprint of /Root/SM_SMBuilding
  = indoor (18 SphereLights in the store stage), outside = outdoor (8 parking-lot lamps); lamps with authored
  intensity 0 (/Root/CinematicLight1) are ignored.
* Store lights: one dimmer (0..100 %) for the indoor lamps + the light-grid mesh /Root/SM_Light02 (the 'light'
  object of dt_data.json). Their intensity is set in the SESSION layer to authored x level / 100 (100 % = no
  override).
* Outdoor lights: on / off only. Off = intensity 0 in the SESSION layer, on = as authored (override removed).
* All overrides are removed when the extension stops; level + on/off are remembered in data/store_lights.json and
  applied again when the store opens.
* Power / lumen (placeholder ratings: 60 W, 1200 lm per lamp, 5 % driver standby for the dimmed lamps). A power
  sample every 5 s (store lighting W and total W = every other fixture + store lighting + outdoor lighting) builds
  the 30-minute history the dashboard bridge sends to a new viewer (twin_bridge.py, TwinState.store_lights).
* The light grid's emissive material is NOT dimmed (Unreal material with an emissive texture; follow-up).
"""

import builtins
import json
import os
import time

import carb
import omni.usd

from . import perf_monitor, store_lights
from .paths import store_lights_file

_GLOBAL_HANDLE = "_dt_store_lights_instance"
BUILDING_PRIM = "/Root/SM_SMBuilding"   # indoor = inside its footprint
TICK_S = 1.0
SAVE_DELAY_S = 1.0           # dimmer level written ~1 s after the last change (not on every slider step)


def _log(msg):
    if msg.startswith("ERROR "):
        carb.log_error(f"[dt_store_lights] {msg[6:]}")
    else:
        carb.log_warn(f"[dt_store_lights] {msg}")


def _subscribe_update(fn):
    import omni.kit.app

    try:
        import carb.eventdispatcher

        return carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="dt_store_lights.update", event_name=omni.kit.app.GLOBAL_EVENT_UPDATE, on_event=fn)
    except Exception:
        return omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(fn, name="dt_store_lights")


def _release(sub):
    for name in ("unsubscribe", "reset"):
        m = getattr(sub, name, None)
        if callable(m):
            try:
                m()
            except Exception:
                pass
            return


class _Ref:
    """What dt_info_panels._live_values reads from a panel."""
    __slots__ = ("path", "entry")

    def __init__(self, path, entry):
        self.path, self.entry = path, entry


class DTStoreLights:
    def __init__(self, data_file, state_file=None):
        self._data_file = data_file
        self._state_file = state_file or store_lights_file()
        self.model = store_lights.StoreLights()
        self.outdoor = store_lights.OutdoorLights()
        self._objects = {}
        self._data_mtime = None
        self._last_data_check = 0.0
        self._last_tick = 0.0
        self._sub = None
        self._running = False
        self._stage_key = None
        self._originals = {}         # indoor USD lamp path -> authored intensity (stage as the file has it)
        self._outdoor_orig = {}      # outdoor USD lamp path -> authored intensity
        self._off = set()            # USD lamps with authored intensity 0 (counted nowhere)
        self._grid = []              # 'light' objects of dt_data.json that are not USD lamps (the light grid)
        self._save_due = None        # monotonic time to write data/store_lights.json (slider drags: one write)

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._load_data(force=True)
        saved = store_lights.load_settings(self._state_file)
        if "level_pct" in saved:
            self.model.set_level(saved["level_pct"])
        if "outdoor_on" in saved:
            self.outdoor.on = saved["outdoor_on"]
        if saved:
            _log(f"dimmer {self.model.level:.0f} %, outdoor lights {'on' if self.outdoor.on else 'off'} "
                 f"(remembered in {self._state_file})")
        self._sub = _subscribe_update(self._on_update)
        self._running = True
        self._tick(time.monotonic())
        _log("started (store lights dimmer, lighting power history)")

    def stop(self):
        self._running = False
        if self._save_due is not None:
            self._flush_settings()
        _release(self._sub)
        self._sub = None
        try:
            stage = omni.usd.get_context().get_stage()
            paths = list(self._originals) + list(self._outdoor_orig)
            if stage is not None and paths:
                store_lights.clear(stage, paths)
        except Exception as exc:
            _log(f"could not remove the dimmer overrides: {exc}")
        self._originals, self._outdoor_orig = {}, {}
        _log("stopped")

    # ---------------------------------------------------------------- data file (same as the panels)
    def _load_data(self, force=False):
        now = time.monotonic()
        if not force and now - self._last_data_check < 2.0:
            return
        self._last_data_check = now
        try:
            mtime = os.path.getmtime(self._data_file)
            if mtime == self._data_mtime:
                return
            with open(self._data_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            data = data if isinstance(data, dict) else {}
            self._objects = {p: e for p, e in (data.get("objects") or {}).items() if isinstance(e, dict) and "type" in e}
            self.model.set_ratings(data.get("light_defaults"))
            self.outdoor.set_ratings(data.get("light_defaults"))
            self._data_mtime = mtime
            self._stage_key = None       # count the lamps again
        except Exception as exc:
            if self._data_mtime != "error":
                _log(f"could not read {self._data_file}: {exc}")
            self._data_mtime = "error"

    # ---------------------------------------------------------------- per frame
    def _on_update(self, *_):
        if not self._running:
            return
        now = time.monotonic()
        if now - self._last_tick < TICK_S:
            return
        self._last_tick = now
        t0 = time.perf_counter()
        try:
            self._tick(now)
        except Exception as exc:
            _log(f"ERROR {exc}")
        perf_monitor.record("store_lights", time.perf_counter() - t0)

    def _tick(self, now):
        self._load_data()
        if self._save_due is not None and now >= self._save_due:
            self._flush_settings()
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is not None:
            try:
                key = (ctx.get_stage_id(), stage.GetRootLayer().identifier)
            except Exception:
                key = stage.GetRootLayer().identifier
            if key != self._stage_key:
                self._stage_key = key
                self._scan(stage)
        if self.model.sample_due(now):
            self.model.sample(now, self.other_power_w(now), self.outdoor.power_w)

    def _scan(self, stage):
        """New stage: find + split the lamps, read their authored intensity, apply the remembered level / switch."""
        indoor, outdoor, off = store_lights.split_lamps(stage, BUILDING_PRIM)
        self._originals = {p: store_lights.authored_intensity(stage, p) for p in indoor}
        self._outdoor_orig = {p: store_lights.authored_intensity(stage, p) for p in outdoor}
        self._off = set(off)
        lamp_set = set(indoor) | set(outdoor) | self._off
        self._grid = []
        for path, e in self._objects.items():
            if e.get("type") != "light" or path in lamp_set:
                continue
            prim = stage.GetPrimAtPath(path) if path.startswith("/") else None
            if prim and prim.IsValid() and not store_lights.is_lamp(prim):
                self._grid.append(path)
        self.model.lamps = len(indoor) + len(self._grid)
        self.outdoor.lamps = len(outdoor)
        if self.model.level < 100.0:
            store_lights.apply_level(stage, self._originals, self.model.level)
        if not self.outdoor.on:
            store_lights.apply_level(stage, self._outdoor_orig, 0.0)
        _log(f"{len(indoor)} indoor USD lamps + {len(self._grid)} light grid {self._grid} on the dimmer "
             f"({self.model.lamps} lamps, {self.model.level:.0f} %, {self.model.power_w:.0f} W); {len(outdoor)} outdoor "
             f"lamps {'on' if self.outdoor.on else 'off'} ({self.outdoor.power_w:.0f} W); intensity 0, not counted: {off}")

    # ---------------------------------------------------------------- dimmer
    def _flush_settings(self):
        self._save_due = None
        store_lights.save_settings(self._state_file, self.model.level, self.outdoor.on)

    def set_level(self, value):
        level = self.model.set_level(value)
        self._save_due = time.monotonic() + SAVE_DELAY_S
        stage = omni.usd.get_context().get_stage()
        if stage is not None and self._originals:
            store_lights.apply_level(stage, self._originals, level)
        _log(f"dimmer {level:.0f} % -> {self.model.power_w:.0f} W, {self.model.lumen:.0f} lm")
        return level

    def set_outdoor(self, on):
        self.outdoor.on = bool(on)
        self._flush_settings()
        stage = omni.usd.get_context().get_stage()
        if stage is not None and self._outdoor_orig:
            store_lights.apply_level(stage, self._outdoor_orig, 100.0 if self.outdoor.on else 0.0)
        _log(f"outdoor lights {'on' if self.outdoor.on else 'off'} -> {self.outdoor.power_w:.0f} W")
        return self.outdoor.on

    # ---------------------------------------------------------------- live values (panels + bridge)
    def apply_live(self, path, entry, values):
        """Light fixtures follow the dimmer: power = one lamp's power now, lumen (light grid) scaled by the level.
        (A USD lamp's own intensity is read from the prim, which already carries the dimmed value.)"""
        if entry.get("type") != "light":
            return values
        if path in self._outdoor_orig:
            values["power_w"] = self.outdoor.lamp_power_w
        elif path in self._off:
            values["power_w"] = 0.0
        else:
            values["power_w"] = self.model.lamp_power_w
        inten = values.get("intensity")
        if isinstance(inten, tuple) and inten and inten[0] == "lm":
            values["intensity"] = ("lm", float(entry.get("intensity_lm", self.model.lumen_per_lamp)) * self.model.level / 100.0)
        return values

    def other_power_w(self, now=None):
        """Power of every fixture except lights (the same live values the panels and the dashboard show)."""
        from . import dt_info_panels

        now = time.monotonic() if now is None else now
        panels = _instance(dt_info_panels)
        total = 0.0
        for path, e in self._objects.items():
            if e.get("type") == "light" or "power_w" not in e:
                continue
            v = None
            if panels is not None:
                try:
                    v = panels._live_values(_Ref(path, panels._registry.get(path, e)), now - panels._t0).get("power_w")
                except Exception:
                    v = None
            try:
                total += float(e["power_w"] if v is None else v)
            except (TypeError, ValueError):
                pass
        return total

    def state(self, with_history=False):
        return self.model.state(time.monotonic(), with_history=with_history)

    def outdoor_state(self):
        return self.outdoor.state()


# ------------------------------------------------------------------ helpers
def _instance(module):
    inst = getattr(builtins, module._GLOBAL_HANDLE, None)
    return inst if inst is not None and getattr(inst, "_running", False) else None


# ------------------------------------------------------------------ single global instance
def get():
    """The running dimmer (None when stopped)."""
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    return inst if inst is not None and inst._running else None


def start(data_file):
    stop()
    inst = DTStoreLights(data_file)
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


def is_running():
    return get() is not None


def set_level(value):
    inst = get()
    if inst is None:
        _log(f"dimmer {value} ignored: store lights not running")
        return None
    return inst.set_level(value)


def set_outdoor(on):
    inst = get()
    if inst is None:
        _log(f"outdoor lights {on} ignored: store lights not running")
        return None
    return inst.set_outdoor(on)


def stop():
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    if inst is not None:
        try:
            inst.stop()
        finally:
            try:
                delattr(builtins, _GLOBAL_HANDLE)
            except AttributeError:
                pass
