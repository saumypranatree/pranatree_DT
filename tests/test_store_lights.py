"""Unit tests for store_lights.py (dimmer -> power / lumen / history; USD lamps in the session layer).
Pure Python + pxr - no Isaac Sim needed.

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import store_lights as sl  # noqa: E402
from pxr import Sdf, Usd, UsdGeom, UsdLux  # noqa: E402

LAMPS = 19   # the store stage: 18 indoor USD SphereLights + the light grid /Root/SM_Light02
OUTDOOR = 8  # lamps outside the building (CinematicLight1, intensity 0, counts nowhere)


class ModelTest(unittest.TestCase):
    def test_contract_numbers(self):
        """Same constants as STORE_LIGHTS in dashboard/src/twin/types.ts."""
        self.assertEqual((sl.STANDBY_FRACTION, sl.RATED_W_PER_LAMP, sl.LUMEN_PER_LAMP), (0.05, 60.0, 1200.0))

    def test_power_and_lumen(self):
        m = sl.StoreLights(lamps=LAMPS)
        cases = {100: (1140.0, 22800), 30: (381.9, 6840), 50: (598.5, 11400), 1: (67.83, 228), 0: (0.0, 0)}
        for level, (watts, lumen) in cases.items():
            m.set_level(level)
            self.assertAlmostEqual(m.power_w, watts, places=6, msg=level)
            self.assertAlmostEqual(m.lumen, lumen, places=6, msg=level)
            self.assertEqual(m.lamps_on, 0 if level == 0 else LAMPS)

    def test_standby_jump_above_zero(self):
        """A dimmed lamp still draws the driver's standby share; only 0 % is really off."""
        self.assertEqual(sl.power_factor(0), 0.0)
        self.assertAlmostEqual(sl.power_factor(0.001), 0.05, places=4)
        self.assertEqual(sl.power_factor(100), 1.0)

    def test_clamp(self):
        m = sl.StoreLights()
        self.assertEqual(m.set_level(150), 100.0)
        self.assertEqual(m.set_level(-5), 0.0)
        self.assertEqual(m.set_level("42.5"), 42.5)
        for bad in (None, True, "x", float("nan"), float("inf"), [1]):
            with self.assertRaises(ValueError, msg=bad):
                m.set_level(bad)
        self.assertEqual(m.level, 42.5)

    def test_ratings_from_data_file(self):
        m = sl.StoreLights(lamps=2)
        m.set_ratings({"power_w": 40, "intensity_lm": 800})
        self.assertEqual((m.rated_w, m.lumen_per_lamp), (40.0, 800.0))
        m.set_ratings({"power_w": "big", "intensity_lm": -1})   # bad values ignored
        m.set_ratings(None)
        self.assertEqual((m.rated_w, m.lumen_per_lamp), (40.0, 800.0))
        self.assertEqual(m.power_w, 80.0)

    def test_state(self):
        m = sl.StoreLights(lamps=LAMPS, level=30)
        st = m.state(10.0)
        self.assertEqual(st, {"level_pct": 30.0, "lamps": LAMPS, "lamps_on": LAMPS, "rated_w_per_lamp": 60.0,
                              "power_w": 381.9, "lumen": 6840})
        self.assertNotIn("history", st)

    def test_history_5s_30min(self):
        m = sl.StoreLights(lamps=LAMPS)
        t = 0.0
        while t < 2400:                       # 40 minutes, one tick per second
            if t == 1200:
                m.set_level(30)
            m.sample(t, 19220.0, 480.0)
            t += 1.0
        self.assertEqual(len(m.history), sl.HISTORY_LEN)
        h = m.state(t, with_history=True)["history"]
        self.assertEqual(len(h["t_s"]), sl.HISTORY_LEN)
        self.assertAlmostEqual(h["t_s"][-1], -5.0)               # last sample at 2395 s
        self.assertAlmostEqual(h["t_s"][0], -1800.0)
        self.assertTrue(all(b - a == 5.0 for a, b in zip(h["t_s"], h["t_s"][1:])))
        self.assertEqual(h["lighting_w"][0], 1140.0)             # 100 % before the dimmer moved
        self.assertEqual(h["lighting_w"][-1], 381.9)
        self.assertEqual(h["total_w"][-1], 19220.0 + 381.9 + 480.0)   # total includes the outdoor lights

    def test_outdoor_on_off(self):
        o = sl.OutdoorLights(lamps=OUTDOOR)
        self.assertEqual(o.state(), {"on": True, "lamps": 8, "power_w": 480.0, "lumen": 9600})
        o.on = False
        self.assertEqual(o.state(), {"on": False, "lamps": 8, "power_w": 0.0, "lumen": 0})
        o.set_ratings({"power_w": 100})
        o.on = True
        self.assertEqual(o.power_w, 800.0)

    def test_remembered_settings(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "sub", "store_lights.json")
        self.assertEqual(sl.load_settings(path), {})                       # missing file
        self.assertTrue(sl.save_settings(path, 35, False))
        self.assertEqual(sl.load_settings(path), {"level_pct": 35.0, "outdoor_on": False})
        with open(path, "w") as f:
            json.dump({"level_pct": "nonsense", "outdoor_on": "yes"}, f)
        self.assertEqual(sl.load_settings(path), {})
        with open(path, "w") as f:
            json.dump({"level_pct": 250}, f)                               # older file: no outdoor entry
        self.assertEqual(sl.load_settings(path), {"level_pct": 100.0})
        with open(path, "w") as f:
            f.write("{broken")
        self.assertEqual(sl.load_settings(path), {})

    def test_footprint(self):
        lo, hi = (-2075, -2342.5), (2075, 2342.5)
        self.assertTrue(sl.inside_footprint(0, 0, lo, hi))
        self.assertTrue(sl.inside_footprint(818, -2293, lo, hi))           # lamp row behind the entrance facade
        self.assertFalse(sl.inside_footprint(-979, -3202, lo, hi))         # parking lot post
        self.assertFalse(sl.inside_footprint(2070, 0, lo, hi))             # within the 20 cm margin
        self.assertFalse(sl.inside_footprint(818, -2293, lo, hi, margin=60))


