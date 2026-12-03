"""Unit tests for people_view.py (pure numpy, no Isaac Sim needed)."""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import cctv_cam  # noqa: E402
import cctv_layout  # noqa: E402
import people_view as pv  # noqa: E402

CAM = cctv_cam.VirtualCamera(0.0, 0.0, 4.5, yaw_deg=0.0, pitch_deg=30.0, name="T")       # looks along +X, 30 deg down
PROJECT = pv.virtual_camera_project(CAM)
BOUNDS = (-30.0, -30.0, 30.0, 30.0)


def maps_with(*occluders):
    """occluders: (x0, y0, x1, y1, z_lo, z_hi)."""
    occ = [("o", "shelf", (a, b, c, d), lo, hi) for a, b, c, d, lo, hi in occluders]
    return cctv_layout.occluder_maps(occ, BOUNDS)


class BoxTest(unittest.TestCase):
    def test_matches_the_pinhole_person_box(self):
        b = pv.people_boxes(PROJECT, CAM, None, [(7, 8.0, 0.0)])
        self.assertEqual(len(b), 1)
        x1, y1, x2, y2 = CAM.person_box(8.0, 0.0)                    # feet and head rows must agree exactly
        self.assertAlmostEqual(b[0]["y"], y1 / CAM.h, 3)
        self.assertAlmostEqual(b[0]["y"] + b[0]["h"], y2 / CAM.h, 3)
        self.assertAlmostEqual(b[0]["x"] + b[0]["w"] / 2, 0.5, 2)    # on the optical axis: centred
        self.assertAlmostEqual(b[0]["w"], (x2 - x1) / CAM.w, delta=0.15 * (x2 - x1) / CAM.w)
        self.assertEqual((b[0]["id"], b[0]["occ"]), (7, False))
        self.assertAlmostEqual(b[0]["d"], 8.0, 1)

    def test_a_nearer_person_has_a_bigger_box(self):
        b = {x["id"]: x for x in pv.people_boxes(PROJECT, CAM, None, [(1, 5.0, 0.0), (2, 12.0, 0.0)])}
        self.assertGreater(b[1]["h"], b[2]["h"])
        self.assertGreater(b[1]["y"] + b[1]["h"], b[2]["y"] + b[2]["h"])        # nearer feet are lower in the image

    def test_drawn_far_to_near(self):
        out = pv.people_boxes(PROJECT, CAM, None, [(1, 5.0, 0.0), (2, 12.0, 3.0), (3, 8.0, -3.0)])
        self.assertEqual([o["id"] for o in out], [2, 3, 1])
        self.assertEqual([o["d"] for o in out], sorted((o["d"] for o in out), reverse=True))

    def test_no_people(self):
        self.assertEqual(pv.people_boxes(PROJECT, CAM, None, []), [])


class FrameAndRangeTest(unittest.TestCase):
    def test_range(self):
        self.assertEqual(pv.people_boxes(PROJECT, CAM, None, [(1, 0.4, 0.0)]), [])               # closer than MIN_RANGE_M
        self.assertEqual(pv.people_boxes(PROJECT, CAM, None, [(1, cctv_layout.MAX_RANGE_M + 2.0, 0.0)]), [])
        self.assertEqual(len(pv.people_boxes(PROJECT, CAM, None, [(1, cctv_layout.MAX_RANGE_M - 2.0, 0.0)])), 1)

    def test_behind_the_camera(self):
        self.assertEqual(pv.people_boxes(PROJECT, CAM, None, [(1, -6.0, 0.0), (2, -3.0, 4.0)]), [])

    def test_outside_the_image(self):
        self.assertEqual(pv.people_boxes(PROJECT, CAM, None, [(1, 6.0, 12.0)]), [])             # far to the side

    def test_partly_outside_is_clipped_and_kept(self):
        # a person standing on the left edge of the image: about half of the box is inside
        y = 6.0 * 0.82
        out = pv.people_boxes(PROJECT, CAM, None, [(1, 6.0, y)])
        self.assertTrue(out)
        b = out[0]
        self.assertGreaterEqual(b["x"], 0.0)
        self.assertLessEqual(b["x"] + b["w"], 1.0 + 1e-9)

    def test_mostly_outside_is_dropped(self):
        self.assertEqual(pv.people_boxes(PROJECT, CAM, None, [(1, 6.0, 6.0 * 1.2)]), [])


