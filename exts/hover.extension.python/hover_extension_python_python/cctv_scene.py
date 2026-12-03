"""Geometry of the 12 CCTV cameras as REAL USD cameras + visible camera bodies + view cones. Pure Python (math only,
no omni / pxr) so it is unit tested (tests/test_cctv_scene.py); the Kit side is dt_cctv.py.

Store frame (cctv_cam.py): X, Y = floor metres, Z up. USD camera frame: the camera looks down its local -Z, +Y is up,
+X is right. Matrices here are 4x4 nested lists in USD's ROW-VECTOR convention (p_parent = p_local * M): row 0 = the
parent-frame direction of local X, row 1 = of local Y, row 2 = of local Z, row 3 = translation. `Gf.Matrix4d(list)` takes
exactly this.

Camera-local body frame (X right, Y up, Z BACK, the camera looks along -Z): the origin is the front of the lens, so the
camera prim and the VirtualCamera position coincide. BODY_SCALE enlarges the housing so it is visible from the overview
cameras (the real thing is ~0.1 m).
"""

import math

try:
    from . import cctv_cam, cctv_layout
except ImportError:  # imported as a top-level module (offline scripts / tests)
    import cctv_cam
    import cctv_layout

IDENTITY = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]

# ---- USD lens: 16:9 sensor, hFOV from cctv_cam (90 deg) -> focal length = h_aperture / (2 tan(hFOV / 2))
H_APERTURE_MM = 36.0
ASPECT = 16.0 / 9.0
CLIP_NEAR_M = 0.05
CLIP_FAR_M = 200.0

# ---- body parts in metres (before BODY_SCALE), camera-local frame
BODY_SCALE = 2.0
LENS_RADIUS_M, LENS_LENGTH_M = 0.032, 0.05
HOUSING_SIZE_M = (0.11, 0.09, 0.26)           # width X, height Y, depth Z
LED_RADIUS_M = 0.012
LED_OFFSET_M = (0.040, 0.030)                 # x, y on the front face of the housing
STEM_LENGTH_M = 0.70                          # vertical mount pole above the housing
STEM_RADIUS_M = 0.02
PLATE_SIZE_M = (0.25, 0.25, 0.02)             # ceiling plate on top of the pole
BALL_RADIUS_M = 0.035                         # joint between housing and pole

# ---- wall bracket (cameras whose name contains "wall"): horizontal arm from the housing back to a wall plate.
# ASSUMED: the real wall is about MOUNT_PAD_M (cctv_layout) behind the camera; the wall direction is taken as the
# horizontal direction opposite to the viewing direction (the stage's wall positions were not read).
WALL_ARM_M = 0.30                             # arm length before BODY_SCALE is NOT applied: real metres
WALL_PLATE_M = (0.25, 0.25, 0.02)             # plate width, height, thickness

# ---- view cone (wireframe bars)
CONE_BAR_M = 0.03                             # bar thickness
CONE_EDGE_SAMPLES = 5                         # footprint points per image edge (-> 4 * 5 = 20 bars)
CONE_LIFT_M = 0.05                            # footprint a little above the floor


# ------------------------------------------------------------------ camera records
def camera_id(name):
    """'C3 north-west wall' -> 'C3' (prim name /DT_Cctv/C3)."""
    return str(name).split()[0]


def camera_records(layout=None):
    """The approved layout as plain dicts (what dtState.cctv.cameras and the dashboard's static copy carry)."""
    out = []
    for name, x, y, h, yaw, pitch in (layout or cctv_layout.CAMERAS):
        out.append({"id": camera_id(name), "name": name, "x_m": float(x), "y_m": float(y), "height_m": float(h),
                    "yaw_deg": float(yaw), "pitch_deg": float(pitch), "hfov_deg": cctv_cam.DEFAULT_HFOV_DEG})
    return out


def find_camera(key, records=None):
    """Record of a camera given by id ('C3') or full name ('C3 north-west wall'); None if unknown."""
    for r in records or camera_records():
        if key == r["id"] or key == r["name"]:
            return r
    return None


# ------------------------------------------------------------------ vectors (tuples)
def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    n = math.sqrt(_dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0.0, 0.0, 1.0)


