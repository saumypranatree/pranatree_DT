"""
Digital Twin - Customer Heatmap (placeholder data)  -  Isaac Sim 5.0.0 (Kit 107)
Part of the supermarket.digital_twin extension (also runs alone in the Script Editor).

What it shows
    * Placeholder customers (blue dots) walking the store's walkable floor.
    * A floor heatmap built from where those customers walk and stop:
      green = few people, yellow = medium, red = most people. Empty floor stays clear.
    * The TOP_AISLES_MARKED most visited aisles outlined on the floor with a label
      ("#1 MOST VISITED - Aisle 3 ...").
    * A "Store Insights (placeholder)" window: customers in store, busiest aisles,
      best-selling products (units), average stop time, and on/off switches.

Where the numbers come from (all placeholder, nothing is real)
    * Shelves / fridges / vending positions are read from the stage using the prim
      paths in DATA_FILE (the same dt_data.json as the info panels).
    * Walkable floor = the area covered by those fixtures, minus the fixtures themselves
      (and, with AUTO_OBSTACLES, other floor-standing props such as counters).
    * Aisle N = the floor around SM_Shelf_NA and SM_Shelf_NB.
    * Customers pick aisles with random (seeded) popularity, walk there on the grid,
      stop for a while and sometimes "buy" one of that aisle's items from dt_data.json.
      Heat, visits and sales are counted from that simulation.

Nothing is written to your USD file. In "usd" mode the heatmap mesh lives in the
session layer only and is removed by stop().
Optional overrides can be added to dt_data.json under "heatmap" (see _read_overrides).
"""

import builtins
import collections
import json
import math
import random
import re
import time

import carb
import numpy as np
import omni.kit.app
import omni.ui as ui
import omni.usd
from omni.kit.viewport.utility import get_active_viewport_window
from omni.ui import scene as sc
from pxr import Sdf, Usd, UsdGeom, Vt

# ------------------------------------------------------------------ settings
try:
    from .paths import default_data_file

    DATA_FILE = default_data_file()  # <repo>/data/dt_data.json
except ImportError:  # pasted into the Script Editor (no package) - set your path here
    DATA_FILE = "/home/saumy/Works/Unreal/For_Digitaltwin/dt_data.json"
HEATMAP_MODE = "overlay"      # "overlay": see-through colours drawn over the viewport (default)
                              # "usd": a coloured floor mesh in the scene (hidden behind shelves, visible in renders)
NUM_CUSTOMERS = 30            # placeholder customers in the store at once
CELL_M = 0.5                  # heatmap cell size in metres
SIM_SPEED = 2.0               # simulated seconds per real second
PREWARM_S = 900               # simulate this many seconds at start so the heatmap is filled immediately
HEAT_HALF_LIFE_S = 1800       # old activity fades out with this half-life (simulated seconds)
WALK_SPEED_MPS = 0.9
DWELL_S = (4.0, 20.0)         # how long a customer stops at an aisle
BUY_PROBABILITY = 0.55        # chance that a stop ends with a purchase
LEAVE_PROBABILITY = 0.18      # chance that a customer leaves after a stop (a new one enters)
AISLE_REACH_M = 1.2           # floor around a shelf that counts as its aisle
FIXTURE_PAD_M = 0.15          # extra clearance around fixtures
AUTO_OBSTACLES = True         # also treat other floor-standing props (counters, racks, bins) as obstacles
BUILDING_PRIM = "/Root/SM_SMBuilding"   # building mesh: its floor = where customers may walk,
                                        # its walls / pillars / glass = where they may not
USE_BUILDING_GEOMETRY = True
WALL_BAND_M = (0.15, 1.8)     # building geometry between these heights above the floor blocks walking
TOP_AISLES_MARKED = 3
HEAT_LIFT_M = 0.03            # heatmap height above the floor
SEED = 7
LAYOUT_SCALE = 2.0            # same screen-space correction as dt_info_panels.py
DEBUG = False

_GLOBAL_HANDLE = "_dt_heatmap_instance"
_FRAME_ID = "dt_heatmap_frame"
_SESSION_ROOT = "/DT_Heatmap"
_WINDOW_TITLE = "Store Insights (placeholder)"

FIXTURE_TYPES = ("shelf", "wall_fridge", "fridge", "meat_fridge", "vending")
_SHELF_RE = re.compile(r"SM_Shelf_(\d+)([A-Za-z]*)$")
RANK_COLORS = ["#FF3B30", "#FF8A00", "#FFC400"]


# ------------------------------------------------------------------ helpers
def _log(msg):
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


def heat_color(t):
    """0..1 -> (r, g, b): green (low) -> yellow -> red (high)."""
    t = max(0.0, min(1.0, t))
    if t < 0.5:
        k = t / 0.5
        return (0.15 + 0.85 * k, 0.80 + 0.05 * k, 0.25 - 0.15 * k)
    k = (t - 0.5) / 0.5
    return (1.0 - 0.05 * k, 0.85 - 0.70 * k, 0.10)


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


