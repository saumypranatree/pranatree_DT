"""Unit tests for cctv_scene.py (pure Python): USD camera matrices agree with cctv_cam.VirtualCamera, lens, cone, body.

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import cctv_cam  # noqa: E402
import cctv_layout  # noqa: E402
import cctv_scene as cs  # noqa: E402


def _close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class Records(unittest.TestCase):
    def test_nine_ids_without_c4_c6_c8(self):
        recs = cs.camera_records()
        self.assertEqual(len(recs), 9)
        self.assertEqual([r["id"] for r in recs], [f"C{i}" for i in range(1, 13) if i not in (4, 6, 8)])  # removed by the owner
        self.assertEqual(recs[2]["name"], "C3 north-west wall")
        self.assertEqual(cs.find_camera("C3")["name"], "C3 north-west wall")
        self.assertEqual(cs.find_camera("C3 north-west wall")["id"], "C3")
        self.assertIsNone(cs.find_camera("C13"))


class Matrices(unittest.TestCase):
    def test_orthonormal_right_handed(self):
        for yaw in (0, 40, 150, 310):
            r, u, b = cs.axes(yaw, 30)
            for v in (r, u, b):
                self.assertAlmostEqual(math.sqrt(sum(c * c for c in v)), 1.0, places=9)
            self.assertAlmostEqual(sum(a * c for a, c in zip(r, u)), 0.0, places=9)
            self.assertTrue(_close(cs._cross(r, u), b))          # X x Y = Z
            self.assertGreater(u[2], 0.0)                         # up stays up

    def test_forward_is_minus_z(self):
        for rec in cs.camera_records():
            vc = cctv_cam.VirtualCamera(rec["x_m"], rec["y_m"], rec["height_m"], rec["yaw_deg"], rec["pitch_deg"])
            _, _, back = cs.axes(rec["yaw_deg"], rec["pitch_deg"])
            self.assertTrue(_close(tuple(-vc.forward), back, 1e-9), rec["name"])

    def test_translation_in_stage_units(self):
        m = cs.camera_matrix(18.5, -4.6, 4.5, 150, 30, units_per_m=100.0, floor=12.0)
        self.assertTrue(_close(m[3][:3], (1850.0, -460.0, 462.0)))

    def test_pixels_agree_with_virtual_camera(self):
        """A point projected through the USD camera model (matrix + 90 deg hFOV pinhole) lands on the same pixel as
        cctv_cam.VirtualCamera for every camera of the layout."""
        rng = np.random.default_rng(3)
        for rec in cs.camera_records():
            vc = cctv_cam.VirtualCamera(rec["x_m"], rec["y_m"], rec["height_m"], rec["yaw_deg"], rec["pitch_deg"])
            m = cs.camera_matrix(rec["x_m"], rec["y_m"], rec["height_m"], rec["yaw_deg"], rec["pitch_deg"],
                                 units_per_m=1.0)
            n = 0
            for _ in range(200):
                p = (rec["x_m"] + rng.uniform(-15, 15), rec["y_m"] + rng.uniform(-15, 15), rng.uniform(0, 2))
                u, v, d = cs.project_usd(m, p)
                uu, vv, dd = vc.project(p)
                if d <= 0.2:
                    continue
                n += 1
                self.assertAlmostEqual(u, float(uu[0]), places=6)
                self.assertAlmostEqual(v, float(vv[0]), places=6)
                self.assertAlmostEqual(d, float(dd[0]), places=6)
            self.assertGreater(n, 20)

    def test_axis_point_is_image_centre(self):
        rec = cs.camera_records()[4]
        m = cs.camera_matrix(rec["x_m"], rec["y_m"], rec["height_m"], rec["yaw_deg"], rec["pitch_deg"], 1.0)
        fwd = tuple(-c for c in cs.axes(rec["yaw_deg"], rec["pitch_deg"])[2])
        p = (rec["x_m"] + 5 * fwd[0], rec["y_m"] + 5 * fwd[1], rec["height_m"] + 5 * fwd[2])
        u, v, d = cs.project_usd(m, p)
        self.assertAlmostEqual(u, 960.0, places=6)
        self.assertAlmostEqual(v, 540.0, places=6)
        self.assertAlmostEqual(d, 5.0, places=6)
        # the matrix really maps local -Z to the optical axis
        q = cs.transform_point(m, (0.0, 0.0, -5.0))
        self.assertTrue(_close(q, p))

    def test_orientation_matrix_has_no_translation(self):
        m = cs.orientation_matrix(40, 30)
        self.assertEqual(m[3], [0.0, 0.0, 0.0, 1.0])


class Lens(unittest.TestCase):
    def test_hfov_90_at_16_9(self):
        lens = cs.usd_lens()
        self.assertAlmostEqual(lens["focal_length"], 18.0, places=9)             # 36 / (2 tan 45)
        self.assertAlmostEqual(lens["v_aperture"] / lens["h_aperture"], 9 / 16, places=9)
        hfov = 2 * math.degrees(math.atan(lens["h_aperture"] / (2 * lens["focal_length"])))
        self.assertAlmostEqual(hfov, cctv_cam.DEFAULT_HFOV_DEG, places=9)
        self.assertAlmostEqual(cs.vfov_deg(), 58.716, places=2)


class Cone(unittest.TestCase):
    def test_corners_inside_range_and_on_or_above_floor(self):
        for rec in cs.camera_records():
            for p in cs.cone_corners(rec) + cs.cone_outline(rec):
                self.assertGreaterEqual(p[2], cs.CONE_LIFT_M - 1e-6, rec["name"])
                self.assertLessEqual(p[2], rec["height_m"] + 1e-6)
                self.assertLessEqual(math.hypot(p[0] - rec["x_m"], p[1] - rec["y_m"]), cctv_layout.MAX_RANGE_M + 1e-6)

    def test_outline_points_reproject_to_image_border(self):
        rec = cs.camera_records()[0]
        vc = cctv_cam.VirtualCamera(rec["x_m"], rec["y_m"], rec["height_m"], rec["yaw_deg"], rec["pitch_deg"])
        for p in cs.cone_outline(rec):
            u, v, _ = vc.project(p)
            u, v = float(u[0]), float(v[0])
            on_border = min(abs(u), abs(u - 1920), abs(v), abs(v - 1080)) < 1e-4
            self.assertTrue(on_border, (u, v))
            self.assertTrue(-1e-4 <= u <= 1920 + 1e-4 and -1e-4 <= v <= 1080 + 1e-4)

    def test_bottom_corner_hits_floor_top_corner_is_range_limited(self):
        rec = cs.camera_records()[0]
        bl = cs.cone_point(rec, 0, 1080)
        self.assertAlmostEqual(bl[2], cs.CONE_LIFT_M, places=6)                      # lower rays meet the floor
        tl = cs.cone_point(rec, 0, 0)
        self.assertAlmostEqual(math.hypot(tl[0] - rec["x_m"], tl[1] - rec["y_m"]), 18.0, places=6)

    def test_footprint_xy(self):
        rec = cs.camera_records()[0]
        fp = cs.footprint_xy(rec)
        self.assertEqual(len(fp), 4 * cs.CONE_EDGE_SAMPLES)
        for (x, y), p in zip(fp, cs.cone_outline(rec)):
            self.assertAlmostEqual(x, p[0], delta=0.006)
            self.assertAlmostEqual(y, p[1], delta=0.006)

    def test_edges_count(self):
        rec = cs.camera_records()[1]
        edges = cs.cone_edges(rec)
        self.assertEqual(len(edges), 4 + 4 * cs.CONE_EDGE_SAMPLES)
        ring = [e[0] for e in edges[4:]]
        self.assertTrue(_close(edges[-1][1], ring[0]))                               # closed polygon


class Parts(unittest.TestCase):
    def test_segment_matrix_fills_segment(self):
        p0, p1 = (1.0, 2.0, 3.0), (4.0, 6.0, 15.0)
        m = cs.segment_matrix(p0, p1, 0.2, 0.3)
        length = math.dist(p0, p1)
        self.assertTrue(_close(cs.transform_point(m, (0, 0, -0.5)), p0))
        self.assertTrue(_close(cs.transform_point(m, (0, 0, 0.5)), p1))
        self.assertAlmostEqual(math.hypot(*m[2][:3]), length, places=9)
        self.assertAlmostEqual(math.hypot(*m[0][:3]), 0.2, places=9)
        self.assertAlmostEqual(math.hypot(*m[1][:3]), 0.3, places=9)
        # vertical segment (helper axis must not degenerate)
        m = cs.segment_matrix((0, 0, 0), (0, 0, 7), 1, 1)
        self.assertTrue(_close(cs.transform_point(m, (0, 0, 0.5)), (0, 0, 7)))

    def test_body_sits_behind_the_lens_origin(self):
        parts = cs.body_parts(units_per_m=100.0, body_scale=1.0)
        self.assertEqual(set(parts), {"Lens", "Housing", "Led"})
        for name, p in parts.items():
            self.assertGreaterEqual(p["center"][2], 0.0, name)                       # nothing in front of the lens
        self.assertAlmostEqual(parts["Lens"]["center"][2] + parts["Lens"]["height"] / 2, cs.LENS_LENGTH_M * 100, places=6)
        h = parts["Housing"]
        self.assertAlmostEqual(h["center"][2] - h["size"][2] / 2, cs.LENS_LENGTH_M * 100, places=6)
        self.assertGreater(parts["Led"]["center"][2], 0.0)

    def test_body_scale_and_units(self):
        a = cs.body_parts(100.0, 1.0)["Housing"]["size"]
        b = cs.body_parts(100.0, 2.0)["Housing"]["size"]
        c = cs.body_parts(1.0, 1.0)["Housing"]["size"]
        self.assertTrue(_close(tuple(2 * v for v in a), b))
        self.assertTrue(_close(tuple(v / 100 for v in a), c))

    def test_mount_pole_is_vertical_and_above_housing(self):
        mp = cs.mount_parts(40, 30, units_per_m=1.0, body_scale=1.0)
        p0, p1 = mp["stem"]
        self.assertAlmostEqual(p1[0], p0[0], places=9)
        self.assertAlmostEqual(p1[1], p0[1], places=9)
        self.assertAlmostEqual(p1[2] - p0[2], cs.STEM_LENGTH_M, places=9)
        self.assertGreater(mp["plate_center"][2], p1[2])
        # foot lies on the housing's top centre: back along the housing from the lens tip, above the axis
        right, up, back = cs.axes(40, 30)
        local = (0.0, cs.HOUSING_SIZE_M[1] / 2, cs.LENS_LENGTH_M + cs.HOUSING_SIZE_M[2] / 2)
        want = tuple(local[1] * up[i] + local[2] * back[i] for i in range(3))
        self.assertTrue(_close(p0, want))


class WallBracket(unittest.TestCase):
    def test_only_wall_cameras_get_a_bracket(self):
        walls = [r["id"] for r in cs.camera_records() if cs.is_wall(r)]
        self.assertEqual(walls, ["C1", "C3"])

    def test_arm_is_horizontal_and_points_away_from_the_view(self):
        for yaw in (150, 310, 130, 40):  # arm geometry only, any yaw
            wp = cs.wall_mount_parts(yaw, 30, units_per_m=1.0, body_scale=1.0)
            a0, a1 = wp["arm"]
            self.assertAlmostEqual(a1[2], a0[2], places=9)
            d = (a1[0] - a0[0], a1[1] - a0[1])
            self.assertAlmostEqual(math.hypot(*d), cs.WALL_ARM_M, places=9)
            fwd = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
            self.assertAlmostEqual(d[0] * fwd[0] + d[1] * fwd[1], -cs.WALL_ARM_M, places=9)
            self.assertTrue(_close(a0, wp["ball_center"]))


class Status(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(cs.status_from_fusion("live"), "online")
        self.assertEqual(cs.status_from_fusion("holding"), "degraded")
        self.assertEqual(cs.status_from_fusion("fading"), "degraded")
        self.assertEqual(cs.status_from_fusion("offline"), "offline")
        self.assertEqual(cs.status_from_fusion(None), "simulated")


class DashboardData(unittest.TestCase):
    def test_typescript_copy_matches_python(self):
        """dashboard/src/data/cctvCameras.ts is generated from cctv_layout.CAMERAS: run
        scripts/gen_cctv_dashboard_data.py when this fails."""
        import importlib.util
        root = os.path.join(os.path.dirname(__file__), "..")
        spec = importlib.util.spec_from_file_location("gen_cctv", os.path.join(root, "scripts", "gen_cctv_dashboard_data.py"))
        gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen)
        with open(gen.OUT, encoding="utf-8") as f:
            self.assertEqual(f.read(), gen.render(), "cctvCameras.ts is out of date")


if __name__ == "__main__":
    unittest.main()
