"""Live NOW glow + short TRAIL for the 3D twin (design doc docs/LIVE_HEATMAP_DESIGN.md, phase P4). Pure Python + numpy:
no omni / pxr / carb, unit tested (tests/test_live_glow.py). The Kit side (dt_heatmap.py) only draws what is decided here.

Everything is SIMULATION: the positions come from the simulated CCTV chain (cctv_sim -> Fusion -> LiveHeat), never from
real cameras.

Idea. The floor heat texture (a 90 s decaying average, percentile-normalised) cannot show "who is here NOW": a lone
shopper adds almost nothing to it. So every shopper slot gets a few soft glow discs on a FIXED absolute scale
(0..SCALE_MAX_PER_M2 = 0.5 persons/m2, the colours of store_sim.HEAT_STOPS):
  * NOW   one disc under the reported position. Its colour level comes from LiveHeat.now sampled at that position
          (a lone shopper = yellow-green, a group = orange / red). One pre-built disc per level, only the visible one is
          shown, so no material is ever re-bound.
  * TRAIL a few ghost discs at TRAIL_AGES_S seconds ago along the reported path, fading from yellow-green to
          blue / transparent over ~TRAIL_SPAN_S seconds. Ghost k always has the same age, so its look is fixed too.
"""

import bisect
import collections
import math

import numpy as np

try:
    from . import cctv_layout, cctv_sim, live_heat
    from .live_heat import SCALE_MAX_PER_M2, TRAIL_HALF_LIFE_S
    from .store_sim import heat_color, _gauss_blur, _heat_colors, _smoothstep, _upsample, CELL_M
except ImportError:  # imported as a top-level module (offline scripts / tests)
    import cctv_layout
    import cctv_sim
    import live_heat
    from live_heat import SCALE_MAX_PER_M2, TRAIL_HALF_LIFE_S
    from store_sim import heat_color, _gauss_blur, _heat_colors, _smoothstep, _upsample, CELL_M

# ---- look (ASSUMED / tunable, checked with scripts/preview_live_glow.py, not yet seen in Isaac Sim) ----
NOW_LEVEL_VALUES = (0.28, 0.38, 0.48)      # persons/m2 each pre-built NOW disc stands for (green-yellow / yellow / orange)
NOW_LEVEL_EDGES = (0.25, 0.35)             # LiveHeat.now at the shopper: < edge[0] -> level 0 (a lone, moving shopper), < edge[1] -> 1, else 2
NOW_MIN_PER_M2 = 0.04                      # below this no NOW disc (nobody there / still fading in)
NOW_HYSTERESIS = 0.15                      # relative margin before a disc changes level (no flicker at an edge)
LONE_PEAK_PER_M2 = 0.28                    # NOW value of one lone shopper: 1 person / (2 pi sigma^2), sigma ~0.75 m
# ======================================================================================================================
# TRAIL LENGTH - change this one number (seconds) to make the trail behind every shopper shorter or longer; restart the
# extension afterwards. The ghost discs keep their relative spacing (8 ghosts, the design of a 20 s trail scaled to this
# length) and the trail has faded to nothing at exactly this age. Original value: 20.0.
# Check what is in use: live_glow.TRAIL_LENGTH_S / TRAIL_AGES_S, the "[dt_heatmap] live ... trail" log line at start, and
# the legend of the Store Insights window ("trail ~8 s").
# ======================================================================================================================
TRAIL_LENGTH_S = 1
_TRAIL_DESIGN_AGES_S = (1.5, 3.0, 4.5, 6.5, 8.5, 11.0, 14.0, 17.0)    # ghost ages of the original 20 s trail (s ago)
_TRAIL_DESIGN_SPAN_S = 20.0
if not TRAIL_LENGTH_S > 0.0:
    raise ValueError(f"TRAIL_LENGTH_S must be > 0, got {TRAIL_LENGTH_S!r}")
