"""Virtual CCTV camera geometry (pinhole model). Pure Python + numpy - no omni / pxr imports.

Used to turn the simulated shopper positions into pixel boxes (what a real detector would output) and back into
floor positions (what the real chain would compute). See docs/LIVE_HEATMAP_DESIGN.md section 4.

COORDINATE FRAME (store frame): X, Y = floor metres (= stage cm / 100), Z up, floor at Z = 0.
YAW CONVENTION: yaw_deg is the compass direction of the optical axis seen from ABOVE, measured counter-clockwise
from +X (right-handed, Z-up):  yaw 0 -> looks along +X,  yaw 90 -> looks along +Y,  yaw 180 -> -X,  yaw -90 -> -Y.
PITCH: pitch_deg is how far the optical axis points DOWN from horizontal (30 = tilted down 30 degrees).
Image: u to the right, v downward, origin top-left; principal point at the image centre (no lens distortion).

ASSUMED (owner gave no real camera specs): height 4.5 m, pitch 30 deg, hFOV 90 deg, 1920x1080, person 1.7 m tall
and 0.5 m shoulder width. Replace with measurements (phase 7).
"""

import math

import numpy as np

# ---- ASSUMED defaults (design doc section 3: "owner, no real specs") ----
DEFAULT_HEIGHT_M = 4.5          # ASSUMED mounting height
DEFAULT_PITCH_DEG = 30.0        # ASSUMED tilt down
DEFAULT_HFOV_DEG = 90.0         # ASSUMED horizontal field of view
DEFAULT_WIDTH_PX = 1920         # ASSUMED
DEFAULT_HEIGHT_PX = 1080        # ASSUMED
PERSON_HEIGHT_M = 1.7           # ASSUMED
PERSON_SHOULDER_M = 0.5         # ASSUMED
MIN_DEPTH_M = 0.1               # points closer than this along the optical axis count as "not in front"


