"""Three saved camera views with a smooth glide between them. Pure pxr (Gf) + json - no omni / Kit imports,
so it is unit tested without Isaac Sim (tests/test_camera_rig.py); dt_heatmap.py does the Kit side.

    Camera 1 = /Root/Camera of the stage (its pose + lens are read, the prim itself is never moved)
    Camera 2 = top-down view 93.6 m above the store, lens fitted so the whole building fills the viewport
    Camera 3 = high view from the front right (south-east) over the parking lot and the store (overview_pose),
               lens fitted so the parking lot + building fill the viewport

The viewport always looks through Kit's own perspective camera; a camera button glides that camera
(position, rotation, lens) to the saved view in TRANSITION_S seconds with an ease-in-out curve.
The view you leave is remembered as that camera's new pose (data/cameras.json); "Reset cameras" forgets
them. From the free view (no camera chosen yet) a glide always starts at Camera 1, as agreed.
"Save current view as Camera N" (dashboard save_camera) stores what is on screen as that camera's pose.
"""

import json
import math
import os

from pxr import Gf

CAMERA_NAMES = ("Camera 1", "Camera 2", "Camera 3")
TRANSITION_S = 1.5
FIT_MARGIN = 0.92             # Camera 2 lens: building fills 92 % of the view

# Camera 2 default: world matrix given by the user (stage units = cm, USD row-vector convention)
CAMERA2_MATRIX = Gf.Matrix4d(
    (0.9999998629221643, 0.0005235987516549615, -3.695757214801018e-16, 0),
    (-0.0005235474092232448, 0.9999018061095349, -0.014003715114223313, 0),
    (-0.000007332327751969504, 0.014003713194624354, 0.9999019431739292, 0),
    (6.062683748929963, 344.8624894572626, 9358.00702866411, 1),
)
DEFAULT_H_APERTURE = 20.955   # Kit default (mm)
DEFAULT_FOCAL = 18.147


class Pose:
    """A camera view: world matrix (rotation + translation, no scale), lens and the point it orbits around."""

    def __init__(self, matrix, focal_length=DEFAULT_FOCAL, h_aperture=DEFAULT_H_APERTURE, coi=None):
        self.matrix = _clean(Gf.Matrix4d(matrix))
        self.focal_length = float(focal_length)
        self.h_aperture = float(h_aperture)
        if coi is None:   # default: 10 m straight ahead
            coi = self.position + self.forward * 1000.0
        self.coi = Gf.Vec3d(*coi)

    @property
    def position(self):
        return self.matrix.ExtractTranslation()

    @property
    def forward(self):
        return self.matrix.TransformDir(Gf.Vec3d(0, 0, -1)).GetNormalized()

    @property
    def rotation(self):
        return self.matrix.ExtractRotationQuat().GetNormalized()

    def to_json(self):
        return {"matrix": [self.matrix[r][c] for r in range(4) for c in range(4)],
                "focal_length": self.focal_length, "horizontal_aperture": self.h_aperture,
                "center_of_interest": list(self.coi)}

    @classmethod
    def from_json(cls, d):
        m = d["matrix"]
        return cls(Gf.Matrix4d(*[m[r * 4:(r + 1) * 4] for r in range(4)]), d["focal_length"],
                   d["horizontal_aperture"], d.get("center_of_interest"))

    def same_as(self, other, pos_tol=1.0, rot_tol_deg=0.1, lens_tol=0.01):
        rot = math.degrees(_quat_angle(self.rotation, other.rotation))
        return ((self.position - other.position).GetLength() <= pos_tol and rot <= rot_tol_deg
                and abs(self.focal_length - other.focal_length) <= lens_tol
                and abs(self.h_aperture - other.h_aperture) <= lens_tol)


def _clean(m):
    """Drop scale / shear: keep an orthonormal rotation + translation."""
    t = m.ExtractTranslation()
    q = m.ExtractRotationQuat().GetNormalized()
    out = Gf.Matrix4d(1.0).SetRotate(q)
    out.SetTranslateOnly(t)
    return out


def _quat_angle(a, b):
    d = abs(a.GetReal() * b.GetReal() + Gf.Dot(a.GetImaginary(), b.GetImaginary()))
    return 2.0 * math.acos(min(1.0, d))


