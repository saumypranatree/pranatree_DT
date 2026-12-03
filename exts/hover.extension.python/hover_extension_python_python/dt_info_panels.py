"""
Digital Twin Info Panels  -  Isaac Sim 5.0.0 (Kit 107)
Core of the hover.extension.python extension (started automatically when the extension loads).
The same file also runs on its own in Window > Script Editor; run `stop()` there to remove everything.

What it does
    * Hover a shelf / refrigerator / vending machine / light in the viewport
      -> an info panel appears above that object, with a coloured outline box.
    * Click (select) an object -> its panel stays pinned, titled "(SELECTED)".
      Ctrl+click selects several. Clicking empty space or pressing Esc
      (mouse over the viewport) clears the selection and unpins all panels.
    * Anything not listed in the data file shows nothing.
    * Values come from DATA_FILE (placeholder data). Numbers drift slowly so the
      panels look live. Saving the JSON while this runs reloads it automatically.
    * Lights: /Root/SM_Light02 comes from the data file. Real USD light prims
      (SphereLight, RectLight, ...) are also picked up automatically and show
      their real `inputs:intensity`. USD lights have no geometry, so they cannot
      be hovered - select them in the Stage panel to see their panel.

Replaces the earlier hover prim-path tooltip (it is stopped automatically).
"""

import builtins
import functools
import hashlib
import json
import math
import os
import time

import carb
import carb.input
import omni.appwindow
import omni.kit.app
import omni.ui as ui
import omni.usd
from omni.kit.viewport.utility import get_active_viewport_window
from omni.ui import scene as sc
from pxr import Sdf, Usd, UsdGeom, UsdLux

try:
    from . import dt_clock
except ImportError:  # loaded as a top-level module (tests / Script Editor)
    import dt_clock

# ------------------------------------------------------------------ settings
try:
    from .paths import default_data_file

    DATA_FILE = default_data_file()  # <repo>/data/dt_data.json
except ImportError:  # pasted into the Script Editor (no package) - set your path here
    DATA_FILE = "/home/saumy/Works/Unreal/For_Digitaltwin/dt_data.json"
INCLUDE_ALL_USD_LIGHTS = True  # also show panels for every real USD light prim in the stage
MAX_QUERY_HZ = 30.0            # max hover scene queries per second
VALUE_REFRESH_S = 0.5          # how often the drifting values are updated
DATA_CHECK_S = 1.0             # how often DATA_FILE is checked for changes
PANEL_MIN_WIDTH = 240          # panels grow wider to fit their longest line of text
PANEL_LIFT = 40                # length of the line between object and panel (pixels)
# omni.ui.scene screen-space shapes came out at half the size of the text in Isaac Sim 5.0
# (see your screenshots), so every box / position is multiplied by this. Font sizes are not.
# If boxes look too big around the text, lower it (e.g. 1.5); if text spills out, raise it.
LAYOUT_SCALE = 2.0
DEBUG = False                  # True -> throttled diagnostics in the Console

_FRAME_ID = "dt_info_panels_frame"
_GLOBAL_HANDLE = "_dt_info_panels_instance"
_OLD_TOOLTIP_HANDLE = "_hover_prim_tooltip_instance"
_QUERY_NAME = "dt_info_panels.query"

TYPE_STYLE = {
    "shelf":       {"title": "SHELF",             "color": "#FFCC00"},
    "wall_fridge": {"title": "WALL REFRIGERATOR", "color": "#FF4D4D"},
    "fridge":      {"title": "REFRIGERATOR",      "color": "#FF4D4D"},
    "meat_fridge": {"title": "MEAT REFRIGERATOR", "color": "#FF7A3D"},
    "vending":     {"title": "VENDING MACHINE",   "color": "#B37BFF"},
    "light":       {"title": "LIGHT",             "color": "#33C8FF"},
    "checkout":    {"title": "CHECKOUT",          "color": "#3CC8C8"},
    "bakery":      {"title": "BAKERY COUNTER",    "color": "#E0A040"},
    "produce":     {"title": "PRODUCE STAND",     "color": "#5BD15B"},
}

