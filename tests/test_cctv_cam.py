"""Unit tests for cctv_cam.py (numpy only). Worked example from docs/LIVE_HEATMAP_DESIGN.md section 4.

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
from cctv_cam import VirtualCamera  # noqa: E402


def doc_cam():
    return VirtualCamera(0, 0, 4.5, yaw_deg=0, pitch_deg=30, width_px=1920, height_px=1080, hfov_deg=90)


class WorkedExample(unittest.TestCase):
    def test_focal_and_depth(self):
        cam = doc_cam()
        self.assertAlmostEqual(cam.f, 960.0, places=6)
        _, _, d = cam.floor_to_pixel(10.0, 0.0)
        self.assertAlmostEqual(float(d), 10 * math.cos(math.radians(30)) + 4.5 * 0.5, places=6)  # 10.91

    def test_foot_head_box(self):
        cam = doc_cam()
        box = cam.person_box(10.0, 0.0)
        x1, y1, x2, y2 = box
        self.assertAlmostEqual(y2, 443, delta=1)         # foot row
        self.assertAlmostEqual(y1, 294, delta=1)         # head row
        self.assertAlmostEqual(x2 - x1, 44, delta=1)     # width
        self.assertAlmostEqual(y2 - y1, 149, delta=1.5)  # height
        self.assertAlmostEqual(0.5 * (x1 + x2), 960.0, delta=1e-6)  # on the centre column

    def test_back_projection(self):
        cam = doc_cam()
        X, Y = cam.box_to_floor(cam.person_box(10.0, 0.0))
        self.assertAlmostEqual(X, 10.0, delta=0.01)
        self.assertAlmostEqual(Y, 0.0, delta=0.01)


class RoundTrip(unittest.TestCase):
    def test_grid_all_yaws(self):
        for yaw in (0, 37, 90, 180, -120):
            cam = VirtualCamera(3.0, -2.0, 4.5, yaw_deg=yaw)
            worst, n = 0.0, 0
            for fx in np.arange(1.0, 25.0, 1.0):          # distance along the view direction
                for fy in np.arange(-10.0, 10.5, 1.0):    # lateral offset to the camera's right
                    ps = math.radians(yaw)
                    x = 3.0 + fx * math.cos(ps) + fy * math.sin(ps)
                    y = -2.0 + fx * math.sin(ps) - fy * math.cos(ps)
                    if not cam.floor_visible(x, y):
                        continue
                    u, v, _ = cam.floor_to_pixel(x, y)
                    X, Y = cam.pixel_to_floor(float(u), float(v))
                    worst = max(worst, math.hypot(X - x, Y - y))
                    n += 1
            self.assertGreater(n, 100)
            self.assertLess(worst, 0.01, f"yaw {yaw}")

    def test_yaw_convention(self):
        """yaw 90 looks along +Y: a point ahead on +Y is on the centre column; +X is to the camera's right."""
        cam = VirtualCamera(0, 0, 4.5, yaw_deg=90)
        u, _, _ = cam.floor_to_pixel(0.0, 10.0)
        self.assertAlmostEqual(float(u), 960.0, places=6)
        u2, _, _ = cam.floor_to_pixel(2.0, 10.0)
        self.assertGreater(float(u2), 960.0)

    def test_homography_matches_projection(self):
        cam = VirtualCamera(1, 2, 4.0, yaw_deg=20)
        p = cam.Hm @ np.array([8.0, 5.0, 1.0])
        u, v, _ = cam.floor_to_pixel(8.0, 5.0)
        self.assertAlmostEqual(p[0] / p[2], float(u), places=6)
        self.assertAlmostEqual(p[1] / p[2], float(v), places=6)


class Visibility(unittest.TestCase):
    def test_behind_camera_rejected(self):
        cam = doc_cam()
        self.assertFalse(bool(cam.floor_visible(-10.0, 0.0)))
        self.assertTrue(np.isnan(cam.floor_to_pixel(-10.0, 0.0)[0]))
        self.assertIsNone(cam.person_box(-10.0, 0.0))
        self.assertFalse(cam.person_visible(-10.0, 0.0))

    def test_outside_image_rejected(self):
        cam = doc_cam()
        self.assertFalse(bool(cam.floor_visible(10.0, 30.0)))    # far to the side
        self.assertFalse(bool(cam.floor_visible(1.0, 0.0)))      # too close: below the bottom edge
        self.assertTrue(bool(cam.floor_visible(10.0, 0.0)))

    def test_above_horizon_pixel_not_floor(self):
        # vertical half-FOV = atan(540/960) = 29.4 deg: with pitch 30 the top row still points 0.6 deg DOWN (hits the
        # floor ~400 m away - the true numbers, not 'sky'), so use pitch 10: top row is 19.4 deg ABOVE the horizon.
        cam = VirtualCamera(0, 0, 4.5, pitch_deg=10)
        self.assertIsNone(cam.pixel_to_floor(960, 0))
        self.assertIsNotNone(cam.pixel_to_floor(960, 1079))
        self.assertGreater(doc_cam().pixel_to_floor(960, 0)[0], 300.0)


class Sensitivity(unittest.TestCase):
    def test_three_pixel_foot_error(self):
        cam = doc_cam()
        for dist, expect in ((10.0, 0.08), (20.0, 0.26)):
            _, v, _ = cam.floor_to_pixel(dist, 0.0)
            X, _ = cam.pixel_to_floor(960.0, float(v) - 3.0)     # feet detected 3 px too high
            self.assertAlmostEqual(abs(X - dist), expect, delta=0.03)


if __name__ == "__main__":
    unittest.main()