def ease(t):
    """Smooth ease-in-out (smootherstep): starts and ends with zero speed and zero acceleration."""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def interpolate(a, b, t):
    """Pose between a (t=0) and b (t=1): position / lens / orbit point linear, rotation spherical (slerp)."""
    k = ease(t)
    qa, qb = a.rotation, b.rotation
    if Gf.Dot(qa.GetImaginary(), qb.GetImaginary()) + qa.GetReal() * qb.GetReal() < 0:
        qb = -qb   # shortest way round
    q = Gf.Slerp(k, qa, qb)
    m = Gf.Matrix4d(1.0).SetRotate(q.GetNormalized())
    m.SetTranslateOnly(a.position + (b.position - a.position) * k)
    return Pose(m, a.focal_length + (b.focal_length - a.focal_length) * k,
                a.h_aperture + (b.h_aperture - a.h_aperture) * k, a.coi + (b.coi - a.coi) * k)


def fit_focal(matrix, h_aperture, aspect, points, margin=FIT_MARGIN):
    """Focal length (mm) at which all world `points` fit in a viewport of width/height `aspect`.
    Kit keeps the horizontal aperture and derives the vertical one from the viewport aspect."""
    inv = _clean(Gf.Matrix4d(matrix)).GetInverse()
    sx = sy = 1e-9
    for p in points:
        c = inv.Transform(Gf.Vec3d(*p))
        depth = -c[2]                      # cameras look down -Z
        if depth <= 1e-6:
            continue
        sx = max(sx, abs(c[0]) / depth)
        sy = max(sy, abs(c[1]) / depth)
    v_aperture = h_aperture / max(aspect, 1e-6)
    return margin * min(h_aperture / (2.0 * sx), v_aperture / (2.0 * sy))


# Camera 3 default: looks at the centre of parking lot + building from the front right (compass direction of the
# camera seen from the site centre, clockwise from +Y = north; 180 = south = entrance side, 90 = east), from high up
OVERVIEW_AZIMUTH_DEG = 150.0
OVERVIEW_ELEVATION_DEG = 38.0
OVERVIEW_REF_FOCAL = 24.0     # distance: the site fits a 24 mm lens (fill 1.0); the lens is then fitted (fit_focal)
# Used when the stage has neither prim: /Root/SM_ParkingLot_Base and /Root/SM_SMBuilding of the store stage (cm)
SITE_BOX_FALLBACK = ((-2745.0, -7322.5, -12.0), (2745.0, 3117.5, -12.0))
BUILDING_BOX_FALLBACK = ((-2075.0, -2342.5, 0.0), (2075.0, 2342.5, 900.0))


def box_corners(boxes):
    """8 corners of every (min, max) box."""
    return [(x, y, z) for lo, hi in boxes for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


def overview_pose(boxes, aspect=16.0 / 9.0, azimuth_deg=OVERVIEW_AZIMUTH_DEG, elevation_deg=OVERVIEW_ELEVATION_DEG,
                  h_aperture=DEFAULT_H_APERTURE, ref_focal=OVERVIEW_REF_FOCAL, margin=FIT_MARGIN):
    """Camera 3 default: a high view of all `boxes` (world (min, max) pairs, e.g. parking lot + building; Z-up).
    The camera looks at the centre of their union from `azimuth_deg` (compass direction from that centre to the
    camera, clockwise from +Y) and `elevation_deg` above the horizon, at the smallest distance at which every
    corner fits a `ref_focal` lens; then the lens is fitted to the viewport aspect (fit_focal) so the boxes fill
    `margin` of the view. Returns a Pose orbiting around the centre of the union (on its floor)."""
    boxes = [(Gf.Vec3d(*lo), Gf.Vec3d(*hi)) for lo, hi in boxes]
    if not boxes:
        raise ValueError("overview_pose: no boxes")
    lo = Gf.Vec3d(*(min(b[0][k] for b in boxes) for k in range(3)))
    hi = Gf.Vec3d(*(max(b[1][k] for b in boxes) for k in range(3)))
    c = (lo + hi) * 0.5
    up = Gf.Vec3d(0, 0, 1)
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    to_eye = Gf.Vec3d(math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))
    fwd = -to_eye
    right = Gf.Cross(fwd, up).GetNormalized()
    cam_up = Gf.Cross(right, fwd).GetNormalized()
    tan_h = h_aperture / (2.0 * ref_focal)
    tan_v = tan_h / max(aspect, 1e-6)
    corners = box_corners(boxes)
    dist = 0.0
    for p in corners:
        d = Gf.Vec3d(*p) - c
        dist = max(dist, max(abs(Gf.Dot(d, right)) / tan_h, abs(Gf.Dot(d, cam_up)) / tan_v) - Gf.Dot(d, fwd))
    eye = c + to_eye * dist
    matrix = Gf.Matrix4d(1.0).SetLookAt(eye, c, up).GetInverse()
    focal = fit_focal(matrix, h_aperture, aspect, corners, margin)
    return Pose(matrix, focal, h_aperture, Gf.Vec3d(c[0], c[1], lo[2]))