# ------------------------------------------------------------------ store layout (pure python / numpy)
class Aisle:
    def __init__(self, number, shelves, rect, items):
        self.number = number
        self.name = f"Aisle {number}"
        self.shelves = shelves          # prim names
        self.rect = rect                # (min0, min1, max0, max1) floor rectangle, stage units
        self.items = items
        self.cells = []                 # walkable (i, j) cells inside the aisle
        self.popularity = 1.0
        self.visits = 0
        self.center = ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)


class StoreGrid:
    """Walkable floor grid built from fixture footprints (all coordinates in stage units, 2 horizontal axes)."""

    def __init__(self, fixtures, obstacles, bounds, floor_h, units_per_m, shelf_items,
                 floor_pts=None, wall_pts=None, entrance=None):
        self.u = units_per_m
        self.floor = floor_h
        self.cell = CELL_M * units_per_m
        self.b = bounds  # (min0, min1, max0, max1)
        self.nx = max(2, int(math.ceil((bounds[2] - bounds[0]) / self.cell)))
        self.ny = max(2, int(math.ceil((bounds[3] - bounds[1]) / self.cell)))
        pad = FIXTURE_PAD_M * units_per_m

        cx = bounds[0] + (np.arange(self.nx) + 0.5) * self.cell
        cy = bounds[1] + (np.arange(self.ny) + 0.5) * self.cell
        gx, gy = np.meshgrid(cx, cy, indexing="ij")
        blocked = np.zeros((self.nx, self.ny), dtype=bool)
        for r in [f[2] for f in fixtures] + list(obstacles):
            blocked |= (gx >= r[0] - pad) & (gx <= r[2] + pad) & (gy >= r[1] - pad) & (gy <= r[3] + pad)
        self.floor_found = False
        if wall_pts is not None and len(wall_pts):
            blocked |= self._rasterize(wall_pts)
        walk = ~blocked
        if floor_pts is not None and len(floor_pts):
            floor_mask = self._rasterize(floor_pts)
            if floor_mask.mean() > 0.2:  # building floor really lies under this area
                walk &= floor_mask
                self.floor_found = True
        self.walkable = self._largest_component(walk)
        self.walkable_area_m2 = float(self.walkable.sum()) * CELL_M * CELL_M

        # aisles: group shelves by number (SM_Shelf_3A + SM_Shelf_3B -> Aisle 3)
        groups = collections.OrderedDict()
        for name, kind, rect in fixtures:
            if kind != "shelf":
                continue
            m = _SHELF_RE.search(name)
            key = int(m.group(1)) if m else name
            groups.setdefault(key, []).append((name, rect))
        reach = AISLE_REACH_M * units_per_m
        self.aisles = []
        for key, members in sorted(groups.items(), key=lambda kv: str(kv[0]).zfill(6)):
            r0 = min(r[0] for _, r in members) - reach
            r1 = min(r[1] for _, r in members) - reach
            r2 = max(r[2] for _, r in members) + reach
            r3 = max(r[3] for _, r in members) + reach
            items = []
            for name, _ in members:
                for it in shelf_items.get(name, []):
                    if it not in items:
                        items.append(it)
            aisle = Aisle(key, [n for n, _ in members], (r0, r1, r2, r3), items)
            inside = (gx >= r0) & (gx <= r2) & (gy >= r1) & (gy <= r3) & self.walkable
            aisle.cells = [(int(i), int(j)) for i, j in zip(*np.nonzero(inside))]
            if aisle.cells:
                self.aisles.append(aisle)

        # entrance cells: walkable cells on the outer edge of the grid
        edge = np.zeros_like(self.walkable)
        edge[0, :] = edge[-1, :] = True
        edge[:, 0] = edge[:, -1] = True
        spawn = [(int(i), int(j)) for i, j in zip(*np.nonzero(edge & self.walkable))]
        if entrance is not None:  # optional "entrance": [a, b] in dt_data.json -> customers enter there
            d2 = (gx - entrance[0]) ** 2 + (gy - entrance[1]) ** 2
            near = self.walkable & (d2 <= (2.0 * units_per_m) ** 2)
            spawn = [(int(i), int(j)) for i, j in zip(*np.nonzero(near))] or spawn
        self.spawn_cells = spawn or [(int(i), int(j)) for i, j in zip(*np.nonzero(self.walkable))]

    def _rasterize(self, pts):
        pts = np.asarray(pts, dtype=np.float64)
        i = np.floor((pts[:, 0] - self.b[0]) / self.cell).astype(int)
        j = np.floor((pts[:, 1] - self.b[1]) / self.cell).astype(int)
        ok = (i >= 0) & (i < self.nx) & (j >= 0) & (j < self.ny)
        mask = np.zeros((self.nx, self.ny), dtype=bool)
        mask[i[ok], j[ok]] = True
        return mask

    @staticmethod
    def _largest_component(walk):
        nx, ny = walk.shape
        label = np.zeros(walk.shape, dtype=np.int32)
        best, best_size, cur = 0, 0, 0
        for i in range(nx):
            for j in range(ny):
                if walk[i, j] and not label[i, j]:
                    cur += 1
                    size = 0
                    dq = collections.deque([(i, j)])
                    label[i, j] = cur
                    while dq:
                        a, b = dq.popleft()
                        size += 1
                        for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            p, q = a + da, b + db
                            if 0 <= p < nx and 0 <= q < ny and walk[p, q] and not label[p, q]:
                                label[p, q] = cur
                                dq.append((p, q))
                    if size > best_size:
                        best, best_size = cur, size
        return label == best if best else walk

    def center_of(self, i, j):
        return (self.b[0] + (i + 0.5) * self.cell, self.b[1] + (j + 0.5) * self.cell)

    def cell_of(self, p0, p1):
        i = int((p0 - self.b[0]) / self.cell)
        j = int((p1 - self.b[1]) / self.cell)
        return min(max(i, 0), self.nx - 1), min(max(j, 0), self.ny - 1)

    def path(self, start, goal):
        """4-connected BFS on walkable cells; returns list of cells (without start) or None."""
        if start == goal:
            return []
        prev = {start: None}
        dq = collections.deque([start])
        w = self.walkable
        while dq:
            a, b = dq.popleft()
            for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (a + da, b + db)
                if 0 <= n[0] < self.nx and 0 <= n[1] < self.ny and w[n] and n not in prev:
                    prev[n] = (a, b)
                    if n == goal:
                        out = [n]
                        while prev[out[-1]] != start:
                            out.append(prev[out[-1]])
                        return out[::-1]
                    dq.append(n)
        return None


