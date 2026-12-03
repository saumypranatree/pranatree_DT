"""
Digital Twin - Customer Heatmap (placeholder data)  -  Isaac Sim 5.0.0 (Kit 107)
Part of the hover.extension.python extension.

What it shows
    * Placeholder customers shopping on the store's customer floor: round dots lying on the floor
      (blue = cart, purple = basket) with a white notch pointing where they walk; they move at real
      walking pace and turn smoothly.
    * A floor heatmap built from where those customers walk and stop:
      green = few people, yellow = medium, red = most people. Floor nobody uses stays clear.
    * The TOP_AISLES_MARKED top shelf aisles outlined on the floor with a small rank badge (#1 / #2 / #3),
      ranked by footfall + sales (store_sim.rank_aisles: 50 % visits + 50 % units sold, each normalised across
      the aisles; setting aisle_rank_weights); their details (visits / hour, units sold, top item) are listed in
      Store Insights.
    * A "Store Insights (placeholder)" window: customers (carts / baskets), time in store, visits per
      zone, checkout queues and waiting times, top aisles, best-selling products, on/off switches.

Where the numbers come from (all placeholder, nothing is real)
    * Fixture positions are read from the stage using the prim paths in dt_data.json; the customer
      floor, entrance and zone weights come from its "heatmap" block (store_layout.py).
    * Customers enter at the entrance, visit shelf aisles, fridges, produce, bakery and vending,
      queue at an OPEN checkout, pay and leave (store_sim.py). Heat, visits, queues and sales are
      counted from that simulation.

Two display modes (switch in Store Insights):
    * "usd" (default) - inside the 3D scene: the heat image is the texture of one floor quad and customers are
      small discs, so walls and shelves in front of them hide them like real objects. They live in the session
      layer only (never saved) and are removed by stop(). A "Glow" slider keeps them readable in any lighting.
    * "overlay" - drawn on top of the viewport picture (always visible, also through walls).
The heat image is computed once (store_sim.heat_image) and only its pixels are uploaded on updates.
Nothing is written to your USD file.
"""

import builtins
import ctypes
import json
import math
import time

import carb
import carb.settings
import numpy as np
import omni.kit.app
import omni.ui as ui
import omni.usd
from omni.kit.viewport.utility import get_active_viewport_window
from omni.ui import scene as sc
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

from . import camera_rig, dt_clock, dt_man, live_glow, perf_monitor, store_day, store_layout, store_sim
from .paths import cameras_file, character_asset, default_data_file, walking_man_asset
from .store_sim import heat_color

# ------------------------------------------------------------------ settings
DATA_FILE = default_data_file()  # <repo>/data/dt_data.json
HEATMAP_MODE = "usd"          # "usd": heat floor + customer discs inside the 3D scene, hidden behind walls (default)
                              # "overlay": drawn on top of the viewport picture (always visible)
GLOW = 150.0                  # in-scene mode: emissive intensity of heat + customers (0 = lit only by the scene)
GLOW_MAX = 1000.0             # range of the Glow slider in Store Insights (heatmap only)
CUSTOMER_GLOW = 0.0           # customers: no glow and a matte surface, so they keep their dark colour in any light
SIM_SPEED = 1.0               # simulated seconds per real second (1 = real time, customers walk at real pace)
PREWARM_S = 3600              # simulate this many seconds at start so the heatmap is filled immediately
PREWARM_CHUNK_S = 30          # ... spread over frames (this many simulated seconds per frame) - no UI freeze
HEAT_REDRAW_S = 4.0           # (was 2.0: hm.heat.upload measured 67-97 ms per redraw in logs/twin.log, ~every 2 s a visible stall)
                              # heat texture refresh. With the short heat memory (store_sim.HEAT_HALF_LIFE_S) the floor
                              # should visibly build and fade, which needs a refresh every few seconds, not 10. Old
                              # measurement: ~150 ms per upload (waited for the renderer) at 2 s; probably far lower now
                              # with set_raw_bytes_data (see _upload). NOT yet measured in Isaac Sim: watch the [perf]
                              # hm.heat.upload timer for hitching; if it hitches use 3-5 s. No interpolation between redraws.
HEAT_PX_PER_CELL = 2          # static heat image: 2 px per 0.5 m cell (was 4 -> 4x fewer pixels to upload; the 1 m blur hides it)
HEAT_SKIP_DIFF = 2            # skip the upload when no pixel channel changed by more than this (0..255) since the last one
LIVE_CHAIN_S = 0.1            # simulated CCTV chain + live drawing run this often (cameras report at 5 fps, so per-frame is wasted)
START_CAMERA = "Camera 1"     # view taken once when the store is ready ("" = leave Kit's default camera). Without it the
                              # default perspective camera sits wherever Kit put it (inside / outside the 40 m store)
                              # and the stream looks blank until a camera button is pressed.
HEAT_FLIP_V = False           # True if the heat image shows up mirrored north <-> south on the floor
HEAT_TEXTURE = "dt_heatmap"   # in-scene mode: material texture "dynamic://dt_heatmap" (lives in memory)
LABEL_REDRAW_S = 5.0          # how often the top-aisle labels are checked
TOP_AISLES_MARKED = 3
BADGE_LIFT_M = 2.4            # rank badge height above the floor (just above the shelves)
HEAT_LIFT_M = 0.03            # heatmap height above the floor
LAYOUT_SCALE = 2.0            # same screen-space correction as dt_info_panels.py
DOT_RADIUS_M = {"cart": 0.35, "basket": 0.24}   # customer dots, lying flat on the floor
DOT_LIFT_M = 0.06             # dots just above the heatmap
DOT_HEIGHT_M = 0.03           # in-scene dots: thickness of the disc
WALKING_FIGURES = True        # EXPERIMENT (branch experiment/animated-shoppers): some shoppers are animated low-poly people (dt_man.py)
                              # instead of discs. False = discs only. An exception disables only the figures (_fig_failed).
# Animated people (shopper -> figure, see _update_figures): (character, shirt colour name or None, how many). "man" = the Sketchfab
# walking man (its T-shirt is Material_004, trousers Material_006); the others are Quaternius 'Ultimate Modular Males' (CC0)
# characters from lowpoly/characters (scripts/convert_character.py). Every other shopper stays a disc.
FIGURE_PLAN = (("man", "red", 3), ("man", "blue", 2), ("man", "green", 3), ("man", "white", 2),
               ("Casual", None, 6), ("Adventurer", None, 6), ("Suit", None, 6), ("Formal", None, 6), ("Worker", None, 6))   # 40 people
SHIRT_COLORS = {"red": (0.8, 0.0, 0.0065), "blue": (0.02, 0.2, 0.85), "green": (0.05, 0.6, 0.1), "white": (0.9, 0.9, 0.9)}
BLUE_SHIRT_TROUSERS = (0.05, 0.05, 0.06)    # the man's trousers are blue: a blue shirt gets dark trousers so it reads as a shirt
SHOW_DISCS = False            # False: shoppers without an animated figure are NOT drawn (no discs at all). They still count in the
                              # KPIs, the heat, the queues and the simulated cameras. True: they are drawn as discs (previous look).
FIGURES_PER_FRAME = 2         # build at most this many new figures per frame (one figure ~0.2 s): no start-up freeze
FIGURE_HEIGHT_M = 1.75
DAY_CYCLE = True              # simulated store day (store_day.py): 6 AM .. 11 PM in 3 minutes drives the number of shoppers and the
                              # static heat (empty at 6 AM, busy at 6 PM). False = fixed crowd and the old 90 s heat memory.
LIVE_HEAT = True              # setting live_heat: NOW glow under every shopper + ~20 s trail (simulated CCTV chain, usd mode);
                              # False = only the floor heat, exactly as before. Also the "Live" switch in Store Insights.
LIVE_NOISE = "PERFECT"        # setting live_heat_noise: PERFECT | REALISTIC (cctv_sim; every noise value is ASSUMED)
LIVE_NOW_LIFT_M = 0.048       # NOW glow height above the floor (heat 0.03 < ghosts 0.04 < NOW 0.048 < customer dots 0.06)
LIVE_GHOST_LIFT_M = 0.040
LIVE_TRAIL_STYLE = "discs"    # "discs" = round NOW glow + separate round trail discs (the previous look); "comet" = ribbon trail + floor patch
LIVE_FLOOR = LIVE_TRAIL_STYLE == "comet"   # organic heat patch under the shoppers (live_glow.live_floor_image) instead of round NOW discs
LIVE_FLOOR_S = 0.25          # that floor image is recomputed + uploaded this often (4 Hz)
LIVE_FLOOR_LIFT_M = 0.035    # between the static heat (0.03) and the trail ribbon (0.04)
LIVE_FLOOR_TEXTURE = "dt_live_floor"
LIVE_DRAW_S = 0.1             # trail ghosts are repositioned this often (NOW glow every frame)
DEBUG = False

_GLOBAL_HANDLE = "_dt_heatmap_instance"
_FRAME_ID = "dt_heatmap_frame"
_SESSION_ROOT = "/DT_Heatmap"
_GLOW_TEXTURE = "dt_glow_"        # live glow: small shared dynamic textures dynamic://dt_glow_<look>, created once
_FRACTIONAL_OPACITY = "/rtx/raytracing/fractionalCutoutOpacity"  # RTX: soft (not cut-out) transparency
_WINDOW_TITLE = "Store Insights (placeholder)"
WINDOW_TITLE = _WINDOW_TITLE
STREAM_PANEL_WIDTH = 420        # stream layout: Store Insights floats top-right over the viewport
STREAM_PANEL_MARGIN = 12
STREAM_PANEL_BG = 0xC0181818    # semi-transparent dark background (0xAABBGGRR)
_stream_layout = False          # set by extension.py when started with run_stream.sh
_stream_show_insights = True    # stream layout: show the Store Insights window (setting stream_show_insights).
                                # False = window hidden but fully working (switches / camera / layer methods)