FOCUS_ELEVATION_DEG = 50.0    # focus view (dashboard "focus" command): looks down at the object at this angle
FOCUS_FILL = 0.7              # ... and the object's bounding box fills 70 % of the view


def focus_pose(bmin, bmax, eye=None, aspect=16.0 / 9.0, up_axis="Z", min_distance=0.0,
               focal_length=DEFAULT_FOCAL, h_aperture=DEFAULT_H_APERTURE,
               elevation_deg=FOCUS_ELEVATION_DEG, fill=FOCUS_FILL, visible_x=(0.0, 1.0)):
    """Angled view framing the world box (bmin, bmax): looks at the box centre from above at `elevation_deg`,
    facing the box's long side (the front of a shelf), from the side the camera `eye` is on now (so the glide
    does not swing round the object). The distance is the smallest at which all 8 box corners fit inside
    `fill` of the view. visible_x = (left, right) part of the view width (0..1) that is not covered, e.g. by the
    Store Insights window floating over the stream: the box is framed and centred inside it.
    Returns a Pose orbiting around the box centre."""
    up = Gf.Vec3d(0, 0, 1) if str(up_axis).upper() == "Z" else Gf.Vec3d(0, 1, 0)
    ha, hb = (Gf.Vec3d(1, 0, 0), Gf.Vec3d(0, 1, 0)) if up[2] else (Gf.Vec3d(1, 0, 0), Gf.Vec3d(0, 0, 1))
    lo, hi = Gf.Vec3d(*bmin), Gf.Vec3d(*bmax)
    c = (lo + hi) * 0.5
    size = hi - lo
    sa, sb = abs(Gf.Dot(size, ha)), abs(Gf.Dot(size, hb))
    to_eye = None
    if eye is not None:
        v = Gf.Vec3d(*eye) - c
        v = v - up * Gf.Dot(v, up)                  # horizontal part
        if v.GetLength() > 1e-6:
            to_eye = v.GetNormalized()
    if max(sa, sb) > 1.3 * max(min(sa, sb), 1e-9):  # elongated: look at the long side
        side = hb if sa >= sb else ha
        if to_eye is not None and Gf.Dot(to_eye, side) < 0:
            side = -side
    else:                                           # roughly square: keep the current direction
        side = to_eye if to_eye is not None else -hb
    el = math.radians(elevation_deg)
    fwd = (-side * math.cos(el) - up * math.sin(el)).GetNormalized()    # camera -> object, looking down
    right = Gf.Cross(fwd, up).GetNormalized()
    cam_up = Gf.Cross(right, fwd).GetNormalized()
    x0, x1 = max(0.0, min(visible_x)), min(1.0, max(visible_x))
    if x1 - x0 < 0.2:                               # (almost) nothing visible: use the whole view
        x0, x1 = 0.0, 1.0
    tan_full = h_aperture / (2.0 * focal_length)
    tan_v = tan_full * fill / max(aspect, 1e-6)
    tan_h = tan_full * fill * (x1 - x0)            # half width of the visible part
    shift = (x0 + x1) - 1.0                         # its centre in NDC (-1 left .. 1 right)
    dist = float(min_distance)
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                d = Gf.Vec3d(x, y, z) - c
                need = max(abs(Gf.Dot(d, right)) / tan_h, abs(Gf.Dot(d, cam_up)) / tan_v) - Gf.Dot(d, fwd)
                dist = max(dist, need)
    eye_pos = c - fwd * dist - right * (shift * dist * tan_full)   # slide sideways: box centre at `shift`
    matrix = Gf.Matrix4d(1.0).SetLookAt(eye_pos, eye_pos + fwd, up).GetInverse()
    return Pose(matrix, focal_length, h_aperture, c)


