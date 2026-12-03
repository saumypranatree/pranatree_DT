"""Reads the shelves and products from the USD stage and runs shelf_gaps on them (pxr only, no omni imports).

Used by dt_shelf_gaps.py (Kit) and scripts/gen_shelf_gaps_demo.py (no Isaac Sim). Nothing is written to the stage."""

try:
    from . import shelf_gaps
except ImportError:  # loaded as a top-level module (tests / scripts)
    import shelf_gaps

PRODUCT_ROOT = "/Root"
GONDOLA_HEIGHT_TOL_CM = 10.0     # shelves this much higher / lower than the usual gondola are not scanned


def _units_per_cm(stage):
    """Stage units per centimetre (1.0 for the cm stage)."""
    from pxr import UsdGeom

    return 0.01 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)


def _bbox_cache():
    from pxr import Usd, UsdGeom

    return UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])


def _box(cache, prim):
    rng = cache.ComputeWorldBound(prim).ComputeAlignedRange()
    if rng.IsEmpty():
        return None
    lo, hi = rng.GetMin(), rng.GetMax()
    if abs(lo[0]) > 1e20 or abs(hi[0]) > 1e20:
        return None
    return (float(lo[0]), float(lo[1]), float(lo[2])), (float(hi[0]), float(hi[1]), float(hi[2]))


def collect_items(stage, cache=None, root=PRODUCT_ROOT):
    """Every product-like child of /Root: [shelf_gaps.Item] with its world bounding box."""
    cache = cache or _bbox_cache()
    u = _units_per_cm(stage)
    out = []
    parent = stage.GetPrimAtPath(root)
    if not parent or not parent.IsValid():
        return out
    for prim in parent.GetChildren():
        name = prim.GetName()
        if not name.startswith("SM_"):
            continue
        box = _box(cache, prim)
        if box is None or not shelf_gaps.is_product(name, box[0], box[1], u, WALL_SHELF_MAX_ITEM_CM):
            continue
        out.append(shelf_gaps.Item(name, box[0], box[1]))
    return out


# Fixtures that are not the common gondola. Board heights of the bread shelves were read from their mesh (vertex heights
# cluster at about 25 / 77 / 130 / 181 cm) and from the baguette piles that stand on them (bottoms at 24 / 74 / 130 cm).
WALL_SHELF_LEVELS_CM = {"SM_BreadShelf": (25.0, 76.0, 130.0, 181.0), "SM_BreadShelf2": (25.0, 76.0, 130.0, 181.0)}
WALL_SHELF_MAX_ITEM_CM = 230.0              # a baguette pile is 194 cm long: the 120 cm "banner" limit of the gondolas must not apply
PRODUCE_UNIT_PREFIX = ("SM_FruitCrate",)     # on a produce stand the unit is a crate, not a single fruit inside it
PRODUCE_LEVEL_SUPPORT = 2                    # crates needed to call a tier a tier


def _inside(it, lo, hi, pad):
    cx, cy = 0.5 * (it.lo[0] + it.hi[0]), 0.5 * (it.lo[1] + it.hi[1])
    return lo[0] - pad <= cx <= hi[0] + pad and lo[1] - pad <= cy <= hi[1] + pad


def scan_stage(stage, shelf_paths, types=None):
    """Empty space of every shelf in `shelf_paths` ({path: type} in `types`, default "shelf").
    -> ({path: ShelfResult}, gondola levels, skipped paths).
    * gondolas (the usual 2.19 m shelves): rows common to all of them, two faces;
    * other "shelf" fixtures (bread shelves): one face, their own board heights (WALL_SHELF_LEVELS_CM);
    * "produce" stands: the fruit crates are the unit, tiers read from the crates, two faces.
    Anything else (bakery counters, ...) is skipped."""
    types = types or {}
    cache = _bbox_cache()
    u = _units_per_cm(stage)
    items = collect_items(stage, cache)
    boxes = {}
    for path in shelf_paths:
        prim = stage.GetPrimAtPath(path)
        box = _box(cache, prim) if prim and prim.IsValid() else None
        if box is not None:
            boxes[path] = box
    shelf_like = {p: b for p, b in boxes.items() if types.get(p, "shelf") == "shelf"}
    heights = sorted(b[1][2] - b[0][2] for b in shelf_like.values())
    usual = heights[len(heights) // 2] if heights else 0.0
    gondolas = {p: b for p, b in shelf_like.items() if abs((b[1][2] - b[0][2]) - usual) <= GONDOLA_HEIGHT_TOL_CM * u}
    pad = shelf_gaps.XY_PAD_CM * u
    bottoms = []
    for it in items:
        for lo, hi in gondolas.values():
            if _inside(it, lo, hi, pad) and lo[2] - 5 * u <= it.lo[2] < hi[2] - shelf_gaps.ABOVE_SHELF_CM * u:
                bottoms.append(it.lo[2])
                break
    levels = shelf_gaps.row_levels(bottoms, u)
    results, skipped = {}, []
    for path in sorted(shelf_paths):
        if path not in boxes:
            skipped.append(path)
            continue
        lo, hi = boxes[path]
        kind = types.get(path, "shelf")
        name = path.rsplit("/", 1)[-1]
        if path in gondolas:
            results[path] = shelf_gaps.find_shelf_gaps(path, lo, hi, items, levels, u)
        elif kind == "shelf" and name in WALL_SHELF_LEVELS_CM:
            lv = [z * u for z in WALL_SHELF_LEVELS_CM[name]]
            results[path] = shelf_gaps.find_shelf_gaps(path, lo, hi, items, lv, u, single=True, free_top=True,
                                                       max_item_cm=WALL_SHELF_MAX_ITEM_CM)
        elif kind == "produce":
            crates = [it for it in items if it.name.startswith(PRODUCE_UNIT_PREFIX) and _inside(it, lo, hi, pad)]
            lv = shelf_gaps.row_levels([it.lo[2] for it in crates], u, PRODUCE_LEVEL_SUPPORT)
            results[path] = shelf_gaps.find_shelf_gaps(path, lo, hi, crates, lv, u, free_top=True)
        else:
            skipped.append(path)
    return results, levels, skipped