_PERSP = "/OmniverseKit_Persp"   # Kit's own perspective camera (session layer) - the one the glide moves
CAMERA1_PRIM = "/Root/Camera"   # Camera 1 default view (read only, never moved)
BUILDING_PRIM = "/Root/SM_SMBuilding"   # Camera 2 lens is fitted to this prim's bounding box
SITE_PRIM = "/Root/SM_ParkingLot_Base"  # Camera 3 frames this (parking lot) + the building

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
CUSTOMER_HEX = {"cart": "#061A4D", "basket": "#2A0748"}   # very dark navy (cart) / very dark purple (basket)
C_CUSTOMER = {k: _rgba(v) for k, v in CUSTOMER_HEX.items()}
C_WHITE = _rgba("#FFFFFF")
RGB_CUSTOMER = {k: tuple(int(v[i:i + 2], 16) / 255.0 for i in (1, 3, 5)) for k, v in CUSTOMER_HEX.items()}  # 0..1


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
        self._heat_dirty = True
        self._heat_last = None       # previous heat image (skip the upload when it did not visibly change)
        self._live_ready = False
        self._live_acc = 0.0         # simulated seconds not yet given to the live chain
        self._heat_provider = None   # overlay: ui.ByteImageProvider behind one sc.Image
        self._heat_image = None
        self._start_camera_pending = False
        self.day = store_day.DayClock() if DAY_CYCLE else None   # time of day of the simulated store day (None = off)
        self._heat_ref = None        # colour-scale EMA carried between redraws (store_sim.heat_image prev_ref)
        self._usd_texture = None     # in-scene: ui.DynamicTextureProvider(HEAT_TEXTURE)
        self._saved_fractional = None
        self._dots = []              # in-scene mode: per customer slot, Sdf specs updated every frame
        self._glow = GLOW
        self._live = None            # live_glow.LiveChain (simulated CCTV chain), built on the first live frame
        self._figs = []              # [{"name", "man": dt_man.WalkingMan, "cid": shopper id or None}] (experiment), built on the first frame
        self._fig_failed = False
        self._fig_ids = frozenset()  # shoppers drawn as a figure now (their disc is parked)
        self._fig_t = None
        self._live_failed = False    # an exception disabled ONLY the live layer (logged once)
        self._live_slots = []        # per customer slot: pre-built NOW discs (one per level) + trail ghosts
        self._live_tex = {}          # look index -> ui.DynamicTextureProvider (never re-created)
        self._live_tex_data = {}     # look index -> uint8 RGBA kept alive for the provider
        self._live_looks = []        # material paths (Glow slider)
        self._last_ghost = float("-inf")
        self._last_floor = float("-inf")
        self._floor_tex = None
        self._floor_rgba = None
        self._rig = camera_rig.CameraRig(cameras_file())
        self._cam_buttons = {}
        self._models = {}            # Store Insights switch / slider models (twin_bridge commands keep them in sync)
        self._placed_for = None      # main-window size the Store Insights window was placed for
        self._last_labels = None
        self._mode = HEATMAP_MODE
        self.info = {}
        self._window = None
        self._labels = {}
        self._show = {"heat": True, "customers": True, "aisles": True, "live": bool(LIVE_HEAT)}
        self._last_real = None
        self._last_heat = 0.0
        self._last_label_check = 0.0
        self._last_window = 0.0
        self._last_err = 0.0

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._running = True
        self._sub = _subscribe_update(self._on_update)
        self._build_window()
        self._update_camera_ui()
        if _stream_layout:
            self.apply_stream_layout()
        _log(f"started ({self._mode} mode) - data file: {self._data_file}")

    def stop(self):
        self._running = False
        self._rig.cancel()
        self._cam_buttons = {}
        self._models = {}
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
        self._prewarm_t0 = dt_clock.now()
        self._heat_dirty, self._last_labels = True, None
        self._heat_ref = None
        self._live = None            # new layout: the live chain and its discs are rebuilt
        self._live_slots = []
        self._start_camera_pending = bool(START_CAMERA)   # once per store layout
        self._markers = []

    # ---------------------------------------------------------------- simulated store day
    def _day_start(self):
        """After the start-up prewarm (which fills the visit statistics with a full crowd): switch to the store day."""
        if self.day is None or self.sim is None:
            return
        self.sim.heat_half_life_s = store_day.HEAT_HALF_LIFE_S
        self._day_jump(self.day.hour)

    def _day_jump(self, hour):
        """Set the time of day and make the store look like that hour right away: the shoppers of that hour are in the
        store and the static heat holds about the last store hour."""
        if self.day is None or self.sim is None:
            return
        self.day.set_hour(hour)
        self.sim.heat_half_life_s = store_day.HEAT_HALF_LIFE_S
        self.sim.apply_target_now(store_day.target_customers(self.day.hour, self.sim.max_customers))
        self.sim.heat[:] = 0.0
        self.sim.prewarm(int(3 * store_day.HEAT_HALF_LIFE_S))
        self._heat_dirty = True
        self._last_heat = float("-inf")

    def set_day_hour(self, hour):
        """Dashboard slider: jump to this hour (6.0 .. 23.0). Ignored when the store day is off or still preparing."""
        if self.day is not None and self._prewarm_left <= 0:
            self._day_jump(hour)

    def set_day_playing(self, on):
        if self.day is not None:
            self.day.playing = bool(on)

    def day_state(self):
        """For the dashboard: {hour, label, playing, start_h, end_h, people} or None when the store day is off."""
        if self.day is None or self.sim is None:
            return None
        return {"hour": round(self.day.hour, 3), "label": self.day.label(), "playing": bool(self.day.playing),
                "start_h": store_day.DAY_START_H, "end_h": store_day.DAY_END_H, "people": len(self.sim.customers),
                "figures": self.figure_counts()[1], "discs": self.figure_counts()[2]}

    def restart_sim(self):
        """New placeholder simulation (same seed) and prewarm again, so a video capture shot starts from the same
        customers and heat every time. The heat texture and labels are redrawn on the next tick. Returns False
        when no store layout is loaded yet."""
        if self.lay is None:
            return False
        self.sim = store_sim.ShopSim(self.lay.grid, self.lay.destinations, self.lay.checkouts,
                                     zone_weights=self.lay.zone_weights)
        self._prewarm_left = PREWARM_S
        self._prewarm_t0 = dt_clock.now()
        self._last_real = None
        self._heat_dirty, self._last_labels = True, None
        self._heat_ref = None
        self._live = None
        self._last_heat = self._last_label_check = float("-inf")
        return True

    @property
    def prewarm_done(self):
        return self.sim is not None and self._prewarm_left <= 0

    # ---------------------------------------------------------------- per frame
    def _on_update(self, *_):
        if not self._running:
            return
        t0 = time.perf_counter()
        try:
            self._tick()
        except Exception as exc:
            now = dt_clock.now()
            if now - self._last_err > 5.0:  # do not flood the console
                self._last_err = now
                carb.log_error(f"[dt_heatmap] {exc}")
        perf_monitor.record("heatmap", time.perf_counter() - t0)

    def _tick(self):
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            return
        key = stage.GetRootLayer().identifier
        if key != self._stage_key:
            self._rig.cancel()     # new stage: camera defaults are read again on the next button press
            self._rig.current = None
            self._rig.defaults = {}
            self._update_camera_ui()
        with perf_monitor.timed("hm.cameras"):
            self._tick_cameras(stage)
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

        now = dt_clock.now()
        if self._start_camera_pending:
            # first frame with a ready store: move Kit's camera to START_CAMERA (same as pressing its button)
            self._start_camera_pending = False
            _log(f"start view: {START_CAMERA}")
            self._on_camera(START_CAMERA)
        if self._prewarm_left > 0:  # fill the heatmap a chunk per frame instead of freezing the UI
            n = min(PREWARM_CHUNK_S, self._prewarm_left)
            self.sim.prewarm(n)
            self._prewarm_left -= n
            if self._prewarm_left <= 0:
                _log(f"placeholder data: {PREWARM_S}s of shopping simulated "
                     f"({dt_clock.now() - self._prewarm_t0:.1f}s over several frames)")
                self._last_real = None
                self._day_start()
            if now - self._last_window > 0.25:
                self._last_window = now
                with perf_monitor.timed("hm.window"):
                    self._update_window()
            return

        if self._last_real is None:
            self._last_real = now
        dt = min(now - self._last_real, 0.25) * SIM_SPEED
        self._last_real = now
        with perf_monitor.timed("hm.step"):
            if self.day is not None:
                self.day.step(dt / SIM_SPEED)
                self.sim.set_target(store_day.target_customers(self.day.hour, self.sim.max_customers))
            self.sim.step(dt)

        if not self._ensure_view():
            return
        if self._mode == "overlay" and len(self._markers) != len(self.sim.customers):
            self._build_markers()
        if now - self._last_heat > HEAT_REDRAW_S:
            self._last_heat = now
            with perf_monitor.timed("hm.heat"):
                self._redraw_heat(stage)
        if now - self._last_label_check > LABEL_REDRAW_S:
            self._last_label_check = now
            with perf_monitor.timed("hm.labels"):
                self._redraw_labels()
        if self._live_wanted() and not self._live_failed and self._mode == "usd":
            self._tick_live_safe(stage, dt, now)
        if self._show["customers"]:
            if self._mode == "usd":
                with perf_monitor.timed("hm.dots"):
                    self._move_dots(stage)
            else:
                self._move_points()
        if now - self._last_window > 1.0:
            self._last_window = now
            with perf_monitor.timed("hm.window"):
                self._update_window()
            if _stream_layout:
                self._place_stream_window()

    # ---------------------------------------------------------------- stream layout
    def apply_stream_layout(self):
        """Streaming: Store Insights floats over the viewport (no docking, see-through background). The
        title bar stays, so its arrow folds the window to one line. With stream_show_insights off the window
        is hidden instead (clean stream for the web dashboard); its models and methods keep working."""
        w = self._window
        if w is None:
            return
        if w.docked:
            w.undock()
        w.flags = w.flags | ui.WINDOW_FLAGS_NO_DOCKING | ui.WINDOW_FLAGS_NO_BACKGROUND
        self._placed_for = None
        if not _stream_show_insights:
            w.visible = False
            return
        w.visible = True
        self._place_stream_window()

    def _place_stream_window(self):
        """Top-right corner of the main window; re-placed only when the stream size changes (so a user
        who drags the window is not fought every second)."""
        w = self._window
        if w is None or not _stream_show_insights:
            return
        size = (int(ui.Workspace.get_main_window_width()), int(ui.Workspace.get_main_window_height()))
        if size == self._placed_for or size[0] <= 0 or size[1] <= 0:
            return
        self._placed_for = size
        w.visible = True
        w.width = STREAM_PANEL_WIDTH
        w.height = max(200, min(760, size[1] - 2 * STREAM_PANEL_MARGIN))
        w.position_x = max(0, size[0] - STREAM_PANEL_WIDTH - STREAM_PANEL_MARGIN)
        w.position_y = STREAM_PANEL_MARGIN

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
        self._apply_overlay_visibility()
        vw.viewport_api.add_scene_view(self._view)
        self._vw = vw
        self._heat_dirty, self._last_labels = True, None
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
        self._heat_image = self._heat_provider = None
        self._markers = []

    def _clear_layers(self):
        for xf in (self._heat_xf, self._aisle_xf, self._cust_xf):
            if xf is not None:
                xf.clear()
        self._markers = []
        self._heat_image = self._heat_provider = None
        self._heat_dirty, self._last_labels = True, None

    def _customer_pos(self, c):
        p = self.sim.draw_pos(c)       # simulated position + collision-avoidance offset
        return self.lay.world(p[0], p[1], DOT_LIFT_M)

    def _rotation(self, heading):
        """Matrix turning the dot's notch (+x) to `heading` around the stage's up axis."""
        a0, a1, up = self.lay.axes
        if up == 2:   # Z-up: heading measured in the XY plane
            return sc.Matrix44.get_rotation_matrix(0, 0, heading)
        return sc.Matrix44.get_rotation_matrix(0, -heading, 0)   # Y-up: floor is XZ, a1 = Z

    def _build_markers(self):
        """One dot per customer slot, created once; afterwards only position, rotation and colour change.
        Flat on the floor in world space (sc.Arc), so it shrinks with distance like a real object and the
        notch shows the walking direction. (sc.Points gave random colours in Isaac Sim 5.0.)"""
        self._cust_xf.clear()
        self._markers = []
        axis = 2 if self.lay.axes[2] == 2 else 1   # circle plane perpendicular to the up axis
        u = self.lay.units_per_m
        with self._cust_xf:
            for c in self.sim.customers:
                r = DOT_RADIUS_M[c.kind] * u
                move = sc.Transform(transform=sc.Matrix44.get_translation_matrix(*self._customer_pos(c)))
                with move:
                    turn = sc.Transform(transform=self._rotation(c.heading))
                    with turn:
                        fill = sc.Arc(r, axis=axis, begin=-math.pi, end=math.pi, color=C_CUSTOMER[c.kind], wireframe=False,
                                      tesselation=24)
                        ring = sc.Arc(r, axis=axis, begin=-math.pi, end=math.pi, color=C_WHITE, wireframe=True,
                                      thickness=1.5, tesselation=24)
                        notch = sc.Line([0.2 * r, 0, 0], [r, 0, 0], color=C_WHITE, thickness=3)
                self._markers.append({"move": move, "turn": turn, "fill": fill, "ring": ring, "notch": notch,
                                      "kind": c.kind})

    def _move_points(self):
        u = self.lay.units_per_m
        for m, c in zip(self._markers, self.sim.customers):
            m["move"].transform = sc.Matrix44.get_translation_matrix(*self._customer_pos(c))
            m["turn"].transform = self._rotation(c.heading)
            if m["kind"] != c.kind:   # this slot got a new customer with the other kind
                r = DOT_RADIUS_M[c.kind] * u
                m["fill"].color = C_CUSTOMER[c.kind]
                m["fill"].radius = m["ring"].radius = r
                m["notch"].start, m["notch"].end = [0.2 * r, 0, 0], [r, 0, 0]
                m["kind"] = c.kind

    def _redraw_heat(self, stage):
        """Recompute the smooth heat image and upload it to the overlay image or the in-scene texture."""
        if not self._show["heat"]:
            return
        with perf_monitor.timed("hm.heat.image"):
            # Short heat memory makes the raw 97th-percentile colour scale jump as shoppers come and go; smoothing it
            # across redraws (EMA inside heat_image) keeps the colours from pumping brighter / darker every 2 s.
            rgba, self._heat_ref = store_sim.heat_image(self.lay.grid, self.sim.heat, prev_ref=self._heat_ref,
                                                        return_ref=True, px_per_cell=HEAT_PX_PER_CELL,
                                                        fixed_ref=store_day.DAY_HEAT_REF if self.day is not None else None,
                                                        gamma=store_day.DAY_HEAT_GAMMA if self.day is not None else 1.0)
        if HEAT_FLIP_V:
            rgba = rgba[::-1]
        rgba = np.ascontiguousarray(rgba)
        size = [rgba.shape[1], rgba.shape[0]]
        last = self._heat_last
        if (not self._heat_dirty and last is not None and last.shape == rgba.shape
                and int(np.abs(rgba.astype(np.int16) - last).max()) <= HEAT_SKIP_DIFF):
            return                                    # nothing visibly changed: no upload, no stall
        self._heat_last = rgba
        if self._mode == "usd":
            self._ensure_usd(stage)
            with perf_monitor.timed("hm.heat.upload"):
                self._upload(self._usd_texture, rgba, size)
        else:
            self._ensure_heat_image(size)
            self._upload(self._heat_provider, rgba, size)
        self._heat_dirty = False

    def _upload(self, provider, rgba, size):
        """Hand the RGBA pixels to the texture. set_raw_bytes_data reads the numpy buffer directly (~1 ms);
        set_data_array converted it element by element (~150 ms for 320x268, a visible freeze every 2 s).
        The array is kept alive until the next upload in case the copy happens later."""
        self._upload_keepalive = rgba
        try:
            capsule = _capsule(rgba)
            with perf_monitor.timed("hm.upload.set"):      # Kit's hand-off alone (vs hm.heat.upload = this whole call)
                provider.set_raw_bytes_data(capsule, size, ui.TextureFormat.RGBA8_UNORM)
        except Exception as exc:
            if not getattr(self, "_raw_upload_warned", False):
                self._raw_upload_warned = True
                _log(f"fast texture upload unavailable ({exc}) - using set_data_array")
            provider.set_data_array(rgba, size)

    def _ensure_heat_image(self, size):
        """One sc.Image lying on the floor, covering the grid, created once. (sc.PolygonMesh crashed
        Isaac Sim 5.0; sc.Widget leaked a GPU texture per re-creation - this is one texture, reused.)"""
        if self._heat_image is not None:
            return
        g = self.lay.grid
        self._heat_provider = ui.ByteImageProvider()
        center = self.lay.world((g.b[0] + g.b[2]) / 2.0, (g.b[1] + g.b[3]) / 2.0, HEAT_LIFT_M)
        kwargs = {} if self.lay.axes[2] == 2 else {"axis": 1}  # Z-up: floor = XY plane (default); Y-up: XZ
        with self._heat_xf:
            with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*center)):
                self._heat_image = sc.Image(
                    self._heat_provider, width=g.b[2] - g.b[0], height=g.b[3] - g.b[1],
                    fill_policy=sc.Image.FillPolicy.STRETCH, image_width=size[0], image_height=size[1], **kwargs
                )

    def _redraw_labels(self):
        """Top aisles: coloured outline on the floor + one small "#N" badge above the aisle. Badges are tiny
        on purpose, so neighbouring aisles never clutter (details are in Store Insights). Redrawn only when
        the ranking changes."""
        if not self._show["aisles"]:
            return
        ranked = [a.dest for a in self.sim.aisle_scores()[:TOP_AISLES_MARKED] if a.score > 0]
        key = [a.name for a in ranked]
        if key == self._last_labels:
            return
        self._last_labels = key
        self._aisle_xf.clear()
        with self._aisle_xf:
            for rank, aisle in enumerate(ranked):
                color = _rgba(RANK_COLORS[min(rank, len(RANK_COLORS) - 1)])
                r0, r1, r2, r3 = aisle.rect
                corners = [(r0, r1), (r2, r1), (r2, r3), (r0, r3)]
                for k in range(4):
                    p, q = corners[k], corners[(k + 1) % 4]
                    sc.Line(self.lay.world(p[0], p[1], 0.05), self.lay.world(q[0], q[1], 0.05), color=color,
                            thickness=4 if rank == 0 else 2.5)
                anchor = self.lay.world(aisle.center[0], aisle.center[1], BADGE_LIFT_M)
                with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*anchor)):
                    with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                        with sc.Transform(scale_to=sc.Space.SCREEN):
                            _rank_badge(f"#{rank + 1}", color)

    # ---------------------------------------------------------------- "usd" mode: heat + customers in the scene
    def _omnipbr(self, stage, path, inputs):
        """OmniPBR material in the session layer (caller sets the session edit target)."""
        mat = UsdShade.Material.Define(stage, path)
        shader = UsdShade.Shader.Define(stage, path + "/Shader")
        shader.SetSourceAsset(Sdf.AssetPath("OmniPBR.mdl"), "mdl")
        shader.SetSourceAssetSubIdentifier("OmniPBR", "mdl")
        for name, vtype, value in inputs:
            shader.CreateInput(name, vtype).Set(value)
        out = shader.CreateOutput("out", Sdf.ValueTypeNames.Token)
        for o in ("surface", "displacement", "volume"):
            mat.CreateOutput(f"mdl:{o}", Sdf.ValueTypeNames.Token).ConnectToSource(out)
        return mat

    def _ensure_usd(self, stage):
        """One textured floor quad + OmniPBR material in the session layer. The texture is an in-memory
        dynamic texture, so updates never touch USD (and nothing is ever written to the user's file)."""
        if self._usd_texture is None:
            self._usd_texture = ui.DynamicTextureProvider(HEAT_TEXTURE)
        if stage.GetPrimAtPath(_SESSION_ROOT + "/HeatMesh"):
            return
        settings = carb.settings.get_settings()
        if self._saved_fractional is None:
            self._saved_fractional = bool(settings.get(_FRACTIONAL_OPACITY))
        settings.set(_FRACTIONAL_OPACITY, True)  # see-through soft edges instead of a hard cut-out

        b0, b1, b2, b3 = self.lay.grid.b
        tex = Sdf.AssetPath(f"dynamic://{HEAT_TEXTURE}")
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            UsdGeom.Xform.Define(stage, _SESSION_ROOT)
            mesh = UsdGeom.Mesh.Define(stage, _SESSION_ROOT + "/HeatMesh")
            prim = mesh.GetPrim()
            prim.CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)
            mesh.CreateDoubleSidedAttr().Set(True)
            corners = [(b0, b1), (b2, b1), (b2, b3), (b0, b3)]
            mesh.CreatePointsAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*self.lay.world(a, b, HEAT_LIFT_M)) for a, b in corners]))
            mesh.CreateFaceVertexCountsAttr().Set(Vt.IntArray([4]))
            mesh.CreateFaceVertexIndicesAttr().Set(Vt.IntArray([0, 1, 2, 3]))
            mesh.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*self.lay.world(b0, b1, HEAT_LIFT_M)),
                                                       Gf.Vec3f(*self.lay.world(b2, b3, HEAT_LIFT_M))]))
            st = UsdGeom.PrimvarsAPI(prim).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                                          UsdGeom.Tokens.vertex)
            st.Set(Vt.Vec2fArray([(0, 0), (1, 0), (1, 1), (0, 1)]))  # image row 0 (north) = v 1
            if not self._show["heat"]:
                mesh.MakeInvisible()
            mat = self._omnipbr(stage, _SESSION_ROOT + "/Looks/Heat", (
                ("diffuse_texture", Sdf.ValueTypeNames.Asset, tex),
                ("enable_opacity", Sdf.ValueTypeNames.Bool, True),
                ("enable_opacity_texture", Sdf.ValueTypeNames.Bool, True),
                ("opacity_texture", Sdf.ValueTypeNames.Asset, tex),
                ("opacity_mode", Sdf.ValueTypeNames.Int, 0),          # mono_alpha: opacity = texture alpha
                ("opacity_threshold", Sdf.ValueTypeNames.Float, 0.0),
                ("enable_emission", Sdf.ValueTypeNames.Bool, True),   # glow: readable in any lighting
                ("emissive_color_texture", Sdf.ValueTypeNames.Asset, tex),
                ("emissive_intensity", Sdf.ValueTypeNames.Float, float(self._glow)),
                ("reflection_roughness_constant", Sdf.ValueTypeNames.Float, 1.0),
                ("specular_level", Sdf.ValueTypeNames.Float, 0.0),
            ))
            UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)

    def _dot_geometry(self, kind):
        """(disc radius, notch translate, notch scale) for a customer kind, in stage units."""
        u = self.lay.units_per_m
        r = DOT_RADIUS_M[kind] * u
        up = self.lay.axes[2]
        top = DOT_HEIGHT_M * u / 2.0                    # disc top, relative to the dot centre
        size = [0.8 * r, 0.05 * u, 0.012 * u]           # notch: along +x, thin, flat on the disc
        pos = [0.6 * r, 0.0, top + 0.006 * u]
        if up != 2:                                      # Y-up: heights go to y
            size = [size[0], size[2], size[1]]
            pos = [pos[0], pos[2], pos[1]]
        return r, Gf.Vec3d(*pos), Gf.Vec3f(*size)

    def _ensure_dots(self, stage):
        """One flat disc + white notch per customer slot in the session layer, created once. Only the slot's
        translate / rotate change every frame (written in one Sdf change block); kind changes swap the
        material and size. Discs are real geometry, so walls and shelves hide them."""
        n = self.sim.max_customers          # one disc per possible shopper; unused ones are parked below the floor
        if len(self._dots) == n and stage.GetPrimAtPath(_SESSION_ROOT + "/Customers"):
            return
        self._ensure_usd(stage)
        layer = stage.GetSessionLayer()
        up = self.lay.axes[2]
        axis = "Z" if up == 2 else "Y"
        u = self.lay.units_per_m
        self._dots = []
        with Usd.EditContext(stage, layer):
            if stage.GetPrimAtPath(_SESSION_ROOT + "/Customers"):
                stage.RemovePrim(_SESSION_ROOT + "/Customers")
            root = UsdGeom.Xform.Define(stage, _SESSION_ROOT + "/Customers")
            if not self._show["customers"]:
                root.MakeInvisible()
            looks = {}
            for key, rgb in list(RGB_CUSTOMER.items()) + [("notch", (1.0, 1.0, 1.0))]:
                looks[key] = self._omnipbr(stage, f"{_SESSION_ROOT}/Looks/Customer_{key}", (
                    ("diffuse_color_constant", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
                    ("reflection_roughness_constant", Sdf.ValueTypeNames.Float, 1.0),   # matte: no shiny
                    ("specular_level", Sdf.ValueTypeNames.Float, 0.0),                  # highlight washing it out
                    ("enable_emission", Sdf.ValueTypeNames.Bool, CUSTOMER_GLOW > 0),
                    ("emissive_color", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
                    ("emissive_intensity", Sdf.ValueTypeNames.Float, float(CUSTOMER_GLOW)),
                ))
            for k in range(n):
                c = self.sim.customers[k] if k < len(self.sim.customers) else None
                kind = c.kind if c is not None else "cart"
                path = f"{_SESSION_ROOT}/Customers/C_{k:02d}"
                xf = UsdGeom.Xform.Define(stage, path)
                xf.AddTranslateOp().Set(Gf.Vec3d(*(self._customer_pos(c) if c is not None else self._parked())))
                rot = xf.AddRotateZOp() if up == 2 else xf.AddRotateYOp()
                rot.Set(self._dot_angle(c.heading if c is not None else 0.0))
                r, npos, nsize = self._dot_geometry(kind)
                disc = UsdGeom.Cylinder.Define(stage, path + "/Disc")
                disc.CreateAxisAttr().Set(axis)
                disc.CreateRadiusAttr().Set(r)
                disc.CreateHeightAttr().Set(DOT_HEIGHT_M * u)
                disc.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(-r, -r, -r), Gf.Vec3f(r, r, r)]))
                notch = UsdGeom.Cube.Define(stage, path + "/Notch")
                notch.CreateSizeAttr().Set(1.0)
                notch.AddTranslateOp().Set(npos)
                notch.AddScaleOp().Set(nsize)
                for g in (disc, notch):
                    g.GetPrim().CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)
                UsdShade.MaterialBindingAPI.Apply(disc.GetPrim()).Bind(looks[kind])
                UsdShade.MaterialBindingAPI.Apply(notch.GetPrim()).Bind(looks["notch"])
                rot_name = "xformOp:rotateZ" if up == 2 else "xformOp:rotateY"
                self._dots.append({
                    "t": layer.GetAttributeAtPath(f"{path}.xformOp:translate"),
                    "r": layer.GetAttributeAtPath(f"{path}.{rot_name}"),
                    "disc": disc, "notch": notch, "kind": kind, "looks": looks, "parked": c is None,
                })

    def _parked(self):
        """Stage position below the floor where unused customer discs / glow quads wait."""
        return tuple(self.lay.world(0.0, 0.0, -1000.0))

    def _make_figures(self):
        figs, k = [], 0
        for char, shirt, count in FIGURE_PLAN:
            for _ in range(count):
                if char == "man":
                    colors = {"Material_004": SHIRT_COLORS[shirt]}
                    if shirt == "blue":
                        colors["Material_006"] = BLUE_SHIRT_TROUSERS
                    man = dt_man.WalkingMan(walking_man_asset(), _SESSION_ROOT + "/Customers", name=f"Fig_{k:02d}_man_{shirt}",
                                            phase0=k * 0.137, colors=colors)
                else:
                    walk, idle = character_asset(char)
                    man = dt_man.WalkingMan(walk, _SESSION_ROOT + "/Customers", height_m=FIGURE_HEIGHT_M, stride_m=2.0,
                                            idle_asset=idle, name=f"Fig_{k:02d}_{char}", phase0=k * 0.137)
                figs.append({"name": char if shirt is None else f"{char} {shirt}", "man": man, "cid": None, "built": False})
                k += 1
        return figs

    def _update_figures(self, stage, custs):
        """EXPERIMENT: animated figures replace the discs of a few shoppers. A figure follows ONE shopper (by id); when that
        shopper leaves the store the figure takes the next shopper that has no figure (it jumps to them). Any exception is
        logged once and switches off only the figures (the discs keep running)."""
        try:
            if self.lay.axes[2] != 2:
                raise RuntimeError("the walking figures need a Z-up stage")
            if not self._figs:
                self._figs = self._make_figures()
            budget = FIGURES_PER_FRAME
            for f in self._figs:
                if not f["built"]:
                    if budget <= 0:
                        continue
                    budget -= 1
                f["built"] = True
                if f["man"].ensure(stage, self.lay.units_per_m):
                    m = f["man"]
                    n_mesh = sum(1 for p in Usd.PrimRange(stage.GetPrimAtPath(m.prim_path), Usd.TraverseInstanceProxies())
                                 if p.IsA(UsdGeom.Mesh))
                    _log(f"walking figure built: {f['name']} ({n_mesh} meshes, {m.rots.shape[1]} joints, idle clip "
                         f"{'yes' if m.idle_clip is not None else 'no'}, scale {m._scale:.3f}) "
                         f"[{sum(1 for g in self._figs if g['built'])}/{len(self._figs)}]")
            now = dt_clock.now()
            dt = 0.0 if self._fig_t is None else min(max(now - self._fig_t, 0.0), 0.25)
            self._fig_t = now
            by_id = {c.id: c for c in custs}
            ready = [f for f in self._figs if f["built"]]
            for f, cid in zip(ready, dt_man.assign_figures([f["cid"] for f in ready], [c.id for c in custs])):
                f["cid"] = cid
            for f in ready:
                c = by_id.get(f["cid"])
                f["man"].update(stage, self._customer_pos(c) if c is not None else None,
                                c.heading if c is not None else 0.0, c.speed if c is not None else 0.0, dt)
            self._fig_ids = frozenset(f["cid"] for f in self._figs if f["cid"] is not None)
        except Exception as exc:
            self._fig_failed = True
            self._fig_ids = frozenset()
            _log(f"ERROR walking figures disabled (the discs keep running): {exc!r}")
            for f in self._figs:
                try:
                    f["man"].remove(stage)
                except Exception:
                    pass

    def figure_counts(self):
        """(shoppers in the store, shoppers drawn as animated figures, shoppers drawn as discs)."""
        n = len(self.sim.customers) if self.sim is not None else 0
        fig = len(self._fig_ids) if WALKING_FIGURES and not self._fig_failed else 0
        return n, fig, (n - fig) if SHOW_DISCS or not (WALKING_FIGURES and not self._fig_failed) else 0

    def _dot_angle(self, heading):
        """Heading (radians, from +a towards +b) -> rotate op angle in degrees."""
        deg = math.degrees(heading)
        return deg if self.lay.axes[2] == 2 else -deg   # Y-up: rotating about +Y turns +x towards -z

    def _move_dots(self, stage):
        self._ensure_dots(stage)
        custs = self.sim.customers
        fig_ids = self._fig_ids if WALKING_FIGURES and not self._fig_failed else frozenset()
        with Sdf.ChangeBlock():  # one notification for all customers
            for k, d in enumerate(self._dots):
                if SHOW_DISCS and k < len(custs) and custs[k].id not in fig_ids:
                    c = custs[k]
                    d["t"].default = Gf.Vec3d(*self._customer_pos(c))
                    d["r"].default = float(self._dot_angle(c.heading))
                    d["parked"] = False
                elif not d["parked"]:       # fewer shoppers than discs (quiet hour): park the extra discs
                    d["t"].default = Gf.Vec3d(*self._parked())
                    d["parked"] = True
        if WALKING_FIGURES and not self._fig_failed:
            with perf_monitor.timed("hm.figures"):
                self._update_figures(stage, custs)
        for d, c in zip(self._dots, self.sim.customers):
            if d["kind"] != c.kind:   # this slot got a new customer with the other kind (rare)
                r, npos, nsize = self._dot_geometry(c.kind)
                with Usd.EditContext(stage, stage.GetSessionLayer()):
                    d["disc"].GetRadiusAttr().Set(r)
                    d["disc"].GetExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(-r, -r, -r), Gf.Vec3f(r, r, r)]))
                    ops = d["notch"].GetOrderedXformOps()
                    ops[0].Set(npos)
                    ops[1].Set(nsize)
                    UsdShade.MaterialBindingAPI(d["disc"].GetPrim()).Bind(d["looks"][c.kind])
                d["kind"] = c.kind

    # ---------------------------------------------------------------- live NOW glow + trail ("usd" mode)
    def _live_wanted(self):
        """Live glow + trail only while the shoppers themselves are shown (dashboard "Shoppers" switch)."""
        return bool(self._show["live"] and self._show["customers"])

    def _tick_live_safe(self, stage, dt, now):
        """Any exception in the live layer is logged ONCE and switches off only that layer (the floor heat, the
        customer discs and everything else keep running)."""
        try:
            with perf_monitor.timed("hm.live"):
                self._tick_live(stage, dt, now)
        except Exception as exc:
            self._live_failed = True
            _log(f"ERROR live NOW glow + trail disabled (floor heat unchanged): {exc!r}")
            try:
                self._set_usd_visible("Live", False)
            except Exception:
                pass

    def _tick_live(self, stage, dt, now):
        if self._live is None:
            t0 = time.perf_counter()
            self._live = live_glow.LiveChain(self.lay.grid, LIVE_NOISE)
            self._live_ready = False
            _log(f"live NOW glow + trail: simulated CCTV chain ({self._live.mode}, {len(self._live.cams)} cameras, "
                 f"{self._live.n_occluders} occluders) built in {time.perf_counter() - t0:.2f}s; "
                 f"trail {live_glow.TRAIL_LENGTH_S:g} s (live_glow.TRAIL_LENGTH_S), {len(live_glow.TRAIL_AGES_S)} ghosts at "
                 f"{', '.join(f'{a:g}' for a in live_glow.TRAIL_AGES_S)} s ago")
            if self._live.n_occluders == 0:
                _log("live: data/cctv_occluders.json missing - cameras see through fixtures (run scripts/preview_cctv_cameras.py)")
        customers = self.sim.customers
        self._live_acc += dt
        if self._live_acc < LIVE_CHAIN_S and self._live_ready:
            return                       # cameras report at 5 fps: nothing new to compute or draw this frame
        step, self._live_acc = self._live_acc, 0.0
        with perf_monitor.timed("hm.live.chain"):
            self._live.update(customers, step)
            states = self._visible_states(customers, self._live.states(customers))
        self._ensure_live(stage, self.sim.max_customers)
        self._live_ready = True
        with perf_monitor.timed("hm.live.draw"):
            self._draw_live(states, now)
        self._draw_live_floor(now)

    def _visible_states(self, customers, states):
        """The live glow + trail only under shoppers that are DRAWN (an animated figure, or a disc when SHOW_DISCS): a shopper
        without a body must not leave a glow / trail behind (heat with nobody there). Their history keeps running, so the trail
        is there as soon as they get a figure."""
        if SHOW_DISCS or not (WALKING_FIGURES and not self._fig_failed):
            return states
        ids = self._fig_ids
        empty = live_glow.SlotState(None, -1, [None] * len(live_glow.TRAIL_AGES_S), 0.0, None)
        return [st if c.id in ids else empty for c, st in zip(customers, states)]

    def _ensure_live(self, stage, n):
        """Soft glow discs per customer slot in the session layer, created ONCE: len(NOW levels) NOW discs + one
        ghost per trail age. Each is a textured quad (shared small dynamic texture per look, same OmniPBR recipe as the
        heat quad). Afterwards only translate / visibility change, in one Sdf change block. No material is re-bound."""
        if len(self._live_slots) == n and stage.GetPrimAtPath(_SESSION_ROOT + "/Live"):
            return
        self._ensure_usd(stage)
        layer = stage.GetSessionLayer()
        u = self.lay.units_per_m
        n_now = len(live_glow.NOW_LEVEL_VALUES)
        # looks: the NOW discs, then one per comet piece (colour + opacity fade along the piece)
        if LIVE_TRAIL_STYLE == "comet":
            textures = ([live_glow.glow_texture(v) for v in live_glow.NOW_LEVEL_VALUES]
                        + [live_glow.comet_texture(v0, v1) for v0, v1 in live_glow.comet_look_values()])
        else:       # NOW levels, then one round ghost per trail age
            textures = [live_glow.glow_texture(v) for v in live_glow.look_values()]
        self._live_looks = []
        for i, tex in enumerate(textures):
            tex = np.ascontiguousarray(tex)
            if i not in self._live_tex:
                self._live_tex[i] = ui.DynamicTextureProvider(f"{_GLOW_TEXTURE}{i}")
            self._live_tex_data[i] = tex
            self._upload(self._live_tex[i], tex, [tex.shape[1], tex.shape[0]])
        off = self.lay.world(0.0, 0.0, 0.0)

        def quad_points(radius_m):
            r = radius_m * u
            pts = []
            for da, db in ((-r, -r), (r, -r), (r, r), (-r, r)):
                w = self.lay.world(da, db, 0.0)
                pts.append(Gf.Vec3f(*[w[k] - off[k] for k in range(3)]))
            return pts

        self._live_slots = []
        with Usd.EditContext(stage, layer):
            if stage.GetPrimAtPath(_SESSION_ROOT + "/Live"):
                stage.RemovePrim(_SESSION_ROOT + "/Live")
            root = UsdGeom.Xform.Define(stage, _SESSION_ROOT + "/Live")
            if not self._live_wanted():
                root.MakeInvisible()
            mats = []
            for i, _ in enumerate(textures):
                tex = Sdf.AssetPath(f"dynamic://{_GLOW_TEXTURE}{i}")
                path = f"{_SESSION_ROOT}/Looks/Glow_{i}"
                mats.append(self._omnipbr(stage, path, (
                    ("diffuse_texture", Sdf.ValueTypeNames.Asset, tex),
                    ("enable_opacity", Sdf.ValueTypeNames.Bool, True),
                    ("enable_opacity_texture", Sdf.ValueTypeNames.Bool, True),
                    ("opacity_texture", Sdf.ValueTypeNames.Asset, tex),
                    ("opacity_mode", Sdf.ValueTypeNames.Int, 0),
                    ("opacity_threshold", Sdf.ValueTypeNames.Float, 0.0),
                    ("enable_emission", Sdf.ValueTypeNames.Bool, True),
                    ("emissive_color_texture", Sdf.ValueTypeNames.Asset, tex),
                    ("emissive_intensity", Sdf.ValueTypeNames.Float, float(self._glow)),
                    ("reflection_roughness_constant", Sdf.ValueTypeNames.Float, 1.0),
                    ("specular_level", Sdf.ValueTypeNames.Float, 0.0),
                )))
                self._live_looks.append(path)
            now_pts, ghost_pts = quad_points(live_glow.NOW_RADIUS_M), quad_points(live_glow.GHOST_RADIUS_M)
            uv = Vt.Vec2fArray([(0, 0), (1, 0), (1, 1), (0, 1)])

            def disc(path, pts, mat):
                mesh = UsdGeom.Mesh.Define(stage, path)
                prim = mesh.GetPrim()
                prim.CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)
                mesh.CreateDoubleSidedAttr().Set(True)
                mesh.CreatePointsAttr().Set(Vt.Vec3fArray(pts))
                mesh.CreateFaceVertexCountsAttr().Set(Vt.IntArray([4]))
                mesh.CreateFaceVertexIndicesAttr().Set(Vt.IntArray([0, 1, 2, 3]))
                mesh.CreateExtentAttr().Set(Vt.Vec3fArray([pts[0], pts[2]]))
                UsdGeom.PrimvarsAPI(prim).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                                         UsdGeom.Tokens.vertex).Set(uv)
                mesh.AddTranslateOp().Set(Gf.Vec3d(*self.lay.world(0.0, 0.0, -1000.0)))
                mesh.CreateVisibilityAttr().Set(UsdGeom.Tokens.invisible)
                UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)
                return {"t": layer.GetAttributeAtPath(f"{path}.xformOp:translate"),
                        "vis": layer.GetAttributeAtPath(f"{path}.visibility"), "on": False, "pos": None}

            if LIVE_FLOOR:
                self._build_floor_quad(stage)
            sub = live_glow.COMET_SUBDIV

            def ribbon(path, mat):
                """One comet piece: a strip of `sub` quads along the path. Its points are WORLD positions (no transform),
                rewritten while the shopper walks; u runs along the path (head -> tail), v across."""
                mesh = UsdGeom.Mesh.Define(stage, path)
                prim = mesh.GetPrim()
                prim.CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)
                mesh.CreateDoubleSidedAttr().Set(True)
                hidden = Gf.Vec3f(*self.lay.world(0.0, 0.0, -1000.0))
                mesh.CreatePointsAttr().Set(Vt.Vec3fArray([hidden] * (2 * (sub + 1))))
                mesh.CreateFaceVertexCountsAttr().Set(Vt.IntArray([4] * sub))
                mesh.CreateFaceVertexIndicesAttr().Set(Vt.IntArray(
                    [v for i in range(sub) for v in (2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2)]))
                UsdGeom.PrimvarsAPI(prim).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                                         UsdGeom.Tokens.vertex).Set(Vt.Vec2fArray(
                    [(i / sub, v) for i in range(sub + 1) for v in (0.0, 1.0)]))
                mesh.CreateVisibilityAttr().Set(UsdGeom.Tokens.invisible)
                UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)
                return {"p": layer.GetAttributeAtPath(f"{path}.points"),
                        "vis": layer.GetAttributeAtPath(f"{path}.visibility"), "on": False, "pos": None}

            for k in range(n):
                slot = {"now": [disc(f"{_SESSION_ROOT}/Live/N_{k:02d}_{l}", now_pts, mats[l]) for l in range(n_now)],
                        "ghost": [], "comet": []}
                if LIVE_TRAIL_STYLE == "comet":
                    slot["comet"] = [ribbon(f"{_SESSION_ROOT}/Live/T_{k:02d}_{j}", mats[n_now + j])
                                     for j in range(len(live_glow.COMET_AGES_S) - 1)]
                else:
                    slot["ghost"] = [disc(f"{_SESSION_ROOT}/Live/G_{k:02d}_{j}", ghost_pts, mats[n_now + j])
                                     for j in range(len(live_glow.TRAIL_AGES_S))]
                self._live_slots.append(slot)

    def _build_floor_quad(self, stage):
        """One floor quad under /Live with its own dynamic texture (created once, only re-uploaded)."""
        if self._floor_tex is None:
            self._floor_tex = ui.DynamicTextureProvider(LIVE_FLOOR_TEXTURE)
        b0, b1, b2, b3 = self.lay.grid.b
        tex = Sdf.AssetPath(f"dynamic://{LIVE_FLOOR_TEXTURE}")
        mesh = UsdGeom.Mesh.Define(stage, _SESSION_ROOT + "/Live/Floor")
        prim = mesh.GetPrim()
        prim.CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)
        mesh.CreateDoubleSidedAttr().Set(True)
        corners = [(b0, b1), (b2, b1), (b2, b3), (b0, b3)]
        pts = [Gf.Vec3f(*self.lay.world(a, b, LIVE_FLOOR_LIFT_M)) for a, b in corners]
        mesh.CreatePointsAttr().Set(Vt.Vec3fArray(pts))
        mesh.CreateFaceVertexCountsAttr().Set(Vt.IntArray([4]))
        mesh.CreateFaceVertexIndicesAttr().Set(Vt.IntArray([0, 1, 2, 3]))
        mesh.CreateExtentAttr().Set(Vt.Vec3fArray([pts[0], pts[2]]))
        UsdGeom.PrimvarsAPI(prim).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                                UsdGeom.Tokens.vertex).Set(Vt.Vec2fArray([(0, 0), (1, 0), (1, 1), (0, 1)]))
        mat = self._omnipbr(stage, _SESSION_ROOT + "/Looks/LiveFloor", (
            ("diffuse_texture", Sdf.ValueTypeNames.Asset, tex),
            ("enable_opacity", Sdf.ValueTypeNames.Bool, True),
            ("enable_opacity_texture", Sdf.ValueTypeNames.Bool, True),
            ("opacity_texture", Sdf.ValueTypeNames.Asset, tex),
            ("opacity_mode", Sdf.ValueTypeNames.Int, 0),
            ("opacity_threshold", Sdf.ValueTypeNames.Float, 0.0),
            ("enable_emission", Sdf.ValueTypeNames.Bool, True),
            ("emissive_color_texture", Sdf.ValueTypeNames.Asset, tex),
            ("emissive_intensity", Sdf.ValueTypeNames.Float, float(self._glow)),
            ("reflection_roughness_constant", Sdf.ValueTypeNames.Float, 1.0),
            ("specular_level", Sdf.ValueTypeNames.Float, 0.0),
        ))
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)
        self._last_floor = float("-inf")          # upload a first image right away

    def _draw_live_floor(self, now):
        """Organic live heat under the shoppers: LiveHeat.trail (NOW + the decaying recent path) on the fixed scale."""
        if not LIVE_FLOOR or self._floor_tex is None or now - self._last_floor < LIVE_FLOOR_S:
            return
        self._last_floor = now
        with perf_monitor.timed("hm.live.floor"):
            rgba = live_glow.live_floor_image(self.lay.grid, self._live.heat.trail)
            if HEAT_FLIP_V:
                rgba = rgba[::-1]
            rgba = np.ascontiguousarray(rgba)
            self._floor_rgba = rgba                       # own buffer, alive until the next upload
            self._upload(self._floor_tex, rgba, [rgba.shape[1], rgba.shape[0]])

    @staticmethod
    def _live_set(d, p, lift_pos):
        """Show disc d at lift_pos (a stage position) or hide it (p None). Writes only on change."""
        if p is None:
            if d["on"]:
                d["vis"].default = UsdGeom.Tokens.invisible
                d["on"] = False
            return
        if d["pos"] != lift_pos:
            d["t"].default = Gf.Vec3d(*lift_pos)
            d["pos"] = lift_pos
        if not d["on"]:
            d["vis"].default = UsdGeom.Tokens.inherited
            d["on"] = True

    @staticmethod
    def _ribbon_set(d, pts):
        """Show comet piece d with these world points (flat [left, right, left, right, ...]) or hide it (None)."""
        if pts is None:
            if d["on"]:
                d["vis"].default = UsdGeom.Tokens.invisible
                d["on"] = False
            return
        if d["pos"] != pts:
            d["p"].default = Vt.Vec3fArray([Gf.Vec3f(*q) for q in pts])
            d["pos"] = pts
        if not d["on"]:
            d["vis"].default = UsdGeom.Tokens.inherited
            d["on"] = True

    def _draw_live(self, states, now):
        u = self.lay.units_per_m
        ghosts_due = now - self._last_ghost >= LIVE_DRAW_S
        if ghosts_due:
            self._last_ghost = now
        world = self.lay.world
        with Sdf.ChangeBlock():  # one notification for every disc
            for slot in self._live_slots[len(states):]:        # fewer shoppers than slots: hide the unused ones
                for d in slot["now"] + slot["ghost"]:
                    self._live_set(d, None, None)
                for d in slot["comet"]:
                    self._ribbon_set(d, None)
            for slot, st in zip(self._live_slots, states):
                pos = None
                if st.xy is not None and st.level >= 0:
                    pos = tuple(world(st.xy[0] * u, st.xy[1] * u, LIVE_NOW_LIFT_M))
                for l, d in enumerate(slot["now"]):
                    self._live_set(d, pos if (l == st.level and not LIVE_FLOOR) else None, pos)
                if ghosts_due and slot["ghost"]:        # round trail discs at the positions of TRAIL_AGES_S ago
                    for d, g in zip(slot["ghost"], st.ghosts):
                        self._live_set(d, g, None if g is None else tuple(world(g[0] * u, g[1] * u, LIVE_GHOST_LIFT_M)))
                if ghosts_due:        # comet trail: ribbon pieces follow the recent path
                    for d, piece in zip(slot["comet"], st.comet or ()):
                        if piece is None:
                            self._ribbon_set(d, None)
                            continue
                        self._ribbon_set(d, tuple(tuple(world(e[0] * u, e[1] * u, LIVE_GHOST_LIFT_M))
                                                  for pair in piece for e in pair))

    def _set_glow(self, value):
        """Glow slider: emissive intensity of the in-scene heatmap (customers keep CUSTOMER_GLOW)."""
        self._glow = float(value)
        stage = omni.usd.get_context().get_stage()
        looks = stage.GetPrimAtPath(_SESSION_ROOT + "/Looks") if stage else None
        if not looks:
            return
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            attr = stage.GetPrimAtPath(f"{_SESSION_ROOT}/Looks/Heat/Shader").GetAttribute("inputs:emissive_intensity")
            if attr:
                attr.Set(self._glow)
            for path in self._live_looks:
                a = stage.GetPrimAtPath(path + "/Shader").GetAttribute("inputs:emissive_intensity")
                if a:
                    a.Set(self._glow)

    def _set_usd_visible(self, child, visible):
        stage = omni.usd.get_context().get_stage()
        prim = stage.GetPrimAtPath(f"{_SESSION_ROOT}/{child}") if stage else None
        if not prim:
            return
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            img = UsdGeom.Imageable(prim)
            img.MakeVisible() if visible else img.MakeInvisible()

    def _remove_usd(self):
        self._dots = []
        self._live_slots = []   # the prims go with /DT_Heatmap; the chain and the textures are kept
        stage = omni.usd.get_context().get_stage()
        if stage is not None:
            try:
                with Usd.EditContext(stage, stage.GetSessionLayer()):
                    if stage.GetPrimAtPath(_SESSION_ROOT):
                        stage.RemovePrim(_SESSION_ROOT)
            except Exception:
                pass
        if self._saved_fractional is not None:  # put the render setting back as the user had it
            try:
                carb.settings.get_settings().set(_FRACTIONAL_OPACITY, self._saved_fractional)
            except Exception:
                pass
            self._saved_fractional = None

    # ---------------------------------------------------------------- cameras (Store Insights buttons)
    def _viewport_api(self):
        vw = get_active_viewport_window()
        return vw.viewport_api if vw is not None else None

    @staticmethod
    def _read_pose(stage, path):
        """Pose of any camera prim: world matrix, lens and orbit point (omni:kit:centerOfInterest)."""
        prim = stage.GetPrimAtPath(path)
        if not prim or not prim.IsA(UsdGeom.Camera):
            return None
        cam = UsdGeom.Camera(prim)
        world = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        coi_attr = prim.GetAttribute("omni:kit:centerOfInterest")
        coi = world.Transform(Gf.Vec3d(*coi_attr.Get())) if coi_attr and coi_attr.Get() is not None else None
        return camera_rig.Pose(world, cam.GetFocalLengthAttr().Get() or camera_rig.DEFAULT_FOCAL,
                               cam.GetHorizontalApertureAttr().Get() or camera_rig.DEFAULT_H_APERTURE, coi)

    def _camera_defaults(self, stage, vp):
        """Camera 1 = /Root/Camera as it is now; Camera 2 = the agreed top-down matrix, lens fitted so the
        building fills the current viewport; Camera 3 = high view from the front right over the parking lot and
        the building (camera_rig.overview_pose from both bounding boxes, lens fitted to the viewport)."""
        cam1 = self._read_pose(stage, CAMERA1_PRIM)
        if cam1 is None:
            _log(f"{CAMERA1_PRIM} not found - Camera 1 uses the current view")
            cam1 = self._read_pose(stage, vp.camera_path)
        try:
            w, h = vp.resolution
            aspect = w / h if w and h else 16.0 / 9.0
        except Exception:
            aspect = 16.0 / 9.0
        building = stage.GetPrimAtPath(BUILDING_PRIM)
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        rng = cache.ComputeWorldBound(building).ComputeAlignedRange() if building else None
        m2 = camera_rig.CAMERA2_MATRIX
        if rng is not None and not rng.IsEmpty():
            lo, hi = rng.GetMin(), rng.GetMax()
            corners = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
            focal = camera_rig.fit_focal(m2, camera_rig.DEFAULT_H_APERTURE, aspect, corners)
            floor = lo[2]
        else:
            focal, floor = 22.0, 0.0
        pos = m2.ExtractTranslation()
        cam2 = camera_rig.Pose(m2, focal, camera_rig.DEFAULT_H_APERTURE, (pos[0], pos[1], floor))
        boxes = []
        for path, fallback in ((SITE_PRIM, camera_rig.SITE_BOX_FALLBACK), (BUILDING_PRIM, camera_rig.BUILDING_BOX_FALLBACK)):
            prim = stage.GetPrimAtPath(path)
            r = cache.ComputeWorldBound(prim).ComputeAlignedRange() if prim else None
            if r is not None and not r.IsEmpty():
                boxes.append((tuple(r.GetMin()), tuple(r.GetMax())))
            else:
                _log(f"{path} not found - Camera 3 uses its size in the store stage")
                boxes.append(fallback)
        cam3 = camera_rig.overview_pose(boxes, aspect)
        self._rig.set_defaults(cam1, cam2, cam3)
        eye3 = cam3.position
        _log(f"cameras: Camera 2 lens {focal:.1f} mm (building fills the {aspect:.2f}:1 viewport); Camera 3 at "
             f"({eye3[0] / 100:.0f}, {eye3[1] / 100:.0f}, {eye3[2] / 100:.0f}) m, lens {cam3.focal_length:.1f} mm")

    def _on_camera(self, name):
        """Camera button: glide Kit's perspective camera to the saved view (ignored while gliding)."""
        try:
            stage = omni.usd.get_context().get_stage()
            vp = self._viewport_api()
            if stage is None or vp is None or self._rig.busy:
                return
            if not self._rig.defaults:
                self._camera_defaults(stage, vp)
            view = self._read_pose(stage, vp.camera_path)
            if self._rig.request(name, view, dt_clock.now()):
                if str(vp.camera_path) != _PERSP:   # e.g. looking through /Root/Camera: never move that prim
                    vp.camera_path = _PERSP
                self._tick_cameras(stage)           # first frame of the glide right away
            self._update_camera_ui()
        except Exception as exc:
            carb.log_error(f"[dt_heatmap] camera switch failed: {exc}")

    def save_camera(self, name):
        """Dashboard "Save current view as <name>": the view on screen becomes that camera (data/cameras.json).
        Ignored while a glide runs. Returns True if saved."""
        try:
            stage = omni.usd.get_context().get_stage()
            vp = self._viewport_api()
            if stage is None or vp is None:
                return False
            if not self._rig.defaults:
                self._camera_defaults(stage, vp)
            view = self._read_pose(stage, vp.camera_path)
            ok = self._rig.save_view(name, view)
            _log(f"current view saved as {name}" if ok else f"save {name} ignored (camera moving or no view)")
            self._update_camera_ui()
            return ok
        except Exception as exc:
            carb.log_error(f"[dt_heatmap] save camera failed: {exc}")
            return False

    def glide_to_pose(self, pose):
        """Glide Kit's perspective camera to any camera_rig.Pose (twin_bridge "focus"). Returns True if started."""
        stage = omni.usd.get_context().get_stage()
        vp = self._viewport_api()
        if stage is None or vp is None:
            return False
        if not self._rig.defaults:
            self._camera_defaults(stage, vp)     # so the camera buttons work afterwards
        view = self._read_pose(stage, vp.camera_path)
        ok = self._rig.glide_to(pose, view, dt_clock.now())
        if ok:
            if str(vp.camera_path) != _PERSP:
                vp.camera_path = _PERSP
            self._tick_cameras(stage)
        self._update_camera_ui()
        return ok

    def set_layer(self, key, on):
        """Switch "heat" / "customers" / "aisles" like the Store Insights check box (and keep the box in sync)."""
        model = self._models.get(key)
        if model is not None and model.get_value_as_bool() != bool(on):
            model.set_value(bool(on))            # its callback calls _toggle
        elif self._show.get(key) != bool(on):
            self._toggle(key, bool(on))

    def set_glow(self, value):
        """Glow slider value (clamped to its range), Store Insights slider kept in sync."""
        value = max(0.0, min(GLOW_MAX, float(value)))
        model = self._models.get("glow")
        if model is not None:
            model.set_value(value)               # its callback calls _set_glow
        if self._glow != value:
            self._set_glow(value)

    def _reset_cameras(self):
        self._rig.reset()
        self._update_camera_ui()
        _log("cameras reset to their default views")

    def _tick_cameras(self, stage):
        pose, done = self._rig.update(dt_clock.now())
        if pose is None:
            return
        try:
            self._apply_pose(stage, pose, set_coi=done)
        except Exception as exc:
            self._rig.cancel()
            carb.log_error(f"[dt_heatmap] camera glide stopped: {exc}")
        if done:
            self._update_camera_ui()

    def _apply_pose(self, stage, pose, set_coi):
        """Move Kit's perspective camera. All writes go to the session layer (never the user's file), like
        Kit's own camera navigation, without undo entries."""
        import omni.kit.commands

        prim = stage.GetPrimAtPath(_PERSP)
        if not prim:
            raise RuntimeError(f"{_PERSP} not found")
        xf = UsdGeom.Xformable(prim)
        parent = xf.ComputeParentToWorldTransform(Usd.TimeCode.Default())
        old_world = xf.ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        inv_parent = parent.GetInverse()
        new_local = pose.matrix * inv_parent
        vp = self._viewport_api()
        ctx_name = vp.usd_context_name if vp is not None else ""
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            omni.kit.commands.create(
                "TransformPrimCommand", path=_PERSP, new_transform_matrix=new_local,
                old_transform_matrix=old_world * inv_parent, time_code=Usd.TimeCode.Default(),
                usd_context_name=ctx_name,
            ).do()
            cam = UsdGeom.Camera(prim)
            cam.GetFocalLengthAttr().Set(pose.focal_length)
            cam.GetHorizontalApertureAttr().Set(pose.h_aperture)
            if set_coi:   # orbiting afterwards turns around the saved point (e.g. the store floor)
                local_coi = pose.matrix.GetInverse().Transform(pose.coi)
                attr = prim.GetAttribute("omni:kit:centerOfInterest")
                if not attr:
                    attr = prim.CreateAttribute("omni:kit:centerOfInterest", Sdf.ValueTypeNames.Vector3d)
                attr.Set(Gf.Vec3d(*local_coi))

    def _update_camera_ui(self):
        if not self._cam_buttons:
            return
        busy = self._rig.busy
        for name, btn in self._cam_buttons.items():
            btn.enabled = not busy
            btn.checked = name == self._rig.current
        label = self._labels.get("camera_status")
        if label is not None:
            target = (self._rig._glide[3] or "the selected object") if busy else None
            label.text = (f"Moving to {target} ..." if busy else
                          f"Showing {self._rig.current} (moves are remembered)" if self._rig.current else
                          "Free view - pick a camera")

    # ---------------------------------------------------------------- insights window
    def _build_window(self):
        self._window = ui.Window(_WINDOW_TITLE, width=400, height=760)
        L = self._labels
        with self._window.frame:
            with ui.ZStack():
                ui.Rectangle(style={"background_color": STREAM_PANEL_BG})
                with ui.ScrollingFrame():
                    with ui.VStack(spacing=6, height=0):
                        ui.Label("All numbers are PLACEHOLDER (simulated customers)",
                                 style={"color": 0xFF8AA0B0, "font_size": 12})
                        L["status"] = ui.Label("", style={"color": 0xFF20B0FF, "font_size": 12})
                        L["perf"] = ui.Label("Render: measuring ...", style={"color": 0xFF8AA0B0, "font_size": 12})
                        ui.Label("Cameras", style={"font_size": 15})
                        with ui.HStack(height=26, spacing=6):
                            for name in camera_rig.CAMERA_NAMES:
                                self._cam_buttons[name] = ui.Button(name, clicked_fn=lambda n=name: self._on_camera(n))
                            ui.Button("Reset cameras", clicked_fn=self._reset_cameras)
                        L["camera_status"] = ui.Label("", style={"color": 0xFF8AA0B0, "font_size": 12})
                        for key, text in (("heat", "Heatmap"), ("customers", "Customers"), ("aisles", "Top aisles"),
                                          ("live", "Live: shoppers now + trail (simulated CCTV)")):
                            with ui.HStack(height=22):
                                cb = ui.CheckBox(width=22)
                                cb.model.set_value(self._show[key])
                                cb.model.add_value_changed_fn(lambda m, k=key: self._toggle(k, m.get_value_as_bool()))
                                self._models[key] = cb.model
                                ui.Label(text)
                        with ui.HStack(height=22):
                            cb = ui.CheckBox(width=22)
                            cb.model.set_value(self._mode == "usd")
                            cb.model.add_value_changed_fn(lambda m: self._set_mode("usd" if m.get_value_as_bool() else "overlay"))
                            ui.Label("Heatmap + customers inside the scene (hidden behind walls)")
                        with ui.HStack(height=22, spacing=6):
                            ui.Label("Glow", width=40)
                            glow = ui.FloatSlider(min=0.0, max=GLOW_MAX, step=10.0)
                            glow.model.set_value(self._glow)
                            glow.model.add_value_changed_fn(lambda m: self._set_glow(m.get_value_as_float()))
                            self._models["glow"] = glow.model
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
                        ui.Label("Top aisles (footfall + sales: visits / h, units sold)", style={"font_size": 15})
                        L["aisles"] = [self._bar_row(value_width=110, name_width=200) for _ in range(6)]
                        ui.Spacer(height=6)
                        ui.Label("Best-selling products (units)", style={"font_size": 15})
                        L["products"] = [self._bar_row() for _ in range(8)]
                        ui.Spacer(height=6)
                        with ui.HStack(height=16):
                            ui.Label("Customers:", width=72, style={"font_size": 12})
                            for kind, text in (("cart", " cart   "), ("basket", " basket")):
                                ui.Circle(width=12, height=12, style={"background_color": C_CUSTOMER[kind]})
                                ui.Label(text, width=0, style={"font_size": 12})
                        # derived from the constants: the floor heat is an average over about two half-lives
                        L["legend"] = ui.Label("", style={"color": 0xFF8AA0B0, "font_size": 12}, word_wrap=True)
                        with ui.HStack(height=16):
                            ui.Label("Heat:", width=40, style={"font_size": 12})
                            ui.Label("low ", width=0, style={"font_size": 12})
                            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                                r, g, b = heat_color(t)
                                ui.Rectangle(width=22, style={"background_color": _rgba(
                                    "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255)))})
                            ui.Label(" high", width=0, style={"font_size": 12})

    def _bar_row(self, value_width=50, name_width=150):
        with ui.HStack(height=20, spacing=6):
            name = ui.Label("", width=name_width, elided_text=True)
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

    def _apply_overlay_visibility(self):
        """Overlay layers: labels always; heat + customers only in overlay mode."""
        for key, xf in (("heat", self._heat_xf), ("aisles", self._aisle_xf), ("customers", self._cust_xf)):
            if xf is not None:
                xf.visible = self._show[key] and (key == "aisles" or self._mode == "overlay")

    def _set_mode(self, mode):
        self._mode = mode
        if mode != "usd":
            self._remove_usd()          # heat quad + customer discs leave the scene
        elif self._cust_xf is not None:
            self._cust_xf.clear()       # overlay dots are rebuilt if the overlay comes back
            self._markers = []
        self._apply_overlay_visibility()
        self._heat_dirty = True
        self._last_heat = 0.0

    def _toggle(self, key, value):
        self._show[key] = value
        self._apply_overlay_visibility()
        if key == "heat":
            self._set_usd_visible("HeatMesh", value)
            self._heat_dirty = True
            self._last_heat = 0.0
        elif key == "customers":
            self._set_usd_visible("Customers", value)
            self._set_usd_visible("Live", self._live_wanted() and not self._live_failed)   # glow + trail follow the shoppers
        elif key == "live":
            self._set_usd_visible("Live", self._live_wanted() and not self._live_failed)
        elif key == "aisles":
            self._last_labels = None
            self._last_label_check = 0.0

    def _reset(self):
        self._stage_key = None  # re-read the data file, rebuild the grid + a new placeholder simulation

    def _update_window(self):
        if self._window is None or self.sim is None or not self._window.visible:
            return      # hidden (stream without Store Insights): nothing to draw, refreshed when shown again
        s, L = self.sim, self._labels
        if self._prewarm_left > 0:
            L["status"].text = f"Preparing placeholder data ... {100.0 * (1 - self._prewarm_left / PREWARM_S):.0f}%"
        else:
            L["status"].text = ""
        L["perf"].text = perf_monitor.summary()
        heat_min = round(2 * (self.sim.heat_half_life_s if self.sim is not None else store_sim.HEAT_HALF_LIFE_S) / 60)
        if self._live_failed:
            L["legend"].text = f"Live glow off (error, see log). Floor heat: last ~{heat_min} min (simulated)"
        elif self._live_wanted() and self._mode == "usd":
            L["legend"].text = (f"Live: shoppers now + trail ~{live_glow.TRAIL_LENGTH_S:g} s (simulated); "
                                f"floor heat: last ~{heat_min} min")
        else:
            L["legend"].text = f"Live heat - last ~{heat_min} min, simulated data"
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
        def top_item(a):
            return max(a.items, key=lambda i: s.sales.get(i, 0)) if a.items else "-"

        # bar = score (footfall + sales), value = both components
        self._fill_bars(L["aisles"], [(f"#{k + 1} {r.dest.name} - top: {top_item(r.dest)}", r.score,
                                       f"{s.visits_per_hour(r.dest):.0f}/h  {r.sales_units} u")
                                      for k, r in enumerate(s.aisle_scores())],
                        colors=[_rgba(c) for c in RANK_COLORS])
        best = s.sales.most_common(len(L["products"]))
        self._fill_bars(L["products"], [(f"{k + 1}. {n}", v, str(v)) for k, (n, v) in enumerate(best)])


# ------------------------------------------------------------------ omni.ui.scene drawing helpers
def _capsule(arr):
    """PyCapsule around a contiguous numpy buffer (what ImageProvider.set_raw_bytes_data expects)."""
    new = ctypes.pythonapi.PyCapsule_New
    new.restype = ctypes.py_object
    new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    return new(arr.ctypes.data, None, None)


def _abgr(c):
    r, g, b, a = [int(max(0.0, min(1.0, v)) * 255) for v in c]
    return (a << 24) | (b << 16) | (g << 8) | r


def _rank_badge(text, color):
    """Small screen-space badge, e.g. "#1": coloured pill, white outline, white text (~40 x 24 px)."""
    S = LAYOUT_SCALE
    w, h = 18 + len(text) * 9, 24
    sc.Rectangle(width=w * S, height=h * S, color=color)
    sc.Rectangle(width=w * S, height=h * S, color=C_WHITE, wireframe=True, thickness=1.5)
    sc.Label(text, color=C_WHITE, size=15, alignment=ui.Alignment.CENTER)


# ------------------------------------------------------------------ single global instance
def start(data_file=None):
    stop()
    inst = DTHeatmap(data_file)
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


def set_stream_layout(on=True, show_window=None):
    """Stream layout on/off for the running instance and for instances started later. show_window: show the
    Store Insights window in the stream (None = keep the current choice)."""
    global _stream_layout, _stream_show_insights
    _stream_layout = bool(on)
    if show_window is not None:
        _stream_show_insights = bool(show_window)
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    if inst is not None and on:
        inst.apply_stream_layout()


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
