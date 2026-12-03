"""Offline test of dt_man.py with the real asset on an in-memory stage (pxr only, no Isaac Sim)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
from pxr import Gf, Usd, UsdGeom, UsdShade, UsdSkel  # noqa: E402

import dt_man  # noqa: E402
import paths  # noqa: E402

ASSET = paths.walking_man_asset()


@unittest.skipUnless(os.path.isfile(ASSET), "walking man asset not in lowpoly/")
class WalkingManTest(unittest.TestCase):
    def setUp(self):
        self.stage = Usd.Stage.CreateInMemory()
        UsdGeom.SetStageUpAxis(self.stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(self.stage, 0.01)
        UsdGeom.Xform.Define(self.stage, "/DT")
        self.man = dt_man.WalkingMan(ASSET, "/DT")
        self.man.load()

    def test_asset_loaded(self):
        self.assertEqual(self.man.rots.shape[1], 65)
        self.assertGreater(abs(self.man.drift), 100.0)                 # the asset has root motion that gets removed
        self.assertTrue((self.man.trans[:, 0, 2] == self.man.trans[0, 0, 2]).all())

    def test_built_once_in_the_session_layer(self):
        self.assertTrue(self.man.ensure(self.stage, 100.0))
        self.assertFalse(self.man.ensure(self.stage, 100.0))
        self.assertIsNone(self.stage.GetRootLayer().GetPrimAtPath("/DT/Man"))          # nothing in the root layer
        self.assertIsNotNone(self.stage.GetSessionLayer().GetPrimAtPath("/DT/Man"))
        self.assertTrue(self.stage.GetPrimAtPath(self.man._anim_path).IsA(UsdSkel.Animation))

    def test_animation_is_bound_to_the_skeleton(self):
        """The asset has a SkelAnimation but no skel:animationSource: without our binding UsdSkel shows the bind (T) pose."""
        raw = Usd.Stage.Open(ASSET)
        skel = next(p for p in raw.Traverse() if p.IsA(UsdSkel.Skeleton))
        self.assertFalse(UsdSkel.BindingAPI(skel).GetAnimationSourceRel().GetTargets())       # the problem in the asset
        self.man.ensure(self.stage, 100.0)
        root = next(p for p in self.stage.Traverse() if p.IsA(UsdSkel.Root))
        skel = next(p for p in self.stage.Traverse() if p.IsA(UsdSkel.Skeleton))
        cache = UsdSkel.Cache()
        cache.Populate(UsdSkel.Root(root), Usd.TraverseInstanceProxies())
        self.assertTrue(bool(cache.GetSkelQuery(UsdSkel.Skeleton(skel)).GetAnimQuery()))

    def test_height_is_about_1_7_m(self):
        self.man.ensure(self.stage, 100.0)
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default", "render"])
        size = cache.ComputeWorldBound(self.stage.GetPrimAtPath("/DT/Man")).ComputeAlignedRange().GetSize()
        self.assertAlmostEqual(size[2], 170.0, delta=3.0)      # Z up: height

    def test_moves_and_the_pose_follows_the_distance(self):
        self.man.ensure(self.stage, 100.0)
        self.man.update(self.stage, (500.0, 300.0, 6.0), 0.0, 0.0, 0.1)
        anim = UsdSkel.Animation(self.stage.GetPrimAtPath(self.man._anim_path))
        r0 = [tuple(q.GetImaginary()) for q in anim.GetRotationsAttr().Get()]
        self.assertEqual(self.man.phase, 0.0)
        self.man.update(self.stage, (520.0, 300.0, 6.0), 0.0, 120.0, 0.1)      # 1.2 m/s for 0.1 s
        self.assertGreater(self.man.phase, 0.05)
        r1 = [tuple(q.GetImaginary()) for q in anim.GetRotationsAttr().Get()]
        self.assertNotEqual(r0, r1)
        xf = UsdGeom.Xformable(self.stage.GetPrimAtPath("/DT/Man"))
        self.assertEqual(xf.ComputeLocalToWorldTransform(0).ExtractTranslation(), Gf.Vec3d(520, 300, 6))

    def test_standing_still_keeps_the_legs_still(self):
        self.man.ensure(self.stage, 100.0)
        self.man.update(self.stage, (0.0, 0.0, 0.0), 0.0, 100.0, 0.5)
        p = self.man.phase
        for _ in range(10):
            self.man.update(self.stage, (0.0, 0.0, 0.0), 1.0, 0.0, 0.5)
        self.assertEqual(self.man.phase, p)

    def test_stopping_eases_back_to_the_standing_pose(self):
        """Walking freezes the legs mid-stride when he stops; the pose must return to the idle (standing) pose."""
        self.man.ensure(self.stage, 100.0)
        anim = UsdSkel.Animation(self.stage.GetPrimAtPath(self.man._anim_path))

        def rots():
            return [(q.GetReal(), *q.GetImaginary()) for q in anim.GetRotationsAttr().Get()]

        pos = (0.0, 0.0, 0.0)
        for _ in range(20):                                              # walk 2 s: well away from the standing pose
            self.man.update(self.stage, pos, 0.0, 120.0, 0.1)
        self.assertEqual(self.man.idle_w, 0.0)
        walking = rots()
        self.man.update(self.stage, pos, 0.0, 0.0, 0.1)                  # stops: easing, not a jump
        self.assertTrue(0.0 < self.man.idle_w < 1.0)
        for _ in range(10):
            self.man.update(self.stage, pos, 0.0, 0.0, 0.1)
        self.assertEqual(self.man.idle_w, 1.0)
        standing = rots()
        self.assertNotEqual(walking, standing)
        want, _ = dt_man.walk_pose.idle_pose(self.man.rots, self.man.trans)
        for got, exp in zip(standing, want):
            for g, e in zip(got, exp):
                self.assertAlmostEqual(g, float(e), places=5)
        for _ in range(5):                                               # and he stays standing, no more writes
            self.man.update(self.stage, pos, 0.0, 0.0, 0.1)
        self.assertEqual(rots(), standing)
        self.man.update(self.stage, pos, 0.0, 120.0, 0.5)                # walks again: leaves the standing pose
        self.assertLess(self.man.idle_w, 1.0)

    def test_a_typeless_leftover_is_rebuilt(self):
        with Usd.EditContext(self.stage, self.stage.GetSessionLayer()):
            self.stage.OverridePrim("/DT/Man")                       # typeless: UsdGeom.Imageable has no visibility there
        self.assertTrue(self.man.ensure(self.stage, 100.0))
        self.assertTrue(self.stage.GetPrimAtPath("/DT/Man").IsA(UsdGeom.Xform))
        self.man.update(self.stage, None, 0.0, 0.0, 0.1)             # hiding must not raise
        self.assertEqual(UsdGeom.Imageable(self.stage.GetPrimAtPath("/DT/Man")).ComputeVisibility(), "invisible")

    def test_each_figure_has_its_own_shirt_colour(self):
        """Material_004 is the red T-shirt (Material_006 the blue trousers); a colour override is per figure, session layer only."""
        green = dt_man.WalkingMan(ASSET, "/DT", name="G", colors={"Material_004": (0.05, 0.6, 0.1)})
        white = dt_man.WalkingMan(ASSET, "/DT", name="W", colors={"Material_004": (0.9, 0.9, 0.9), "Material_006": (0.05, 0.05, 0.06)})
        plain = dt_man.WalkingMan(ASSET, "/DT", name="R")
        for m in (green, white, plain):
            m.ensure(self.stage, 100.0)

        def colour(m, mat):
            sh = self.stage.GetPrimAtPath(f"{m.prim_path}/Body/{m.shaders[mat]}")
            return tuple(round(c, 2) for c in UsdShade.Shader(sh).GetInput("diffuseColor").Get())

        self.assertEqual(colour(green, "Material_004"), (0.05, 0.6, 0.1))
        self.assertEqual(colour(white, "Material_004"), (0.9, 0.9, 0.9))
        self.assertEqual(colour(white, "Material_006"), (0.05, 0.05, 0.06))
        self.assertEqual(colour(plain, "Material_004"), (0.8, 0.0, 0.01))                  # others keep the red shirt
        self.assertEqual(colour(green, "Material_006"), (0.01, 0.18, 0.8))                 # and the blue trousers
        raw = Usd.Stage.Open(ASSET)
        sh = raw.GetPrimAtPath("/scene/" + green.shaders["Material_004"])
        self.assertEqual(tuple(round(c, 2) for c in UsdShade.Shader(sh).GetInput("diffuseColor").Get()), (0.8, 0.0, 0.01))   # file untouched

    def test_an_unknown_material_is_reported(self):
        bad = dt_man.WalkingMan(ASSET, "/DT", name="B", colors={"NoSuchMaterial": (1, 0, 0)})
        with self.assertRaises(RuntimeError):
            bad.ensure(self.stage, 100.0)

    def test_figures_of_one_character_share_the_loaded_files(self):
        a = dt_man.WalkingMan(ASSET, "/DT", name="A1")
        b = dt_man.WalkingMan(ASSET, "/DT", name="A2")
        a.load()
        b.load()
        self.assertIs(a.rots, b.rots)

    def test_pose_writes_are_limited_to_20_hz(self):
        m = dt_man.WalkingMan(ASSET, "/DT", name="T")
        m.ensure(self.stage, 100.0)
        writes = []
        original = m._write_pose
        m._write_pose = lambda stage: (writes.append(1), original(stage))[1]
        for i in range(60):                                          # 2 s at 30 FPS, walking
            m.update(self.stage, (i * 4.0, 0, 0), 0.0, 120.0, 1 / 30)
        self.assertLessEqual(len(writes), 2 * 20 + 2)
        self.assertGreater(len(writes), 20)

    def test_has_seven_meshes(self):
        self.man.ensure(self.stage, 100.0)
        n = sum(1 for p in Usd.PrimRange(self.stage.GetPrimAtPath("/DT/Man"), Usd.TraverseInstanceProxies())
                if p.IsA(UsdGeom.Mesh))
        self.assertEqual(n, 7)

    def test_hide_and_show(self):
        self.man.ensure(self.stage, 100.0)
        self.man.update(self.stage, None, 0.0, 0.0, 0.1)
        self.assertEqual(UsdGeom.Imageable(self.stage.GetPrimAtPath("/DT/Man")).ComputeVisibility(), "invisible")
        self.man.update(self.stage, (0, 0, 0), 0.0, 0.0, 0.1)
        self.assertEqual(UsdGeom.Imageable(self.stage.GetPrimAtPath("/DT/Man")).ComputeVisibility(), "inherited")


class AssignFigures(unittest.TestCase):
    def test_figures_take_the_first_free_shoppers(self):
        self.assertEqual(dt_man.assign_figures([None] * 3, [10, 11, 12, 13, 14]), [10, 11, 12])

    def test_a_figure_keeps_his_shopper_and_a_free_one_takes_over_when_he_leaves(self):
        cids = dt_man.assign_figures([None] * 3, [10, 11, 12, 13])
        self.assertEqual(dt_man.assign_figures(cids, [10, 12, 13, 14]), [10, 13, 12])          # 11 left: figure 2 takes 13
        self.assertEqual(dt_man.assign_figures([10, 13, 12], [10, 13, 12, 99]), [10, 13, 12])  # nobody changes while all stay

    def test_fewer_shoppers_than_figures(self):
        self.assertEqual(dt_man.assign_figures([None] * 3, [7]), [7, None, None])
        self.assertEqual(dt_man.assign_figures([7, 8, 9], []), [None, None, None])

    def test_no_shopper_gets_two_figures(self):
        cids = dt_man.assign_figures([5, 5, None], [5, 6])
        self.assertEqual(len(set(c for c in cids if c is not None)), len([c for c in cids if c is not None]))


if __name__ == "__main__":
    unittest.main()


CASUAL, CASUAL_IDLE = paths.character_asset("Casual")


@unittest.skipUnless(os.path.isfile(CASUAL) and os.path.isfile(CASUAL_IDLE), "converted Casual character not in lowpoly/characters")
class CasualTest(unittest.TestCase):
    def setUp(self):
        self.stage = Usd.Stage.CreateInMemory()
        UsdGeom.SetStageUpAxis(self.stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(self.stage, 0.01)
        UsdGeom.Xform.Define(self.stage, "/DT")
        self.man = dt_man.WalkingMan(CASUAL, "/DT", height_m=1.75, stride_m=2.0, idle_asset=CASUAL_IDLE)
        self.man.load()

    def skinned_points(self):
        from pxr import Vt
        root = next(p for p in self.stage.Traverse() if p.IsA(UsdSkel.Root))
        skel = next(p for p in self.stage.Traverse() if p.IsA(UsdSkel.Skeleton))
        cache = UsdSkel.Cache()
        cache.Populate(UsdSkel.Root(root), Usd.TraverseInstanceProxies())
        xf = cache.GetSkelQuery(UsdSkel.Skeleton(skel)).ComputeSkinningTransforms(Usd.TimeCode(0.0))
        out = []
        for mesh in (p for p in self.stage.Traverse() if p.IsA(UsdGeom.Mesh)):
            q = cache.GetSkinningQuery(mesh)
            pts = Vt.Vec3fArray(UsdGeom.Mesh(mesh).GetPointsAttr().Get())
            if q and q.HasJointInfluences():
                q.ComputeSkinnedPoints(xf, pts, Usd.TimeCode(0.0))
            m = UsdGeom.Xformable(mesh).ComputeLocalToWorldTransform(Usd.TimeCode(0.0))
            out += [tuple(m.Transform(Gf.Vec3d(*v))) for v in pts]
        return out

    def test_loaded_with_both_clips_in_place(self):
        self.assertEqual(self.man.rots.shape, (41, 79, 4))
        self.assertEqual(self.man.idle_clip[1].shape, (51, 79, 4))
        self.assertAlmostEqual(self.man.asset_height, 1.852, delta=0.01)
        self.assertAlmostEqual(self.man.drift, 0.0, places=3)                        # the Walk is in place
        self.assertEqual(self.man.forward, (0.0, -1.0, 0.0))                          # Z-up Blender export faces -Y
        self.assertAlmostEqual(self.man.idle_seconds, 50 / 24.0, places=3)

    def test_height_and_facing_in_the_twin(self):
        self.man.ensure(self.stage, 100.0)
        self.man.update(self.stage, (0.0, 0.0, 0.0), 0.0, 0.0, 0.05)                  # standing, heading 0 (+X)
        P = [p for p in self.skinned_points()]
        z = [p[2] for p in P]
        x = [p[0] for p in P]
        self.assertAlmostEqual(max(z) - min(z), 175.0, delta=4.0)                      # 1.75 m in cm
        self.assertGreater(max(x), 2.0 * abs(min(x)))                                  # toes point to +X: he faces his heading

    def test_idle_clip_animates_while_standing_and_walk_only_when_moving(self):
        self.man.ensure(self.stage, 100.0)
        anim = UsdSkel.Animation(self.stage.GetPrimAtPath(self.man._anim_path))

        def rots():
            return [(q.GetReal(), *q.GetImaginary()) for q in anim.GetRotationsAttr().Get()]

        pos = (0.0, 0.0, 0.0)
        for _ in range(12):
            self.man.update(self.stage, pos, 0.0, 0.0, 0.1)
        a = rots()
        ph = self.man.phase
        for _ in range(8):                                                             # still standing: breathing / sway moves
            self.man.update(self.stage, pos, 0.0, 0.0, 0.1)
        self.assertNotEqual(a, rots())
        self.assertEqual(self.man.phase, ph)                                           # but the walk phase did not advance
        for _ in range(10):
            self.man.update(self.stage, pos, 0.0, 120.0, 0.1)                          # 1.2 m/s
        self.assertEqual(self.man.idle_w, 0.0)
        self.assertGreater(self.man.phase, ph)