class VirtualCamera:
    """One ceiling / wall camera. All positions in the store frame (metres)."""

    def __init__(self, x, y, height=DEFAULT_HEIGHT_M, yaw_deg=0.0, pitch_deg=DEFAULT_PITCH_DEG,
                 width_px=DEFAULT_WIDTH_PX, height_px=DEFAULT_HEIGHT_PX, hfov_deg=DEFAULT_HFOV_DEG, name=""):
        self.name = name
        self.pos = np.array([float(x), float(y), float(height)])
        self.yaw_deg = float(yaw_deg)
        self.pitch_deg = float(pitch_deg)
        self.w = int(width_px)
        self.h = int(height_px)
        self.hfov_deg = float(hfov_deg)
        # f_px = (W/2) / tan(hFOV/2): pixels per unit of (lateral / depth). Square pixels -> same f for u and v.
        self.f = (self.w / 2.0) / math.tan(math.radians(self.hfov_deg) / 2.0)
        self.cx = self.w / 2.0
        self.cy = self.h / 2.0
        self.K = np.array([[self.f, 0.0, self.cx], [0.0, self.f, self.cy], [0.0, 0.0, 1.0]])
        a, psi = math.radians(self.pitch_deg), math.radians(self.yaw_deg)
        # Camera axes in the store frame. forward = optical axis; right = image +u; down = image +v.
        # For yaw 0 these give exactly the design-doc formulas (Zc = X cos a + H sin a;
        # v - cy = f (-X sin a + H cos a) / Zc; u - cx = f (-Y) / Zc).
        self.forward = np.array([math.cos(a) * math.cos(psi), math.cos(a) * math.sin(psi), -math.sin(a)])
        self.right = np.array([math.sin(psi), -math.cos(psi), 0.0])
        self.down = np.array([-math.sin(a) * math.cos(psi), -math.sin(a) * math.sin(psi), -math.cos(a)])
        # Rows = camera axes: rotation world->camera. Pixel = K * R * (P - C).
        self.R = np.vstack([self.right, self.down, self.forward])
        # Floor homography: for P = (X, Y, 0) the Z column drops out:  s*[u v 1]^T = Hm * [X Y 1]^T
        # with Hm = K * [R[:,0], R[:,1], -R @ C]. Its inverse maps pixel -> floor.
        self.Hm = self.K @ np.column_stack([self.R[:, 0], self.R[:, 1], -self.R @ self.pos])
        self.Hinv = np.linalg.inv(self.Hm)

    # ---- projection ----
    def project(self, points):
        """World points (N,3) or (3,) -> (u, v, depth). depth = distance along the optical axis (>0 = in front).
        u, v are NaN where depth <= MIN_DEPTH_M (behind the camera: the division would mirror the point)."""
        p = np.atleast_2d(np.asarray(points, dtype=float)) - self.pos
        cam = p @ self.R.T
        depth = cam[:, 2]
        ok = depth > MIN_DEPTH_M
        safe = np.where(ok, depth, 1.0)
        u = np.where(ok, self.cx + self.f * cam[:, 0] / safe, np.nan)
        v = np.where(ok, self.cy + self.f * cam[:, 1] / safe, np.nan)
        return u, v, depth

    def floor_to_pixel(self, x, y):
        """Floor point (x, y, 0) -> (u, v, depth). Arrays or scalars; NaN pixel if behind the camera."""
        x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
        pts = np.stack([x.ravel(), y.ravel(), np.zeros(x.size)], axis=1)
        u, v, d = self.project(pts)
        sh = x.shape
        return u.reshape(sh), v.reshape(sh), d.reshape(sh)

    def person_box(self, x, y, height=PERSON_HEIGHT_M, shoulder=PERSON_SHOULDER_M):
        """Person standing at floor (x, y) -> (x1, y1, x2, y2) pixel box, or None if the feet are behind the camera.
        Vertical extent = projection of the feet (z=0) and the head (z=height). Width = shoulder * f / depth, with
        depth taken at the FEET so the doc number (44 px at 10 m) reproduces; the box is centred on the feet column
        (a tilted camera shifts the head column slightly - ignored, it is a few pixels). Not clipped to the image."""
        uf, vf, df = self.project([x, y, 0.0])
        uh, vh, dh = self.project([x, y, height])
        if not (df[0] > MIN_DEPTH_M and dh[0] > MIN_DEPTH_M):
            return None
        half = 0.5 * shoulder * self.f / df[0]
        return (float(uf[0] - half), float(vh[0]), float(uf[0] + half), float(vf[0]))

    @staticmethod
    def box_feet(box):
        """Feet point of a detection = bottom-centre of its box (what a tracker reports as 'where they stand')."""
        return 0.5 * (box[0] + box[2]), box[3]

    # ---- back-projection ----
    def pixel_to_floor(self, u, v):
        """Pixel -> floor point (X, Y) metres via the inverse homography. Valid ONLY for pixels whose ray hits the
        floor in front of the camera (below the horizon); otherwise returns None. Scalars only."""
        ray = self.R.T @ np.linalg.inv(self.K) @ np.array([u, v, 1.0])   # world direction of the pixel's ray
        if ray[2] >= -1e-9:                                              # pointing level / upward: never hits floor
            return None
        t = -self.pos[2] / ray[2]
        p = self.pos + t * ray
        return float(p[0]), float(p[1])

    def box_to_floor(self, box):
        """Detection box -> floor metres of its bottom-centre."""
        return self.pixel_to_floor(*self.box_feet(box))

    # ---- visibility ----
    def pixel_inside(self, u, v, margin=0.0):
        return (u >= margin) & (u <= self.w - margin) & (v >= margin) & (v <= self.h - margin)

    def floor_visible(self, x, y, margin=0.0):
        """Boolean array: floor point is in front of the camera AND inside the image."""
        u, v, d = self.floor_to_pixel(x, y)
        with np.errstate(invalid="ignore"):
            return (d > MIN_DEPTH_M) & self.pixel_inside(u, v, margin)

    def person_visible(self, x, y, margin=0.0):
        """Whole person (feet AND head) inside the image - what a detector needs for a clean box."""
        box = self.person_box(x, y)
        if box is None:
            return False
        return bool(box[1] >= margin and box[3] <= self.h - margin and box[0] >= margin and box[2] <= self.w - margin)

    def ground_distance(self, x, y):
        return np.hypot(np.asarray(x, float) - self.pos[0], np.asarray(y, float) - self.pos[1])