def axes(yaw_deg, pitch_deg):
    """World directions (right, up, back) of a camera: same yaw / pitch convention as cctv_cam.VirtualCamera
    (yaw CCW from +X seen from above, pitch down). back = -forward (USD local +Z)."""
    a, p = math.radians(pitch_deg), math.radians(yaw_deg)
    forward = (math.cos(a) * math.cos(p), math.cos(a) * math.sin(p), -math.sin(a))
    right = (math.sin(p), -math.cos(p), 0.0)
    up = _cross(right, forward)          # right x forward = up (right-handed: X right, Y up, -Z forward)
    return right, up, _scale(forward, -1.0)


def rotation_rows(yaw_deg, pitch_deg):
    """Rows (right, up, back) = parent-frame directions of the camera's local X, Y, Z."""
    return axes(yaw_deg, pitch_deg)


def matrix_from_rows(rows, translation):
    r0, r1, r2 = rows
    return [[r0[0], r0[1], r0[2], 0.0], [r1[0], r1[1], r1[2], 0.0], [r2[0], r2[1], r2[2], 0.0],
            [translation[0], translation[1], translation[2], 1.0]]


def camera_matrix(x_m, y_m, height_m, yaw_deg, pitch_deg, units_per_m=100.0, floor=0.0):
    """Local-to-world matrix of the USD camera prim in STAGE units (Z up). floor = stage Z of the floor."""
    pos = (x_m * units_per_m, y_m * units_per_m, floor + height_m * units_per_m)
    return matrix_from_rows(axes(yaw_deg, pitch_deg), pos)


def orientation_matrix(yaw_deg, pitch_deg):
    """Rotation only (the body Xform under the translated camera Xform)."""
    return matrix_from_rows(axes(yaw_deg, pitch_deg), (0.0, 0.0, 0.0))


def transform_point(m, p):
    """p_world = p_local * M (row-vector convention)."""
    return tuple(p[0] * m[0][i] + p[1] * m[1][i] + p[2] * m[2][i] + m[3][i] for i in range(3))


def usd_lens(hfov_deg=cctv_cam.DEFAULT_HFOV_DEG, h_aperture=H_APERTURE_MM, aspect=ASPECT):
    """focal length / apertures (mm) of a pinhole USD camera with the given horizontal FOV."""
    return {"focal_length": h_aperture / (2.0 * math.tan(math.radians(hfov_deg) / 2.0)),
            "h_aperture": h_aperture, "v_aperture": h_aperture / aspect}


def vfov_deg(hfov_deg=cctv_cam.DEFAULT_HFOV_DEG, aspect=ASPECT):
    return math.degrees(2.0 * math.atan(math.tan(math.radians(hfov_deg) / 2.0) / aspect))


