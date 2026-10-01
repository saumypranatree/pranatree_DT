"""Reads the store layout for the heatmap from the USD stage + dt_data.json. Uses pxr + numpy only
(no omni.ui / Kit), so it also runs offline with Isaac Sim's python.sh (see scripts/preview_heatmap.py).

Optional "heatmap" block in dt_data.json (stage units):
    "customer_area": [[min_a, min_b, max_a, max_b], ...]   floor customers may use (default: around the fixtures)
    "entrance": [a, b]                                      where customers enter and leave
    "bounds": [min_a, min_b, max_a, max_b]                  grid extent (default: customer_area / fixtures)
    "floor": 0.0                                            floor height
    "exclude_obstacles": ["/Root/..."]                      prims that must not block walking
    "zone_weights": {"aisle": 0.45, "fridge": 0.2, ...}     how often each zone is visited
Checkout counters are data objects of type "checkout"; "status": "OPEN" / "CLOSED" decides which are used.
"""

import time

import numpy as np
from pxr import Sdf, Usd, UsdGeom

try:
    from . import store_sim
except ImportError:  # imported as a top-level module (offline preview / tests)
    import store_sim

FIXTURE_TYPES = ("shelf", "wall_fridge", "fridge", "meat_fridge", "vending", "checkout", "bakery", "produce")
BUILDING_PRIM = "/Root/SM_SMBuilding"   # building mesh: its floor = where customers may walk,
                                        # its walls / pillars / glass = where they may not
USE_BUILDING_GEOMETRY = True
AUTO_OBSTACLES = True                   # also treat other floor-standing props (counters, racks, bins) as obstacles


class NoFixturesError(RuntimeError):
    """None of the data file's fixtures exist in the stage (wrong / empty stage)."""


class StoreLayout:
    """Everything the simulation and the overlay need about the store."""

    def __init__(self):
        self.grid = None
        self.destinations = []
        self.checkouts = []
        self.fixtures = []
        self.axes = (0, 1, 2)       # horizontal a, horizontal b, up
        self.units_per_m = 100.0
        self.floor = 0.0
        self.zone_weights = {}
        self.info = {"building": "-", "floor_area": "-", "walkable": "-"}

    def world(self, pa, pb, lift_m=0.0):
        a0, a1, up = self.axes
        v = [0.0, 0.0, 0.0]
        v[a0], v[a1], v[up] = pa, pb, self.floor + lift_m * self.units_per_m
        return v


