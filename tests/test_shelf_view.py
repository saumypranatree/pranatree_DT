"""Unit tests for shelf_view.py (pure numpy, no Isaac Sim needed)."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import shelf_gaps as sg  # noqa: E402
import shelf_view as sv  # noqa: E402

FX = 2.0     # projection scale (about 53 degrees field of view): ndc_x = FX * x_cam / depth


def camera_matrix(eye, target, up=(0, 0, 1), fx=FX, fy=FX, near=1.0, far=5000.0):
    """view * projection in USD's row-vector convention for a camera at `eye` looking at `target` (camera looks down -Z)."""
    eye, target, up = (np.array(v, dtype=float) for v in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    cam_to_world = np.eye(4)
    cam_to_world[0, :3], cam_to_world[1, :3], cam_to_world[2, :3], cam_to_world[3, :3] = r, u, -f, eye
    view = np.linalg.inv(cam_to_world)
    proj = np.array([[fx, 0, 0, 0], [0, fy, 0, 0], [0, 0, -(far + near) / (far - near), -1],
                     [0, 0, -2 * far * near / (far - near), 0]])
    return view @ proj


def shelf(side=0):
    """Gondola 132 deep (x) x 534 long (y) with one gap on the given face: 66 cm long, board row 1 (z 15 .. 67)."""
    gap = sg.Gap("/s", side, 1, "gap", (0.0 if side == 0 else 66.0, 100.0, 15.0), (66.0 if side == 0 else 132.0, 166.0, 67.0),
                 66.0, 2, "PF Cat Food", "row", 30.0)
    return sg.ShelfResult("/s", [gap], axis=1, mid=66.0, dep_lo=0.0, dep_hi=132.0)


class ProjectionTest(unittest.TestCase):
    def test_front_rect_is_on_the_outer_face(self):
        res = shelf(0)
        pts = sv.front_rect(res.gaps[0], 1)
        self.assertEqual({p[0] for p in pts}, {0.0})                       # face 0 = low-x plane
        self.assertEqual(sorted({p[1] for p in pts}), [100.0, 166.0])
        self.assertEqual(sorted({p[2] for p in pts}), [15.0, 67.0])
        self.assertEqual({p[0] for p in sv.front_rect(shelf(1).gaps[0], 1)}, {132.0})

    def test_box_in_front_of_the_camera(self):
        res = shelf(0)
        # camera 250 cm in front of the face, aimed at the centre of the gap
        m = camera_matrix((-250.0, 133.0, 41.0), (0.0, 133.0, 41.0))
        boxes = sv.view_boxes(m, (-250.0, 133.0, 41.0), {"/s": res})
        self.assertEqual(len(boxes), 1)
        b = boxes[0]
        self.assertAlmostEqual(b["x"] + b["w"] / 2, 0.5, 3)               # centred
        self.assertAlmostEqual(b["y"] + b["h"] / 2, 0.5, 3)
        self.assertAlmostEqual(b["w"], 0.5 * 66.0 * FX / 250.0, 3)        # 66 cm at 250 cm
        self.assertAlmostEqual(b["h"], 0.5 * 52.0 * FX / 250.0, 3)        # 52 cm board height
        self.assertEqual((b["shelf"], b["items"], b["kind"], b["product"]), ("/s", 2, "gap", "PF Cat Food"))

    def test_the_other_face_is_not_visible(self):
        res = shelf(0)
        eye = (400.0, 133.0, 41.0)                                         # behind the shelf (other aisle)
        m = camera_matrix(eye, (0.0, 133.0, 41.0))
        self.assertEqual(sv.view_boxes(m, eye, {"/s": res}), [])
        res1 = shelf(1)
        self.assertEqual(len(sv.view_boxes(m, eye, {"/s": res1})), 1)      # but face 1 faces that camera

    def test_too_far_is_not_inspected(self):
        res = shelf(0)
        eye = (-(sv.VIEW_RANGE_M * 100.0 + 50.0), 133.0, 41.0)
        m = camera_matrix(eye, (0.0, 133.0, 41.0))
        self.assertEqual(sv.view_boxes(m, eye, {"/s": res}), [])

    def test_focus_distance_is_inside_the_range(self):
        # the dashboard's shelf view stands about 8 m from the shelf (looks down at 50 degrees): it must still produce boxes
        res = shelf(0)
        eye = (-500.0, 133.0, 600.0)
        m = camera_matrix(eye, (0.0, 133.0, 100.0))
        self.assertGreater(((eye[0]) ** 2 + (500.0) ** 2) ** 0.5, 600.0)       # further than the old 6 m limit
        self.assertEqual(len(sv.view_boxes(m, eye, {"/s": res})), 1)

    def test_a_shelf_in_the_way_hides_the_boxes(self):
        # shelf A (face 0 towards the camera) stands in front of shelf B: the camera sees B's low-depth face only past A
        a = shelf(0)
        a.box_lo, a.box_hi = (0.0, 0.0, 0.0), (132.0, 534.0, 219.0)
        gap_b = sg.Gap("/b", 0, 1, "gap", (400.0, 100.0, 15.0), (466.0, 166.0, 67.0), 66.0, 2, "CF Can", "row", 30.0)
        b = sg.ShelfResult("/b", [gap_b], axis=1, mid=466.0, dep_lo=400.0, dep_hi=532.0,
                           box_lo=(400.0, 0.0, 0.0), box_hi=(532.0, 534.0, 219.0))
        eye = (-250.0, 133.0, 100.0)
        m = camera_matrix(eye, (400.0, 133.0, 41.0))
        low = sv.view_boxes(m, eye, {"/a": a, "/b": b})
        self.assertEqual([x["shelf"] for x in low if x["shelf"] == "/b"], [])               # B is hidden behind A
        high = (-250.0, 133.0, 600.0)                                                        # from above the line passes over A
        m2 = camera_matrix(high, (400.0, 133.0, 41.0))
        self.assertIn("/b", [x["shelf"] for x in sv.view_boxes(m2, high, {"/a": a, "/b": b})])

    def test_only_the_selected_shelf(self):
        a = shelf(0)
        b = sg.ShelfResult("/b", [sg.Gap("/b", 0, 1, "gap", (400.0, 100.0, 15.0), (466.0, 166.0, 67.0), 66.0, 2, "CF Can", "row", 30.0)],
                           axis=1, mid=466.0, dep_lo=400.0, dep_hi=532.0, box_lo=(400.0, 0.0, 0.0), box_hi=(532.0, 534.0, 219.0))
        eye = (-250.0, 133.0, 600.0)
        m = camera_matrix(eye, (0.0, 133.0, 41.0))
        self.assertEqual({x["shelf"] for x in sv.view_boxes(m, eye, {"/a": a, "/b": b}, only="/a")}, {"/a"})
        self.assertEqual({x["shelf"] for x in sv.view_boxes(m, eye, {"/a": a, "/b": b}, only="/b")} - {"/b"}, set())

    def test_pick_shelf_by_line_of_sight(self):
        a = shelf(0)
        a.box_lo, a.box_hi = (0.0, 0.0, 0.0), (132.0, 534.0, 219.0)
        far = sg.ShelfResult("/far", [], axis=1, mid=466.0, dep_lo=400.0, dep_hi=532.0, box_lo=(400.0, 900.0, 0.0), box_hi=(532.0, 1434.0, 219.0))
        eye = (-250.0, 133.0, 100.0)
        self.assertEqual(sv.pick_shelf(eye, (1.0, 0.0, 0.0), {"/a": a, "/far": far}), "/a")
        self.assertIsNone(sv.pick_shelf(eye, (-1.0, 0.0, 0.0), {"/a": a, "/far": far}))        # looking away

    def test_one_sided_fixture_faces_the_open_side(self):
        res = sg.ShelfResult("/w", [sg.Gap("/w", 0, 1, "row_empty", (0.0, 10.0, 25.0), (63.0, 210.0, 68.0), 200.0, 3, "", "shelf", 66.0)],
                             axis=1, mid=31.5, dep_lo=0.0, dep_hi=63.0, box_lo=(0.0, 0.0, 0.0), box_hi=(63.0, 208.0, 194.0), single=True)
        for eye, plane in (((-250.0, 110.0, 100.0), 0.0), ((300.0, 110.0, 100.0), 63.0)):
            self.assertEqual(sv.open_plane(eye, res), plane)
            m = camera_matrix(eye, ((0.0 if plane == 0.0 else 63.0), 110.0, 45.0))
            self.assertEqual(len(sv.view_boxes(m, eye, {"/w": res})), 1)
        self.assertIsNone(sv.open_plane((-250.0, 110.0, 100.0), shelf(0)))

    def test_blocked_segment(self):
        self.assertTrue(sv.blocked((0, 0, 0), (10, 0, 0), (4, -1, -1), (6, 1, 1)))
        self.assertFalse(sv.blocked((0, 0, 0), (10, 0, 0), (4, 2, -1), (6, 3, 1)))
        self.assertFalse(sv.blocked((0, 0, 0), (3, 0, 0), (4, -1, -1), (6, 1, 1)))          # box is beyond the target

    def test_camera_looking_away(self):
        res = shelf(0)
        eye = (-250.0, 133.0, 41.0)
        m = camera_matrix(eye, (-500.0, 133.0, 41.0))                     # looks away from the shelf
        self.assertEqual(sv.view_boxes(m, eye, {"/s": res}), [])

    def test_off_screen_and_clipping(self):
        res = shelf(0)
        eye = (-250.0, 133.0, 41.0)
        far_left = camera_matrix(eye, (0.0, 800.0, 41.0))                  # aimed far to the side: gap is off screen
        self.assertEqual(sv.view_boxes(far_left, eye, {"/s": res}), [])
        edge = camera_matrix(eye, (0.0, 133.0 + 66.0 / 2 + 60.0, 41.0))    # gap partly outside the frame
        boxes = sv.view_boxes(edge, eye, {"/s": res})
        self.assertEqual(len(boxes), 1)
        self.assertTrue(0.0 <= boxes[0]["x"] and boxes[0]["x"] + boxes[0]["w"] <= 1.0)

    def test_to_uv_mapping_is_used(self):
        res = shelf(0)
        eye = (-250.0, 133.0, 41.0)
        m = camera_matrix(eye, (0.0, 133.0, 41.0))
        full = sv.view_boxes(m, eye, {"/s": res})[0]
        half = sv.view_boxes(m, eye, {"/s": res}, to_uv=lambda x, y: (0.25 * (x + 1), 0.5 * (y + 1)))[0]   # letterboxed frame
        self.assertAlmostEqual(half["w"], full["w"] / 2, 3)

    def test_behind_the_camera_is_none(self):
        m = camera_matrix((0, 0, 0), (1, 0, 0))
        self.assertIsNone(sv.project(m, [(-5.0, 0.0, 0.0)])[0])
        self.assertIsNotNone(sv.project(m, [(5.0, 0.0, 0.0)])[0])

    def test_rect_from_uv(self):
        self.assertIsNone(sv.rect_from_uv([None, (0.2, 0.2), (0.4, 0.2), (0.4, 0.4)]))
        self.assertIsNone(sv.rect_from_uv([(0.5, 0.5), (0.5005, 0.5), (0.5005, 0.5005), (0.5, 0.5005)]))   # too small
        self.assertEqual(sv.rect_from_uv([(0.2, 0.8), (0.4, 0.8), (0.4, 0.6), (0.2, 0.6)]), (0.2, 0.2, 0.2, 0.2))   # v up -> y down

    def test_same_view(self):
        m = camera_matrix((-250.0, 133.0, 41.0), (0.0, 133.0, 41.0))
        self.assertTrue(sv.same_view(m, m.copy()))
        self.assertFalse(sv.same_view(m, camera_matrix((-250.0, 140.0, 41.0), (0.0, 133.0, 41.0))))
        self.assertFalse(sv.same_view(m, camera_matrix((-250.0, 133.0, 41.0), (0.0, 133.0, 60.0))))
        self.assertFalse(sv.same_view(None, m))

    def test_small_rotation_is_noticed(self):
        # the translation row is in hundreds of cm; a shared tolerance would swallow a small turn of the camera
        eye = (-800.0, 133.0, 300.0)
        m = camera_matrix(eye, (0.0, 133.0, 41.0))
        turned = camera_matrix(eye, (0.0, 133.0 + 800.0 * 0.0035, 41.0))        # about 0.2 degrees to the side
        self.assertFalse(sv.same_view(m, turned))
        self.assertTrue(sv.same_view(m, camera_matrix(eye, (0.0, 133.0, 41.0))))


if __name__ == "__main__":
    unittest.main()