TRAIL_AGES_S = tuple(round(a * TRAIL_LENGTH_S / _TRAIL_DESIGN_SPAN_S, 3) for a in _TRAIL_DESIGN_AGES_S)   # ghost ages (s ago)
TRAIL_SPAN_S = float(TRAIL_LENGTH_S)       # trail is gone after this
TRAIL_MIN_SEP_M = 0.45                     # ghost closer than this to the shopper / the previous ghost is hidden
TRAIL_MAX_GAP_S = 1.5                      # no ghost where the path has a hole (no detection) longer than this
HISTORY_DT_S = 0.2                         # one history sample per camera frame
NOW_RADIUS_M = 1.25
# COMET trail: one tapered ribbon per age interval instead of separate discs. Same ages / fade values / span as the ghosts
# (TRAIL_AGES_S, trail_value, TRAIL_SPAN_S): the ribbon runs from the shopper (age 0) to TRAIL_SPAN_S, one piece per
# interval, each piece with its own look (colour + opacity fade from its start value to its end value along the piece).
COMET_AGES_S = (0.0,) + TRAIL_AGES_S + (TRAIL_SPAN_S,)
COMET_SUBDIV = 3                           # cross sections per piece - 1 (so a piece bends with the path)
COMET_HEAD_HALF_WIDTH_M = 0.35             # half width at the shopper, tapering linearly to the tail
COMET_TAIL_HALF_WIDTH_M = 0.04
COMET_MIN_LEN_M = 0.15                     # a piece shorter than this (standing still) is hidden
GHOST_RADIUS_M = 0.6
ALPHA_MAX = 0.80
ALPHA_RAMP = (0.015, 0.16)                 # persons/m2: opacity ramps up smoothly between these
ASSOC_RADIUS_M = 2.0                       # reported point this close to a shopper belongs to them
TEX_SIZE = 48


# ------------------------------------------------------------------ fixed-scale value -> colour / opacity
def fixed_scale_t(value_per_m2):
    """persons/m2 -> 0..1 on the FIXED scale 0..SCALE_MAX_PER_M2 (values above are clamped for display only)."""
    v = float(value_per_m2)
    if not math.isfinite(v):
        return 0.0
    return min(max(v / SCALE_MAX_PER_M2, 0.0), 1.0)


def glow_color(value_per_m2):
    """(r, g, b) 0..1 from the existing HEAT_STOPS ramp at the fixed scale."""
    return heat_color(fixed_scale_t(value_per_m2))


def glow_alpha(value_per_m2):
    """Peak opacity (0..ALPHA_MAX) of a glow at this value: smoothstep over ALPHA_RAMP, 0 for nothing."""
    lo, hi = ALPHA_RAMP
    x = min(max((float(value_per_m2) - lo) / (hi - lo), 0.0), 1.0) if math.isfinite(value_per_m2) else 0.0
    return ALPHA_MAX * x * x * (3.0 - 2.0 * x)


def trail_value(age_s, peak=LONE_PEAK_PER_M2):
    """Value a trail ghost of this age stands for: the lone-shopper peak, halving every TRAIL_HALF_LIFE_S (as
    LiveHeat.trail does) and tapering linearly to 0 at TRAIL_SPAN_S so the trail really ends."""
    a = float(age_s)
    if not math.isfinite(a) or a < 0:
        a = 0.0
    if a >= TRAIL_SPAN_S:
        return 0.0
    return float(peak) * 2.0 ** (-a / TRAIL_HALF_LIFE_S) * (1.0 - a / TRAIL_SPAN_S)


def now_level(value_per_m2, prev=-1):
    """NOW disc to show for LiveHeat.now at the shopper: -1 none, else 0..len(NOW_LEVEL_VALUES)-1. `prev` (the level
    shown last frame) adds hysteresis: a level is only left when the value is NOW_HYSTERESIS beyond its edge."""
    v = float(value_per_m2)
    if not math.isfinite(v) or v < NOW_MIN_PER_M2 * (1.0 - NOW_HYSTERESIS if prev >= 0 else 1.0):
        return -1
    raw = sum(v >= e for e in NOW_LEVEL_EDGES)
    if prev >= 0 and raw != prev:
        edge = NOW_LEVEL_EDGES[min(raw, prev)]       # edge k separates level k and k + 1
        if abs(v - edge) < NOW_HYSTERESIS * edge:
            return prev
    return raw


# ------------------------------------------------------------------ textures (one small shared texture per look)
def radial_profile(n=TEX_SIZE):
    """(n, n) float 0..1: soft disc, 1 in the middle, smooth to 0 at the border (1 - r^2)^1.5, 0 outside."""
    c = (n - 1) / 2.0
    y, x = np.mgrid[0:n, 0:n]
    r2 = ((x - c) ** 2 + (y - c) ** 2) / (c + 0.5) ** 2
    return np.clip(1.0 - r2, 0.0, None) ** 1.5