def store_stage():
    """Z-up cm stage like the store: 3 sphere lamps (one at intensity 0), a rect lamp, sky dome, sun, a mesh."""
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    for name, value in (("SpotLight", 16000.0), ("SpotLight2", 80000.0), ("CinematicLight1", 0.0)):
        UsdLux.SphereLight.Define(stage, f"/Root/{name}").CreateIntensityAttr(value)
    UsdLux.RectLight.Define(stage, "/Root/Lamps/Panel").CreateIntensityAttr(500.0)
    UsdLux.DomeLight.Define(stage, "/Root/SkyLight").CreateIntensityAttr(0.0)
    UsdLux.DistantLight.Define(stage, "/Root/Sun").CreateIntensityAttr(3000.0)
    UsdGeom.Mesh.Define(stage, "/Root/SM_Light02")
    building = UsdGeom.Cube.Define(stage, "/Root/SM_SMBuilding")      # 2 x 2 x 2 m cube around the origin ...
    building.CreateSizeAttr(200.0)
    for name, xyz in (("SpotLight", (0, 0, 150)), ("SpotLight2", (50, -75, 150)), ("CinematicLight1", (0, -500, 900)),
                      ("Lamps/Panel", (0, -400, 600))):                 # ... Panel is outside it (parking lot)
        UsdGeom.Xformable(stage.GetPrimAtPath(f"/Root/{name}")).AddTranslateOp().Set(xyz)
    return stage


