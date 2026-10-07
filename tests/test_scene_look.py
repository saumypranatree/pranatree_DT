"""Unit tests for scene_look.py (pxr only - no Isaac Sim, no stage file needed).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import scene_look  # noqa: E402
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade  # noqa: E402


def small_building():
    """Z-up cm stage: a building mesh with a floor quad (concrete), a shop window (glass, 1 m high) and a
    skylight (glass, 7 m high), plus a sky dome at intensity 0. Everything in the ROOT layer."""
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 0.01)
    mesh = UsdGeom.Mesh.Define(stage, "/Root/SM_SMBuilding")
    quads = [(0, 0), (100, 700), (700, 700)]   # (min z, max z) per face: floor, window, skylight
    pts, counts, idx = [], [], []
    for k, (z0, z1) in enumerate(quads):
        base = len(pts)
        pts += [(0, k * 100, z0), (100, k * 100, z0), (100, k * 100 + 50, z1), (0, k * 100 + 50, z1)]
        counts.append(4)
        idx += [base, base + 1, base + 2, base + 3]
    mesh.CreatePointsAttr(pts)
    mesh.CreateFaceVertexCountsAttr(counts)
    mesh.CreateFaceVertexIndicesAttr(idx)
    looks = {n: UsdShade.Material.Define(stage, f"/Root/Looks/{n}") for n in ("Concrete", "OmniGlass")}
    for face, name, mat in ((0, "Section0", "Concrete"), (1, "Section1", "OmniGlass"), (2, "Section2", "OmniGlass")):
        s = UsdGeom.Subset.CreateGeomSubset(mesh, name, UsdGeom.Tokens.face, [face], "materialBind")
        UsdShade.MaterialBindingAPI.Apply(s.GetPrim()).Bind(looks[mat])
    UsdLux.DomeLight.Define(stage, "/Root/SkyLight").CreateIntensityAttr(0.0)
    return stage


def bound(stage, path):
    return UsdShade.MaterialBindingAPI(stage.GetPrimAtPath(path)).ComputeBoundMaterial()[0].GetPath()


class SceneLookTest(unittest.TestCase):
    def setUp(self):
        self.stage = small_building()
        self.root_before = self.stage.GetRootLayer().ExportToString()

    def test_only_ceiling_glass_selected(self):
        names = [p.GetName() for p in scene_look.ceiling_glass_subsets(self.stage, "/Root/SM_SMBuilding")]
        self.assertEqual(names, ["Section2"])          # skylight yes; shop window and floor no

    def test_hide_and_clear(self):
        hidden = scene_look.hide_ceiling_glass(self.stage, "/Root/SM_SMBuilding")
        self.assertEqual(hidden, ["/Root/SM_SMBuilding/Section2"])
        self.assertEqual(bound(self.stage, hidden[0]), Sdf.Path(scene_look.INVISIBLE_MATERIAL))
        self.assertEqual(bound(self.stage, "/Root/SM_SMBuilding/Section1"), Sdf.Path("/Root/Looks/OmniGlass"))
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root_before)   # file untouched
        scene_look.clear(self.stage, hidden)
        self.assertEqual(bound(self.stage, hidden[0]), Sdf.Path("/Root/Looks/OmniGlass"))
        self.assertFalse(self.stage.GetPrimAtPath(scene_look.ROOT))

    def test_sky(self):
        before = scene_look.set_sky(self.stage, "/Root/SkyLight", 1500.0)
        self.assertEqual(before, 0.0)
        self.assertEqual(UsdLux.DomeLight(self.stage.GetPrimAtPath("/Root/SkyLight")).GetIntensityAttr().Get(), 1500.0)
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root_before)
        scene_look.clear(self.stage, ["/Root/SkyLight"])
        self.assertEqual(UsdLux.DomeLight(self.stage.GetPrimAtPath("/Root/SkyLight")).GetIntensityAttr().Get(), 0.0)

    def test_hide(self):
        self.assertTrue(scene_look.hide(self.stage, "/Root/SM_SMBuilding"))
        img = UsdGeom.Imageable(self.stage.GetPrimAtPath("/Root/SM_SMBuilding"))
        self.assertEqual(img.ComputeVisibility(), UsdGeom.Tokens.invisible)
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root_before)
        scene_look.clear(self.stage, ["/Root/SM_SMBuilding"])
        self.assertEqual(img.ComputeVisibility(), UsdGeom.Tokens.inherited)

    def test_sun_vector(self):
        def close(a, b):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=6)

        close(scene_look.sun_vector(90, 123), (0, 0, 1))                 # zenith, azimuth irrelevant
        close(scene_look.sun_vector(0, 0), (0, 1, 0))                    # north horizon = +Y
        close(scene_look.sun_vector(0, 90), (1, 0, 0))                   # east = +X
        close(scene_look.sun_vector(0, 180), (0, -1, 0))                 # south = -Y (store entrance)
        h = math.sqrt(0.5)
        close(scene_look.sun_vector(45, 270), (-h, 0, h))                # west, 45 deg up
        close(scene_look.sun_vector(0, 0, "Y"), (0, 0, -1))              # Y-up: north = -Z
        close(scene_look.sun_vector(90, 0, "Y"), (0, 1, 0))
        for el, az in ((10, 0), (35, 225), (60, 300), (89, 45)):
            self.assertAlmostEqual(scene_look.sun_vector(el, az).GetLength(), 1.0, places=9)

    def test_sun_orientation_points_light_away_from_sun(self):
        for el, az in ((90, 0), (45, 225), (20, 100), (70, 330)):
            q = scene_look.sun_orientation(el, az)
            light_dir = Gf.Rotation(Gf.Quatd(q)).TransformDir(Gf.Vec3d(0, 0, -1))    # DistantLight shines along -Z
            to_sun = scene_look.sun_vector(el, az)
            for a, b in zip(light_dir, -to_sun):
                self.assertAlmostEqual(a, b, places=5)

    def test_sun_settings(self):
        d = scene_look.SUN_DEFAULTS
        s = scene_look.sun_settings(lambda key, default: default)
        self.assertEqual(s, dict(enabled=True, **d))
        given = {"sun_enabled": "false", "sun_intensity": "1500", "sun_elevation_deg": 120,
                 "sun_azimuth_deg": -90, "sun_angle_deg": "soft"}
        s = scene_look.sun_settings(lambda key, default: given.get(key, default))
        self.assertFalse(s["enabled"])
        self.assertEqual(s["intensity"], 1500.0)
        self.assertEqual(s["elevation_deg"], 90.0)        # clamped
        self.assertEqual(s["azimuth_deg"], 270.0)         # wrapped
        self.assertEqual(s["angle_deg"], d["angle_deg"])  # bad value -> default
        s = scene_look.sun_settings(lambda key, default: float("nan") if key == "sun_intensity" else default)
        self.assertEqual(s["intensity"], d["intensity"])

    def test_sun_in_session_layer_and_clear(self):
        path = scene_look.add_sun(self.stage, intensity=2500.0, elevation_deg=40.0, azimuth_deg=230.0, angle_deg=1.0)
        path = scene_look.add_sun(self.stage, intensity=2000.0, elevation_deg=40.0, azimuth_deg=230.0)  # again: ok
        sun = UsdLux.DistantLight(self.stage.GetPrimAtPath(path))
        self.assertTrue(sun)
        self.assertEqual(sun.GetIntensityAttr().Get(), 2000.0)
        world = UsdGeom.Xformable(sun.GetPrim()).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        light_dir = world.TransformDir(Gf.Vec3d(0, 0, -1)).GetNormalized()
        self.assertLess(light_dir[2], 0)                                   # shines downwards
        self.assertGreater(light_dir[1], 0)                                # from the south-west towards north-east
        self.assertGreater(light_dir[0], 0)
        self.assertIsNotNone(self.stage.GetSessionLayer().GetPrimAtPath(path))
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root_before)   # file untouched
        scene_look.clear(self.stage, [])
        self.assertFalse(self.stage.GetPrimAtPath(path))

    def test_missing_prims_are_harmless(self):
        self.assertEqual(scene_look.hide_ceiling_glass(self.stage, "/Root/Nope"), [])
        self.assertIsNone(scene_look.set_sky(self.stage, "/Root/Nope", 100.0))


class RoofToggleTest(unittest.TestCase):
    """Roof = ceiling glass: hidden by default in the twin, shown again from the dashboard."""

    def setUp(self):
        scene_look._CEILING_CACHE.clear()     # every in-memory stage is a new store
        self.stage = small_building()
        self.b = "/Root/SM_SMBuilding"

    def test_cycle(self):
        self.assertTrue(scene_look.ceiling_visible(self.stage, self.b))                 # as in the model
        scene_look.hide_ceiling_glass(self.stage, self.b)
        self.assertFalse(scene_look.ceiling_visible(self.stage, self.b))
        self.assertEqual(scene_look.set_ceiling_visible(self.stage, self.b, True), ["/Root/SM_SMBuilding/Section2"])
        self.assertTrue(scene_look.ceiling_visible(self.stage, self.b))
        self.assertEqual(bound(self.stage, "/Root/SM_SMBuilding/Section2"), Sdf.Path("/Root/Looks/OmniGlass"))
        scene_look.set_ceiling_visible(self.stage, self.b, False)                    # found again although hidden
        self.assertFalse(scene_look.ceiling_visible(self.stage, self.b))
        self.assertEqual(bound(self.stage, "/Root/SM_SMBuilding/Section1"), Sdf.Path("/Root/Looks/OmniGlass"))  # shop window kept

    def test_root_layer_untouched(self):
        scene_look.set_ceiling_visible(self.stage, self.b, False)
        scene_look.set_ceiling_visible(self.stage, self.b, True)
        spec = self.stage.GetRootLayer().GetPrimAtPath("/Root/SM_SMBuilding/Section2")
        self.assertEqual(spec.relationships["material:binding"].targetPathList.explicitItems, [Sdf.Path("/Root/Looks/OmniGlass")])

    def test_no_ceiling(self):
        self.assertIsNone(scene_look.ceiling_visible(self.stage, "/Root/Nope"))


class LiveSunTest(unittest.TestCase):
    """update_sun / sun_state: the dashboard's light controls change the session-layer sun only."""

    def setUp(self):
        self.stage = small_building()

    def test_state_without_sun(self):
        self.assertFalse(scene_look.sun_state(self.stage)["sun"])

    def test_update_creates_then_changes(self):
        st = scene_look.update_sun(self.stage, sun=True, intensity=5000, elevation_deg=30, azimuth_deg=200)
        self.assertEqual((st["sun"], st["intensity"], st["elevation_deg"], st["azimuth_deg"]), (True, 5000, 30, 200))
        st = scene_look.update_sun(self.stage, azimuth_deg=-90)          # wraps, keeps the rest
        self.assertAlmostEqual(st["azimuth_deg"], 270.0)
        self.assertEqual((st["intensity"], st["elevation_deg"]), (5000, 30))
        st = scene_look.update_sun(self.stage, elevation_deg=200, intensity=1e9)   # clamped
        self.assertEqual((st["elevation_deg"], st["intensity"]), (90.0, 20000.0))

    def test_orientation_follows_direction(self):
        scene_look.update_sun(self.stage, sun=True, elevation_deg=90, azimuth_deg=0)
        prim = self.stage.GetPrimAtPath(scene_look.SUN)
        m = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        light_dir = m.TransformDir(Gf.Vec3d(0, 0, -1)).GetNormalized()
        self.assertLess(light_dir[2], -0.999)                          # sun overhead -> light points down

    def test_off_on_and_session_only(self):
        scene_look.update_sun(self.stage, sun=True)
        self.assertFalse(scene_look.update_sun(self.stage, sun=False)["sun"])
        self.assertTrue(scene_look.update_sun(self.stage, sun=True)["sun"])
        self.assertIsNone(self.stage.GetRootLayer().GetPrimAtPath(scene_look.SUN))
        self.assertIsNotNone(self.stage.GetSessionLayer().GetPrimAtPath(scene_look.SUN))

    def test_off_without_sun_creates_nothing(self):
        scene_look.update_sun(self.stage, sun=False)
        self.assertFalse(self.stage.GetPrimAtPath(scene_look.SUN))


if __name__ == "__main__":
    unittest.main()