def glow_texture(value_per_m2, n=TEX_SIZE):
    """uint8 (n, n, 4) RGBA of a glow disc for this value on the fixed scale (colour from the ramp, alpha = radial
    profile * glow_alpha). White is not used: the colour is the same in every pixel, only alpha is soft."""
    r, g, b = glow_color(value_per_m2)
    a = radial_profile(n) * glow_alpha(value_per_m2)
    out = np.empty((n, n, 4), np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = round(r * 255), round(g * 255), round(b * 255)
    out[..., 3] = np.clip(np.rint(a * 255), 0, 255).astype(np.uint8)
    return out


def look_values():
    """Values of every pre-built look, in a fixed order: the NOW levels, then one per ghost age."""
    return list(NOW_LEVEL_VALUES) + [trail_value(a) for a in TRAIL_AGES_S]


# ------------------------------------------------------------------ organic floor heat under the shoppers
FLOOR_PX_PER_CELL = 2            # image resolution: 2 px per 0.5 m cell (25 cm per pixel) - cheap enough for ~4 Hz
FLOOR_BLUR_M = 0.9               # smoothing of the live field over the walkable floor (blobs follow aisles, not circles)
FLOOR_EDGE_M = 0.2               # soft edge where the floor meets fixtures / walls
FLOOR_NOISE_AMOUNT = 0.35        # +- relative variation of the heat: irregular, patchy blobs instead of perfect gaussians
FLOOR_NOISE_SIGMA_CELLS = 1.6    # size of that patchiness (in 0.5 m cells)
FLOOR_NOISE_SEED = 7
FLOOR_GAIN = 1.7                 # display gain on the fixed scale (blurring lowers a lone shopper's peak; 1 = unscaled)


def _floor_cache(grid, px_per_cell):
    """Per grid, once: walkable mask (image orientation), its pixel version + soft edge, and the static noise factor."""
    key = (px_per_cell, FLOOR_EDGE_M, FLOOR_NOISE_AMOUNT, FLOOR_NOISE_SIGMA_CELLS, FLOOR_NOISE_SEED)
    c = getattr(grid, "_live_floor_cache", None)
    if c is not None and c[0] == key:
        return c[1:]
    walk = grid.walkable.T[::-1, :].astype(np.float64)
    walk_px = np.kron(walk, np.ones((px_per_cell, px_per_cell))) > 0.5
    inside = _smoothstep(0.35, 0.75, _gauss_blur(walk_px.astype(np.float64), FLOOR_EDGE_M / (CELL_M / px_per_cell)))
    rng = np.random.default_rng(FLOOR_NOISE_SEED)
    n = _gauss_blur(rng.random(walk.shape), FLOOR_NOISE_SIGMA_CELLS)
    n = (n - n.min()) / max(float(n.max() - n.min()), 1e-9)               # 0..1, smooth
    factor = 1.0 + FLOOR_NOISE_AMOUNT * (2.0 * n - 1.0)
    grid._live_floor_cache = (key, walk, walk_px, inside, factor)
    return walk, walk_px, inside, factor


def live_floor_image(grid, field, px_per_cell=FLOOR_PX_PER_CELL, blur_m=FLOOR_BLUR_M):
    """Live occupancy field (persons/m2 per grid cell, e.g. LiveHeat.trail) -> RGBA uint8 floor image, north up, covering
    the grid bounds. FIXED scale (0..SCALE_MAX_PER_M2, like the glow discs - a quiet store stays cool), blurred only over
    walkable floor so the heat follows the aisles and stops at fixtures, modulated by smooth static noise so the blobs
    are irregular. Transparent where nothing happened. Pure numpy."""
    walk, walk_px, inside, factor = _floor_cache(grid, px_per_cell)
    h = np.where(grid.walkable, field, 0.0).T[::-1, :]
    sigma = blur_m / CELL_M
    t = _gauss_blur(h, sigma) / np.maximum(_gauss_blur(walk, sigma), 1e-6)
    t = _upsample(t * factor, px_per_cell)
    t = np.clip(FLOOR_GAIN * t / SCALE_MAX_PER_M2, 0.0, 1.0)
    lo, hi = (v / SCALE_MAX_PER_M2 for v in ALPHA_RAMP)
    alpha = ALPHA_MAX * _smoothstep(lo, hi, t) * inside
    rgba = np.empty(t.shape + (4,), np.uint8)
    rgba[..., :3] = np.round(_heat_colors(t) * 255.0)
    rgba[..., 3] = np.round(alpha * 255.0)
    return rgba


def comet_half_width(age_s):
    """Half width (m) of the comet at this age: wide at the shopper, a thin tip at TRAIL_SPAN_S."""
    f = min(max(float(age_s) / TRAIL_SPAN_S, 0.0), 1.0)
    return COMET_TAIL_HALF_WIDTH_M + (COMET_HEAD_HALF_WIDTH_M - COMET_TAIL_HALF_WIDTH_M) * (1.0 - f)


def comet_look_values():
    """[(start value, end value)] per comet piece (len(COMET_AGES_S) - 1): what trail_value says at its two ends."""
    return [(trail_value(a0), trail_value(a1)) for a0, a1 in zip(COMET_AGES_S[:-1], COMET_AGES_S[1:])]


def comet_texture(v0, v1, nu=32, nv=16):
    """uint8 (nv, nu, 4) RGBA of one comet piece. Column x runs along the path from the head end (value v0) to the tail
    end (value v1); colour and opacity follow the fixed-scale ramp per column, opacity is soft across the width."""
    out = np.zeros((nv, nu, 4), np.uint8)
    vy = (np.arange(nv) + 0.5) / nv * 2.0 - 1.0
    across = np.clip(1.0 - vy * vy, 0.0, None) ** 1.5
    for x in range(nu):
        v = float(v0) + (float(v1) - float(v0)) * (x + 0.5) / nu
        r, g, b = glow_color(v)
        out[:, x, 0], out[:, x, 1], out[:, x, 2] = round(r * 255), round(g * 255), round(b * 255)
        out[:, x, 3] = np.clip(np.rint(across * glow_alpha(v) * 255), 0, 255).astype(np.uint8)
    return out


def comet_geometry(points, half_widths):
    """Ribbon edges along a path. points: [(x, y) or None]; half_widths: same length. Returns [((lx, ly), (rx, ry)) or
    None]: the left / right edge point at every path point, perpendicular to the local direction (neighbours; one-sided
    at the ends). None where the point is None or the direction is unknown (all neighbours on the same spot)."""
    n = len(points)
    out = []
    for i in range(n):
        p = points[i]
        if p is None:
            out.append(None)
            continue
        a = next((points[j] for j in range(i - 1, max(i - 3, -1), -1) if points[j] is not None), None)
        b = next((points[j] for j in range(i + 1, min(i + 3, n)) if points[j] is not None), None)
        a, b = (a if a is not None else p), (b if b is not None else p)
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy)
        if d < 1e-6:
            out.append(None)
            continue
        nx, ny = -dy / d, dx / d
        w = float(half_widths[i])
        out.append(((p[0] + nx * w, p[1] + ny * w), (p[0] - nx * w, p[1] - ny * w)))
    return out