class OcclusionTest(unittest.TestCase):
    def test_hidden_behind_a_tall_fixture(self):
        # a 4.5 m camera sees over a shelf unless the shelf stands close to the person: this one is 0.7 - 1 m in front of them
        m = maps_with((5.0, -1.5, 5.4, 1.5, 0.0, 2.3))
        self.assertEqual(pv.people_boxes(PROJECT, CAM, m, [(1, 6.0, 0.0)]), [])
        self.assertEqual(len(pv.people_boxes(PROJECT, CAM, m, [(2, 6.0, 4.0)])), 1)     # beside it: visible

    def test_partly_hidden_behind_a_low_fixture(self):
        m = maps_with((5.4, -1.5, 5.8, 1.5, 0.0, 1.0))                     # a 1 m counter just in front of the person
        full = pv.people_boxes(PROJECT, CAM, None, [(1, 6.5, 0.0)])[0]
        part = pv.people_boxes(PROJECT, CAM, m, [(1, 6.5, 0.0)])
        self.assertEqual(len(part), 1)
        self.assertTrue(part[0]["occ"])
        self.assertLess(part[0]["y"] + part[0]["h"], full["y"] + full["h"])   # the box ends above the feet
        self.assertAlmostEqual(part[0]["y"], full["y"], 3)                    # the head is still where it was

    def test_a_fixture_far_behind_the_person_does_not_matter(self):
        m = maps_with((9.0, -1.5, 10.0, 1.5, 0.0, 3.0))
        self.assertEqual(len(pv.people_boxes(PROJECT, CAM, m, [(1, 6.0, 0.0)])), 1)

    def test_head_hidden_means_not_detected(self):
        m = maps_with((4.4, -1.5, 4.8, 1.5, 0.0, 2.3))                     # blocks the ray to the head as well as to the feet
        self.assertEqual(pv.people_boxes(PROJECT, CAM, m, [(1, 5.7, 0.0)]), [])


class PeopleHidePeopleTest(unittest.TestCase):
    def test_a_person_right_behind_another_is_not_detected(self):
        out = pv.people_boxes(PROJECT, CAM, None, [(1, 9.0, 0.0), (2, 9.05, 0.0)])
        self.assertEqual([o["id"] for o in out], [1])

    def test_people_side_by_side_are_both_detected(self):
        out = pv.people_boxes(PROJECT, CAM, None, [(1, 9.0, -0.8), (2, 9.0, 0.8)])
        self.assertEqual(sorted(o["id"] for o in out), [1, 2])

    def test_a_partial_overlap_keeps_both(self):
        out = pv.people_boxes(PROJECT, CAM, None, [(1, 7.0, 0.0), (2, 12.0, 0.3)])
        self.assertEqual(sorted(o["id"] for o in out), [1, 2])


class PoseTest(unittest.TestCase):
    def test_nominal_pose(self):
        self.assertTrue(pv.pose_matches(CAM, CAM.pos, CAM.forward))

    def test_moved_camera(self):
        self.assertFalse(pv.pose_matches(CAM, CAM.pos + np.array([0.0, 0.2, 0.0]), CAM.forward))
        self.assertTrue(pv.pose_matches(CAM, CAM.pos + np.array([0.0, 0.02, 0.0]), CAM.forward))

    def test_turned_camera(self):
        a = math.radians(2.0)
        turned = np.array([CAM.forward[0] * math.cos(a) - CAM.forward[1] * math.sin(a),
                           CAM.forward[0] * math.sin(a) + CAM.forward[1] * math.cos(a), CAM.forward[2]])
        self.assertFalse(pv.pose_matches(CAM, CAM.pos, turned))
        self.assertFalse(pv.pose_matches(CAM, CAM.pos, np.zeros(3)))


class RealCameraTest(unittest.TestCase):
    def test_every_approved_camera_sees_someone_in_its_own_view(self):
        # a person 8 m in front of each approved camera (along its yaw) is detected unless a fixture hides them
        for cam in cctv_layout.make_cameras():
            yaw = math.radians(cam.yaw_deg)
            x, y = cam.pos[0] + 8.0 * math.cos(yaw), cam.pos[1] + 8.0 * math.sin(yaw)
            out = pv.people_boxes(pv.virtual_camera_project(cam), cam, None, [(1, x, y)])
            self.assertEqual(len(out), 1, cam.name)
            self.assertAlmostEqual(out[0]["x"] + out[0]["w"] / 2, 0.5, 1, cam.name)

    def test_the_chain_and_this_module_share_the_visibility_rule(self):
        m = maps_with((5.4, -1.5, 5.8, 1.5, 0.0, 1.0))
        h = cctv_layout.visible_bottom(CAM.pos, np.array([6.5, 6.5]), np.array([0.0, 4.0]), m)
        self.assertGreater(h[0], 0.0)           # behind the counter: lowest visible height above the floor
        self.assertEqual(h[1], 0.0)             # beside it: feet visible


if __name__ == "__main__":
    unittest.main()