# ------------------------------------------------------------------ placeholder customer simulation
class Customer:
    def __init__(self, cid, pos):
        self.id = cid
        self.pos = pos            # (h0, h1) stage units
        self.waypoints = []
        self.dwell_left = 0.0
        self.aisle = None


class ShopSim:
    def __init__(self, grid):
        self.g = grid
        self.rng = random.Random(SEED)
        self.heat = np.zeros((grid.nx, grid.ny), dtype=np.float64)
        self.sales = collections.Counter()
        self.total_visits = 0
        self.dwell_sum = 0.0
        self.dwell_count = 0
        self.sim_time = 0.0
        self.item_weight = {}
        for a in grid.aisles:
            a.popularity = self.rng.uniform(0.25, 1.0) ** 1.5
            for it in a.items:
                self.item_weight[it] = self.rng.uniform(0.2, 1.0) ** 2
        self._next_id = 0
        self.customers = [self._new_customer(anywhere=True) for _ in range(NUM_CUSTOMERS)]

    def _new_customer(self, anywhere=False):
        cells = np.nonzero(self.g.walkable)
        if anywhere:
            k = self.rng.randrange(len(cells[0]))
            cell = (int(cells[0][k]), int(cells[1][k]))
        else:
            cell = self.rng.choice(self.g.spawn_cells)
        self._next_id += 1
        c = Customer(self._next_id, self._jitter(self.g.center_of(*cell)))
        self._plan(c)
        return c

    def _jitter(self, p):
        j = self.g.cell * 0.3
        return (p[0] + self.rng.uniform(-j, j), p[1] + self.rng.uniform(-j, j))

    def _plan(self, c):
        aisles = self.g.aisles
        if not aisles:
            return
        for _ in range(6):
            aisle = self.rng.choices(aisles, weights=[a.popularity for a in aisles])[0]
            goal = self.rng.choice(aisle.cells)
            route = self.g.path(self.g.cell_of(*c.pos), goal)
            if route is not None:
                c.waypoints = [self._jitter(self.g.center_of(*cell)) for cell in route]
                c.aisle = aisle
                return

    def step(self, dt):
        self.sim_time += dt
        self.heat *= math.exp(-math.log(2.0) * dt / HEAT_HALF_LIFE_S)
        speed = WALK_SPEED_MPS * self.g.u
        for idx, c in enumerate(self.customers):
            cell = self.g.cell_of(*c.pos)
            if c.dwell_left > 0.0:
                c.dwell_left -= dt
                self.heat[cell] += dt * 2.0  # standing still counts more than walking past
                if c.dwell_left <= 0.0:
                    if self.rng.random() < LEAVE_PROBABILITY:
                        self.customers[idx] = self._new_customer()
                    else:
                        self._plan(c)
                continue
            self.heat[cell] += dt
            if not c.waypoints:
                if c.aisle is not None:
                    self._arrive(c)
                else:
                    self._plan(c)
                continue
            dist = speed * dt
            while dist > 0 and c.waypoints:
                tx, ty = c.waypoints[0]
                dx, dy = tx - c.pos[0], ty - c.pos[1]
                d = math.hypot(dx, dy)
                if d <= dist:
                    c.pos = (tx, ty)
                    c.waypoints.pop(0)
                    dist -= d
                else:
                    c.pos = (c.pos[0] + dx / d * dist, c.pos[1] + dy / d * dist)
                    dist = 0

    def _arrive(self, c):
        a = c.aisle
        a.visits += 1
        self.total_visits += 1
        dwell = self.rng.uniform(*DWELL_S)
        c.dwell_left = dwell
        self.dwell_sum += dwell
        self.dwell_count += 1
        if a.items and self.rng.random() < BUY_PROBABILITY:
            item = self.rng.choices(a.items, weights=[self.item_weight[i] for i in a.items])[0]
            self.sales[item] += self.rng.randint(1, 3)
        c.aisle = None

    def prewarm(self, seconds, dt=1.0):
        for _ in range(int(seconds / dt)):
            self.step(dt)

    def heat_normalized(self):
        """Blurred, 0..1 heat per cell (0 on blocked cells)."""
        h = self.heat
        k = np.array([1.0, 4.0, 6.0, 4.0, 1.0]) / 16.0
        p = np.pad(h, ((2, 2), (0, 0)), mode="edge")
        h = sum(k[i] * p[i:i + h.shape[0], :] for i in range(5))
        p = np.pad(h, ((0, 0), (2, 2)), mode="edge")
        h = sum(k[i] * p[:, i:i + h.shape[1]] for i in range(5))
        h = np.where(self.g.walkable, h, 0.0)
        vals = h[self.g.walkable]
        ref = np.percentile(vals[vals > 0], 97) if np.any(vals > 0) else 1.0
        return np.clip(h / max(ref, 1e-9), 0.0, 1.0)

    def top_aisles(self, n=None):
        ranked = sorted(self.g.aisles, key=lambda a: a.visits, reverse=True)
        return ranked if n is None else ranked[:n]

    def visits_per_hour(self, aisle):
        return aisle.visits / max(self.sim_time / 3600.0, 1e-6)


