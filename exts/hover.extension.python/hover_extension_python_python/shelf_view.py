"""2D boxes of the empty spaces in one camera image (SIMULATED computer vision) - pure numpy, no omni / pxr imports
(tests/test_shelf_view.py).

A real detector returns, per object, a rectangle (x, y, w, h) in the IMAGE of one camera. Here the rectangle is computed by
projecting the front of every empty space (a rectangle on the shelf face: along the shelf x height of the board) through the
view-projection matrix of the camera the button was pressed in. Image coordinates are normalised to the rendered frame:
x / y in 0..1, (0, 0) = top-left - the dashboard draws them over the video.

Matrices use USD's row-vector convention: clip = [x, y, z, 1] @ M, M = view * projection (Kit: viewport_api.world_to_ndc).
Line of sight: a box is dropped when the straight line from the camera to the middle of the space passes through another
shelf's bounding box. Not handled: people and other objects standing in front of a shelf.
"""

import numpy as np

VIEW_RANGE_M = 15.0        # faces further from the camera than this are not inspected (the dashboard's shelf view, camera_rig.focus_pose,
                           # stands about 8 m from a 5 m shelf: it looks down at 50 degrees and fills 70 % of the frame)
OCCLUDER_SHRINK_CM = 1.0   # occluding shelf boxes are shrunk by this, so a grazing line does not count as blocked
MIN_SIDE = 0.006           # boxes smaller than this fraction of the frame (width or height) are dropped
SAME_VIEW_TOL = 1e-3       # relative change of each matrix element still counted as "the same camera view"


def front_rect(gap, axis, plane=None):
    """The 4 corners (3D, stage units) of an empty space's front: the rectangle on the shelf face (the outer depth plane of
    its face, or `plane` for a one-sided fixture) spanning the gap along the shelf and the height of the board row."""
    dep = 1 - axis
    if plane is None:
        plane = gap.lo[dep] if gap.side == 0 else gap.hi[dep]
    out = []
    for a, z in ((gap.lo[axis], gap.lo[2]), (gap.hi[axis], gap.lo[2]), (gap.hi[axis], gap.hi[2]), (gap.lo[axis], gap.hi[2])):
        p = [0.0, 0.0, z]
        p[axis], p[dep] = a, plane
        out.append(tuple(p))
    return out


def faces_camera(eye, result, side):
    """True when the camera is outside the shelf, on the side of face `side` (0 = low depth plane, 1 = high)."""
    d = eye[1 - result.axis]
    if result.single:                                  # one-sided fixture: the open side is where the camera is
        return d < result.dep_lo or d > result.dep_hi
    return d < result.dep_lo if side == 0 else d > result.dep_hi


def open_plane(eye, result):
    """The face plane of a one-sided fixture the camera stands in front of (None for a two-faced shelf)."""
    if not result.single:
        return None
    return result.dep_lo if eye[1 - result.axis] < result.dep_lo else result.dep_hi


def project(matrix, points):
    """World points -> list of (ndc_x, ndc_y) or None for a point behind the camera (w <= 0)."""
    m = np.asarray(matrix, dtype=float).reshape(4, 4)
    out = []
    for p in points:
        c = np.array([p[0], p[1], p[2], 1.0]) @ m
        out.append(None if c[3] <= 1e-9 else (c[0] / c[3], c[1] / c[3]))
    return out


def rect_from_uv(uv):
    """Corner uv points (u right, v UP, both 0..1 of the frame) -> clipped box (x, y, w, h) with (0, 0) top-left, or None
    when it is off screen or too small."""
    if any(p is None for p in uv):
        return None
    us = [p[0] for p in uv]
    vs = [1.0 - p[1] for p in uv]
    x0, x1 = max(0.0, min(us)), min(1.0, max(us))
    y0, y1 = max(0.0, min(vs)), min(1.0, max(vs))
    if x1 - x0 < MIN_SIDE or y1 - y0 < MIN_SIDE:
        return None
    return (round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4))


