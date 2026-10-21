"""Store environment in the twin (SIMULATED placeholder data, model in store_env.py).

* Runs the environment model about once per second: store air temperature, humidity, CO2 (customer count from the
  heatmap simulation) and the temperature incidents of fridges / vending / bakery.
* The info panels and the dashboard bridge read the live values through apply_live() / state(), so the twin's
  panels, the dashboard and the 3D markers always show the same numbers.
* 3D markers, all in the SESSION layer under /DT_Environment (never in the user's USD):
    - every fixture whose temperature is out of range gets a glowing red frame around its bounding box and a red
      beacon above it (a wall-fridge cabinet and its doors share one frame);
    - one store sensor (post + sensor head + status light) on the sales floor; the light is green / amber / red
      with the worst of air temperature, humidity and CO2;
    - every shelf / produce stand whose live stock_percent is below store_env.LOW_STOCK_PERCENT (30 %, the
      dashboard's low-stock alert) gets the same glowing red frame (no beacon - a beacon means temperature) under
      /DT_Environment/LowStock. A fixture's frame is built the first time its stock is low and afterwards only
      shown / hidden (visibility) as the stock value crosses the threshold (setting low_stock_markers).
* Incidents (demo): trigger("fridge_failure" | "door_open" | "ventilation_failure" | "ac_failure" | "reset", target).
"""

import builtins
import json
import os
import time

import carb
import omni.usd
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

from . import perf_monitor, store_env

_GLOBAL_HANDLE = "_dt_environment_instance"
SESSION_ROOT = "/DT_Environment"
TICK_S = 1.0
MARKERS = True                 # 3D markers on / off (setting env_markers)
LOW_STOCK_MARKERS = True       # red frame on low-stock shelves / produce (setting low_stock_markers)
ALERT_RGB = (1.0, 0.12, 0.08)
ALERT_GLOW = 1500.0            # emissive intensity of the alert frames / beacons (readable under any lighting)
FRAME_M = 0.05                 # thickness of the alert frame bars
FRAME_PAD_M = 0.04             # frame a little outside the fixture's bounding box
BEACON_M = 0.22                # beacon sphere radius ...
BEACON_LIFT_M = 0.55           # ... its centre above the fixture top
SENSOR_RGB = {"ok": (0.28, 0.66, 0.14), "warning": (1.0, 0.69, 0.13), "critical": (1.0, 0.23, 0.19)}
SENSOR_GLOW = 800.0
SENSOR_POLE_M = 2.6            # sensor post height; head + status light on top (above the shelves, 2.4 m)
SENSOR_POSITION = ""           # "a,b" stage coordinates of the sensor on the floor; "" = near the sales floor centre


def _log(msg):
    if msg.startswith("ERROR "):
        carb.log_error(f"[dt_environment] {msg[6:]}")
    else:
        carb.log_warn(f"[dt_environment] {msg}")


def _subscribe_update(fn):
    import omni.kit.app

    try:
        import carb.eventdispatcher

        return carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="dt_environment.update", event_name=omni.kit.app.GLOBAL_EVENT_UPDATE, on_event=fn)
    except Exception:
        return omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(fn, name="dt_environment")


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