_BARY = {}


def _bary(n):
    if n not in _BARY:
        uv = [(i / n, j / n) for i in range(n + 1) for j in range(n + 1 - i)]
        _BARY[n] = np.array(uv, dtype=np.float64)
    return _BARY[n]


def building_samples(W, tris, axes, floor_h, bounds, units_per_m, step):
    """World points W (N,3) + triangles (T,3) -> (floor_pts, wall_pts) as (K,2) horizontal samples.
    floor = up-facing triangles at floor height; wall = geometry in the WALL_BAND_M height band."""
    a0, a1, up = axes
    if len(tris) == 0:
        return np.zeros((0, 2)), np.zeros((0, 2))
    T = W[tris]                                   # (T,3,3)
    h0, h1, z = T[:, :, a0], T[:, :, a1], T[:, :, up]
    inside = (h0.max(1) >= bounds[0]) & (h0.min(1) <= bounds[2]) & (h1.max(1) >= bounds[1]) & (h1.min(1) <= bounds[3])
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    valid = ln > 1e-9
    nz = np.zeros(len(T))
    nz[valid] = np.abs(nrm[valid, up]) / ln[valid]
    tol = 0.05 * units_per_m
    is_floor = inside & valid & (nz > 0.9) & (np.abs(z - floor_h).max(1) < tol)
    lo, hi = floor_h + WALL_BAND_M[0] * units_per_m, floor_h + WALL_BAND_M[1] * units_per_m
    is_wall = inside & valid & ~is_floor & (z.max(1) > lo) & (z.min(1) < hi)

    def sample(sel, band):
        out = []
        for tri in T[sel]:
            e = max(np.linalg.norm(tri[1] - tri[0]), np.linalg.norm(tri[2] - tri[0]), np.linalg.norm(tri[2] - tri[1]))
            n = int(min(max(1, math.ceil(e / step)), 400))
            uv = _bary(n)
            P = tri[0] + uv[:, :1] * (tri[1] - tri[0]) + uv[:, 1:] * (tri[2] - tri[0])
            if band:
                P = P[(P[:, up] > lo) & (P[:, up] < hi)]
            if len(P):
                out.append(P[:, [a0, a1]])
        return np.concatenate(out) if out else np.zeros((0, 2))

    return sample(is_floor, False), sample(is_wall, True)


HEAT_LEVELS = 8


OVERLAY_BLOCK = 2   # overlay drawn in blocks of 2x2 cells (1 m) to keep the rectangle count low