def project_usd(m, p_world, hfov_deg=cctv_cam.DEFAULT_HFOV_DEG, width_px=cctv_cam.DEFAULT_WIDTH_PX,
                height_px=cctv_cam.DEFAULT_HEIGHT_PX):
    """Pixel (u, v, depth) of a world point for the USD camera with matrix m (inverse of an orthonormal matrix =
    transpose). Used by the tests to prove USD camera and VirtualCamera agree."""
    d = (p_world[0] - m[3][0], p_world[1] - m[3][1], p_world[2] - m[3][2])
    x, y, z = _dot(d, m[0][:3]), _dot(d, m[1][:3]), _dot(d, m[2][:3])
    depth = -z
    f = (width_px / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
    return width_px / 2.0 + f * x / depth, height_px / 2.0 - f * y / depth, depth


# ------------------------------------------------------------------ segments (bars, poles) as matrices
def segment_matrix(p0, p1, sx, sy):
    """Matrix for a unit primitive of height 1 along local Z (Cylinder axis Z with radius 0.5, or a Cube of size 1)
    that fills the segment p0 -> p1: local Z along the segment, scale (sx, sy, length), centred between the points."""
    d = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    length = math.sqrt(_dot(d, d))
    z = _norm(d)
    helper = (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
    x = _norm(_cross(helper, z))
    y = _cross(z, x)
    mid = _scale(_add(p0, p1), 0.5)
    return matrix_from_rows((_scale(x, sx), _scale(y, sy), _scale(z, length)), mid)


# ------------------------------------------------------------------ body (camera-local frame)
def body_parts(units_per_m=100.0, body_scale=BODY_SCALE):
    """Simple parts of the visible camera in the camera-local frame (stage units):
    {name: {"kind": "cube"|"cylinder"|"sphere", "center": (x,y,z), "size"|"radius"+"height": ...}}.
    Cylinders have their axis along Z. The stem + plate are NOT here (they are world-vertical, see mount_parts)."""
    k = units_per_m * body_scale
    hx, hy, hz = HOUSING_SIZE_M
    return {
        "Lens": {"kind": "cylinder", "center": (0.0, 0.0, LENS_LENGTH_M / 2.0 * k), "radius": LENS_RADIUS_M * k,
                 "height": LENS_LENGTH_M * k},
        "Housing": {"kind": "cube", "center": (0.0, 0.0, (LENS_LENGTH_M + hz / 2.0) * k),
                    "size": (hx * k, hy * k, hz * k)},
        "Led": {"kind": "sphere", "center": (LED_OFFSET_M[0] * k, LED_OFFSET_M[1] * k, (LENS_LENGTH_M - 0.004) * k),
                "radius": LED_RADIUS_M * k},
    }


def mount_parts(yaw_deg, pitch_deg, units_per_m=100.0, body_scale=BODY_SCALE):
    """Mount pole above the housing, in the camera's WORLD-ALIGNED frame (origin = camera position):
    stem from the housing's top centre straight up, ball joint at its foot, plate at its top.
    -> {"top_of_housing": p, "stem": (p0, p1), "plate_center": p, "plate_size": (x,y,z), "ball_center": p,
        "ball_radius": r, "stem_radius": r}"""
    k = units_per_m * body_scale
    hx, hy, hz = HOUSING_SIZE_M
    local = (0.0, hy / 2.0 * k, (LENS_LENGTH_M + hz / 2.0) * k)        # housing top centre, camera-local
    right, up, back = axes(yaw_deg, pitch_deg)
    foot = _add(_add(_scale(right, local[0]), _scale(up, local[1])), _scale(back, local[2]))
    top = (foot[0], foot[1], foot[2] + STEM_LENGTH_M * k)
    ps = tuple(v * k for v in PLATE_SIZE_M)
    return {"top_of_housing": foot, "stem": (foot, top), "stem_radius": STEM_RADIUS_M * k,
            "plate_center": (top[0], top[1], top[2] + ps[2] / 2.0), "plate_size": ps,
            "ball_center": foot, "ball_radius": BALL_RADIUS_M * k}


def is_wall(rec):
    """True for the cameras mounted on a wall (name contains 'wall': C1, C3, C4, C8); the others hang on a pole."""
    return "wall" in str(rec.get("name", "")).lower()


def wall_mount_parts(yaw_deg, pitch_deg, units_per_m=100.0, body_scale=BODY_SCALE):
    """Wall bracket in the camera's WORLD-ALIGNED frame (origin = camera position): a horizontal arm from the housing's
    top centre backwards (opposite to the viewing direction, projected on the floor) to a wall plate whose normal is the
    arm. -> {"arm": (p0, p1), "arm_radius": r, "ball_center": p, "ball_radius": r, "plate": (q0, q1), "plate_size": (w, h)}
    (plate = a thin segment q0 -> q1 along the arm, thickness = its length, width / height = plate_size)."""
    k = units_per_m * body_scale
    mp = mount_parts(yaw_deg, pitch_deg, units_per_m, body_scale)
    foot = mp["top_of_housing"]
    yaw = math.radians(yaw_deg)
    back = (-math.cos(yaw), -math.sin(yaw), 0.0)
    end = _add(foot, _scale(back, WALL_ARM_M * k))
    q1 = _add(end, _scale(back, WALL_PLATE_M[2] * k))
    return {"arm": (foot, end), "arm_radius": STEM_RADIUS_M * k, "ball_center": foot, "ball_radius": BALL_RADIUS_M * k,
            "plate": (end, q1), "plate_size": (WALL_PLATE_M[0] * k, WALL_PLATE_M[1] * k)}


# ------------------------------------------------------------------ view cone
def _ray(rec, u, v, width_px=cctv_cam.DEFAULT_WIDTH_PX, height_px=cctv_cam.DEFAULT_HEIGHT_PX):
    """World direction (unit) of image point (u, v) for camera record rec."""
    right, up, back = axes(rec["yaw_deg"], rec["pitch_deg"])
    f = (width_px / 2.0) / math.tan(math.radians(rec["hfov_deg"]) / 2.0)
    x, y = (u - width_px / 2.0) / f, -(v - height_px / 2.0) / f
    return _norm(_add(_add(_scale(right, x), _scale(up, y)), _scale(back, -1.0)))


def cone_point(rec, u, v, max_range_m=cctv_layout.MAX_RANGE_M, lift_m=CONE_LIFT_M):
    """Far end (metres, store frame) of the view ray through image point (u, v): where it meets the floor, or the
    point at ground distance max_range_m if that comes first (rays above the horizon never meet the floor)."""
    d = _ray(rec, u, v)
    apex = (rec["x_m"], rec["y_m"], rec["height_m"])
    horiz = math.hypot(d[0], d[1])
    t = max_range_m / horiz if horiz > 1e-9 else max_range_m
    if d[2] < -1e-9:
        t = min(t, (apex[2] - lift_m) / -d[2])
    return _add(apex, _scale(d, t))


def cone_corners(rec, max_range_m=cctv_layout.MAX_RANGE_M):
    """The 4 image-corner rays' far points (top-left, top-right, bottom-right, bottom-left)."""
    w, h = cctv_cam.DEFAULT_WIDTH_PX, cctv_cam.DEFAULT_HEIGHT_PX
    return [cone_point(rec, u, v, max_range_m) for u, v in ((0, 0), (w, 0), (w, h), (0, h))]


def cone_outline(rec, samples=CONE_EDGE_SAMPLES, max_range_m=cctv_layout.MAX_RANGE_M):
    """Closed polygon (list of points, metres) around the image border mapped to floor / max range."""
    w, h = cctv_cam.DEFAULT_WIDTH_PX, cctv_cam.DEFAULT_HEIGHT_PX
    pts = []
    for (u0, v0), (u1, v1) in (((0, 0), (w, 0)), ((w, 0), (w, h)), ((w, h), (0, h)), ((0, h), (0, 0))):
        for i in range(samples):
            s = i / float(samples)
            pts.append(cone_point(rec, u0 + (u1 - u0) * s, v0 + (v1 - v0) * s, max_range_m))
    return pts


def cone_edges(rec, samples=CONE_EDGE_SAMPLES, max_range_m=cctv_layout.MAX_RANGE_M):
    """Wireframe of the view cone as segments (p0, p1) in metres: 4 lines apex -> image corners + the closed outline."""
    apex = (rec["x_m"], rec["y_m"], rec["height_m"])
    edges = [(apex, c) for c in cone_corners(rec, max_range_m)]
    ring = cone_outline(rec, samples, max_range_m)
    edges += [(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
    return edges


def footprint_xy(rec, samples=CONE_EDGE_SAMPLES, max_range_m=cctv_layout.MAX_RANGE_M):
    """The view cone's outline seen from above: [[x, y], ...] metres (2 decimals) - the floor / range footprint the
    dashboard draws as the camera's coverage on the floor plan."""
    return [[round(p[0], 2), round(p[1], 2)] for p in cone_outline(rec, samples, max_range_m)]


# ------------------------------------------------------------------ status for the dashboard
FUSION_STATUS = {"live": "online", "holding": "degraded", "fading": "degraded", "offline": "offline"}


def status_from_fusion(fusion_state):
    """cctv_sim.Fusion.camera_state()[0] ('live'|'holding'|'fading'|'offline') -> 'online'|'degraded'|'offline';
    None (no simulated chain running) -> 'simulated'."""
    return FUSION_STATUS.get(fusion_state, "simulated") if fusion_state is not None else "simulated"