class UsdTest(unittest.TestCase):
    def setUp(self):
        self.stage = store_stage()
        self.root = self.stage.GetRootLayer().ExportToString()
        self.lamps = sl.find_lamps(self.stage)
        self.orig = {p: sl.authored_intensity(self.stage, p) for p in self.lamps}

    def intensity(self, path):
        return UsdLux.LightAPI(self.stage.GetPrimAtPath(path)).GetIntensityAttr().Get()

    def test_finds_lamps_not_sky_or_sun(self):
        self.assertEqual(sorted(self.lamps), ["/Root/CinematicLight1", "/Root/Lamps/Panel", "/Root/SpotLight",
                                              "/Root/SpotLight2"])

    def test_split_indoor_outdoor_off(self):
        indoor, outdoor, off = sl.split_lamps(self.stage, "/Root/SM_SMBuilding")
        self.assertEqual(sorted(indoor), ["/Root/SpotLight", "/Root/SpotLight2"])
        self.assertEqual(outdoor, ["/Root/Lamps/Panel"])
        self.assertEqual(off, ["/Root/CinematicLight1"])               # authored intensity 0: counted nowhere
        i2, o2, _ = sl.split_lamps(self.stage, "/Root/SM_SMBuilding", margin=30)
        self.assertEqual((i2, o2), (["/Root/SpotLight"], ["/Root/SpotLight2", "/Root/Lamps/Panel"]))
        i3, o3, _ = sl.split_lamps(self.stage, "/Root/NoBuilding")      # no building: every lit lamp indoor
        self.assertEqual((len(i3), o3), (3, []))

    def test_outdoor_off_and_on(self):
        """Outdoor lights off = intensity 0 in the session layer; on = as authored (override removed)."""
        outdoor = {"/Root/Lamps/Panel": 500.0}
        sl.apply_level(self.stage, outdoor, 0)
        self.assertEqual(self.intensity("/Root/Lamps/Panel"), 0.0)
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root)
        sl.apply_level(self.stage, outdoor, 100)
        self.assertEqual(self.intensity("/Root/Lamps/Panel"), 500.0)
        self.assertIsNone(self.stage.GetSessionLayer().GetPrimAtPath("/Root/Lamps"))

    def test_dim_in_session_layer_only(self):
        self.assertEqual(sl.apply_level(self.stage, self.orig, 30), 4)
        self.assertAlmostEqual(self.intensity("/Root/SpotLight"), 4800.0, places=3)
        self.assertAlmostEqual(self.intensity("/Root/SpotLight2"), 24000.0, places=3)
        self.assertEqual(self.intensity("/Root/CinematicLight1"), 0.0)
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root)     # user's layer untouched
        spec = self.stage.GetSessionLayer().GetPrimAtPath("/Root/SpotLight")
        self.assertIn("inputs:intensity", spec.properties)
        self.assertEqual(self.intensity("/Root/SkyLight"), 0.0)
        self.assertEqual(self.intensity("/Root/Sun"), 3000.0)

    def test_dim_again_is_relative_to_authored(self):
        sl.apply_level(self.stage, self.orig, 30)
        sl.apply_level(self.stage, self.orig, 50)
        self.assertAlmostEqual(self.intensity("/Root/SpotLight"), 8000.0, places=3)
        sl.apply_level(self.stage, self.orig, 0)
        self.assertEqual(self.intensity("/Root/SpotLight"), 0.0)

    def test_authored_ignores_leftover_session_override(self):
        sl.apply_level(self.stage, self.orig, 25)      # e.g. left behind by a crash
        self.assertEqual(sl.authored_intensity(self.stage, "/Root/SpotLight"), 16000.0)
        self.assertIsNone(sl.authored_intensity(self.stage, "/Root/Nothing"))

    def test_full_level_and_clear_remove_overrides(self):
        layer = self.stage.GetSessionLayer()
        sl.apply_level(self.stage, self.orig, 30)
        sl.apply_level(self.stage, self.orig, 100)
        self.assertEqual(self.intensity("/Root/SpotLight"), 16000.0)
        self.assertIsNone(layer.GetPrimAtPath("/Root/SpotLight"))
        self.assertIsNone(layer.GetPrimAtPath("/Root/Lamps"))      # empty overs removed up the tree
        sl.apply_level(self.stage, self.orig, 10)
        sl.clear(self.stage, self.lamps)
        self.assertEqual(self.intensity("/Root/SpotLight2"), 80000.0)
        self.assertIsNone(layer.GetPrimAtPath("/Root"))

    def test_clear_keeps_other_session_content(self):
        layer = self.stage.GetSessionLayer()
        with Usd.EditContext(self.stage, layer):
            UsdGeom.Imageable(self.stage.GetPrimAtPath("/Root/SM_Light02")).MakeInvisible()
            UsdLux.LightAPI(self.stage.GetPrimAtPath("/Root/SkyLight")).GetIntensityAttr().Set(1000.0)
        sl.apply_level(self.stage, self.orig, 40)
        sl.clear(self.stage, self.lamps)
        self.assertIsNotNone(layer.GetPrimAtPath("/Root/SM_Light02"))
        self.assertEqual(self.intensity("/Root/SkyLight"), 1000.0)
        self.assertIsNone(layer.GetPrimAtPath("/Root/SpotLight"))


if __name__ == "__main__":
    unittest.main()