def heat_strips(grid, t, eps=0.04, block=OVERLAY_BLOCK):
    """Average heat over block x block cells, then merge neighbouring blocks of the same colour level
    into strips. Returns [(i_start, i_end, j, level)] in block units (block size = grid.cell * block)."""
    nx, ny = int(math.ceil(grid.nx / block)), int(math.ceil(grid.ny / block))
    tp = np.zeros((nx * block, ny * block))
    wp = np.zeros((nx * block, ny * block))
    tp[:grid.nx, :grid.ny] = t * grid.walkable
    wp[:grid.nx, :grid.ny] = grid.walkable
    tb = tp.reshape(nx, block, ny, block).sum(axis=(1, 3))
    wb = wp.reshape(nx, block, ny, block).sum(axis=(1, 3))
    tb = np.where(wb > 0, tb / np.maximum(wb, 1), 0.0)
    show = (wb >= block * block / 2.0) & (tb > eps)   # mostly walkable blocks only
    lv = np.minimum((tb * HEAT_LEVELS).astype(int), HEAT_LEVELS - 1)
    out = []
    for j in range(ny):
        i = 0
        while i < nx:
            if not show[i, j]:
                i += 1
                continue
            k = i
            while k + 1 < nx and show[k + 1, j] and lv[k + 1, j] == lv[i, j]:
                k += 1
            out.append((i, k, j, int(lv[i, j])))
            i = k + 1
    return out


def heat_quads(grid, t, eps=0.04):
    """Vertex-shared quad mesh over walkable cells with heat. Returns positions2d, vertex t, counts, indices."""
    nx, ny = grid.nx, grid.ny
    vt = np.zeros((nx + 1, ny + 1))
    vn = np.zeros((nx + 1, ny + 1))
    w = grid.walkable.astype(float)
    for di in (0, 1):
        for dj in (0, 1):
            vt[di:di + nx, dj:dj + ny] += t * w
            vn[di:di + nx, dj:dj + ny] += w
    vt = np.where(vn > 0, vt / np.maximum(vn, 1), 0.0)
    cells = np.argwhere(grid.walkable & (t > eps))
    vid = {}
    pos, vals, idx = [], [], []
    for i, j in cells:
        for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)):
            key = (a, b)
            if key not in vid:
                vid[key] = len(pos)
                pos.append((grid.b[0] + a * grid.cell, grid.b[1] + b * grid.cell))
                vals.append(float(vt[a, b]))
            idx.append(vid[key])
    return pos, vals, [4] * len(cells), idx


