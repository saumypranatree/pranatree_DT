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

from . import camera_rig, perf_monitor, store_layout, store_sim
from .paths import cameras_file, default_data_file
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
HEAT_REDRAW_S = 10.0          # heat texture refresh. Each upload blocks Kit ~150 ms (waits for the renderer,
                              # independent of texture size), so keep it rare; heat changes slowly anyway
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
DEBUG = False

_GLOBAL_HANDLE = "_dt_heatmap_instance"
_FRAME_ID = "dt_heatmap_frame"
_SESSION_ROOT = "/DT_Heatmap"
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
        self._heat_provider = None   # overlay: ui.ByteImageProvider behind one sc.Image
        self._heat_image = None
        self._usd_texture = None     # in-scene: ui.DynamicTextureProvider(HEAT_TEXTURE)
        self._saved_fractional = None
        self._dots = []              # in-scene mode: per customer slot, Sdf specs updated every frame
        self._glow = GLOW
        self._rig = camera_rig.CameraRig(cameras_file())
        self._cam_buttons = {}
        self._models = {}            # Store Insights switch / slider models (twin_bridge commands keep them in sync)
        self._placed_for = None      # main-window size the Store Insights window was placed for
        self._last_labels = None
        self._mode = HEATMAP_MODE
        self.info = {}
        self._window = None
        self._labels = {}
        self._show = {"heat": True, "customers": True, "aisles": True}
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
        self._prewarm_t0 = time.monotonic()
        self._heat_dirty, self._last_labels = True, None
        self._markers = []

    # ---------------------------------------------------------------- per frame
    def _on_update(self, *_):
        if not self._running:
            return
        t0 = time.perf_counter()
        try:
            self._tick()
        except Exception as exc:
            now = time.monotonic()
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
                with perf_monitor.timed("hm.window"):
                    self._update_window()
            return

        if self._last_real is None:
            self._last_real = now
        dt = min(now - self._last_real, 0.25) * SIM_SPEED
        self._last_real = now
        with perf_monitor.timed("hm.step"):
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
        return self.lay.world(c.pos[0], c.pos[1], DOT_LIFT_M)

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
            rgba = store_sim.heat_image(self.lay.grid, self.sim.heat)
        if HEAT_FLIP_V:
            rgba = rgba[::-1]
        rgba = np.ascontiguousarray(rgba)
        size = [rgba.shape[1], rgba.shape[0]]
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
        n = len(self.sim.customers)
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
            for k, c in enumerate(self.sim.customers):
                path = f"{_SESSION_ROOT}/Customers/C_{k:02d}"
                xf = UsdGeom.Xform.Define(stage, path)
                xf.AddTranslateOp().Set(Gf.Vec3d(*self._customer_pos(c)))
                rot = xf.AddRotateZOp() if up == 2 else xf.AddRotateYOp()
                rot.Set(self._dot_angle(c.heading))
                r, npos, nsize = self._dot_geometry(c.kind)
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
                UsdShade.MaterialBindingAPI.Apply(disc.GetPrim()).Bind(looks[c.kind])
                UsdShade.MaterialBindingAPI.Apply(notch.GetPrim()).Bind(looks["notch"])
                rot_name = "xformOp:rotateZ" if up == 2 else "xformOp:rotateY"
                self._dots.append({
                    "t": layer.GetAttributeAtPath(f"{path}.xformOp:translate"),
                    "r": layer.GetAttributeAtPath(f"{path}.{rot_name}"),
                    "disc": disc, "notch": notch, "kind": c.kind, "looks": looks,
                })

    def _dot_angle(self, heading):
        """Heading (radians, from +a towards +b) -> rotate op angle in degrees."""
        deg = math.degrees(heading)
        return deg if self.lay.axes[2] == 2 else -deg   # Y-up: rotating about +Y turns +x towards -z

    def _move_dots(self, stage):
        self._ensure_dots(stage)
        with Sdf.ChangeBlock():  # one notification for all customers
            for d, c in zip(self._dots, self.sim.customers):
                d["t"].default = Gf.Vec3d(*self._customer_pos(c))
                d["r"].default = float(self._dot_angle(c.heading))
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
            if self._rig.request(name, view, time.monotonic()):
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
        ok = self._rig.glide_to(pose, view, time.monotonic())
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
        pose, done = self._rig.update(time.monotonic())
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
                        for key, text in (("heat", "Heatmap"), ("customers", "Customers"), ("aisles", "Top aisles")):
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
