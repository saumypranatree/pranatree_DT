"""Store lights dimmer in the twin (model + USD helpers in store_lights.py).

* One dimmer (0..100 %) for all store lamps: every USD lamp of the stage (27 SphereLights in the store stage) and
  the light-grid mesh /Root/SM_Light02 (the 'light' object of dt_data.json).
* The USD lamps' intensity is set in the SESSION layer to authored x level / 100 (100 % = no override); the
  overrides are removed when the extension stops, the level is remembered in data/store_lights.json and applied
  again when the store opens.
* Power / lumen follow the dimmer (placeholder ratings: 60 W, 1200 lm per lamp, 5 % driver standby). A power sample
  every 5 s (lighting W and total W = every other fixture + lighting) builds the 30-minute history the dashboard
  bridge sends to a new viewer (twin_bridge.py, TwinState.store_lights).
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
TICK_S = 1.0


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
        self._objects = {}
        self._data_mtime = None
        self._last_data_check = 0.0
        self._last_tick = 0.0
        self._sub = None
        self._running = False
        self._stage_key = None
        self._originals = {}         # USD lamp path -> authored intensity (stage as the file has it)
        self._grid = []              # 'light' objects of dt_data.json that are not USD lamps (the light grid)

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._load_data(force=True)
        if self.model.load(self._state_file):
            _log(f"dimmer {self.model.level:.0f} % (remembered in {self._state_file})")
        self._sub = _subscribe_update(self._on_update)
        self._running = True
        self._tick(time.monotonic())
        _log("started (store lights dimmer, lighting power history)")

    def stop(self):
        self._running = False
        _release(self._sub)
        self._sub = None
        try:
            stage = omni.usd.get_context().get_stage()
            if stage is not None and self._originals:
                store_lights.clear(stage, list(self._originals))
        except Exception as exc:
            _log(f"could not remove the dimmer overrides: {exc}")
        self._originals = {}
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
            self.model.sample(now, self.other_power_w(now))

    def _scan(self, stage):
        """New stage: find the lamps, read their authored intensity, apply the remembered level."""
        lamps = store_lights.find_lamps(stage)
        self._originals = {p: store_lights.authored_intensity(stage, p) for p in lamps}
        lamp_set = set(lamps)
        self._grid = []
        for path, e in self._objects.items():
            if e.get("type") != "light" or path in lamp_set:
                continue
            prim = stage.GetPrimAtPath(path) if path.startswith("/") else None
            if prim and prim.IsValid() and not store_lights.is_lamp(prim):
                self._grid.append(path)
        self.model.lamps = len(lamps) + len(self._grid)
        if self.model.level < 100.0:
            store_lights.apply_level(stage, self._originals, self.model.level)
        _log(f"{len(lamps)} USD lamps + {len(self._grid)} light grid {self._grid} on the dimmer "
             f"({self.model.lamps} lamps, {self.model.level:.0f} %, {self.model.power_w:.0f} W)")

    # ---------------------------------------------------------------- dimmer
    def set_level(self, value):
        level = self.model.set_level(value)
        self.model.save(self._state_file)
        stage = omni.usd.get_context().get_stage()
        if stage is not None and self._originals:
            store_lights.apply_level(stage, self._originals, level)
        _log(f"dimmer {level:.0f} % -> {self.model.power_w:.0f} W, {self.model.lumen:.0f} lm")
        return level

    # ---------------------------------------------------------------- live values (panels + bridge)
    def apply_live(self, path, entry, values):
        """Light fixtures follow the dimmer: power = one lamp's power now, lumen (light grid) scaled by the level.
        (A USD lamp's own intensity is read from the prim, which already carries the dimmed value.)"""
        if entry.get("type") != "light":
            return values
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