def blocked(eye, point, box_lo, box_hi):
    """True when the segment eye -> point passes through the axis-aligned box (slab test)."""
    t0, t1 = 0.0, 1.0
    for i in range(3):
        d = point[i] - eye[i]
        if abs(d) < 1e-12:
            if eye[i] < box_lo[i] or eye[i] > box_hi[i]:
                return False
            continue
        a, b = (box_lo[i] - eye[i]) / d, (box_hi[i] - eye[i]) / d
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 >= t1:
            return False
    return True


def view_boxes(matrix, eye, results, to_uv=None, units_per_m=100.0, only=None):
    """All empty-space boxes of the shelves visible in one camera image.
    matrix = view * projection; eye = camera position (stage units); results = {path: ShelfResult};
    to_uv(ndc_x, ndc_y) -> (u, v) maps NDC to the rendered frame (default: (ndc + 1) / 2, i.e. the frame fills the viewport).
    only = path of the ONE shelf to inspect (the one the camera was sent to); None = every shelf in view.
    -> list of dicts {shelf, id, x, y, w, h, kind, items, product, row, length_cm}."""
    if to_uv is None:
        def to_uv(x, y):
            return 0.5 * (x + 1.0), 0.5 * (y + 1.0)
    from math import dist

    shrink = OCCLUDER_SHRINK_CM * units_per_m / 100.0
    occluders = [(p, tuple(v + shrink for v in r.box_lo), tuple(v - shrink for v in r.box_hi))
                 for p, r in results.items() if r.box_lo and r.box_hi]
    out = []
    for path, res in results.items():
        if only is not None and path != only:
            continue
        plane = open_plane(eye, res)
        for gid, g in enumerate(res.gaps):
            if not faces_camera(eye, res, g.side):
                continue
            corners = front_rect(g, res.axis, plane)
            cx = [sum(c[i] for c in corners) / 4.0 for i in range(3)]
            if dist(cx, eye) > VIEW_RANGE_M * units_per_m:
                continue
            if any(p != path and blocked(eye, cx, lo, hi) for p, lo, hi in occluders):
                continue                                  # another shelf stands in the way
            ndc = project(matrix, corners)
            uv = [None if p is None else to_uv(p[0], p[1]) for p in ndc]
            box = rect_from_uv(uv)
            if box is None:
                continue
            out.append({"shelf": path, "id": gid, "x": box[0], "y": box[1], "w": box[2], "h": box[3], "kind": g.kind,
                        "items": g.items, "product": g.product, "row": g.row, "length_cm": g.length_cm})
    return out


def pick_shelf(eye, forward, results):
    """The shelf the camera is aimed at: among the shelves with a face towards the camera, the one whose box centre is closest to
    the line of sight (eye + t * forward, t > 0). None when no shelf faces the camera."""
    import numpy as np

    e, f = np.asarray(eye, float), np.asarray(forward, float)
    n = float(np.linalg.norm(f))
    if n < 1e-9:
        return None
    f = f / n
    best, best_d = None, None
    for path, res in results.items():
        if not res.box_lo or not any(faces_camera(eye, res, s) for s in ((0,) if res.single else (0, 1))):
            continue
        c = 0.5 * (np.asarray(res.box_lo, float) + np.asarray(res.box_hi, float))
        t = float(np.dot(c - e, f))
        if t <= 0:
            continue
        d = float(np.linalg.norm(c - (e + t * f)))
        if best_d is None or d < best_d:
            best, best_d = path, d
    return best


def same_view(a, b, tol=SAME_VIEW_TOL):
    """True when two view-projection matrices describe (practically) the same camera view."""
    if a is None or b is None:
        return False
    a, b = np.asarray(a, dtype=float).ravel(), np.asarray(b, dtype=float).ravel()
    if a.shape != b.shape:
        return False
    # every element against its OWN size: the translation row is in hundreds of cm, the rotation elements are about 1, so a
    # shared scale (the largest element) would let a small rotation of the camera go unnoticed
    return bool(np.all(np.abs(a - b) <= tol * np.maximum(1.0, np.abs(a))))
