"""Live heatmap accumulators + counters (design doc docs/LIVE_HEATMAP_DESIGN.md sections 2-4, phase P3).
Pure Python + numpy: no omni / pxr / carb. Not wired into Kit. Everything here is SIMULATION input.

    Fusion.points(t_now) -> [(FusedPoint, weight)]   (floor METRES, weight 1 -> 0 while a camera fades)
      -> LiveHeat.step(points, dt, t_now)             NOW | TRAIL | LONG on the store grid (0.5 m cells)
      -> QueueCounter / count_in_rect / ServiceTime   queue per lane, zone occupancy, wait range

UNITS. FusedPoint x / y are metres. StoreGrid.ga / gb / b / cell are STAGE units (units_per_m per metre, grid.u);
every conversion here divides by grid.u (never a hard-coded 100). NOW and TRAIL are persons per m2 (mass / 0.25 m2
cell); LONG is persons/m2 * s (person-seconds per m2) and long_mean() = LONG / observed seconds.

Determinism: no wall clock (time and the local-day key are parameters), no RNG, inputs are never mutated, and every
returned array is finite (no NaN / inf).
"""

import collections
import math
import os

import numpy as np

try:
    from .cctv_sim import HOLD_S, FADE_S, NoiseConfig   # noqa: F401  (HOLD_S / FADE_S re-exported: offline = 2 s hold + 3 s fade)
    from .store_sim import CELL_M, ACCESS_REACH_M   # CELL_M: grid cell size (0.5 m); cell area is read from the grid
except ImportError:  # imported as a top-level module (offline scripts / tests)
    from cctv_sim import HOLD_S, FADE_S, NoiseConfig   # noqa: F401
    from store_sim import CELL_M, ACCESS_REACH_M

# ---- decided by the owner (design doc section 3) ----
NOW_TAU_S = 2.0                  # NOW: EMA time constant            (design doc line 42 / 87)
TRAIL_HALF_LIFE_S = 20.0         # TRAIL: max-hold half-life         (line 43 / 89)
SCALE_MAX_PER_M2 = 0.5           # fixed display scale 0..0.5 persons/m2 (line 42). Display only: values are NOT clipped.
LONG_SNAPSHOT_S = 300.0          # LONG snapshot every 5 min         (line 44)
QUEUE_MEDIAN_FRAMES = 5          # queue = median of the last 5 frames (line 92)
# ---- ASSUMED (placeholders, replace by measurement; design doc line 86) ----
SIGMA_DISPLAY_STAFF_M = 0.75     # ASSUMED display blur, staff view
SIGMA_DISPLAY_SHOPPER_M = 1.5    # ASSUMED display blur, shopper view (P3 only keeps the constant; no shopper kernel yet)
LANE_PAD_M = 0.6                 # ASSUMED lane polygon padding (docs/live_heat_cameras/accuracy_report.md)
SERVICE_WINDOW = 20              # ASSUMED rolling window of service times kept
MIN_SERVICE_SAMPLES = 3          # ASSUMED samples needed before a wait range is shown
KERNEL_REACH_SIGMA = 4.0         # kernel truncated at 4 sigma, then renormalised over walkable cells
_EPS = 1e-12


# ------------------------------------------------------------------ kernel
def sigma_meas(d_m, cfg=None):
    """Position error sigma (m) at ground distance d_m: s0 + s1 * d^2 (NoiseConfig, ASSUMED values 0.10 / 0.002)."""
    cfg = cfg or NoiseConfig()
    d = float(d_m) if d_m is not None and math.isfinite(d_m) else 0.0
    return cfg.pos_s0_m + cfg.pos_s1_m_per_m2 * d * d


def sigma_total(sigma_meas_m, sigma_display_m):
    """sqrt(sigma_meas^2 + sigma_display^2) (design doc line 86)."""
    return math.sqrt(float(sigma_meas_m) ** 2 + float(sigma_display_m) ** 2)


def _axes_m(grid):
    """1-D cell-centre coordinates in metres (grid.ga varies along axis 0, grid.gb along axis 1)."""
    u = float(grid.u)
    return grid.ga[:, 0] / u, grid.gb[0, :] / u


