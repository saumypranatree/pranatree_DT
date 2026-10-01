"""Unit tests for camera_rig.py (pxr Gf only - no Isaac Sim needed).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import camera_rig  # noqa: E402
from camera_rig import CameraRig, Pose  # noqa: E402
from pxr import Gf  # noqa: E402


def look_at(eye, target, up=(0, 0, 1)):
    """Camera world matrix at `eye` looking at `target` (Z-up stage)."""
    return Gf.Matrix4d(1.0).SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*target), Gf.Vec3d(*up)).GetInverse()


CAM1 = Pose(look_at((2757, -1262, 1909), (0, 0, 0)), 18.147, 20.955, (0, 0, 0))
CAM2 = Pose(camera_rig.CAMERA2_MATRIX, 22.0, 20.955, (6, 345, 0))


class EaseTest(unittest.TestCase):
    def test_ends_and_monotonic(self):
        self.assertEqual(camera_rig.ease(0.0), 0.0)
        self.assertEqual(camera_rig.ease(1.0), 1.0)
        vals = [camera_rig.ease(k / 100) for k in range(101)]
        self.assertTrue(all(b >= a for a, b in zip(vals, vals[1:])))

    def test_gentle_start_and_end(self):
        """Ease-in-out: almost no movement in the first and last 5 % of the time."""
        self.assertLess(camera_rig.ease(0.05), 0.002)
        self.assertGreater(camera_rig.ease(0.95), 0.998)


class InterpolateTest(unittest.TestCase):
    def test_endpoints(self):
        self.assertTrue(camera_rig.interpolate(CAM1, CAM2, 0.0).same_as(CAM1))
        self.assertTrue(camera_rig.interpolate(CAM1, CAM2, 1.0).same_as(CAM2))

    def test_smooth_no_jumps(self):
        """60 frames: no step moves or turns much more than the average step."""
        poses = [camera_rig.interpolate(CAM1, CAM2, k / 60) for k in range(61)]
        moves = [(b.position - a.position).GetLength() for a, b in zip(poses, poses[1:])]
        turns = [camera_rig._quat_angle(a.rotation, b.rotation) for a, b in zip(poses, poses[1:])]
        self.assertLess(max(moves), 2.5 * sum(moves) / len(moves))
        self.assertLess(max(turns), 2.5 * sum(turns) / len(turns))

    def test_rotation_stays_orthonormal(self):
        m = camera_rig.interpolate(CAM1, CAM2, 0.37).matrix
        for r in range(3):
            row = Gf.Vec3d(m[r][0], m[r][1], m[r][2])
            self.assertAlmostEqual(row.GetLength(), 1.0, places=6)

    def test_camera2_looks_down(self):
        self.assertLess(CAM2.forward[2], -0.999)


class FitFocalTest(unittest.TestCase):
    def test_store_fits(self):
        """Building box (41.5 x 46.8 x 9 m) fits inside the view at the fitted lens, with margin."""
        corners = [(x, y, z) for x in (-2075, 2075) for y in (-2340, 2340) for z in (0, 900)]
        aspect = 1290 / 730
        f = camera_rig.fit_focal(CAM2.matrix, 20.955, aspect, corners)
        inv = CAM2.matrix.GetInverse()
        for p in corners:
            c = inv.Transform(Gf.Vec3d(*p))
            self.assertLessEqual(abs(c[0]) / -c[2] * f, 20.955 / 2 + 1e-6)
            self.assertLessEqual(abs(c[1]) / -c[2] * f, 20.955 / aspect / 2 + 1e-6)
        self.assertTrue(15.0 < f < 40.0, f)


class RigTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "cameras.json")
        self.rig = CameraRig(self.path)
        self.rig.set_defaults(CAM1, CAM2)
        self.free = Pose(look_at((0, -3000, 500), (0, 0, 0)))

    def run_glide(self, t0):
        pose, done, t = None, False, t0
        while not done:
            t += 1 / 30
            pose, done = self.rig.update(t)
        return pose, t

    def test_free_view_to_camera2_starts_at_camera1(self):
        self.assertTrue(self.rig.request("Camera 2", self.free, 0.0))
        first, _ = self.rig.update(0.0)
        self.assertTrue(first.same_as(CAM1))
        last, _ = self.run_glide(0.0)
        self.assertTrue(last.same_as(CAM2))
        self.assertEqual(self.rig.current, "Camera 2")

    def test_clicks_ignored_while_gliding(self):
        self.rig.request("Camera 2", self.free, 0.0)
        self.assertFalse(self.rig.request("Camera 1", self.free, 0.5))
        self.assertFalse(self.rig.request("Camera 2", self.free, 0.5))

    def test_duration(self):
        self.rig.request("Camera 1", self.free, 10.0)
        _, end = self.run_glide(10.0)
        self.assertAlmostEqual(end - 10.0, camera_rig.TRANSITION_S, delta=1 / 30 + 1e-9)

    def test_back_glides_from_camera2_and_remembers_moves(self):
        self.rig.request("Camera 2", self.free, 0.0)
        self.run_glide(0.0)
        moved = Pose(look_at((500, 300, 8000), (500, 300, 0), up=(0, 1, 0)), 25.0)
        self.assertTrue(self.rig.request("Camera 1", moved, 5.0))
        first, _ = self.rig.update(5.0)
        self.assertTrue(first.same_as(moved))                 # glide starts where the user left Camera 2
        self.assertTrue(self.rig.pose("Camera 2").same_as(moved))
        reloaded = CameraRig(self.path)                       # remembered across restarts
        self.assertTrue(reloaded.saved["Camera 2"].same_as(moved))

    def test_same_camera_ignored(self):
        self.rig.request("Camera 1", self.free, 0.0)
        self.run_glide(0.0)
        self.assertFalse(self.rig.request("Camera 1", self.free, 9.0))

    def test_reset(self):
        self.rig.saved["Camera 1"] = self.free
        self.rig.reset()
        self.assertTrue(self.rig.pose("Camera 1").same_as(CAM1))
        self.assertEqual(CameraRig(self.path).saved, {})

    def test_bad_file_ignored(self):
        with open(self.path, "w") as f:
            f.write("{not json")
        self.assertEqual(CameraRig(self.path).saved, {})


if __name__ == "__main__":
    unittest.main()
