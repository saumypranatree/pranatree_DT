"""
Digital Twin - Customer Heatmap (placeholder data)  -  Isaac Sim 5.0.0 (Kit 107)
Part of the hover.extension.python extension.

What it shows
    * Placeholder customers (blue squares) shopping on the store's customer floor.
    * A floor heatmap built from where those customers walk and stop:
      green = few people, yellow = medium, red = most people. Floor nobody uses stays clear.
    * The TOP_AISLES_MARKED most visited shelf aisles outlined on the floor with a label.
    * A "Store Insights (placeholder)" window: customers (carts / baskets), time in store, visits per
      zone, checkout queues and waiting times, busiest aisles, best-selling products, on/off switches.

Where the numbers come from (all placeholder, nothing is real)
    * Fixture positions are read from the stage using the prim paths in dt_data.json; the customer
      floor, entrance and zone weights come from its "heatmap" block (store_layout.py).
    * Customers enter at the entrance, visit shelf aisles, fridges, produce, bakery and vending,
      queue at an OPEN checkout, pay and leave (store_sim.py). Heat, visits, queues and sales are
      counted from that simulation.

Nothing is written to your USD file. In "usd" mode the heatmap mesh lives in the
session layer only and is removed by stop().
"""

import builtins
import json
import time

import carb
import omni.kit.app
import omni.ui as ui
import omni.usd
from omni.kit.viewport.utility import get_active_viewport_window
from omni.ui import scene as sc
from pxr import Sdf, Usd, UsdGeom, Vt

from . import store_layout, store_sim
from .paths import default_data_file
from .store_sim import heat_color

# ------------------------------------------------------------------ settings
DATA_FILE = default_data_file()  # <repo>/data/dt_data.json
HEATMAP_MODE = "overlay"      # "overlay": see-through colours drawn over the viewport (default)
                              # "usd": a coloured floor mesh in the scene (hidden behind shelves, visible in renders)
SIM_SPEED = 2.0               # simulated seconds per real second
PREWARM_S = 3600              # simulate this many seconds at start so the heatmap is filled immediately
PREWARM_CHUNK_S = 60          # ... spread over frames (this many simulated seconds per frame) - no UI freeze
HEAT_REDRAW_S = 5.0           # how often the heat colours are checked (redrawn only when they changed)
LABEL_REDRAW_S = 5.0          # how often the most-visited-aisle labels are checked
TOP_AISLES_MARKED = 3
HEAT_LIFT_M = 0.03            # heatmap height above the floor
LAYOUT_SCALE = 2.0            # same screen-space correction as dt_info_panels.py
DEBUG = False

_GLOBAL_HANDLE = "_dt_heatmap_instance"
_FRAME_ID = "dt_heatmap_frame"
_SESSION_ROOT = "/DT_Heatmap"
_WINDOW_TITLE = "Store Insights (placeholder)"

RANK_COLORS = ["#FF3B30", "#FF8A00", "#FFC400"]
ZONE_ORDER = ["aisle", "fridge", "produce", "bakery", "vending", "checkout"]


# ------------------------------------------------------------------ helpers
def _log(msg):
    if msg.startswith("ERROR "):
        carb.log_error(f"[dt_heatmap] {msg[6:]}")
    else:
        carb.log_warn(f"[dt_heatmap] {msg}")


def _rgba(hex_rgb, alpha=255):
    h = hex_rgb.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (alpha << 24) | (b << 16) | (g << 8) | r


C_BG = _rgba("#15181C", 235)
C_TEXT = _rgba("#E8ECF1")
C_MUTED = _rgba("#8A94A3")
C_CUSTOMER = _rgba("#2F7BFF")
C_WHITE = _rgba("#FFFFFF")


def _subscribe_update(fn):
    try:
        import carb.eventdispatcher

        return carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="dt_heatmap.update", event_name=omni.kit.app.GLOBAL_EVENT_UPDATE, on_event=fn
        )
    except Exception:
        return omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(
            fn, name="dt_heatmap.update"
        )


def _release(sub):
    for name in ("unsubscribe", "reset"):
        m = getattr(sub, name, None)
        if callable(m):
            try:
                m()
            except Exception:
                pass
            return