def deposit_kernel(grid, x_m, y_m, sigma_total_m, mass=1.0, _axes=None):
    """Gaussian of width sigma_total_m centred on (x_m, y_m) [metres], as a (nx, ny) array of MASS per cell.
    Truncated at 4 sigma and renormalised over WALKABLE cells only, so it sums to min(mass, 1) (a detection is at
    most one person; mass < 0 -> 0). If no walkable cell lies within reach (point inside a shelf, outside the grid)
    the whole mass snaps to the nearest walkable cell centre. A grid without walkable cells gives zeros."""
    out = np.zeros(grid.walkable.shape)
    m = min(max(float(mass), 0.0), 1.0) if math.isfinite(mass) else 0.0
    if m <= 0.0 or not (math.isfinite(x_m) and math.isfinite(y_m)) or not grid.walkable.any():
        return out
    ca, cb = _axes or _axes_m(grid)
    s = max(float(sigma_total_m), 1e-6)
    R = KERNEL_REACH_SIGMA * s
    ia = np.nonzero(np.abs(ca - x_m) <= R)[0]
    ib = np.nonzero(np.abs(cb - y_m) <= R)[0]
    if len(ia) and len(ib):
        win = np.ix_(ia, ib)
        d2 = (ca[ia][:, None] - x_m) ** 2 + (cb[ib][None, :] - y_m) ** 2
        w = np.where(grid.walkable[win], np.exp(-d2 / (2.0 * s * s)), 0.0)
        tot = w.sum()
        if tot > _EPS:
            out[win] = w * (m / tot)
            return out
    d2 = (ca[:, None] - x_m) ** 2 + (cb[None, :] - y_m) ** 2       # snap: nearest walkable cell
    k = int(np.argmin(np.where(grid.walkable, d2, np.inf)))
    out[np.unravel_index(k, d2.shape)] = m
    return out


# ------------------------------------------------------------------ offline mask
def region_status(fusion, t_now):
    """[(state, weight)] per camera index: 'live' | 'holding' | 'fading' | 'offline' (Fusion.camera_state)."""
    return [fusion.camera_state(k, t_now) for k in range(len(fusion.cams))]


def offline_mask(fusion, t_now, include_uncovered=True):
    """Boolean (nx, ny): True where the owning camera is 'offline' (2 s hold + 3 s fade are over). Cells nobody
    owns (owner < 0, "not covered") are also True unless include_uncovered=False. This is a SEPARATE mask: such
    cells are drawn grey, never as value 0."""
    off = np.array([s == "offline" for s, _ in region_status(fusion, t_now)] + [False], dtype=bool)
    owner = np.asarray(fusion.owner)
    m = off[np.where(owner < 0, len(off) - 1, owner)]
    return (m | (owner < 0)) if include_uncovered else m


# ------------------------------------------------------------------ accumulators
def _xy(p):
    """(x, y) metres from a FusedPoint, a (FusedPoint, weight) pair, or a plain (x, y) pair."""
    if isinstance(p, tuple) and len(p) == 2 and hasattr(p[0], "x"):
        p = p[0]
    if hasattr(p, "x"):
        return float(p.x), float(p.y)
    return float(p[0]), float(p[1])