def read_layout(stage, data, log=print):
    """USD stage + parsed dt_data.json -> StoreLayout (grid, destinations, checkouts). Raises if nothing usable."""
    lay = StoreLayout()
    over = data.get("heatmap", {}) if isinstance(data, dict) else {}
    over = over if isinstance(over, dict) else {}
    z_up = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
    a0, a1, up = (0, 1, 2) if z_up else (0, 2, 1)
    lay.axes = (a0, a1, up)
    u = lay.units_per_m = 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])

    def box(prim):
        r = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if r.IsEmpty():
            return None
        mn, mx = r.GetMin(), r.GetMax()
        return (mn[a0], mn[a1], mx[a0], mx[a1]), mn[up], mx[up]

    objects = data.get("objects", {}) if isinstance(data, dict) else {}
    bottoms, all_bottoms, used = [], [], set()
    for path, e in objects.items():
        if not isinstance(e, dict) or e.get("type") not in FIXTURE_TYPES:
            continue
        prim = stage.GetPrimAtPath(path) if Sdf.Path.IsValidPathString(path) else None
        if not prim or not prim.IsValid():
            continue
        b = box(prim)
        if b is None:
            continue
        lay.fixtures.append(store_sim.Fixture(path.rsplit("/", 1)[-1], e["type"], b[0], e.get("items", []),
                                              e.get("status")))
        used.add(path)
        all_bottoms.append(b[1])
        if e["type"] == "shelf":
            bottoms.append(b[1])
    if not lay.fixtures:
        raise NoFixturesError("no shelf / fridge prims from the data file were found in the stage")

    lay.floor = float(over.get("floor", float(np.median(bottoms or all_bottoms))))
    area_rects = [tuple(float(v) for v in r) for r in over.get("customer_area", []) if len(r) == 4]
    if "bounds" in over:
        bounds = tuple(float(v) for v in over["bounds"])
    elif area_rects:
        bounds = (min(r[0] for r in area_rects), min(r[1] for r in area_rects),
                  max(r[2] for r in area_rects), max(r[3] for r in area_rects))
    else:
        pad = 0.3 * u
        rects = [f.rect for f in lay.fixtures]
        bounds = (min(r[0] for r in rects) - pad, min(r[1] for r in rects) - pad,
                  max(r[2] for r in rects) + pad, max(r[3] for r in rects) + pad)

    obstacles = []
    if AUTO_OBSTACLES:
        excluded = set(over.get("exclude_obstacles", []))
        root = stage.GetDefaultPrim() or stage.GetPrimAtPath("/Root")
        m2 = u * u
        for child in root.GetChildren() if root else []:
            path = str(child.GetPath())
            if path in used or path in excluded:
                continue
            b = box(child)
            if b is None:
                continue
            (r0, r1, r2, r3), lo, hi = b
            area = (r2 - r0) * (r3 - r1) / m2
            height = (hi - lo) / u
            near_floor = abs(lo - lay.floor) < 0.3 * u
            inside = r0 < bounds[2] and r2 > bounds[0] and r1 < bounds[3] and r3 > bounds[1]
            if near_floor and inside and 0.25 <= area <= 25.0 and 0.4 <= height <= 3.0:
                obstacles.append((r0, r1, r2, r3))

    floor_pts = wall_pts = None
    bprim = find_building(stage)
    if bprim is not None:
        try:
            W, tris = mesh_world(bprim)
            size = (W.max(0) - W.min(0)) / u
            lay.info["building"] = f"{size[a0]:.1f} x {size[a1]:.1f} m, {size[up]:.1f} m high"
            log(f"building {bprim.GetPath()}: {lay.info['building']} ({len(W)} points, {len(tris)} triangles)")
            if USE_BUILDING_GEOMETRY:
                t0 = time.monotonic()
                floor_pts, wall_pts = store_sim.building_samples(
                    W, tris, (a0, a1, up), lay.floor, bounds, u, store_sim.CELL_M * u / 2.0
                )
                log(f"building floor / wall samples: {len(floor_pts)} / {len(wall_pts)} ({time.monotonic() - t0:.1f}s)")
        except Exception as exc:
            log(f"ERROR could not read building mesh {bprim.GetPath()}: {exc}")
    else:
        log(f"building mesh {BUILDING_PRIM} not found - walkable floor from fixtures only")

    entrance = over.get("entrance")
    entrance = (float(entrance[0]), float(entrance[1])) if entrance else None
    lay.grid, lay.destinations, lay.checkouts = store_sim.build_store(
        lay.fixtures, obstacles, bounds, u, floor_pts, wall_pts, area_rects or None, entrance
    )
    lay.zone_weights = over.get("zone_weights", {}) if isinstance(over.get("zone_weights"), dict) else {}

    g = lay.grid
    area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) / u ** 2
    lay.info["floor_area"] = f"{area:.0f} m² ({(bounds[2] - bounds[0]) / u:.1f} x {(bounds[3] - bounds[1]) / u:.1f} m)"
    lay.info["walkable"] = f"{g.walkable_area_m2:.0f} m²" + ("" if g.floor_found else " (fixtures only)")
    zones = sorted({d.zone for d in lay.destinations})
    open_co = [c.label for c in lay.checkouts if c.usable]
    log(
        f"customer floor {lay.info['floor_area']}, walkable {lay.info['walkable']}, grid {g.nx}x{g.ny} cells of "
        f"{store_sim.CELL_M} m, {len(lay.destinations)} destinations in zones {zones}, {len(obstacles)} extra obstacles, "
        f"open checkouts {open_co}, entrance {'set' if entrance else 'not set (grid edge)'}"
    )
    for c in lay.checkouts:
        if c.is_open and not c.usable:
            log(f"ERROR {c.name}: its lane is not walkable - this checkout is not used")
    return lay


def find_building(stage):
    prim = stage.GetPrimAtPath(BUILDING_PRIM)
    if prim and prim.IsValid() and prim.IsA(UsdGeom.Mesh):
        return prim
    name = BUILDING_PRIM.rsplit("/", 1)[-1]
    for p in stage.Traverse():
        if p.GetName() == name and p.IsA(UsdGeom.Mesh):
            return p
    return None


def mesh_world(prim):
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