class CameraRig:
    """Saved poses + the glide state. The Kit side reads/writes the real viewport camera."""

    def __init__(self, json_path):
        self.json_path = json_path
        self.saved = self._load()          # name -> Pose (only views the user has moved)
        self.defaults = {}                 # name -> Pose, computed from the stage
        self.current = None                # camera currently shown (None = free view)
        self._glide = None                 # (start Pose, target Pose, t0, name - None for a focus glide)
        self._free_from_view = False       # free view reached by a focus glide: next glide starts from the view

    # ---------------------------------------------------------------- poses
    def set_defaults(self, camera1, camera2, camera3=None):
        self.defaults = {"Camera 1": camera1, "Camera 2": camera2}
        if camera3 is not None:
            self.defaults["Camera 3"] = camera3

    def pose(self, name):
        return self.saved.get(name) or self.defaults.get(name)

    @property
    def busy(self):
        return self._glide is not None

    # ---------------------------------------------------------------- user actions
    def request(self, name, view, now):
        """Camera button. `view` = pose the viewport shows right now. Returns False if ignored
        (glide running, unknown camera, already there). The view being left is remembered first."""
        if self.busy or name not in CAMERA_NAMES or self.pose(name) is None:
            return False
        if self.current == name:
            return False
        if self.current is not None:       # remember where the user left the previous camera
            self.remember(self.current, view)
            start = view
        elif name == "Camera 1" or (self._free_from_view and view is not None):
            start = view                   # free view -> Camera 1 (or after a focus): glide from what is on screen
        else:
            start = self.pose("Camera 1")  # free view -> Camera 2 / 3: always starts at Camera 1 (agreed)
        self._glide = (start, self.pose(name), now, name)
        self._free_from_view = False
        return True

    def glide_to(self, target, view, now):
        """Glide to any pose (e.g. framing an object for the dashboard's "focus"). A glide already running
        is redirected from where the camera is now. The camera view being left is remembered as for a camera
        button; afterwards the view is free (no camera chosen) and the next camera glide starts from it.
        Returns False if there is no start view."""
        if self._glide is not None:
            start0, target0, t0, _ = self._glide
            view = interpolate(start0, target0, (now - t0) / TRANSITION_S)
        elif self.current is not None:
            self.remember(self.current, view)
        if view is None:
            return False
        self.current = None
        self._glide = (view, target, now, None)
        self._free_from_view = True
        return True

    def remember(self, name, view):
        if view is not None and not (self.pose(name) and self.pose(name).same_as(view)):
            self.saved[name] = view
            self._save()

    def save_view(self, name, view):
        """Dashboard "Save current view as <name>": the view on screen becomes that camera's pose (written to
        cameras.json, also when it equals the default) and the view counts as showing that camera. Ignored (False)
        while a glide runs, for an unknown camera or without a view."""
        if self.busy or name not in CAMERA_NAMES or view is None:
            return False
        self.saved[name] = view
        self._save()
        self.current = name
        self._free_from_view = False
        return True

    def reset(self):
        """Forget every remembered view; the next glide goes to the default poses."""
        self.saved = {}
        self._save()
        self._glide = None
        self.current = None
        self._free_from_view = False

    def cancel(self):
        self._glide = None

    def update(self, now):
        """Per frame: the pose to show (or None when not gliding) and whether the glide just finished."""
        if self._glide is None:
            return None, False
        start, target, t0, name = self._glide
        t = (now - t0) / TRANSITION_S
        if t >= 1.0:
            self._glide = None
            self.current = name
            return target, True
        return interpolate(start, target, t), False

    # ---------------------------------------------------------------- file
    def _load(self):
        try:
            with open(self.json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {n: Pose.from_json(d) for n, d in data.get("cameras", {}).items() if n in CAMERA_NAMES}
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _save(self):
        data = {
            "_readme": "Camera views remembered by the hover.extension.python Store Insights window (stage units = cm). "
                       "Delete an entry (or press 'Reset cameras') to go back to the default view.",
            "cameras": {n: p.to_json() for n, p in sorted(self.saved.items())},
        }
        tmp = self.json_path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.json_path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
                f.write("\n")
            os.replace(tmp, self.json_path)   # atomic: never a half-written file
        except OSError:
            pass
