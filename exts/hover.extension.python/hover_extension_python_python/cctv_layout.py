"""APPROVED virtual-CCTV layout: the 9 cameras (C1-C12 without C4, C6, C8), their ASSUMED specs, and the occlusion / ownership helpers.
Pure Python + numpy (no omni / pxr). Store frame = floor metres (stage cm / 100), Z up, floor Z = 0.

Owner approved this layout (12 cameras incl. C1 east wall, ~0.2 % blind floor shown as "not covered",
checkout counter height 2.35 m kept and flagged). Positions are a SIMULATION proposal - no real cameras exist.
The USD reader that produced the occluder cache lives in scripts/preview_cctv_cameras.py (needs pxr); it writes
data/cctv_occluders.json, which `load_occluders()` reads so tests / the simulator never need the stage.
"""

import json
import math
import os

import numpy as np

try:
    from . import cctv_cam, paths
except ImportError:  # imported as a top-level module (offline scripts / tests)
    import cctv_cam
    import paths

# ======================================================================================================
# APPROVED CAMERAS: (name, x_m, y_m, mount_height_m, yaw_deg [CCW from +X seen from above], pitch_deg [down])
# 4.5 m and 30 deg are ASSUMED (owner gave no real specs). "wall" = edge of the walkable area, "ceiling" = interior
# point on a 4 m grid off every fixture row (the building is 9 m high: a pole / truss / cable is needed).
# C1 sits above the east wall-fridge row (fixture top 2.0-2.3 m, camera at 4.5 m).
# ======================================================================================================
CAMERAS = [
    ("C1 east wall",        18.5,  -4.6, 4.5, 150.0, 30.0),   # wall (above the east fridge row - flagged, approved)
    ("C2 west-south",      -16.5, -14.6, 4.5,  40.0, 30.0),   # ceiling
    ("C3 north-west wall", -16.5,  11.9, 4.5, 310.0, 30.0),   # wall
    # C4 south-east wall (15.5, -20.6) REMOVED by the owner. Ids are NOT renumbered.
    ("C5 centre-east",       7.5,  -2.6, 4.5,  90.0, 30.0),   # ceiling
    # C6 south-centre (-0.5, -18.6) REMOVED by the owner: its view rendered black in Isaac Sim. Ids are NOT renumbered.
    ("C7 west-middle",     -16.5,  -2.6, 4.5,  50.0, 30.0),   # ceiling
    # C8 south-west wall (-8.5, -20.6) REMOVED by the owner. Ids are NOT renumbered.
    ("C9 centre-north",      3.5,   5.4, 4.5, 290.0, 30.0),   # ceiling
    ("C10 west-north",     -16.5,   5.4, 4.5, 310.0, 30.0),   # ceiling
    ("C11 centre-south",     3.5,  -6.6, 4.5,   0.0, 30.0),   # ceiling
    ("C12 centre",           3.5,  -2.6, 4.5,  70.0, 30.0),   # ceiling
]

# ---- ASSUMED specs shared by every camera (cctv_cam defaults: 4.5 m, 30 deg, 90 deg hFOV, 1920x1080) ----
MAX_RANGE_M = 18.0        # owner accepted: 3 px of foot error = ~0.4 m at 18 m
MIN_RANGE_M = 1.0
OCCLUDER_STEP_M = 0.25    # raster step of the occluder height maps
LOS_SAMPLES = 100         # points along a camera -> target ray
LOS_IGNORE_M = 0.7        # samples this close to the target are skipped (a person stands NEXT to the shelf)
MOUNT_PAD_M = 0.3

OCCLUDER_CACHE = os.path.join(paths.REPO_ROOT, "data", "cctv_occluders.json")


def make_cameras(layout=None):
    """VirtualCamera objects (nominal calibration) for the approved layout."""
    return [cctv_cam.VirtualCamera(x, y, h, yaw, pitch, name=n) for n, x, y, h, yaw, pitch in (layout or CAMERAS)]


# ------------------------------------------------------------------ occluders (rectangles + real heights)
# An occluder = (path, kind, (x0, y0, x1, y1) metres, z_lo_m, z_hi_m); z above the floor. Solid axis-aligned box.
def save_occluders(occ, path=OCCLUDER_CACHE, source=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"source": source, "units": "m, z above floor",
                   "occluders": [[p, k, list(r), lo, hi] for p, k, r, lo, hi in occ]}, f, indent=0)


def load_occluders(path=OCCLUDER_CACHE):
    """Cached occluders read from the stage by scripts/preview_cctv_cameras.py; [] if the cache does not exist."""
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    return [(p, k, tuple(r), lo, hi) for p, k, r, lo, hi in d["occluders"]]


def occluder_maps(occ, bounds_m, step=OCCLUDER_STEP_M):
    """Rasters of occluder top / bottom heights (top = -1 where nothing stands). -> (top, bot, x0, y0, step)."""
    x0, y0, x1, y1 = bounds_m
    nx, ny = int(math.ceil((x1 - x0) / step)), int(math.ceil((y1 - y0) / step))
    top = np.full((nx, ny), -1.0)
    bot = np.full((nx, ny), 99.0)
    for _, _, (a, b, c, d), lo, hi in occ:
        i0, i1 = max(0, int((a - x0) / step)), min(nx, int(math.ceil((c - x0) / step)))
        j0, j1 = max(0, int((b - y0) / step)), min(ny, int(math.ceil((d - y0) / step)))
        top[i0:i1, j0:j1] = np.maximum(top[i0:i1, j0:j1], hi)
        bot[i0:i1, j0:j1] = np.minimum(bot[i0:i1, j0:j1], lo)
    return top, bot, x0, y0, step


