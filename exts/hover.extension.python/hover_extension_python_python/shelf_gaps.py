"""Empty-shelf gap detection (SIMULATED computer vision) - pure Python, no omni / pxr imports (tests/test_shelf_gaps.py).

Every product in the stage is its own mesh with an exact bounding box. A "gap" is found from that geometry, not
from pixels:

  1. products are assigned to a shelf (their centre lies inside the shelf's bounding box), to a SIDE (a gondola has
     two faces - the half of the depth the centre is in) and to a ROW (their bottom z is within ROW_Z_TOL_CM of a
     board level; the levels are common to all gondolas, see row_levels());
  2. along the shelf's long axis the products of one row side are sorted by start and merged (running maximum of
     the end); what remains between them - and between the products and the shelf ends - are the gaps;
  3. capacity = floor((gap + SPACING_CM) / (item_width + SPACING_CM)) - n items need n widths and n-1 spacings - with
     item_width = median width of the row's products
     (median of the whole shelf side when the row holds fewer than MIN_ROW_ITEMS products);
  4. a gap is reported when capacity >= MIN_CAPACITY (1: at least one item fits). A row with no product at all is one
     "row_empty" space.

Capacity counts one item per FACING along the front (items stacked behind each other are not counted).
Other fixtures use the same maths: a bread shelf is single-sided (against a wall: one face, the whole depth) with its own board
heights; a produce stand has its own tiers (heights read from its crates) and its top tier holds items up to the stand top.
All lengths are in stage units; `u` is stage units per centimetre (1.0 for the cm stage). Inputs are plain tuples.
"""

import math
import re
from dataclasses import dataclass, field

# ------------------------------------------------------------------ parameters (centimetres)
MIN_CAPACITY = 1          # a gap must fit at least this many items to count as empty space
SPACING_CM = 1.0          # clearance added to the item width
END_MARGIN_CM = 3.0       # shelf end panels
MIN_ROW_ITEMS = 3         # fewer products in a row than this: use the item width of the whole shelf side
ROW_Z_TOL_CM = 14.0       # a product is on a row when its bottom is this close to the board level
LEVEL_BIN_CM = 5.0        # row_levels(): bottoms are binned like this ...
LEVEL_MIN_SUPPORT = 20    # ... and a level needs this many products (all shelves together)
BOARD_CM = 8.0            # board thickness: the box of a row ends this far below the next board
FREE_TOP_ROW_CM = 40.0    # height of the box of the top tier of a fixture whose top tier holds items up to / above its top
TOP_CLEAR_CM = 2.0        # box top below the shelf top
ABOVE_SHELF_CM = 20.0     # products starting this close to the shelf top or higher rest on top of it, not in it
MAX_ITEM_CM = 120.0       # anything wider is a sign / banner, not a product
XY_PAD_CM = 8.0           # a product belongs to a shelf when its centre is within this of the shelf box
NOT_PRODUCTS = ("SM_AisleNumber", "SM_Ad_", "SM_FoilBalloon", "SM_Shelf", "SM_Wall", "SM_Door", "SM_Light")


@dataclass
class Item:
    """A product: name + world bounding box (lo, hi) in stage units."""
    name: str
    lo: tuple
    hi: tuple


@dataclass
class Gap:
    shelf: str                 # fixture prim path
    side: int                  # 0 = low-depth face, 1 = high-depth face (see face_side())
    row: int                   # 1 = bottom board
    kind: str                  # "gap" | "row_empty"
    lo: tuple                  # world box (x, y, z) in stage units
    hi: tuple
    length_cm: float
    items: int                 # capacity: how many items fit
    product: str               # readable type of the neighbouring products ("" when unknown)
    basis: str                 # item width taken from the "row" or the whole "shelf" side
    item_cm: float             # the item width used (cm)