# (row label, value key) per object type
TYPE_FIELDS = {
    "shelf": [("Max Product Pickup", "max_product_pickup"), ("No. of Products", "num_products"),
              ("Stock %", "stock_percent"), ("Empty Space", "gaps")],
    "wall_fridge": [("Door Status", "door_status"), ("Temperature", "temperature_c"),
                    ("Energy Consumption", "power_w")],
    "fridge": [("Door Status", "door_status"), ("Temperature", "temperature_c"),
               ("Energy Consumption", "power_w")],
    "meat_fridge": [("Door Status", "door_status"), ("Temperature", "temperature_c"),
                    ("Energy Consumption", "power_w")],
    "vending": [("Temperature", "temperature_c"), ("Energy Consumption", "power_w")],
    "light": [("Energy Consumption", "power_w"), ("Intensity", "intensity")],
    "checkout": [("Status", "status"), ("Transactions Today", "transactions_today"),
                 ("Avg. Basket", "avg_basket_inr")],
    "bakery": [("Display Temperature", "temperature_c"), ("Energy Consumption", "power_w")],
    "produce": [("Freshness", "freshness_percent"), ("Stock %", "stock_percent"), ("Empty Space", "gaps")],
}

# Normal temperature drift stays inside these ranges (deg C); incidents (dt_environment / store_env) can take a
# fixture out of its range -> value shown in red. One source for the ranges: store_env.TEMP_RANGE.
try:
    from .store_env import TEMP_RANGE
except ImportError:   # pasted into the Script Editor
    TEMP_RANGE = {"wall_fridge": (2.0, 5.0), "fridge": (2.0, 5.0), "meat_fridge": (-2.0, 2.0), "vending": (4.0, 8.0),
                  "bakery": (18.0, 24.0)}

# Panel layout (pixels) - panel height is computed from these
PAD = 12
TITLE_H = 30
NAME_H = 20
ROW_H = 24
BAR_H = 10
ITEMS_HDR_H = 26
CHIP_H = 24
CHIP_GAP = 6
CHIP_PAD = 8
TITLE_FONT = 15
NAME_FONT = 12
ROW_FONT = 14
CHIP_FONT = 12
VALUE_COL_CHARS = 10   # widest value text expected, e.g. "9999 units", "12,000 lm"


# ------------------------------------------------------------------ small helpers
def _rgba(hex_rgb, alpha=255):
    """'#RRGGBB' -> omni.ui colour int (0xAABBGGRR)."""
    h = hex_rgb.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (alpha << 24) | (b << 16) | (g << 8) | r


C_BG = _rgba("#15181C", 238)
C_TEXT = _rgba("#E8ECF1")
C_MUTED = _rgba("#8A94A3")
C_GREEN = _rgba("#4CD964")
C_AMBER = _rgba("#FFB020")
C_RED = _rgba("#FF4D4D")
C_BAR_BG = _rgba("#2B313A")
C_CHIP_BG = _rgba("#262C34")
C_CHIP_BORDER = _rgba("#3C4450")


def _log(msg):
    carb.log_warn(f"[dt_info_panels] {msg}")


@functools.lru_cache(maxsize=8192)   # same text -> same seed (no md5 on every value refresh)
def _seed(text):
    return int(hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16)


def _wave(key, t, period):
    """Smooth pseudo-random value in about [-1, 1], different for every key."""
    phase = (_seed(key) % 10000) / 10000.0 * 2.0 * math.pi
    return 0.65 * math.sin(2 * math.pi * t / period + phase) + 0.35 * math.sin(
        2 * math.pi * t / (period * 2.7) + phase * 1.7
    )


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _environment():
    """Running dt_environment (incident offsets), or None."""
    try:
        from . import dt_environment
    except ImportError:   # pasted into the Script Editor
        return None
    return dt_environment.get()


def _shelf_gaps():
    """Running gap detection (dt_shelf_gaps), or None."""
    try:
        from . import dt_shelf_gaps
    except ImportError:   # pasted into the Script Editor
        return None
    return dt_shelf_gaps.get()


def _store_lights():
    """Running store-lights dimmer (dt_store_lights), or None."""
    try:
        from . import dt_store_lights
    except ImportError:   # pasted into the Script Editor
        return None
    return dt_store_lights.get()


def _stock_color(pct):
    if pct >= 60:
        return C_GREEN
    if pct >= 30:
        return C_AMBER
    return C_RED


def _text_w(text, size, caps=False):
    """Conservative text width estimate in pixels (upper-case text is wider)."""
    return len(text) * size * (0.72 if caps else 0.62)