def line_of_sight(cpos, px, py, z_target, maps, ignore_m=LOS_IGNORE_M, n=LOS_SAMPLES):
    """True where the straight ray camera -> (px, py, z_target) is NOT blocked by an occluder box (blocked = ray
    height between the box's bottom and top). px, py, z_target are arrays of equal shape (or z scalar).
    Limits: straight rays, point targets, no people-hide-people, 0.25 m raster."""
    top, bot, x0, y0, step = maps
    px, py = np.asarray(px, float), np.asarray(py, float)
    zt = np.broadcast_to(np.asarray(z_target, float), px.shape)
    shape = px.shape
    px, py, zt = px.ravel(), py.ravel(), zt.ravel()
    if px.size == 0:
        return np.ones(shape, bool)
    d = np.hypot(px - cpos[0], py - cpos[1])
    s = np.linspace(0.02, 0.98, n)[:, None]                  # (n, 1) x (N,) -> (n, N): one numpy pass, no Python loop
    x = cpos[0] + s * (px - cpos[0])
    y = cpos[1] + s * (py - cpos[1])
    z = cpos[2] + s * (zt - cpos[2])
    i = np.clip(((x - x0) / step).astype(int), 0, top.shape[0] - 1)
    j = np.clip(((y - y0) / step).astype(int), 0, top.shape[1] - 1)
    far = (1 - s) * d > ignore_m
    blocked = far & (top[i, j] >= z) & (bot[i, j] <= z)
    return (~blocked.any(0)).reshape(shape)


def visible_bottom(cpos, X, Y, maps):
    """Lowest body height (m) whose straight ray to the camera position `cpos` is free, per person: 0 = feet visible; larger =
    feet hidden behind a fixture (a detector's box then ends higher up); inf = not even the 1.7 m head is visible. Vector X, Y."""
    X, Y = np.asarray(X, float), np.asarray(Y, float)
    res = np.zeros(len(X))
    feet = line_of_sight(cpos, X, Y, 0.0, maps)
    blocked = np.nonzero(~feet)[0]
    if len(blocked):
        levels = np.arange(0.1, cctv_cam.PERSON_HEIGHT_M + 1e-9, 0.1)
        gx = np.repeat(X[blocked][:, None], len(levels), 1)
        gy = np.repeat(Y[blocked][:, None], len(levels), 1)
        gz = np.repeat(levels[None, :], len(blocked), 0)
        clear = line_of_sight(cpos, gx, gy, gz, maps)
        res[blocked] = np.where(clear.any(1), levels[clear.argmax(1)], np.inf)
    return res


def view_mask(cam, X, Y):
    """Whole person (feet, head, shoulders) inside the image and ground distance in MIN..MAX range. Vector X, Y."""
    uf, vf, df = cam.project(np.stack([X, Y, np.zeros_like(X)], 1))
    uh, vh, dh = cam.project(np.stack([X, Y, np.full_like(X, cctv_cam.PERSON_HEIGHT_M)], 1))
    dist = cam.ground_distance(X, Y)
    with np.errstate(invalid="ignore"):
        half = 0.5 * cctv_cam.PERSON_SHOULDER_M * cam.f / df
        return ((df > cctv_cam.MIN_DEPTH_M) & (dh > cctv_cam.MIN_DEPTH_M) & (dist >= MIN_RANGE_M)
                & (dist <= MAX_RANGE_M) & (vh >= 0) & (vf <= cam.h) & (uf - half >= 0) & (uf + half <= cam.w))


def cell_masks(cam, X, Y, maps):
    """(seen, clear, head_only) boolean vectors. clear = feet ray free; head_only = feet blocked, 1.7 m head free."""
    seen = view_mask(cam, X, Y)
    clear = np.zeros(X.shape, bool)
    head = np.zeros(X.shape, bool)
    if seen.any():
        f = line_of_sight(cam.pos, X[seen], Y[seen], 0.0, maps)
        h = line_of_sight(cam.pos, X[seen], Y[seen], cctv_cam.PERSON_HEIGHT_M, maps)
        clear[seen] = f
        head[seen] = ~f & h
    return seen, clear, head


# ------------------------------------------------------------------ ownership (fusion rule)
def compute_ownership(cams, grid, maps):
    """Owner camera index for EVERY grid cell (walkable or not, so a noisy point beside a shelf still has an owner),
    -1 where no camera sees. RULE (deterministic): among cameras that see a whole person standing there in range,
    choose the smallest score = ground distance + 100 m if the feet line of sight is blocked; ties -> lowest index.
    This is the colouring in docs/live_heat_cameras/cameras_proposed.png."""
    X, Y = (grid.ga / 100.0).ravel(), (grid.gb / 100.0).ravel()
    score = np.full((len(cams), X.size), np.inf)
    for k, cam in enumerate(cams):
        seen, clear, _ = cell_masks(cam, X, Y, maps)
        score[k] = np.where(seen, cam.ground_distance(X, Y) + np.where(clear, 0.0, 100.0), np.inf)
    owner = score.argmin(0)
    owner[~np.isfinite(score.min(0))] = -1
    return owner.reshape(grid.ga.shape)