# ------------------------------------------------------------------ association + sampling
def nearest_point(points, x, y, radius=ASSOC_RADIUS_M):
    """(x, y) of the reported point nearest to (x, y) within radius [m], else None. points: [(FusedPoint, weight)],
    FusedPoint or (x, y) pairs. Weights are ignored here (the fade weight already scales LiveHeat)."""
    best, bd = None, radius * radius
    for p in points:
        if isinstance(p, tuple) and len(p) == 2 and hasattr(p[0], "x"):
            p = p[0]
        px, py = (p.x, p.y) if hasattr(p, "x") else (p[0], p[1])
        d = (px - x) ** 2 + (py - y) ** 2
        if d <= bd:
            best, bd = (float(px), float(py)), d
    return best


def sample_grid(grid, arr, x_m, y_m):
    """arr[i, j] of the cell under (x_m, y_m) (metres); 0 outside the grid."""
    u = float(grid.u)
    i = int(math.floor((x_m * u - grid.b[0]) / grid.cell))
    j = int(math.floor((y_m * u - grid.b[1]) / grid.cell))
    if 0 <= i < arr.shape[0] and 0 <= j < arr.shape[1]:
        return float(arr[i, j])
    return 0.0


class TrailHistory:
    """Recent reported positions of ONE shopper slot: (t, x, y), at most one per HISTORY_DT_S, kept TRAIL_SPAN_S."""

    def __init__(self):
        self.t, self.x, self.y = collections.deque(), collections.deque(), collections.deque()

    def clear(self):
        self.t.clear(); self.x.clear(); self.y.clear()

    def push(self, t, x, y):
        if self.t and t < self.t[-1]:
            self.clear()                 # the clock went back (restart): never mix old and new
        if self.t and t - self.t[-1] < HISTORY_DT_S - 1e-9:
            return
        self.t.append(float(t)); self.x.append(float(x)); self.y.append(float(y))
        while self.t and t - self.t[0] > TRAIL_SPAN_S + 1.0:
            self.t.popleft(); self.x.popleft(); self.y.popleft()

    def at(self, t_query):
        """Position at t_query by linear interpolation, or None before the first sample, after the last one, or
        inside a gap longer than TRAIL_MAX_GAP_S."""
        if not self.t or t_query < self.t[0] or t_query > self.t[-1]:
            return None
        k = bisect.bisect_left(self.t, t_query)
        if self.t[k] == t_query:
            return self.x[k], self.y[k]
        t0, t1 = self.t[k - 1], self.t[k]
        if t1 - t0 > TRAIL_MAX_GAP_S:
            return None
        f = (t_query - t0) / (t1 - t0)
        return self.x[k - 1] + f * (self.x[k] - self.x[k - 1]), self.y[k - 1] + f * (self.y[k] - self.y[k - 1])

    def ghosts(self, t_now, now_xy, ages=TRAIL_AGES_S, min_sep=TRAIL_MIN_SEP_M):
        """[(x, y) or None] per age: where the shopper was `age` s ago. None when unknown, or when closer than
        min_sep to the shopper (now_xy) or to the previous shown ghost (standing still must not stack discs)."""
        out, last = [], now_xy
        for a in ages:
            p = self.at(t_now - a)
            if p is not None and last is not None and math.hypot(p[0] - last[0], p[1] - last[1]) < min_sep:
                p = None
            if p is not None:
                last = p
            out.append(p)
        return out