@dataclass
class ShelfResult:
    path: str
    gaps: list = field(default_factory=list)
    axis: int = 1              # long axis (0 = x, 1 = y); depth axis = 1 - axis
    mid: float = 0.0           # depth coordinate that splits the two faces
    dep_lo: float = 0.0        # depth extent of the shelf: face 0 is the plane dep_lo, face 1 the plane dep_hi
    dep_hi: float = 0.0
    box_lo: tuple = ()         # world bounding box of the shelf (line-of-sight test in shelf_view)
    box_hi: tuple = ()
    single: bool = False       # one-sided fixture (bread shelf): one face over the whole depth, the camera picks the open side

    @property
    def missing(self):
        return sum(g.items for g in self.gaps)


# ------------------------------------------------------------------ helpers
def is_product(name, lo, hi, u=1.0, max_cm=MAX_ITEM_CM):
    """True for an object that can stand on a shelf (not a sign / banner / structure / light; wider than `max_cm` = banner)."""
    if not name.startswith("SM_") or name.startswith(NOT_PRODUCTS):
        return False
    return max(hi[0] - lo[0], hi[1] - lo[1]) <= max_cm * u


def product_type(name):
    """'SM_PFCatFood32_HalfFull' -> 'PF Cat Food' (the mesh name without number / variant, split at capitals)."""
    base = re.sub(r"_(HalfFull|HalFull|Stacked|Mid|Big|Small)$", "", name[3:] if name.startswith("SM_") else name)
    base = re.sub(r"[\d_]+", " ", base)
    base = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def row_levels(bottoms, u=1.0, min_support=LEVEL_MIN_SUPPORT):
    """Board levels (bottom z of the products) common to all shelves: bin the bottoms, keep bins with
    `min_support` products, merge neighbouring bins. -> sorted list of levels (stage units)."""
    bins = {}
    for z in bottoms:
        k = int(round(z / (LEVEL_BIN_CM * u)))
        bins.setdefault(k, []).append(z)
    keep = sorted(k for k, v in bins.items() if len(v) >= min_support)
    levels, group = [], []
    for k in keep:
        if group and k - group[-1] > 1:
            levels.append(group)
            group = []
        group.append(k)
    if group:
        levels.append(group)
    out = []
    for g in levels:
        zs = [z for k in g for z in bins[k]]
        out.append(sum(zs) / len(zs))
    return out


def face_side(eye_depth, mid):
    """Which face of a gondola a camera at depth coordinate `eye_depth` looks at (0 = low-depth face)."""
    return 0 if eye_depth < mid else 1


def _median(values):
    v = sorted(values)
    n = len(v)
    if n == 0:
        return None
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