class LiveHeat:
    """NOW / TRAIL / LONG accumulators on a StoreGrid.

    now, trail : persons/m2 (nx, ny).   long : persons/m2 * s.   observed_s : seconds each cell was observed.
    step() order per call: O = sum of kernels -> NOW -> TRAIL (uses the new NOW) -> LONG.
      NOW   N <- N + a (O - N), a = 1 - exp(-dt / 2 s)
      TRAIL T <- max(T * 2^(-dt / 20 s), N)
      LONG  L <- L + N dt, only in cells that are not offline (and observed_s += dt there)
    Mass of a detection = clip(conf, 0, 1) * weight (the fade weight 1 -> 0 of Fusion.points; approved default 1).
    An empty list therefore decays NOW with the 2 s tau (no snap). Offline cells decay the same way; the caller
    passes offline_mask() so LONG stops counting there.

    cameras_xy (optional): [(x_m, y_m)] per camera index, to get the distance for sigma_meas(d). Without it d = 0
    (sigma_meas = s0, i.e. too narrow far from a camera) - the Kit wiring must pass it."""

    def __init__(self, grid, sigma_display_m=SIGMA_DISPLAY_STAFF_M, snapshot_path=None, cameras_xy=None, cfg=None):
        self.grid = grid
        self.sigma_display_m = float(sigma_display_m)
        self.snapshot_path = snapshot_path
        self.cameras_xy = None if cameras_xy is None else [(float(a), float(b)) for a, b in cameras_xy]
        self.cfg = cfg or NoiseConfig()
        shape = grid.walkable.shape
        self.now = np.zeros(shape)
        self.trail = np.zeros(shape)
        self.long = np.zeros(shape)
        self.observed_s = np.zeros(shape)
        self._cell_area_m2 = (grid.cell / float(grid.u)) ** 2      # 0.25 m2 on the real grid
        self._axes = _axes_m(grid)
        self._day = None
        self._last_snap_t = None

    # ---- the step
    def step(self, points, dt, t_now, offline=None, day_key=None):
        """points = Fusion.points(t_now); dt seconds since the last call; t_now = module clock (s);
        offline = optional bool mask from offline_mask(); day_key = local-day id (e.g. date.today().isoformat(),
        read by the caller): when it changes, LONG resets (local midnight). Nothing is mutated."""
        dt = float(dt) if math.isfinite(dt) and dt > 0 else 0.0
        if day_key is not None:
            if self._day is not None and str(day_key) != self._day:
                self.reset_long()
            self._day = str(day_key)
        if self._last_snap_t is None:
            self._last_snap_t = float(t_now)
        mass = np.zeros(self.now.shape)
        for fp, w in points:
            conf = float(getattr(fp, "conf", 1.0))
            w = float(w)
            if not (math.isfinite(conf) and math.isfinite(w)):
                continue
            x, y = _xy(fp)
            if not (math.isfinite(x) and math.isfinite(y)):
                continue
            sm = sigma_meas(self._distance(fp, x, y), self.cfg)
            mass += deposit_kernel(self.grid, x, y, sigma_total(sm, self.sigma_display_m),
                                   min(max(conf, 0.0), 1.0) * min(max(w, 0.0), 1.0), self._axes)
        O = mass / self._cell_area_m2
        a = 1.0 - math.exp(-dt / NOW_TAU_S)
        self.now += a * (O - self.now)
        np.maximum(self.trail * 2.0 ** (-dt / TRAIL_HALF_LIFE_S), self.now, out=self.trail)
        seen = np.ones(self.now.shape, bool) if offline is None else ~np.asarray(offline, bool)
        self.long += np.where(seen, self.now * dt, 0.0)
        self.observed_s += np.where(seen, dt, 0.0)

    def _distance(self, fp, x, y):
        k = getattr(fp, "camera", None)
        if self.cameras_xy is None or k is None or not (0 <= int(k) < len(self.cameras_xy)):
            return 0.0
        cx, cy = self.cameras_xy[int(k)]
        return math.hypot(x - cx, y - cy)

    # ---- LONG
    def long_mean(self):
        """Mean persons/m2 over the seconds each cell was observed (0 where it never was: see observed_s)."""
        return np.where(self.observed_s > 0, self.long / np.maximum(self.observed_s, _EPS), 0.0)

    def reset_long(self):
        self.long[:] = 0.0
        self.observed_s[:] = 0.0

    def snapshot_due(self, t_now):
        """True once LONG_SNAPSHOT_S module-clock seconds passed since the last save (or since the first call)."""
        if not self.snapshot_path:
            return False
        if self._last_snap_t is None:
            self._last_snap_t = float(t_now)
            return False
        return float(t_now) - self._last_snap_t >= LONG_SNAPSHOT_S - 1e-9

    def save_snapshot(self, t_now=None, path=None):
        """Atomic npz write (temp file + os.replace). Returns the path or None when no path is configured."""
        path = path or self.snapshot_path
        if not path:
            return None
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            np.savez(f, long=self.long, observed_s=self.observed_s, day=np.array(self._day or ""))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        if t_now is not None:
            self._last_snap_t = float(t_now)
        return path

    def load_snapshot(self, path=None, day_key=None):
        """Restore LONG. False (and LONG untouched) when the file is missing / unreadable / another grid shape /
        another day than day_key. Never raises on a bad file."""
        path = path or self.snapshot_path
        if not path or not os.path.isfile(path):
            return False
        try:
            with np.load(path, allow_pickle=False) as z:
                lg, ob, day = z["long"], z["observed_s"], str(z["day"])
        except Exception:
            return False
        if lg.shape != self.long.shape or ob.shape != self.long.shape or not (np.isfinite(lg).all() and np.isfinite(ob).all()):
            return False
        if day_key is not None and day != str(day_key):
            return False
        self.long, self.observed_s = lg.astype(float), ob.astype(float)
        self._day = day or (None if day_key is None else str(day_key))
        return True