def _comet_fine_ages():
    """Ages of every ribbon cross section: COMET_SUBDIV + 1 per piece, the end of one piece = the start of the next."""
    ages = []
    for a0, a1 in zip(COMET_AGES_S[:-1], COMET_AGES_S[1:]):
        for k in range(COMET_SUBDIV):
            ages.append(a0 + (a1 - a0) * k / COMET_SUBDIV)
    ages.append(COMET_AGES_S[-1])
    return ages


def comet_pieces(hist, t_now, now_xy):
    """Comet ribbon of one shopper: a list per COMET_AGES_S interval of COMET_SUBDIV + 1 edge pairs
    [((lx, ly), (rx, ry)), ...], or None for a piece that is not drawn (unknown path / gap / standing still)."""
    n_piece = len(COMET_AGES_S) - 1
    if now_xy is None:
        return [None] * n_piece
    ages = _comet_fine_ages()
    pts = [tuple(now_xy) if a == 0.0 else hist.at(t_now - a) for a in ages]
    geo = comet_geometry(pts, [comet_half_width(a) for a in ages])
    out = []
    for s in range(n_piece):
        i0 = s * COMET_SUBDIV
        sl_pts, sl_geo = pts[i0:i0 + COMET_SUBDIV + 1], geo[i0:i0 + COMET_SUBDIV + 1]
        if any(g is None for g in sl_geo):
            out.append(None)
            continue
        length = sum(math.hypot(sl_pts[j + 1][0] - sl_pts[j][0], sl_pts[j + 1][1] - sl_pts[j][1])
                     for j in range(COMET_SUBDIV))
        out.append(None if length < COMET_MIN_LEN_M else sl_geo)
    return out


# ------------------------------------------------------------------ the whole chain, pure (no Kit)
LIVE_STEP_S = 0.1                 # LiveHeat.step cadence (it costs ~2.6 ms for 30 points; 10 Hz is plenty for tau = 2 s)
OFFLINE_MASK_S = 1.0              # offline mask refresh