# ------------------------------------------------------------------ Isaac Sim side
class DTHeatmap:
    def __init__(self, data_file=None):
        self._data_file = data_file or DATA_FILE
        self._running = False
        self._sub = None
        self._stage_key = None
        self.lay = None             # store_layout.StoreLayout
        self.sim = None             # store_sim.ShopSim
        self._prewarm_left = 0.0
        self._vw = None
        self._frame = None
        self._view = None
        self._heat_xf = self._aisle_xf = self._cust_xf = None   # overlay layers, updated independently
        self._markers = []          # one sc.Transform per customer
        self._last_strips = None
        self._last_labels = None
        self._mode = HEATMAP_MODE
        self.info = {}
        self._window = None
        self._labels = {}
        self._show = {"heat": True, "customers": True, "aisles": True}
        self._last_real = None
        self._last_heat = 0.0
        self._last_label_check = 0.0
        self._last_points = 0.0
        self._last_window = 0.0
        self._last_err = 0.0

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._running = True
        self._sub = _subscribe_update(self._on_update)
        self._build_window()
        _log(f"started ({self._mode} mode) - data file: {self._data_file}")

    def stop(self):
        self._running = False
        if self._sub is not None:
            _release(self._sub)
        self._sub = None
        self._destroy_view()
        self._remove_usd()
        if self._window is not None:
            self._window.visible = False
            self._window.destroy()
            self._window = None
        _log("stopped")

    # ---------------------------------------------------------------- layout from the stage
    def _build_layout(self, stage):
        with open(self._data_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.lay = store_layout.read_layout(stage, data, log=_log)
        self.info = self.lay.info
        self.sim = store_sim.ShopSim(self.lay.grid, self.lay.destinations, self.lay.checkouts,
                                     zone_weights=self.lay.zone_weights)
        self._prewarm_left = PREWARM_S
        self._prewarm_t0 = time.monotonic()
        self._last_strips = self._last_labels = None
        self._markers = []

    # ---------------------------------------------------------------- per frame
    def _on_update(self, *_):
        if not self._running:
            return
        try:
            self._tick()
        except Exception as exc:
            now = time.monotonic()
            if now - self._last_err > 5.0:  # do not flood the console
                self._last_err = now
                carb.log_error(f"[dt_heatmap] {exc}")

    def _tick(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            return
        key = stage.GetRootLayer().identifier
        if key != self._stage_key:
            self._stage_key = key  # set first: a failing stage is not retried every frame
            self.lay = self.sim = None
            self._remove_usd()
            self._clear_layers()
            try:
                self._build_layout(stage)
            except store_layout.NoFixturesError:  # e.g. the empty stage Isaac Sim shows before the store opens
                _log(f"no store fixtures from the data file in {key} - heatmap waits for the store stage")
                return
            except Exception as exc:
                carb.log_error(f"[dt_heatmap] could not build the store layout: {exc}")
                return
        if self.sim is None:
            return

        now = time.monotonic()
        if self._prewarm_left > 0:  # fill the heatmap a chunk per frame instead of freezing the UI
            n = min(PREWARM_CHUNK_S, self._prewarm_left)
            self.sim.prewarm(n)
            self._prewarm_left -= n
            if self._prewarm_left <= 0:
                _log(f"placeholder data: {PREWARM_S}s of shopping simulated "
                     f"({time.monotonic() - self._prewarm_t0:.1f}s over several frames)")
                self._last_real = None
            if now - self._last_window > 0.25:
                self._last_window = now
                self._update_window()
            return

        if self._last_real is None:
            self._last_real = now
        dt = min(now - self._last_real, 0.25) * SIM_SPEED
        self._last_real = now
        self.sim.step(dt)

        if not self._ensure_view():
            return
        if len(self._markers) != len(self.sim.customers):
            self._build_markers()
        if now - self._last_heat > HEAT_REDRAW_S:
            self._last_heat = now
            self._redraw_heat(stage)
        if now - self._last_label_check > LABEL_REDRAW_S:
            self._last_label_check = now
            self._redraw_labels()
        if self._show["customers"] and now - self._last_points > 0.05:
            self._last_points = now
            self._move_points()
        if now - self._last_window > 1.0:
            self._last_window = now
            self._update_window()

    # ---------------------------------------------------------------- viewport overlay (three layers)
    def _ensure_view(self):
        vw = get_active_viewport_window()
        if vw is None:
            self._destroy_view()
            return False
        if vw is self._vw and self._view is not None:
            return True
        self._destroy_view()
        self._frame = vw.get_frame(_FRAME_ID)
        with self._frame:
            self._view = sc.SceneView()
        with self._view.scene:
            self._heat_xf = sc.Transform()
            self._aisle_xf = sc.Transform()
            self._cust_xf = sc.Transform()
        for key, xf in (("heat", self._heat_xf), ("aisles", self._aisle_xf), ("customers", self._cust_xf)):
            xf.visible = self._show[key] and not (key == "heat" and self._mode != "overlay")
        vw.viewport_api.add_scene_view(self._view)
        self._vw = vw
        self._last_strips = self._last_labels = None
        self._last_heat = self._last_label_check = 0.0
        return True

    def _destroy_view(self):
        if self._view is not None:
            try:
                self._vw.viewport_api.remove_scene_view(self._view)
            except Exception:
                pass
            try:
                self._view.scene.clear()
            except Exception:
                pass
        if self._frame is not None:
            try:
                self._frame.clear()
            except Exception:
                pass
        self._view = self._frame = self._vw = None
        self._heat_xf = self._aisle_xf = self._cust_xf = None
        self._markers = []

    def _clear_layers(self):
        for xf in (self._heat_xf, self._aisle_xf, self._cust_xf):
            if xf is not None:
                xf.clear()
        self._markers = []
        self._last_strips = self._last_labels = None

    def _customer_pos(self, c):
        return self.lay.world(c.pos[0], c.pos[1], 1.0)  # marker at about chest height

    def _build_markers(self):
        """One marker per customer slot, created once; afterwards only their transforms move."""
        self._cust_xf.clear()
        self._markers = []
        with self._cust_xf:
            for c in self.sim.customers:
                # Small screen-space squares. (sc.Points gave random colours in Isaac Sim 5.0.)
                xf = sc.Transform(transform=sc.Matrix44.get_translation_matrix(*self._customer_pos(c)))
                with xf:
                    with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                        with sc.Transform(scale_to=sc.Space.SCREEN):
                            sc.Rectangle(width=12 * LAYOUT_SCALE, height=12 * LAYOUT_SCALE, color=C_CUSTOMER)
                            sc.Rectangle(width=12 * LAYOUT_SCALE, height=12 * LAYOUT_SCALE, color=C_WHITE,
                                         wireframe=True, thickness=1.5)
                self._markers.append(xf)

    def _move_points(self):
        for xf, c in zip(self._markers, self.sim.customers):
            xf.transform = sc.Matrix44.get_translation_matrix(*self._customer_pos(c))

    def _redraw_heat(self, stage):
        """Heat colours are quantised to HEAT_LEVELS, so most checks find nothing changed and draw nothing.
        (sc.PolygonMesh crashed Isaac Sim 5.0 inside omni.ui.scene - plain sc.Rectangle strips are used.)"""
        if not self._show["heat"]:
            return
        t = self.sim.heat_normalized()
        strips = store_sim.heat_strips(self.lay.grid, t)
        if strips == self._last_strips:
            return
        self._last_strips = strips
        if self._mode == "usd":
            self._update_usd(stage, t)
            return
        g = self.lay.grid
        up = self.lay.axes[2]
        cell = g.cell * store_sim.OVERLAY_BLOCK
        self._heat_xf.clear()
        with self._heat_xf:
            for i0, i1, j, level in strips:
                v = (level + 0.5) / store_sim.HEAT_LEVELS
                r, gr, b = heat_color(v)
                color = _abgr((r, gr, b, 0.30 + 0.45 * v))
                c0 = g.b[0] + (i0 + i1 + 1) * 0.5 * cell
                c1 = g.b[1] + (j + 0.5) * cell
                w0 = (i1 - i0 + 1) * cell
                with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*self.lay.world(c0, c1, HEAT_LIFT_M))):
                    if up == 2:   # Z-up stage: floor is the XY plane (sc.Rectangle default)
                        sc.Rectangle(width=w0, height=cell, color=color)
                    else:         # Y-up stage: floor is the XZ plane
                        sc.Rectangle(width=w0, height=cell, color=color, axis=1)

    def _redraw_labels(self):
        if not self._show["aisles"]:
            return
        ranked = [a for a in self.sim.top_aisles(TOP_AISLES_MARKED) if a.visits > 0]
        labels = []
        for rank, aisle in enumerate(ranked):
            top_item = max(aisle.items, key=lambda i: self.sim.sales.get(i, 0)) if aisle.items else "-"
            labels.append((aisle, rank, (
                "#1 MOST VISITED" if rank == 0 else f"#{rank + 1} VISITED",
                f"{aisle.name}  ({' / '.join(aisle.fixtures)})",
                f"{self.sim.visits_per_hour(aisle):.0f} visits / hour",
                f"Top item: {top_item}",
            )))
        key = [(a.name, rank, text) for a, rank, text in labels]
        if key == self._last_labels:
            return
        self._last_labels = key
        self._aisle_xf.clear()
        with self._aisle_xf:
            for aisle, rank, text in labels:
                color = _rgba(RANK_COLORS[min(rank, len(RANK_COLORS) - 1)])
                r0, r1, r2, r3 = aisle.rect
                corners = [(r0, r1), (r2, r1), (r2, r3), (r0, r3)]
                for k in range(4):
                    p, q = corners[k], corners[(k + 1) % 4]
                    sc.Line(self.lay.world(p[0], p[1], 0.05), self.lay.world(q[0], q[1], 0.05), color=color,
                            thickness=4 if rank == 0 else 2.5)
                lines = [(text[0], color, 15), (text[1], C_TEXT, 13), (text[2], C_TEXT, 13), (text[3], C_MUTED, 12)]
                anchor = self.lay.world(aisle.center[0], aisle.center[1], 2.4)
                with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*anchor)):
                    with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                        with sc.Transform(scale_to=sc.Space.SCREEN):
                            _label_panel(lines, color)

    # ---------------------------------------------------------------- "usd" heatmap mode (session layer only)
    def _update_usd(self, stage, t):
        pos2, vals, counts, idx = store_sim.heat_quads(self.lay.grid, t)
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            root = stage.GetPrimAtPath(_SESSION_ROOT)
            if not root:
                UsdGeom.Xform.Define(stage, _SESSION_ROOT)
            mesh = UsdGeom.Mesh.Define(stage, _SESSION_ROOT + "/HeatMesh")
            prim = mesh.GetPrim()
            prim.CreateAttribute("omni:kit:selectable", Sdf.ValueTypeNames.Bool).Set(False)
            mesh.CreateDoubleSidedAttr().Set(True)
            mesh.CreatePointsAttr().Set(Vt.Vec3fArray([tuple(self.lay.world(p[0], p[1], HEAT_LIFT_M)) for p in pos2]))
            mesh.CreateFaceVertexCountsAttr().Set(Vt.IntArray(counts))
            mesh.CreateFaceVertexIndicesAttr().Set(Vt.IntArray(idx))
            cols = mesh.CreateDisplayColorPrimvar(UsdGeom.Tokens.vertex)
            cols.Set(Vt.Vec3fArray([heat_color(v) for v in vals]))

    def _remove_usd(self):
        stage = omni.usd.get_context().get_stage()
        if stage is None:
            return
        try:
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                if stage.GetPrimAtPath(_SESSION_ROOT):
                    stage.RemovePrim(_SESSION_ROOT)
        except Exception:
            pass

    # ---------------------------------------------------------------- insights window
    def _build_window(self):
        self._window = ui.Window(_WINDOW_TITLE, width=400, height=760)
        L = self._labels
        with self._window.frame:
            with ui.ScrollingFrame():
                with ui.VStack(spacing=6, height=0):
                    ui.Label("All numbers are PLACEHOLDER (simulated customers)",
                             style={"color": 0xFF8AA0B0, "font_size": 12})
                    L["status"] = ui.Label("", style={"color": 0xFF20B0FF, "font_size": 12})
                    for key, text in (("heat", "Heatmap"), ("customers", "Customers"), ("aisles", "Most visited aisles")):
                        with ui.HStack(height=22):
                            cb = ui.CheckBox(width=22)
                            cb.model.set_value(self._show[key])
                            cb.model.add_value_changed_fn(lambda m, k=key: self._toggle(k, m.get_value_as_bool()))
                            ui.Label(text)
                    with ui.HStack(height=22):
                        cb = ui.CheckBox(width=22)
                        cb.model.set_value(self._mode == "usd")
                        cb.model.add_value_changed_fn(lambda m: self._set_mode("usd" if m.get_value_as_bool() else "overlay"))
                        ui.Label("Heatmap inside the scene (hidden behind shelves)")
                    ui.Button("Reset placeholder data", height=26, clicked_fn=self._reset)
                    ui.Spacer(height=4)
                    ui.Label("Store size (measured from the stage)", style={"font_size": 15})
                    for key, text in (("building", "Building"), ("floor_area", "Customer floor"), ("walkable", "Walkable")):
                        with ui.HStack(height=20):
                            ui.Label(text, width=100)
                            L["info_" + key] = ui.Label("-", alignment=ui.Alignment.RIGHT_CENTER)
                    ui.Spacer(height=4)
                    for key, text in (("customers", "Customers in store"), ("trip", "Avg. time in store"),
                                      ("visits", "Visits (all zones)"), ("dwell", "Avg. stop time"),
                                      ("period", "Simulated period")):
                        with ui.HStack(height=20):
                            ui.Label(text)
                            L[key] = ui.Label("-", alignment=ui.Alignment.RIGHT_CENTER, width=170)
                    ui.Spacer(height=6)
                    ui.Label("Visits per zone (per hour)", style={"font_size": 15})
                    L["zones"] = [self._bar_row() for _ in ZONE_ORDER]
                    ui.Spacer(height=6)
                    ui.Label("Checkouts (waiting now / avg. wait)", style={"font_size": 15})
                    L["checkouts"] = [self._bar_row(value_width=110) for _ in range(6)]
                    ui.Spacer(height=6)
                    ui.Label("Most visited aisles", style={"font_size": 15})
                    L["aisles"] = [self._bar_row() for _ in range(6)]
                    ui.Spacer(height=6)
                    ui.Label("Best-selling products (units)", style={"font_size": 15})
                    L["products"] = [self._bar_row() for _ in range(8)]
                    ui.Spacer(height=6)
                    with ui.HStack(height=16):
                        ui.Label("Heat:", width=40, style={"font_size": 12})
                        for text, t in (("low", 0.1), ("medium", 0.5), ("high", 0.95)):
                            r, g, b = heat_color(t)
                            ui.Rectangle(width=14, style={"background_color": _rgba(
                                "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255)))})
                            ui.Label(f" {text}", width=60, style={"font_size": 12})

    def _bar_row(self, value_width=50):
        with ui.HStack(height=20, spacing=6):
            name = ui.Label("", width=150, elided_text=True)
            with ui.ZStack():
                ui.Rectangle(style={"background_color": 0xFF3A322B})
                with ui.HStack():
                    bar = ui.Rectangle(width=ui.Percent(0), style={"background_color": 0xFF3B9BFF})
                    ui.Spacer()
            value = ui.Label("", width=value_width, alignment=ui.Alignment.RIGHT_CENTER)
        return name, bar, value

    @staticmethod
    def _fill_bars(rows, entries, colors=None):
        """rows: [(name, bar, value)], entries: [(name_text, amount, value_text)]."""
        top = max([e[1] for e in entries] + [1e-9])
        for k, (name, bar, value) in enumerate(rows):
            if k < len(entries):
                name.text, amount, value.text = entries[k]
                bar.width = ui.Percent(100.0 * amount / top)
                if colors is not None:
                    bar.set_style({"background_color": colors[k] if k < len(colors) else 0xFF8A7A6A})
            else:
                name.text, value.text, bar.width = "", "", ui.Percent(0)

    def _set_mode(self, mode):
        self._mode = mode
        if mode != "usd":
            self._remove_usd()
        if self._heat_xf is not None:
            self._heat_xf.visible = self._show["heat"] and mode == "overlay"
        self._last_strips = None
        self._last_heat = 0.0

    def _toggle(self, key, value):
        self._show[key] = value
        xf = {"heat": self._heat_xf, "aisles": self._aisle_xf, "customers": self._cust_xf}[key]
        if xf is not None:
            xf.visible = value and not (key == "heat" and self._mode != "overlay")
        if key == "heat" and not value:
            self._remove_usd()
        if key == "heat":
            self._last_strips = None
            self._last_heat = 0.0
        elif key == "aisles":
            self._last_labels = None
            self._last_label_check = 0.0

    def _reset(self):
        self._stage_key = None  # re-read the data file, rebuild the grid + a new placeholder simulation

    def _update_window(self):
        if self._window is None or self.sim is None:
            return
        s, L = self.sim, self._labels
        if self._prewarm_left > 0:
            L["status"].text = f"Preparing placeholder data ... {100.0 * (1 - self._prewarm_left / PREWARM_S):.0f}%"
        else:
            L["status"].text = ""
        kinds = s.kinds()
        L["customers"].text = f"{len(s.customers)}  ({kinds.get('cart', 0)} carts, {kinds.get('basket', 0)} baskets)"
        L["trip"].text = f"{s.avg_trip_s() / 60.0:.1f} min"
        L["visits"].text = str(sum(s.zone_visits.values()))
        L["dwell"].text = f"{s.dwell_sum / max(s.dwell_count, 1):.0f} s"
        L["period"].text = f"{s.sim_time / 3600.0:.1f} h"
        for key in ("building", "floor_area", "walkable"):
            L["info_" + key].text = self.info.get(key, "-")

        hours = max(s.sim_time / 3600.0, 1e-6)
        zones = [z for z in ZONE_ORDER if z in s.zones or z == "checkout"]
        self._fill_bars(L["zones"], [(store_sim.ZONE_TITLES[z], s.zone_visits.get(z, 0),
                                      f"{s.zone_visits.get(z, 0) / hours:.0f}") for z in zones])
        cos = sorted(self.lay.checkouts, key=lambda c: c.label)
        self._fill_bars(L["checkouts"], [
            (c.label, len(c.queue), f"{len(c.queue)} / {c.avg_wait():.0f} s") if c.usable
            else (c.label, 0, "closed") for c in cos
        ])
        ranked = s.top_aisles()
        self._fill_bars(L["aisles"], [(f"{k + 1}. {a.name}", a.visits, str(a.visits)) for k, a in enumerate(ranked)],
                        colors=[_rgba(c) for c in RANK_COLORS])
        best = s.sales.most_common(len(L["products"]))
        self._fill_bars(L["products"], [(f"{k + 1}. {n}", v, str(v)) for k, (n, v) in enumerate(best)])


# ------------------------------------------------------------------ omni.ui.scene drawing helpers
def _abgr(c):
    r, g, b, a = [int(max(0.0, min(1.0, v)) * 255) for v in c]
    return (a << 24) | (b << 16) | (g << 8) | r


def _label_panel(lines, accent, pad=10, line_h=20):
    """Small screen-space panel (same scale handling as dt_info_panels.py)."""
    S = LAYOUT_SCALE
    width = max(len(t) * size * (0.72 if t.isupper() else 0.62) for t, _, size in lines) + 2 * pad
    height = len(lines) * line_h + pad
    lift = 30

    def xl(x, y):
        return sc.Matrix44.get_translation_matrix(x * S, y * S, 0)

    sc.Line([0, 0, 0], [0, lift * S, 0], color=accent, thickness=2)
    with sc.Transform(transform=xl(0, lift + height / 2.0)):
        sc.Rectangle(width=width * S, height=height * S, color=C_BG)
        sc.Rectangle(width=width * S, height=height * S, color=accent, wireframe=True, thickness=1.5)
    y = lift + height - pad / 2.0 - line_h / 2.0
    for text, color, size in lines:
        with sc.Transform(transform=xl(-width / 2.0 + pad, y)):
            sc.Label(text, color=color, size=size, alignment=ui.Alignment.LEFT_CENTER)
        y -= line_h


# ------------------------------------------------------------------ single global instance
def start(data_file=None):
    stop()
    inst = DTHeatmap(data_file)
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