# ------------------------------------------------------------------ the detection
def find_shelf_gaps(path, lo, hi, items, levels, u=1.0, min_capacity=MIN_CAPACITY, single=False, free_top=False,
                    max_item_cm=MAX_ITEM_CM):
    """Gaps of one shelf. lo / hi = shelf world bounding box; items = [Item] (any objects, pre-filtered or not);
    levels = row_levels(). single = one-sided fixture (one face over the whole depth); free_top = items may stand up to /
    above the fixture's top (top tier of a bread shelf, produce stand). -> ShelfResult."""
    ex, ey = hi[0] - lo[0], hi[1] - lo[1]
    axis = 1 if ey >= ex else 0          # long horizontal axis
    dep = 1 - axis
    mid = 0.5 * (lo[dep] + hi[dep])
    res = ShelfResult(path, [], axis, mid, lo[dep], hi[dep], tuple(lo), tuple(hi), single)
    if not levels:
        return res
    pad, tol = XY_PAD_CM * u, ROW_Z_TOL_CM * u
    z_top = hi[2]
    mine = []                            # (side, start, end, level index, name)
    for it in items:
        if not is_product(it.name, it.lo, it.hi, u, max_item_cm):
            continue
        c = [0.5 * (it.lo[i] + it.hi[i]) for i in range(3)]
        if not (lo[axis] - pad <= c[axis] <= hi[axis] + pad and lo[dep] - pad <= c[dep] <= hi[dep] + pad):
            continue
        if it.lo[2] < lo[2] - 5 * u or (not free_top and it.lo[2] >= z_top - ABOVE_SHELF_CM * u):
            continue
        r = min(range(len(levels)), key=lambda k: abs(levels[k] - it.lo[2]))
        if abs(levels[r] - it.lo[2]) > tol:
            continue
        mine.append((0 if (single or c[dep] < mid) else 1, it.lo[axis], it.hi[axis], r, it.name))
    start0, end0 = lo[axis] + END_MARGIN_CM * u, hi[axis] - END_MARGIN_CM * u
    for side in ((0,) if single else (0, 1)):
        side_items = [m for m in mine if m[0] == side]
        # width of the whole face; a face without any product borrows the median of the whole fixture
        shelf_w = _median([(m[2] - m[1]) / u for m in side_items]) or _median([(m[2] - m[1]) / u for m in mine])
        d0, d1 = (lo[dep], hi[dep]) if single else ((lo[dep], mid) if side == 0 else (mid, hi[dep]))
        for r, z0 in enumerate(levels):
            row = sorted((m for m in side_items if m[3] == r), key=lambda m: m[1])
            if r + 1 < len(levels):
                z1 = levels[r + 1] - BOARD_CM * u
            elif free_top:
                # top tier of a fixture whose top tier is inside it (bread shelf): up to its top; a tier AT the top (produce
                # stand: crates stand on it): a box of FREE_TOP_ROW_CM above it
                z1 = (z_top - TOP_CLEAR_CM * u) if z_top - z0 >= 8 * u else z0 + FREE_TOP_ROW_CM * u
            else:
                z1 = z_top - TOP_CLEAR_CM * u
            if len(row) >= MIN_ROW_ITEMS:
                w, basis = _median([(m[2] - m[1]) / u for m in row]), "row"
            else:
                w, basis = shelf_w, "shelf"
            if not w or w <= 0:
                continue                  # nothing on this side to measure an item from
            span = []                     # (start, end, label) of every gap on the row
            if not row:
                span.append((start0, end0, "", "row_empty"))
            else:
                cur, cur_name = start0, ""
                for _, a, b, _, name in row:
                    if a - cur > 0:
                        span.append((cur, a, (cur_name, name), "gap"))
                    if b > cur:
                        cur, cur_name = b, name
                if end0 - cur > 0:
                    span.append((cur, end0, (cur_name, ""), "gap"))
            for a, b, near, kind in span:
                length = (b - a) / u
                cap = int(math.floor((length + SPACING_CM) / (w + SPACING_CM) + 1e-9))
                if kind == "gap" and cap < min_capacity:
                    continue
                if kind == "row_empty" and cap < 1:
                    continue
                names = [n for n in near if n] if kind == "gap" else []
                prod = product_type(max(names, key=names.count)) if names else ""
                glo, ghi = [0.0] * 3, [0.0] * 3
                glo[axis], ghi[axis] = a, b
                glo[dep], ghi[dep] = d0, d1
                glo[2], ghi[2] = z0, z1
                res.gaps.append(Gap(path, side, r + 1, kind, tuple(glo), tuple(ghi), round(length, 1), cap, prod,
                                    basis, round(w, 1)))
    return res


# ------------------------------------------------------------------ summaries for the dashboard
def gap_dict(g, idx):
    """One gap as the dashboard reads it (TwinGapItem)."""
    return {"id": idx, "side": g.side, "row": g.row, "kind": g.kind, "length_cm": g.length_cm, "items": g.items,
            "product": g.product, "basis": g.basis}


def shelf_summary(res, detail=False):
    """{"count", "missing", "row_empty"[, "gaps"]} of a ShelfResult."""
    out = {"count": len(res.gaps), "missing": int(res.missing),
           "row_empty": sum(1 for g in res.gaps if g.kind == "row_empty")}
    if detail:
        out["gaps"] = [gap_dict(g, i) for i, g in enumerate(res.gaps)]
    return out