class DTEnvironment:
    def __init__(self, data_file):
        self._data_file = data_file
        self.model = store_env.EnvModel()
        self._objects = {}
        self._customer_area = None
        self._data_mtime = None
        self._last_data_check = 0.0
        self._last_tick = 0.0
        self._sub = None
        self._running = False
        self._stage_key = None
        self._alert_paths = None     # fixture paths framed right now
        self._sensor_level = None
        self._sensor_built = False
        self._low_shown = {}         # low-stock frames built: fixture path -> visible now

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._load_data(force=True)
        self.model.update(time.monotonic())
        self._sub = _subscribe_update(self._on_update)
        self._running = True
        _log("started (simulated air temperature / humidity / CO2, fixture temperature incidents)")

    def stop(self):
        self._running = False
        _release(self._sub)
        self._sub = None
        self._remove_markers()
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
            objects = data.get("objects", {}) if isinstance(data, dict) else {}
            self._objects = {p: e for p, e in objects.items() if isinstance(e, dict) and "type" in e}
            self._customer_area = (data.get("heatmap") or {}).get("customer_area") if isinstance(data, dict) else None
            self.model.set_objects(self._objects)
            self._data_mtime = mtime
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
        perf_monitor.record("environment", time.perf_counter() - t0)

    def _tick(self, now):
        self._load_data()
        hm = _heatmap()
        if hm is not None and hm.sim is not None:
            self.model.set_customers(len(hm.sim.customers))
        self.model.update(now)
        if not MARKERS and not LOW_STOCK_MARKERS:
            return
        stage = omni.usd.get_context().get_stage()
        if stage is None:
            return
        key = stage.GetRootLayer().identifier
        if key != self._stage_key:
            self._stage_key = key
            self._alert_paths, self._sensor_level, self._sensor_built = None, None, False
            self._low_shown = {}
        if LOW_STOCK_MARKERS:
            self._update_low_stock(stage, now)
        if not MARKERS:
            return
        if not self._sensor_built and hm is not None and hm.lay is not None and hm.sim is not None:
            self._sensor_built = self._build_sensor(stage, hm.lay)
        if self._sensor_built:
            lvl = self.model.worst_level(now)
            if lvl != self._sensor_level:
                self._set_sensor_level(stage, lvl)
        alerts = self.alert_paths(now)
        if alerts != self._alert_paths:
            self._build_alerts(stage, alerts)

    # ---------------------------------------------------------------- live values (panels + bridge)
    def apply_live(self, path, entry, values, now=None):
        """Add the incident offsets to live values (as dt_info_panels._live_values returns them): temperature
        (+ cooling failure / open door / AC for bakery) and door status (doors opened by an incident)."""
        now = time.monotonic() if now is None else now
        if "temperature_c" in values and values["temperature_c"] is not None:
            values["temperature_c"] = values["temperature_c"] + self.model.fixture_offset(path, entry.get("type"), now)
        if "door_status" in values:
            values["door_status"] = self.model.door_status(path, values["door_status"])
        return values

    def fixture_temp(self, path, entry, now):
        """Live temperature as the panels show it (drift + incidents), None without one."""
        if "temperature_c" not in entry:
            return None
        from . import dt_info_panels

        panels = _instance(dt_info_panels)
        if panels is not None:
            return panels._live_values(_Ref(path, entry), now - panels._t0).get("temperature_c")
        return self.apply_live(path, entry, {"temperature_c": float(entry["temperature_c"])}, now)["temperature_c"]

    def alert_paths(self, now):
        """Fixtures out of their temperature range; doors of a cabinet that is out of range itself are dropped
        (one frame around the cabinet)."""
        out = set()
        for path, e in self._objects.items():
            if e.get("type") in store_env.TEMP_RANGE and "temperature_c" in e:
                if store_env.temp_out_of_range(e["type"], self.fixture_temp(path, e, now)):
                    out.add(path)
        return frozenset(p for p in out if self._objects[p].get("cabinet") not in out)

    def fixture_stock(self, path, entry, now):
        """Live stock_percent as the panels / dashboard show it (drift), None without one."""
        if "stock_percent" not in entry:
            return None
        from . import dt_info_panels

        panels = _instance(dt_info_panels)
        if panels is not None:
            return panels._live_values(_Ref(path, entry), now - panels._t0).get("stock_percent")
        return float(entry["stock_percent"])

    def low_stock_paths(self, now):
        """Shelves / produce stands below the low-stock threshold right now."""
        return store_env.low_stock_paths(self._objects, lambda p, e: self.fixture_stock(p, e, now))

    def state(self, with_history=False):
        return self.model.state(time.monotonic(), with_history=with_history)

    def trigger(self, kind, target=None):
        p = (target or "").rstrip("/")
        while p and p not in self._objects:     # a picked sub-mesh -> its fixture
            p = p.rsplit("/", 1)[0]
        inc = self.model.trigger(time.monotonic(), kind, p or None)
        if inc is None:
            _log(f"incident {kind} ({target}) not started: no fitting fixture")
        else:
            _log(f"incident: {inc['label']}" + (f" - {inc['target']}" if inc.get("target") else ""))
        self._last_tick = 0.0     # markers / sensor follow on the next frame
        return inc

    # ---------------------------------------------------------------- 3D markers (session layer)
    def _omnipbr(self, stage, path, rgb, glow):
        mat = UsdShade.Material.Define(stage, path)
        shader = UsdShade.Shader.Define(stage, path + "/Shader")
        shader.SetSourceAsset(Sdf.AssetPath("OmniPBR.mdl"), "mdl")
        shader.SetSourceAssetSubIdentifier("OmniPBR", "mdl")
        for name, vtype, value in (
            ("diffuse_color_constant", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
            ("reflection_roughness_constant", Sdf.ValueTypeNames.Float, 1.0),
            ("specular_level", Sdf.ValueTypeNames.Float, 0.0),
            ("enable_emission", Sdf.ValueTypeNames.Bool, glow > 0),
            ("emissive_color", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
            ("emissive_intensity", Sdf.ValueTypeNames.Float, float(glow)),
        ):
            shader.CreateInput(name, vtype).Set(value)
        out = shader.CreateOutput("out", Sdf.ValueTypeNames.Token)
        for o in ("surface", "displacement", "volume"):
            mat.CreateOutput(f"mdl:{o}", Sdf.ValueTypeNames.Token).ConnectToSource(out)
        return mat

    def _look(self, stage, name, rgb, glow):
        path = f"{SESSION_ROOT}/Looks/{name}"
        prim = stage.GetPrimAtPath(path)
        return UsdShade.Material(prim) if prim else self._omnipbr(stage, path, rgb, glow)

    @staticmethod
    def _no_shadow(gprim):
        gprim.GetPrim().CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)

    def _box(self, stage, path, center, size, mat):
        cube = UsdGeom.Cube.Define(stage, path)
        cube.CreateSizeAttr().Set(1.0)
        cube.AddTranslateOp().Set(Gf.Vec3d(*center))
        cube.AddScaleOp().Set(Gf.Vec3f(*size))
        self._no_shadow(cube)
        UsdShade.MaterialBindingAPI.Apply(cube.GetPrim()).Bind(mat)
        return cube

    def _sphere(self, stage, path, center, radius, mat):
        sph = UsdGeom.Sphere.Define(stage, path)
        sph.CreateRadiusAttr().Set(radius)
        sph.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(-radius, -radius, -radius), Gf.Vec3f(radius, radius, radius)]))
        sph.AddTranslateOp().Set(Gf.Vec3d(*center))
        self._no_shadow(sph)
        UsdShade.MaterialBindingAPI.Apply(sph.GetPrim()).Bind(mat)
        return sph

    def _frame(self, stage, root, path, cache, mat, units_per_m):
        """Red frame (12 bars along the edges of the fixture's world bounding box, a little outside it) as
        children of the Xform `root`. Caller sets the session edit target. -> (lo, hi) corners, None when the
        fixture has no prim / bounds."""
        prim = stage.GetPrimAtPath(path)
        if not prim or not prim.IsValid():
            return None
        rng = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if rng.IsEmpty():
            return None
        t = FRAME_M * units_per_m
        pad = FRAME_PAD_M * units_per_m
        lo = [rng.GetMin()[i] - pad for i in range(3)]
        hi = [rng.GetMax()[i] + pad for i in range(3)]
        c = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
        d = [hi[i] - lo[i] for i in range(3)]
        UsdGeom.Xform.Define(stage, root).GetPrim().SetCustomDataByKey("dt:fixture", path)
        n = 0
        for axis in range(3):           # 4 bars parallel to each axis
            o1, o2 = [i for i in range(3) if i != axis]
            for s1 in (lo[o1], hi[o1]):
                for s2 in (lo[o2], hi[o2]):
                    center = list(c)
                    center[o1], center[o2] = s1, s2
                    size = [t, t, t]
                    size[axis] = d[axis] + t
                    self._box(stage, f"{root}/E{n:02d}", center, size, mat)
                    n += 1
        return lo, hi

    @staticmethod
    def _units_per_m(stage):
        return 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)

    @staticmethod
    def _bbox_cache():
        return UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])

    def _build_alerts(self, stage, paths):
        """Red frame + beacon above every fixture out of range.
        Rebuilt only when the set of fixtures changes (an incident starts / ends)."""
        self._alert_paths = paths
        units_per_m = self._units_per_m(stage)
        up = 2 if UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z else 1
        cache = self._bbox_cache()
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            if stage.GetPrimAtPath(SESSION_ROOT + "/Alerts"):
                stage.RemovePrim(SESSION_ROOT + "/Alerts")
            if not paths:
                return
            UsdGeom.Xform.Define(stage, SESSION_ROOT)
            UsdGeom.Xform.Define(stage, SESSION_ROOT + "/Alerts")
            mat = self._look(stage, "Alert", ALERT_RGB, ALERT_GLOW)
            for k, path in enumerate(sorted(paths)):
                root = f"{SESSION_ROOT}/Alerts/A_{k:02d}"
                box = self._frame(stage, root, path, cache, mat, units_per_m)
                if box is None:
                    continue
                lo, hi = box
                top = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
                top[up] = hi[up] + BEACON_LIFT_M * units_per_m
                self._sphere(stage, f"{root}/Beacon", top, BEACON_M * units_per_m, mat)
        if paths:
            _log(f"temperature alert markers: {sorted(paths)}")

    def _update_low_stock(self, stage, now):
        """Red frame on every shelf / produce stand with low stock. A frame is built once (the first time that
        fixture is low) and afterwards only shown / hidden; nothing is authored while the set does not change."""
        create, show, hide = store_env.marker_changes(self._low_shown, self.low_stock_paths(now))
        if not (create or show or hide):
            return
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            if create:
                units_per_m = self._units_per_m(stage)
                cache = self._bbox_cache()
                UsdGeom.Xform.Define(stage, SESSION_ROOT)
                UsdGeom.Xform.Define(stage, SESSION_ROOT + "/LowStock")
                mat = self._look(stage, "Alert", ALERT_RGB, ALERT_GLOW)
                for path in create:
                    root = f"{SESSION_ROOT}/LowStock/{_prim_name(path)}"
                    if self._frame(stage, root, path, cache, mat, units_per_m) is None and stage.GetPrimAtPath(root):
                        stage.RemovePrim(root)
                    self._low_shown[path] = True     # also when it has no bounds: not retried every second
            for path, visible in [(p, True) for p in show] + [(p, False) for p in hide]:
                prim = stage.GetPrimAtPath(f"{SESSION_ROOT}/LowStock/{_prim_name(path)}")
                if prim:
                    UsdGeom.Imageable(prim).CreateVisibilityAttr().Set(
                        UsdGeom.Tokens.inherited if visible else UsdGeom.Tokens.invisible)
                self._low_shown[path] = visible
        _log(f"low-stock markers (stock below {store_env.LOW_STOCK_PERCENT:.0f} %): "
             f"{sorted(p for p, v in self._low_shown.items() if v)}")

    def _sensor_spot(self, lay):
        """Sensor position (a, b): setting, else the walkable cell next to a fixture closest to the centre of
        the main customer area (so it stands at the edge of an aisle, not in the middle of the walkway)."""
        if SENSOR_POSITION:
            try:
                a, b = (float(x) for x in SENSOR_POSITION.split(","))
                return a, b
            except ValueError:
                _log(f"bad env_sensor_position {SENSOR_POSITION!r} - using the sales floor centre")
        import numpy as np

        grid = lay.grid
        area = self._customer_area[0] if self._customer_area else grid.b
        ca, cb = (area[0] + area[2]) / 2.0, (area[1] + area[3]) / 2.0
        w = grid.walkable
        edge = np.zeros_like(w)
        edge[1:, :] |= ~w[:-1, :]
        edge[:-1, :] |= ~w[1:, :]
        edge[:, 1:] |= ~w[:, :-1]
        edge[:, :-1] |= ~w[:, 1:]
        cand = np.argwhere(w & edge)
        if len(cand) == 0:
            return ca, cb
        pts = np.array([grid.center_of(i, j) for i, j in cand])
        k = int(np.argmin((pts[:, 0] - ca) ** 2 + (pts[:, 1] - cb) ** 2))
        return float(pts[k, 0]), float(pts[k, 1])

    def _build_sensor(self, stage, lay):
        """Post + sensor head + status light at the sales floor centre (session layer)."""
        try:
            a, b = self._sensor_spot(lay)
            u = lay.units_per_m
            up = lay.axes[2]
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                root = SESSION_ROOT + "/StoreSensor"
                if stage.GetPrimAtPath(root):
                    stage.RemovePrim(root)
                UsdGeom.Xform.Define(stage, SESSION_ROOT)
                UsdGeom.Xform.Define(stage, root)
                pole_mat = self._look(stage, "SensorPost", (0.55, 0.57, 0.6), 0.0)
                head_mat = self._look(stage, "SensorHead", (0.08, 0.09, 0.1), 0.0)
                for lvl, rgb in SENSOR_RGB.items():
                    self._look(stage, f"Sensor_{lvl}", rgb, SENSOR_GLOW)
                pole = UsdGeom.Cylinder.Define(stage, root + "/Post")
                r = 0.035 * u
                h = SENSOR_POLE_M * u
                pole.CreateAxisAttr().Set("Z" if up == 2 else "Y")
                pole.CreateRadiusAttr().Set(r)
                pole.CreateHeightAttr().Set(h)
                pole.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(-r, -r, -h / 2), Gf.Vec3f(r, r, h / 2)]
                                                          if up == 2 else [Gf.Vec3f(-r, -h / 2, -r), Gf.Vec3f(r, h / 2, r)]))
                pole.AddTranslateOp().Set(Gf.Vec3d(*lay.world(a, b, SENSOR_POLE_M / 2.0)))
                self._no_shadow(pole)
                UsdShade.MaterialBindingAPI.Apply(pole.GetPrim()).Bind(pole_mat)
                hs = 0.32 * u
                self._box(stage, root + "/Head", lay.world(a, b, SENSOR_POLE_M + 0.16), (hs, hs, hs), head_mat)
                self._sphere(stage, root + "/Status", lay.world(a, b, SENSOR_POLE_M + 0.32 + 0.14), 0.17 * u,
                             self._look(stage, "Sensor_ok", SENSOR_RGB["ok"], SENSOR_GLOW))
            self._sensor_level = "ok"
            _log(f"store sensor marker at ({a:.0f}, {b:.0f})")
            return True
        except Exception as exc:
            _log(f"ERROR could not place the store sensor marker: {exc}")
            return True     # do not retry every second

    def _set_sensor_level(self, stage, lvl):
        prim = stage.GetPrimAtPath(SESSION_ROOT + "/StoreSensor/Status")
        mat = stage.GetPrimAtPath(f"{SESSION_ROOT}/Looks/Sensor_{lvl}")
        self._sensor_level = lvl
        if prim and mat:
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                UsdShade.MaterialBindingAPI(prim).Bind(UsdShade.Material(mat))

    def _remove_markers(self):
        try:
            stage = omni.usd.get_context().get_stage()
            if stage is not None and stage.GetPrimAtPath(SESSION_ROOT):
                with Usd.EditContext(stage, stage.GetSessionLayer()):
                    stage.RemovePrim(SESSION_ROOT)
        except Exception as exc:
            _log(f"could not remove {SESSION_ROOT}: {exc}")


# ------------------------------------------------------------------ helpers
def _prim_name(path):
    """Fixture path -> valid prim name for its marker ("/Root/SM_Shelf_4B" -> "SM_Shelf_4B")."""
    name = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in path.rstrip("/").rsplit("/", 1)[-1])
    return name if name and not name[0].isdigit() else "F_" + name


def _instance(module):
    inst = getattr(builtins, module._GLOBAL_HANDLE, None)
    return inst if inst is not None and getattr(inst, "_running", False) else None


def _heatmap():
    from . import dt_heatmap

    return _instance(dt_heatmap)


# ------------------------------------------------------------------ single global instance
def get():
    """The running environment (None when stopped)."""
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    return inst if inst is not None and inst._running else None


def start(data_file):
    stop()
    inst = DTEnvironment(data_file)
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


def is_running():
    return get() is not None


def trigger(kind, target=None):
    inst = get()
    if inst is None:
        _log(f"incident {kind} ignored: environment not running")
        return None
    return inst.trigger(kind, target)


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
