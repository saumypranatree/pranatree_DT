"""Unit tests for scene_look.py (pxr only - no Isaac Sim, no stage file needed).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import scene_look  # noqa: E402
from pxr import Sdf, Usd, UsdGeom, UsdLux, UsdShade  # noqa: E402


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

    def test_missing_prims_are_harmless(self):
        self.assertEqual(scene_look.hide_ceiling_glass(self.stage, "/Root/Nope"), [])
        self.assertIsNone(scene_look.set_sky(self.stage, "/Root/Nope", 100.0))


if __name__ == "__main__":
    unittest.main()