# ------------------------------------------------------------------ Isaac Sim side
class DTHeatmap:
    def __init__(self, data_file=None):
        self._data_file = data_file or DATA_FILE
        self._running = False
        self._sub = None
        self._stage_key = None
        self.grid = None
        self.sim = None
        self._axes = (0, 1, 2)  # horizontal a, horizontal b, up
        self._vw = None
        self._frame = None
        self._view = None
        self._markers = []          # one sc.Transform per customer
        self._mode = HEATMAP_MODE
        self.info = {}
        self._window = None
        self._labels = {}
        self._show = {"heat": True, "customers": True, "aisles": True}
        self._last_real = None
        self._last_rebuild = 0.0
        self._last_points = 0.0
        self._last_window = 0.0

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
    def _read_overrides(self, data):
        """Optional block in dt_data.json:
        "heatmap": {"bounds": [min_a, min_b, max_a, max_b], "floor": 0.0,
                    "exclude_obstacles": ["/Root/SM_Something"]}   (stage units)"""
        o = data.get("heatmap", {}) if isinstance(data, dict) else {}
        return o if isinstance(o, dict) else {}

    def _build_layout(self, stage):
        with open(self._data_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        over = self._read_overrides(data)
        z_up = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
        a0, a1, up = (0, 1, 2) if z_up else (0, 2, 1)
        self._axes = (a0, a1, up)
        units_per_m = 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])

        def box(prim):
            r = cache.ComputeWorldBound(prim).ComputeAlignedRange()
            if r.IsEmpty():
                return None
            mn, mx = r.GetMin(), r.GetMax()
            return (mn[a0], mn[a1], mx[a0], mx[a1]), mn[up], mx[up]

        fixtures, bottoms, all_bottoms, shelf_items, used = [], [], [], {}, set()
        for path, e in data.get("objects", {}).items():
            if not isinstance(e, dict) or e.get("type") not in FIXTURE_TYPES:
                continue
            prim = stage.GetPrimAtPath(path) if Sdf.Path.IsValidPathString(path) else None
            if not prim or not prim.IsValid():
                continue
            b = box(prim)
            if b is None:
                continue
            name = path.rsplit("/", 1)[-1]
            fixtures.append((name, e["type"], b[0]))
            all_bottoms.append(b[1])
            used.add(path)
            if e["type"] == "shelf":
                bottoms.append(b[1])
                shelf_items[name] = list(e.get("items", []))
        if not fixtures:
            raise RuntimeError("no shelf / fridge prims from the data file were found in the stage")

        floor = float(over.get("floor", float(np.median(bottoms if bottoms else all_bottoms))))
        if "bounds" in over:
            bounds = tuple(float(v) for v in over["bounds"])
        else:
            pad = 0.3 * units_per_m
            bounds = (min(f[2][0] for f in fixtures) - pad, min(f[2][1] for f in fixtures) - pad,
                      max(f[2][2] for f in fixtures) + pad, max(f[2][3] for f in fixtures) + pad)

        obstacles = []
        if AUTO_OBSTACLES:
            excluded = set(over.get("exclude_obstacles", []))
            root = stage.GetDefaultPrim() or stage.GetPrimAtPath("/Root")
            m2 = units_per_m * units_per_m
            for child in root.GetChildren() if root else []:
                path = str(child.GetPath())
                if path in used or path in excluded:
                    continue
                b = box(child)
                if b is None:
                    continue
                (r0, r1, r2, r3), lo, hi = b
                area = (r2 - r0) * (r3 - r1) / m2
                height = (hi - lo) / units_per_m
                near_floor = abs(lo - floor) < 0.3 * units_per_m
                inside = r0 < bounds[2] and r2 > bounds[0] and r1 < bounds[3] and r3 > bounds[1]
                if near_floor and inside and 0.25 <= area <= 25.0 and 0.4 <= height <= 3.0:
                    obstacles.append((r0, r1, r2, r3))
        # building mesh: real floor + walls / pillars / glass
        floor_pts = wall_pts = None
        self.info = {"building": "-", "floor_area": "-", "walkable": "-"}
        bprim = self._find_building(stage)
        if bprim is not None:
            try:
                W, tris = self._mesh_world(bprim)
                size = (W.max(0) - W.min(0)) / units_per_m
                self.info["building"] = f"{size[a0]:.1f} x {size[a1]:.1f} m, {size[up]:.1f} m high"
                _log(f"building {bprim.GetPath()}: {self.info['building']} ({len(W)} points, {len(tris)} triangles)")
                if USE_BUILDING_GEOMETRY:
                    t0 = time.monotonic()
                    floor_pts, wall_pts = building_samples(
                        W, tris, (a0, a1, up), floor, bounds, units_per_m, CELL_M * units_per_m / 2.0
                    )
                    _log(f"building floor / wall samples: {len(floor_pts)} / {len(wall_pts)} "
                         f"({time.monotonic() - t0:.1f}s)")
            except Exception as exc:
                carb.log_error(f"[dt_heatmap] could not read building mesh {bprim.GetPath()}: {exc}")
        else:
            _log(f"building mesh {BUILDING_PRIM} not found - walkable floor from fixtures only")

        entrance = over.get("entrance")
        self.grid = StoreGrid(fixtures, obstacles, bounds, floor, units_per_m, shelf_items,
                              floor_pts=floor_pts, wall_pts=wall_pts,
                              entrance=tuple(entrance) if entrance else None)
        area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) / units_per_m ** 2
        self.info["floor_area"] = f"{area:.0f} m\u00b2 ({(bounds[2]-bounds[0])/units_per_m:.1f} x {(bounds[3]-bounds[1])/units_per_m:.1f} m)"
        self.info["walkable"] = f"{self.grid.walkable_area_m2:.0f} m\u00b2" + ("" if self.grid.floor_found else " (fixtures only)")
        _log(
            f"sales floor {self.info['floor_area']}, walkable {self.info['walkable']}, grid {self.grid.nx}x{self.grid.ny} "
            f"cells of {CELL_M} m, {len(self.grid.aisles)} aisles, {len(obstacles)} extra obstacles, "
            f"bounds (stage units) {tuple(round(v, 1) for v in bounds)}, floor height {floor:.1f}"
        )
        t0 = time.monotonic()
        self.sim = ShopSim(self.grid)
        self.sim.prewarm(PREWARM_S)
        _log(f"placeholder data: {PREWARM_S}s of shopping simulated in {time.monotonic() - t0:.1f}s")

    @staticmethod
    def _find_building(stage):
        prim = stage.GetPrimAtPath(BUILDING_PRIM)
        if prim and prim.IsValid() and prim.IsA(UsdGeom.Mesh):
            return prim
        name = BUILDING_PRIM.rsplit("/", 1)[-1]
        for p in stage.Traverse():
            if p.GetName() == name and p.IsA(UsdGeom.Mesh):
                return p
        return None

    @staticmethod
    def _mesh_world(prim):
        mesh = UsdGeom.Mesh(prim)
        pts = np.asarray(mesh.GetPointsAttr().Get(), dtype=np.float64)
        counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get(), dtype=np.int64)
        idx = np.asarray(mesh.GetFaceVertexIndicesAttr().Get(), dtype=np.int64)
        M = np.array(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()), dtype=np.float64)
        W = (np.c_[pts, np.ones(len(pts))] @ M)[:, :3]  # USD matrices are row-vector style
        offsets = np.concatenate([[0], np.cumsum(counts)[:-1]])
        tris = []
        for c in np.unique(counts):  # fan-triangulate faces, grouped by vertex count
            if c < 3:
                continue
            o = offsets[counts == c]
            for k in range(1, c - 1):
                tris.append(np.stack([idx[o], idx[o + k], idx[o + k + 1]], axis=1))
        return W, (np.concatenate(tris) if tris else np.zeros((0, 3), dtype=np.int64))

    def _world(self, p0, p1, lift_m=0.0):
        a0, a1, up = self._axes
        v = [0.0, 0.0, 0.0]
        v[a0], v[a1], v[up] = p0, p1, self.grid.floor + lift_m * self.grid.u
        return v

    # ---------------------------------------------------------------- per frame
    def _on_update(self, *_):
        if not self._running:
            return
        try:
            self._tick()
        except Exception as exc:
            now = time.monotonic()
            if now - getattr(self, "_last_err", 0.0) > 5.0:  # do not flood the console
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
            self.grid = self.sim = None
            self._remove_usd()
            try:
                self._build_layout(stage)
            except Exception as exc:
                carb.log_error(f"[dt_heatmap] could not build the store layout: {exc}")
                return
            self._last_rebuild = 0.0
        if self.sim is None:
            return

        now = time.monotonic()
        if self._last_real is None:
            self._last_real = now
        dt = min(now - self._last_real, 0.25) * SIM_SPEED
        self._last_real = now
        self.sim.step(dt)

        if not self._ensure_view():
            return
        if now - self._last_rebuild > 1.0:
            self._last_rebuild = now
            self._rebuild_overlay()
            if self._mode == "usd":
                self._update_usd(stage)
        elif self._show["customers"] and now - self._last_points > 0.05:
            self._last_points = now
            self._move_points()
        if now - self._last_window > 1.0:
            self._last_window = now
            self._update_window()

    # ---------------------------------------------------------------- viewport overlay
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
        vw.viewport_api.add_scene_view(self._view)
        self._vw = vw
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
        self._markers = []

    def _customer_pos(self, c):
        return self._world(c.pos[0], c.pos[1], 1.0)  # marker at about chest height

    def _move_points(self):
        """Move the customer markers (no rebuild; only their transforms change)."""
        for xf, c in zip(self._markers, self.sim.customers):
            xf.transform = sc.Matrix44.get_translation_matrix(*self._customer_pos(c))

    def _rebuild_overlay(self):
        scene = self._view.scene
        scene.clear()
        self._markers = []
        with scene:
            if self._show["heat"] and self._mode == "overlay":
                self._draw_heat()
            if self._show["aisles"]:
                self._draw_aisle_ranks()
            if self._show["customers"]:
                # Customer markers: small screen-space squares. (sc.Points gave random colours in Isaac Sim 5.0.)
                for c in self.sim.customers:
                    xf = sc.Transform(transform=sc.Matrix44.get_translation_matrix(*self._customer_pos(c)))
                    with xf:
                        with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                            with sc.Transform(scale_to=sc.Space.SCREEN):
                                sc.Rectangle(width=12 * LAYOUT_SCALE, height=12 * LAYOUT_SCALE, color=C_CUSTOMER)
                                sc.Rectangle(width=12 * LAYOUT_SCALE, height=12 * LAYOUT_SCALE, color=C_WHITE,
                                             wireframe=True, thickness=1.5)
                    self._markers.append(xf)

    def _draw_heat(self):
        """Overlay heatmap drawn with plain sc.Rectangle strips.
        (sc.PolygonMesh crashed Isaac Sim 5.0 inside omni.ui.scene - it is not used any more.)"""
        t = self.sim.heat_normalized()
        a0, a1, up = self._axes
        for i0, i1, j, level in heat_strips(self.grid, t):
            v = (level + 0.5) / HEAT_LEVELS
            r, g, b = heat_color(v)
            color = _abgr((r, g, b, 0.30 + 0.45 * v))
            cell = self.grid.cell * OVERLAY_BLOCK
            c0 = self.grid.b[0] + (i0 + i1 + 1) * 0.5 * cell
            c1 = self.grid.b[1] + (j + 0.5) * cell
            w0 = (i1 - i0 + 1) * cell
            with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*self._world(c0, c1, HEAT_LIFT_M))):
                if up == 2:   # Z-up stage: floor is the XY plane (sc.Rectangle default)
                    sc.Rectangle(width=w0, height=cell, color=color)
                else:         # Y-up stage: floor is the XZ plane
                    sc.Rectangle(width=w0, height=cell, color=color, axis=1)

    def _draw_aisle_ranks(self):
        ranked = [a for a in self.sim.top_aisles(TOP_AISLES_MARKED) if a.visits > 0]
        for rank, aisle in enumerate(ranked):
            color = _rgba(RANK_COLORS[min(rank, len(RANK_COLORS) - 1)])
            r0, r1, r2, r3 = aisle.rect
            corners = [(r0, r1), (r2, r1), (r2, r3), (r0, r3)]
            for k in range(4):
                p, q = corners[k], corners[(k + 1) % 4]
                sc.Line(self._world(p[0], p[1], 0.05), self._world(q[0], q[1], 0.05), color=color,
                        thickness=4 if rank == 0 else 2.5)
            title = "#1 MOST VISITED" if rank == 0 else f"#{rank + 1} VISITED"
            top_item = max(aisle.items, key=lambda i: self.sim.sales.get(i, 0)) if aisle.items else "-"
            lines = [
                (title, color, 15),
                (f"{aisle.name}  ({' / '.join(aisle.shelves)})", C_TEXT, 13),
                (f"{self.sim.visits_per_hour(aisle):.0f} visits / hour", C_TEXT, 13),
                (f"Top item: {top_item}", C_MUTED, 12),
            ]
            anchor = self._world(aisle.center[0], aisle.center[1], 2.4)
            with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*anchor)):
                with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                    with sc.Transform(scale_to=sc.Space.SCREEN):
                        _label_panel(lines, color)

    # ---------------------------------------------------------------- "usd" heatmap mode (session layer only)
    def _update_usd(self, stage):
        if not self._show["heat"]:
            self._remove_usd()
            return
        t = self.sim.heat_normalized()
        pos2, vals, counts, idx = heat_quads(self.grid, t)
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            root = stage.GetPrimAtPath(_SESSION_ROOT)
            if not root:
                UsdGeom.Xform.Define(stage, _SESSION_ROOT)
            mesh = UsdGeom.Mesh.Define(stage, _SESSION_ROOT + "/HeatMesh")
            prim = mesh.GetPrim()
            prim.CreateAttribute("omni:kit:selectable", Sdf.ValueTypeNames.Bool).Set(False)
            mesh.CreateDoubleSidedAttr().Set(True)
            mesh.CreatePointsAttr().Set(Vt.Vec3fArray([tuple(self._world(p[0], p[1], HEAT_LIFT_M)) for p in pos2]))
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
        self._window = ui.Window(_WINDOW_TITLE, width=380, height=700)
        L = self._labels
        with self._window.frame:
            with ui.ScrollingFrame():
                with ui.VStack(spacing=6, height=0):
                    ui.Label("All numbers are PLACEHOLDER (simulated customers)",
                             style={"color": 0xFF8AA0B0, "font_size": 12})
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
                    for key, text in (("building", "Building"), ("floor_area", "Sales floor"), ("walkable", "Walkable")):
                        with ui.HStack(height=20):
                            ui.Label(text, width=90)
                            L["info_" + key] = ui.Label("-", alignment=ui.Alignment.RIGHT_CENTER)
                    ui.Spacer(height=4)
                    for key, text in (("customers", "Customers in store"), ("visits", "Aisle visits"),
                                      ("dwell", "Avg. stop time"), ("period", "Simulated period")):
                        with ui.HStack(height=20):
                            ui.Label(text)
                            L[key] = ui.Label("-", alignment=ui.Alignment.RIGHT_CENTER, width=120)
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

    def _bar_row(self):
        with ui.HStack(height=20, spacing=6):
            name = ui.Label("", width=150, elided_text=True)
            with ui.ZStack():
                ui.Rectangle(style={"background_color": 0xFF3A322B})
                with ui.HStack():
                    bar = ui.Rectangle(width=ui.Percent(0), style={"background_color": 0xFF3B9BFF})
                    ui.Spacer()
            value = ui.Label("", width=50, alignment=ui.Alignment.RIGHT_CENTER)
        return name, bar, value

    def _set_mode(self, mode):
        self._mode = mode
        if mode != "usd":
            self._remove_usd()
        self._last_rebuild = 0.0

    def _toggle(self, key, value):
        self._show[key] = value
        self._last_rebuild = 0.0

    def _reset(self):
        self._stage_key = None  # rebuild grid + new placeholder simulation

    def _update_window(self):
        if self._window is None or self.sim is None:
            return
        s, L = self.sim, self._labels
        L["customers"].text = str(len(s.customers))
        L["visits"].text = str(s.total_visits)
        L["dwell"].text = f"{s.dwell_sum / max(s.dwell_count, 1):.0f} s"
        L["period"].text = f"{s.sim_time / 3600.0:.1f} h"
        for key in ("building", "floor_area", "walkable"):
            L["info_" + key].text = self.info.get(key, "-")
        ranked = s.top_aisles()
        top = max([a.visits for a in ranked] + [1])
        for k, (name, bar, value) in enumerate(L["aisles"]):
            if k < len(ranked):
                a = ranked[k]
                name.text, value.text = f"{k + 1}. {a.name}", str(a.visits)
                bar.width = ui.Percent(100.0 * a.visits / top)
                bar.set_style({"background_color": _rgba(RANK_COLORS[k]) if k < len(RANK_COLORS) else 0xFF8A7A6A})
            else:
                name.text, value.text, bar.width = "", "", ui.Percent(0)
        best = s.sales.most_common(len(L["products"]))
        top = max([v for _, v in best] + [1])
        for k, (name, bar, value) in enumerate(L["products"]):
            if k < len(best):
                name.text, value.text = f"{k + 1}. {best[k][0]}", str(best[k][1])
                bar.width = ui.Percent(100.0 * best[k][1] / top)
            else:
                name.text, value.text, bar.width = "", "", ui.Percent(0)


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