def _chip_width(name):
    return _text_w(name, CHIP_FONT) + 2 * CHIP_PAD


def _panel_title(entry, pinned):
    return TYPE_STYLE[entry["type"]]["title"] + ("  (SELECTED)" if pinned else "")


def _field_label(entry, label, key):
    return "Intensity (USD)" if key == "intensity" and entry.get("real_light") else label


def _panel_width(entry, pinned, name):
    widths = [PANEL_MIN_WIDTH, _text_w(_panel_title(entry, pinned), TITLE_FONT, caps=True) + 2 * PAD,
              _text_w(name, NAME_FONT) + 2 * PAD]
    for label, key in TYPE_FIELDS[entry["type"]]:
        widths.append(_text_w(_field_label(entry, label, key), ROW_FONT) + 24
                      + VALUE_COL_CHARS * ROW_FONT * 0.62 + 2 * PAD)
    for item in entry.get("items", []):
        widths.append(_chip_width(item) + 2 * PAD)
    return max(widths)


def _chip_rows(items, panel_w):
    """Split item names into rows that fit the panel width."""
    max_w = panel_w - 2 * PAD
    rows, row, row_w = [], [], 0
    for name in items:
        w = _chip_width(name)
        if row and row_w + CHIP_GAP + w > max_w:
            rows.append(row)
            row, row_w = [], 0
        row.append(name)
        row_w += w + (CHIP_GAP if row_w else 0)
    if row:
        rows.append(row)
    return rows


def _has_bar(kind):
    return any(key == "stock_percent" for _, key in TYPE_FIELDS[kind])


def _panel_height(entry, panel_w):
    kind = entry["type"]
    h = TITLE_H + NAME_H + len(TYPE_FIELDS[kind]) * ROW_H
    if _has_bar(kind):
        h += BAR_H + 8
    if entry.get("items"):
        h += ITEMS_HDR_H + len(_chip_rows(entry["items"], panel_w)) * (CHIP_H + CHIP_GAP)
    return h + PAD


def _is_usd_light(prim):
    try:
        if prim.HasAPI(UsdLux.LightAPI):
            return True
    except Exception:
        pass
    try:
        return prim.IsA(UsdLux.BoundableLightBase) or prim.IsA(UsdLux.NonboundableLightBase)
    except Exception:
        return False


def _subscribe_update(fn):
    try:
        import carb.eventdispatcher

        return carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="dt_info_panels.update",
            event_name=omni.kit.app.GLOBAL_EVENT_UPDATE,
            on_event=fn,
        )
    except Exception:
        return omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(
            fn, name="dt_info_panels.update"
        )


def _release_subscription(sub):
    if sub is None:
        return
    for name in ("unsubscribe", "reset"):
        method = getattr(sub, name, None)
        if callable(method):
            try:
                method()
            except Exception:
                pass
            return


def _xlate(x, y):
    """Translation in layout pixels, converted to screen-space units."""
    return sc.Matrix44.get_translation_matrix(x * LAYOUT_SCALE, y * LAYOUT_SCALE, 0)


def _rect(cx, cy, w, h, color, wireframe=False, thickness=1.0):
    """Rectangle centred at (cx, cy), in layout pixels. Drawn directly - no textures."""
    with sc.Transform(transform=_xlate(cx, cy)):
        return sc.Rectangle(
            width=w * LAYOUT_SCALE, height=h * LAYOUT_SCALE, color=color, wireframe=wireframe, thickness=thickness
        )


def _text(x, y, text, color, size, align=None):
    """Text anchored at (x, y) in layout pixels; by default starts at x, centred vertically on y."""
    with sc.Transform(transform=_xlate(x, y)):
        return sc.Label(text, color=color, size=size, alignment=align or ui.Alignment.LEFT_CENTER)


class _Panel:
    """References to the drawn items of one panel so values can be updated in place."""

    def __init__(self, path, entry, pinned):
        self.path = path
        self.entry = entry
        self.pinned = pinned
        self.value_labels = {}
        self.bar_xf = None
        self.bar_fill = None
        self.bar_left = 0.0
        self.bar_y = 0.0
        self.bar_full = 0.0