# ------------------------------------------------------------------ counters
def lane_polygon(checkout, units_per_m, pad_m=LANE_PAD_M):
    """Lane polygon in METRES: bounding box of the checkout's slot points (stage units) padded by pad_m, as 4
    corners. Same definition as docs/live_heat_cameras/accuracy_report.md."""
    pts = np.asarray(checkout.slot_points, float) / float(units_per_m)
    x0, y0 = pts.min(0) - pad_m
    x1, y1 = pts.max(0) + pad_m
    return [(float(x0), float(y0)), (float(x1), float(y0)), (float(x1), float(y1)), (float(x0), float(y1))]


def zone_rect(rect, units_per_m, reach_m=ACCESS_REACH_M):
    """Fixture / destination rect (stage units) -> metres rect (x0, y0, x1, y1) grown by reach_m on every side
    (same rule as store_sim cells_near). Inclusive at the boundary."""
    u = float(units_per_m)
    return (rect[0] / u - reach_m, rect[1] / u - reach_m, rect[2] / u + reach_m, rect[3] / u + reach_m)


def count_in_rect(points, rect):
    """Number of points inside rect (x0, y0, x1, y1) metres, boundary included. A point in two overlapping zones
    counts in each. Track ids are never used."""
    x0, y0, x1, y1 = rect
    n = 0
    for p in points:
        x, y = _xy(p)
        if math.isfinite(x) and math.isfinite(y) and x0 <= x <= x1 and y0 <= y <= y1:
            n += 1
    return n


def count_in_polygon(points, polygon):
    """Points inside a simple polygon [(x, y)...] (ray casting; boundary counts as inside)."""
    n = 0
    for p in points:
        x, y = _xy(p)
        if math.isfinite(x) and math.isfinite(y) and _inside(x, y, polygon):
            n += 1
    return n


def _inside(x, y, poly):
    inside = False
    for k in range(len(poly)):
        (ax, ay), (bx, by) = poly[k], poly[(k + 1) % len(poly)]
        if (min(ax, bx) - _EPS <= x <= max(ax, bx) + _EPS and min(ay, by) - _EPS <= y <= max(ay, by) + _EPS
                and abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) <= 1e-9 * (1 + abs(bx - ax) + abs(by - ay))):
            return True                                           # on an edge
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def total_in_store(points):
    """Everyone accepted by fusion (all points in the list; no ids, no weights)."""
    return len(points)


class QueueCounter:
    """Queue length of one lane = median of the last QUEUE_MEDIAN_FRAMES per-frame counts (fewer frames: median of
    those available; an even number of frames can give x.5). Call update() once per camera frame. count() is None
    while the lane is offline (never 0) or before the first frame."""

    def __init__(self, polygon):
        self.polygon = list(polygon)
        self._frames = collections.deque(maxlen=QUEUE_MEDIAN_FRAMES)
        self._offline = False

    def update(self, points, offline=False):
        """points = accepted points of this frame ((x, y), FusedPoint or (FusedPoint, w)); offline = lane region
        is offline (history is cleared so stale counts never return)."""
        if offline:
            self._offline = True
            self._frames.clear()
            return
        self._offline = False
        self._frames.append(count_in_polygon(points, self.polygon))

    def count(self):
        if self._offline or not self._frames:
            return None
        return float(np.median(list(self._frames)))


class ServiceTime:
    """Rolling median of observed service (pay) times in seconds. In the simulation the caller feeds the true pay
    time (PAY_S): the wait is SIMULATED."""

    def __init__(self, window=SERVICE_WINDOW, min_samples=MIN_SERVICE_SAMPLES):
        self._v = collections.deque(maxlen=window)
        self.min_samples = min_samples

    def add(self, seconds):
        s = float(seconds)
        if math.isfinite(s) and s > 0:
            self._v.append(s)

    def median(self):
        return float(np.median(list(self._v))) if len(self._v) >= self.min_samples else None

    def wait_range(self, queue):
        """(low, high) seconds = (queue - 1) and (queue + 1) times the median service time (low >= 0); None until
        enough samples or when queue is None (offline)."""
        m = self.median()
        if m is None or queue is None or not math.isfinite(queue):
            return None
        return (max(queue - 1.0, 0.0) * m, max(queue + 1.0, 0.0) * m)