class SlotState:
    """What to draw for one shopper slot. xy: reported position in metres or None (nobody reported near this slot);
    level: NOW disc 0..2 or -1; ghosts: [(x, y) or None] per TRAIL_AGES_S entry."""
    __slots__ = ("xy", "level", "ghosts", "value", "comet")

    def __init__(self, xy, level, ghosts, value, comet=None):
        self.xy, self.level, self.ghosts, self.value, self.comet = xy, level, ghosts, value, comet


class LiveChain:
    """Simulated CCTV chain (CctvSimulator -> Fusion -> LiveHeat) fed from the ShopSim customers, plus per-slot trail
    history. Pure Python: construct once per store layout, call update(customers, dt) every frame, then states().
    Needs a grid in cm (units_per_m == 100, like cctv_layout). Every number is SIMULATED."""

    def __init__(self, grid, mode="PERFECT", occluders=None, cfg=None):
        if abs(float(grid.u) - 100.0) > 0.01:
            raise ValueError("live chain needs a stage in centimetres (units_per_m = 100)")
        self.grid = grid
        self.cams = cctv_layout.make_cameras()
        occ = cctv_layout.load_occluders() if occluders is None else occluders
        self.n_occluders = len(occ)
        self.sim = cctv_sim.CctvSimulator(self.cams, occ, cctv_sim.REALISTIC if str(mode).upper() == "REALISTIC"
                                          else cctv_sim.PERFECT, cfg=cfg)
        self.owner = cctv_layout.compute_ownership(self.cams, grid, self.sim.maps)
        self.fusion = cctv_sim.Fusion(self.cams, self.owner, (grid.b[0] / 100.0, grid.b[1] / 100.0), grid.cell / 100.0)
        self.heat = live_heat.LiveHeat(grid, cameras_xy=[(c.pos[0], c.pos[1]) for c in self.cams])
        self.t = 0.0
        self._last_cap = -1e18
        self._acc = 0.0
        self._last_mask = -1e18
        self._mask = None
        self._pts = []
        self._hist, self._level = {}, {}      # per customer id

    @property
    def mode(self):
        return self.sim.mode

    def update(self, customers, dt):
        """Advance the simulated clock by dt, capture / deliver camera frames, step LiveHeat. customers: ShopSim
        customers (.id, .pos in stage units); only READ."""
        dt = float(dt) if dt == dt and dt > 0 else 0.0
        self.t += dt
        self._acc += dt
        if self.t - self._last_cap >= self.sim.cfg.frame_dt_s - 1e-9:
            self._last_cap = self.t
            self.sim.capture(self.t, [(c.id, c.pos[0] / 100.0, c.pos[1] / 100.0) for c in customers])
        for fr in self.sim.deliver(self.t):
            self.fusion.ingest(fr)
        self._pts = self.fusion.points(self.t)
        if self._acc >= LIVE_STEP_S:
            if self.t - self._last_mask >= OFFLINE_MASK_S:
                self._last_mask = self.t
                self._mask = live_heat.offline_mask(self.fusion, self.t)
            self.heat.step(self._pts, self._acc, self.t, offline=self._mask)
            self._acc = 0.0

    def states(self, customers):
        """[SlotState] per customer (same order). Call after update(). History and NOW level are kept per customer id, so
        a shopper keeps their trail when others enter or leave the store (the list changes length during a day)."""
        live = {c.id for c in customers}
        for cid in [k for k in self._hist if k not in live]:
            del self._hist[cid]
            self._level.pop(cid, None)
        out = []
        for c in customers:
            hist = self._hist.get(c.id)
            if hist is None:
                hist = self._hist[c.id] = TrailHistory()
            xy = nearest_point(self._pts, c.pos[0] / 100.0, c.pos[1] / 100.0)
            value, level = 0.0, -1
            if xy is not None:
                hist.push(self.t, xy[0], xy[1])
                value = sample_grid(self.grid, self.heat.now, xy[0], xy[1])
                level = now_level(value, self._level.get(c.id, -1))
            self._level[c.id] = level
            out.append(SlotState(xy, level, hist.ghosts(self.t, xy), value, comet_pieces(hist, self.t, xy)))
        return out
