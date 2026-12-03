"""Unit tests for walk_pose.py (pure numpy)."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import walk_pose as wp  # noqa: E402


def cycle():
    times = np.array([0.0, 10.0, 20.0])
    a = np.array([1.0, 0.0, 0.0, 0.0])
    b = wp.normalize([np.cos(0.5), 0.0, np.sin(0.5), 0.0])          # rotation about Y
    rots = np.stack([np.stack([a]), np.stack([b]), np.stack([a])])   # (T=3, J=1, 4)
    trans = np.array([[[0, 0, 0]], [[0, 1, 50]], [[0, 0, 100]]], dtype=float)
    return times, rots, trans


class Pose(unittest.TestCase):
    def test_endpoints_and_middle(self):
        times, rots, trans = cycle()
        r0, t0 = wp.pose_at(times, rots, trans, 0.0)
        np.testing.assert_allclose(r0[0], [1, 0, 0, 0], atol=1e-9)
        rm, tm = wp.pose_at(times, rots, trans, 0.5)
        np.testing.assert_allclose(rm[0], rots[1, 0], atol=1e-9)
        np.testing.assert_allclose(tm[0], [0, 1, 50], atol=1e-9)

    def test_phase_wraps(self):
        times, rots, trans = cycle()
        a = wp.pose_at(times, rots, trans, 0.25)
        b = wp.pose_at(times, rots, trans, 3.25)
        c = wp.pose_at(times, rots, trans, -0.75)
        np.testing.assert_allclose(a[0], b[0], atol=1e-9)
        np.testing.assert_allclose(a[1], c[1], atol=1e-9)

    def test_quaternions_stay_unit_and_take_the_short_arc(self):
        q0 = np.array([1.0, 0, 0, 0])
        q1 = -wp.normalize([np.cos(0.2), np.sin(0.2), 0, 0])         # same rotation, opposite sign
        q = wp.nlerp(q0, q1, 0.5)
        self.assertAlmostEqual(float(np.linalg.norm(q)), 1.0)
        self.assertGreater(q[0], 0.9)                                # no long way round

    def test_root_drift_removed(self):
        _, _, trans = cycle()
        out, drift = wp.remove_root_drift(trans, axis=2)
        self.assertEqual(drift, 100.0)
        self.assertTrue(np.all(out[:, 0, 2] == 0.0))
        self.assertEqual(out[1, 0, 1], 1.0)                          # other axes keep their bob
        self.assertEqual(trans[2, 0, 2], 100.0)                      # input untouched


class Idle(unittest.TestCase):
    def test_idle_is_the_cycle_average_and_unit_length(self):
        times, rots, trans = cycle()
        ri, ti = wp.idle_pose(rots, trans)
        self.assertEqual(ri.shape, (1, 4))
        self.assertAlmostEqual(float(np.linalg.norm(ri[0])), 1.0)
        np.testing.assert_allclose(ti[0], [0, 1 / 3, 50], atol=1e-9)

    def test_blend_ends_and_phase_gap(self):
        times, rots, trans = cycle()
        a = wp.pose_at(times, rots, trans, 0.5)
        b = wp.idle_pose(rots, trans)
        np.testing.assert_allclose(wp.blend_pose(*a, *b, 0.0)[1], a[1])
        np.testing.assert_allclose(wp.blend_pose(*a, *b, 1.0)[1], b[1])
        np.testing.assert_allclose(wp.blend_pose(*a, *b, 7.0)[1], b[1])          # clamped
        self.assertAlmostEqual(wp.phase_gap(0.95, 0.05), 0.1)
        self.assertAlmostEqual(wp.phase_gap(0.2, 0.7), 0.5)


class Phase(unittest.TestCase):
    def test_advances_with_distance_only(self):
        self.assertAlmostEqual(wp.advance_phase(0.0, 75.0, 150.0), 0.5)
        self.assertAlmostEqual(wp.advance_phase(0.9, 30.0, 150.0), 0.1)
        self.assertEqual(wp.advance_phase(0.3, 0.0, 150.0), 0.3)     # standing still: no stepping
        self.assertEqual(wp.advance_phase(0.3, -5.0, 150.0), 0.3)
        self.assertEqual(wp.advance_phase(0.3, 10.0, 0.0), 0.3)


if __name__ == "__main__":
    unittest.main()