# ------------------------------------------------------------------ main class
class DTInfoPanels:
    def __init__(self, data_file=None):
        self._data_file = data_file or DATA_FILE
        self._running = False
        self._t0 = dt_clock.now()

        self._input = None
        self._mouse = None
        self._keyboard = None
        self._update_sub = None

        self._viewport_window = None
        self._frame = None
        self._scene_view = None
        self._view_hovered = False
        self._view_hover_seen = False

        self._data = {}
        self._data_mtime = None
        self._last_data_check = 0.0
        self._stage_key = None
        self._registry = {}         # prim path -> entry dict
        self._missing_logged = set()

        self._mouse_inside = False
        self._last_mouse = None
        self._needs_query = False
        self._last_query_time = 0.0
        self._query_seq = 0
        self._applied_seq = 0
        self._hovered = None        # registry path under the cursor
        self._last_sel_raw = None
        self._pinned = []           # registry paths of selected objects
        self._esc_down = False

        self._panels = []
        self._scene_dirty = True
        self._last_value_refresh = 0.0
        self._debug_count = 0

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        if self._running:
            return
        self._input = carb.input.acquire_input_interface()
        app_window = omni.appwindow.get_default_app_window()
        if app_window:
            self._mouse = app_window.get_mouse()
            self._keyboard = app_window.get_keyboard()
        self._load_data(force=True)
        self._update_sub = _subscribe_update(self._on_update)
        self._running = True
        _log(f"started - data file: {self._data_file}")

    def stop(self):
        was_running = self._running
        self._running = False
        _release_subscription(self._update_sub)
        self._update_sub = None
        self._destroy_scene_view()
        self._panels = []
        self._input = self._mouse = self._keyboard = None
        if was_running:
            _log("stopped")

    # ---------------------------------------------------------------- data
    def _load_data(self, force=False):
        now = dt_clock.now()
        if not force and now - self._last_data_check < DATA_CHECK_S:
            return
        self._last_data_check = now
        try:
            mtime = os.path.getmtime(self._data_file)
        except OSError:
            if self._data_mtime != "missing":
                carb.log_error(f"[dt_info_panels] data file not found: {self._data_file}")
                self._data_mtime = "missing"
                self._data = {}
                self._stage_key = None  # rebuild registry
            return
        if mtime == self._data_mtime:
            return
        try:
            with open(self._data_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            carb.log_error(f"[dt_info_panels] could not read {self._data_file}: {exc} (keeping previous data)")
            self._data_mtime = mtime
            return
        self._data = data
        self._data_mtime = mtime
        self._missing_logged.clear()
        self._stage_key = None  # force registry rebuild with the new data
        if not force:
            _log("data file reloaded")

    def _build_registry(self, stage):
        registry = {}
        objects = self._data.get("objects", {}) if isinstance(self._data, dict) else {}
        for path, entry in objects.items():
            if not isinstance(entry, dict) or entry.get("type") not in TYPE_STYLE:
                if path not in self._missing_logged:
                    carb.log_error(f"[dt_info_panels] {path}: missing or unknown 'type' in data file")
                    self._missing_logged.add(path)
                continue
            prim = stage.GetPrimAtPath(path) if Sdf.Path.IsValidPathString(path) else None
            if not prim or not prim.IsValid():
                if path not in self._missing_logged:
                    _log(f"{path} is in the data file but not in the stage - skipped")
                    self._missing_logged.add(path)
                continue
            e = dict(entry)
            e["real_light"] = e["type"] == "light" and _is_usd_light(prim)
            registry[path] = e

        if INCLUDE_ALL_USD_LIGHTS:
            defaults = self._data.get("light_defaults", {}) if isinstance(self._data, dict) else {}
            for prim in stage.Traverse():
                path = str(prim.GetPath())
                if path in registry or path.startswith("/OmniverseKit"):
                    continue
                if _is_usd_light(prim):
                    base = defaults.get("power_w", 60)
                    # placeholder power, slightly different per light
                    power = base * (0.85 + (_seed(path) % 31) / 100.0)
                    registry[path] = {"type": "light", "power_w": round(power), "real_light": True}
        self._registry = registry
        _log(f"{len(registry)} objects registered")

    def _check_stage(self, ctx, stage):
        try:
            key = (ctx.get_stage_id(), stage.GetRootLayer().identifier)
        except Exception:
            key = stage.GetRootLayer().identifier
        if key != self._stage_key:
            self._stage_key = key
            self._build_registry(stage)
            self._hovered = None
            self._last_sel_raw = None
            self._pinned = []
            self._scene_dirty = True

    # ---------------------------------------------------------------- viewport scene view
    def _ensure_scene_view(self):
        vw = get_active_viewport_window()
        if vw is None:
            self._destroy_scene_view()
            return None
        if vw is self._viewport_window and self._scene_view is not None:
            return vw
        self._destroy_scene_view()
        frame = vw.get_frame(_FRAME_ID)
        with frame:
            self._scene_view = sc.SceneView()
        vw.viewport_api.add_scene_view(self._scene_view)
        self._scene_view.set_mouse_hovered_fn(self._on_view_hovered)
        self._frame = frame
        self._viewport_window = vw
        self._scene_dirty = True
        return vw

    def _destroy_scene_view(self):
        if self._scene_view is not None:
            try:
                if self._viewport_window is not None:
                    self._viewport_window.viewport_api.remove_scene_view(self._scene_view)
            except Exception:
                pass
            try:
                self._scene_view.scene.clear()
            except Exception:
                pass
        if self._frame is not None:
            try:
                self._frame.clear()
            except Exception:
                pass
        self._scene_view = None
        self._frame = None
        self._viewport_window = None
        self._view_hovered = False

    def _on_view_hovered(self, hovered):
        self._view_hover_seen = True
        self._view_hovered = bool(hovered)

    # ---------------------------------------------------------------- per frame
    def _on_update(self, *_):
        if not self._running:
            return
        t0 = time.perf_counter()
        try:
            self._tick()
        except Exception as exc:  # never let an exception kill the update loop
            carb.log_error(f"[dt_info_panels] {exc}")
        try:
            from . import perf_monitor

            perf_monitor.record("info_panels", time.perf_counter() - t0)
        except ImportError:   # pasted into the Script Editor
            pass

    def _tick(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            if self._panels or self._scene_view is not None:
                self._destroy_scene_view()
                self._panels = []
            self._stage_key = None
            return

        self._load_data()
        self._check_stage(ctx, stage)
        vw = self._ensure_scene_view()
        if vw is None:
            return

        self._update_hover(vw)
        self._update_selection(ctx)
        self._check_escape(ctx)

        if self._scene_dirty:
            self._scene_dirty = False
            self._rebuild_scene(stage)
        self._refresh_values()

    # ---------------------------------------------------------------- hover
    def _set_hovered(self, path):
        if path != self._hovered:
            self._hovered = path
            self._scene_dirty = True

    def _resolve(self, path):
        """Hit prim path -> registered object at or above it."""
        if not path:
            return None
        try:
            p = Sdf.Path(path)
        except Exception:
            return None
        while not p.isEmpty and p != Sdf.Path.absoluteRootPath:
            s = str(p)
            if s in self._registry:
                return s
            p = p.GetParentPath()
        return None

    def _update_hover(self, vw):
        if self._mouse is None or self._scene_view is None:
            return
        px = self._input.get_mouse_coords_pixel(self._mouse)
        dpi = ui.Workspace.get_dpi_scale() or 1.0
        mx, my = px.x / dpi, px.y / dpi

        view = self._scene_view
        x0, y0 = view.screen_position_x, view.screen_position_y
        w, h = view.computed_width, view.computed_height
        inside = w > 1 and h > 1 and x0 <= mx < x0 + w and y0 <= my < y0 + h
        if self._view_hover_seen:
            inside = inside and self._view_hovered  # excludes floating windows over the viewport
        self._mouse_inside = inside
        if not inside:
            self._last_mouse = None
            self._set_hovered(None)
            return

        if self._last_mouse != (mx, my):
            self._needs_query = True
        self._last_mouse = (mx, my)
        now = dt_clock.now()
        if not self._needs_query or now - self._last_query_time < 1.0 / MAX_QUERY_HZ:
            return
        self._needs_query = False

        ndc = ((mx - x0) / w * 2.0 - 1.0, 1.0 - (my - y0) / h * 2.0)
        viewport_api = vw.viewport_api
        pixel, hit_vp = viewport_api.map_ndc_to_texture_pixel(ndc)
        if hit_vp is None:
            self._set_hovered(None)
            return
        self._last_query_time = now
        self._query_seq += 1
        seq = self._query_seq
        viewport_api.request_query(
            pixel, lambda path, *args, _seq=seq: self._on_query_complete(_seq, path), query_name=_QUERY_NAME
        )
        if DEBUG:
            self._debug_count += 1
            if self._debug_count % 30 == 0:
                _log(f"mouse=({mx:.0f},{my:.0f}) view=({x0:.0f},{y0:.0f},{w:.0f}x{h:.0f}) ndc={ndc} pixel={pixel}")

    def _on_query_complete(self, seq, path):
        if not self._running or seq <= self._applied_seq:
            return
        self._applied_seq = seq
        if not self._mouse_inside:
            self._set_hovered(None)
            return
        resolved = self._resolve(path)
        if DEBUG:
            _log(f"hit={path!r} -> {resolved}")
        self._set_hovered(resolved)

    # ---------------------------------------------------------------- selection
    def _update_selection(self, ctx):
        raw = tuple(ctx.get_selection().get_selected_prim_paths())
        if raw == self._last_sel_raw:
            return
        self._last_sel_raw = raw
        pinned = []
        for p in raw:
            r = self._resolve(p)
            if r and r not in pinned:
                pinned.append(r)
        if pinned != self._pinned:
            self._pinned = pinned
            self._scene_dirty = True

    def _check_escape(self, ctx):
        if self._keyboard is None:
            return
        down = self._input.get_keyboard_value(self._keyboard, carb.input.KeyboardInput.ESCAPE) > 0.5
        if down and not self._esc_down and self._mouse_inside and self._pinned:
            ctx.get_selection().clear_selected_prim_paths()
        self._esc_down = down

    # ---------------------------------------------------------------- scene building
    def _world_box(self, stage, cache, path):
        prim = stage.GetPrimAtPath(path)
        if not prim or not prim.IsValid():
            return None
        rng = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if not rng.IsEmpty():
            return rng.GetMin(), rng.GetMax()
        # e.g. USD lights without extent: small box around the prim's position
        xf = UsdGeom.Xformable(prim)
        if not xf:
            return None
        c = xf.ComputeLocalToWorldTransform(Usd.TimeCode.Default()).ExtractTranslation()
        s = 0.1 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)  # 10 cm
        return (c[0] - s, c[1] - s, c[2] - s), (c[0] + s, c[1] + s, c[2] + s)

    @staticmethod
    def _draw_box(bmin, bmax, color, thickness):
        x0, y0, z0 = bmin[0], bmin[1], bmin[2]
        x1, y1, z1 = bmax[0], bmax[1], bmax[2]
        corners = [
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
        ]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
        for a, b in edges:
            sc.Line(list(corners[a]), list(corners[b]), color=color, thickness=thickness)

    def _rebuild_scene(self, stage):
        self._panels = []
        if self._scene_view is None:
            return
        scene = self._scene_view.scene
        scene.clear()

        items = [(p, True) for p in self._pinned if p in self._registry]
        if self._hovered and self._hovered in self._registry and self._hovered not in self._pinned:
            items.append((self._hovered, False))
        if not items:
            return

        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        z_up = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
        with scene:
            for path, pinned in items:
                box = self._world_box(stage, cache, path)
                if box is None:
                    continue
                bmin, bmax = box
                entry = self._registry[path]
                accent = _rgba(TYPE_STYLE[entry["type"]]["color"])
                self._draw_box(bmin, bmax, accent, 3.0 if pinned else 1.5)

                cx, cy, cz = [(bmin[i] + bmax[i]) * 0.5 for i in range(3)]
                top = (cx, cy, bmax[2]) if z_up else (cx, bmax[1], cz)
                panel = _Panel(path, entry, pinned)
                name = path.rsplit("/", 1)[-1]
                width = _panel_width(entry, pinned, name)
                height = _panel_height(entry, width)

                with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*top)):
                    with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                        with sc.Transform(scale_to=sc.Space.SCREEN):
                            sc.Line([0, 0, 0], [0, PANEL_LIFT * LAYOUT_SCALE, 0], color=accent, thickness=2)
                            self._draw_panel(panel, name, width, height, accent)
                self._panels.append(panel)
                self._apply_values(panel, dt_clock.now() - self._t0)

    # ---------------------------------------------------------------- panel drawing
    def _draw_panel(self, panel, name, width, height, accent):
        """Draw one panel with plain omni.ui.scene shapes and labels (layout pixels, y up).

        Deliberately NOT sc.Widget: every sc.Widget renders into its own GPU texture,
        and re-creating them on each hover change exhausted the renderer's descriptor
        pool / GPU memory and crashed Isaac Sim.
        Every text line gets its own row band, so nothing overlaps.
        """
        entry = panel.entry
        kind = entry["type"]
        style = TYPE_STYLE[kind]
        W, H = width, height
        left, right = -W / 2.0, W / 2.0
        top = PANEL_LIFT + H
        mid = PANEL_LIFT + H / 2.0

        # background, title band, border (border last so it sits on top)
        _rect(0, mid, W, H, C_BG)
        _rect(0, top - TITLE_H / 2.0, W, TITLE_H, _rgba(style["color"], 70))
        _rect(0, mid, W, H, accent, wireframe=True, thickness=1.5)
        _text(left + PAD, top - TITLE_H / 2.0, _panel_title(entry, panel.pinned), accent, TITLE_FONT)

        y = top - TITLE_H
        _text(left + PAD, y - NAME_H / 2.0, name, C_MUTED, NAME_FONT)
        y -= NAME_H

        panel.value_labels = {}
        for label, key in TYPE_FIELDS[kind]:
            ry = y - ROW_H / 2.0
            _text(left + PAD, ry, _field_label(entry, label, key), C_TEXT, ROW_FONT)
            panel.value_labels[key] = _text(right - PAD, ry, "-", C_TEXT, ROW_FONT, ui.Alignment.RIGHT_CENTER)
            y -= ROW_H

        if _has_bar(kind):
            y -= 4
            bar_w = W - 2 * PAD
            panel.bar_y = y - BAR_H / 2.0
            panel.bar_left = left + PAD
            panel.bar_full = bar_w
            _rect(0, panel.bar_y, bar_w, BAR_H, C_BAR_BG)
            panel.bar_xf = sc.Transform(transform=_xlate(panel.bar_left + 0.5, panel.bar_y))
            with panel.bar_xf:
                panel.bar_fill = sc.Rectangle(width=LAYOUT_SCALE, height=BAR_H * LAYOUT_SCALE, color=C_GREEN)
            y -= BAR_H + 4

        if entry.get("items"):
            _text(left + PAD, y - ITEMS_HDR_H / 2.0, "Available Items", C_MUTED, 13)
            y -= ITEMS_HDR_H
            for row in _chip_rows(entry.get("items", []), W):
                x = left + PAD
                cy = y - CHIP_H / 2.0
                for item in row:
                    w = _chip_width(item)
                    _rect(x + w / 2.0, cy, w, CHIP_H, C_CHIP_BG)
                    _rect(x + w / 2.0, cy, w, CHIP_H, C_CHIP_BORDER, wireframe=True, thickness=1)
                    _text(x + CHIP_PAD, cy, item, C_TEXT, CHIP_FONT)
                    x += w + CHIP_GAP
                y -= CHIP_H + CHIP_GAP

    # ---------------------------------------------------------------- live values
    def _live_values(self, panel, t):
        e = panel.entry
        kind = e["type"]
        path = panel.path
        v = {}
        if "max_product_pickup" in e:
            v["max_product_pickup"] = max(0, round(e["max_product_pickup"] + 2 * _wave(path + "mpp", t, 45)))
        if "num_products" in e:
            v["num_products"] = max(0, round(e["num_products"] + 4 * _wave(path + "np", t, 60)))
        if "stock_percent" in e:
            v["stock_percent"] = _clamp(e["stock_percent"] + 3 * _wave(path + "sp", t, 70), 0, 100)
        if "door_status" in e:
            v["door_status"] = str(e["door_status"]).upper()
        if "status" in e:
            v["status"] = str(e["status"]).upper()
        if "transactions_today" in e:  # only open counters keep scanning
            grow = (t / 90.0) if str(e.get("status", "OPEN")).upper() == "OPEN" else 0.0
            v["transactions_today"] = int(e["transactions_today"] + grow)
        if "avg_basket_inr" in e:
            v["avg_basket_inr"] = max(0.0, e["avg_basket_inr"] * (1 + 0.04 * _wave(path + "ab", t, 80)))
        if "freshness_percent" in e:
            v["freshness_percent"] = _clamp(e["freshness_percent"] + 2 * _wave(path + "fr", t, 90), 0, 100)
        if "temperature_c" in e:
            lo, hi = TEMP_RANGE.get(kind, (-50.0, 50.0))
            v["temperature_c"] = _clamp(e["temperature_c"] + 0.4 * _wave(path + "t", t, 40), lo, hi)
        if "power_w" in e:
            v["power_w"] = max(0.0, e["power_w"] * (1 + 0.06 * _wave(path + "p", t, 30)))
        if kind in ("shelf", "produce"):   # empty space detection (dt_shelf_gaps): (gaps, items that fit) once scanned
            gaps = _shelf_gaps()
            s = gaps.summary(path) if gaps is not None else None
            if s is not None:
                v["gaps"] = (s["count"], s["missing"])
        if kind == "light":
            if e.get("real_light"):
                try:
                    prim = omni.usd.get_context().get_stage().GetPrimAtPath(path)
                    v["intensity"] = ("real", float(prim.GetAttribute("inputs:intensity").Get()))
                except Exception:
                    pass
            elif "intensity_lm" in e:
                v["intensity"] = ("lm", e["intensity_lm"] * (1 + 0.02 * _wave(path + "i", t, 50)))
        env = _environment()
        if env is not None:   # incidents: fridge failure / door left open / AC failure (bakery)
            env.apply_live(path, e, v)
        lights = _store_lights() if kind == "light" else None
        if lights is not None:   # store lights dimmer: lamp power / light-grid lumen follow it
            lights.apply_live(path, e, v)
        return v

    @staticmethod
    def _fmt(key, value):
        if key == "max_product_pickup":
            return f"{value} units"
        if key == "num_products":
            return f"{value}"
        if key == "stock_percent":
            return f"{value:.0f}%"
        if key in ("door_status", "status"):
            return value
        if key == "transactions_today":
            return f"{value}"
        if key == "avg_basket_inr":
            return f"INR {value:,.0f}"
        if key == "freshness_percent":
            return f"{value:.0f}%"
        if key == "temperature_c":
            return f"{value:.1f} °C"
        if key == "power_w":
            return f"{value:.0f} W"
        if key == "gaps":
            return f"{value[0]} spaces, ~{value[1]} items" if value[0] else "none"
        if key == "intensity":
            unit, val = value
            return f"{val:,.0f} lm" if unit == "lm" else f"{val:,.0f}"
        return str(value)

    def _apply_values(self, panel, t):
        if not panel.value_labels:
            return
        values = self._live_values(panel, t)
        for key, label in panel.value_labels.items():
            if key not in values:
                label.text = "-"
                continue
            label.text = self._fmt(key, values[key])
            if key == "door_status":
                label.color = C_GREEN if values[key] == "CLOSED" else C_AMBER
            elif key == "status":
                label.color = C_GREEN if values[key] == "OPEN" else C_MUTED
            elif key in ("stock_percent", "freshness_percent"):
                label.color = _stock_color(values[key])
            elif key == "gaps":
                label.color = C_AMBER if values[key][0] else C_GREEN
            elif key == "temperature_c":
                lo, hi = TEMP_RANGE.get(panel.entry["type"], (-50.0, 50.0))
                label.color = C_TEXT if lo <= values[key] <= hi else C_RED
        if panel.bar_fill is not None and "stock_percent" in values:
            pct = values["stock_percent"]
            fill_w = max(1.0, panel.bar_full * pct / 100.0)
            panel.bar_fill.width = fill_w * LAYOUT_SCALE
            panel.bar_fill.color = _stock_color(pct)
            panel.bar_xf.transform = _xlate(panel.bar_left + fill_w / 2.0, panel.bar_y)

    def _refresh_values(self):
        now = dt_clock.now()
        if now - self._last_value_refresh < VALUE_REFRESH_S:
            return
        self._last_value_refresh = now
        t = now - self._t0
        for panel in self._panels:
            self._apply_values(panel, t)


# ------------------------------------------------------------------ single global instance
def start(data_file=None):
    """Start (or restart) the info panels. Only one instance runs at a time (Script Editor or extension).
    Also stops the old hover prim-path tooltip."""
    old = getattr(builtins, _OLD_TOOLTIP_HANDLE, None)
    if old is not None:
        try:
            old.stop()
        finally:
            try:
                delattr(builtins, _OLD_TOOLTIP_HANDLE)
            except AttributeError:
                pass
    stop()
    inst = DTInfoPanels(data_file)
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


def is_running():
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    return inst is not None and inst._running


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

