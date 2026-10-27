"""Unit tests for the look-dev part of scene_look.py (black background, lamp colour temperature, shelf colour) and
render_profiles.py. pxr only - no Isaac Sim, no stage file needed. Every edit must land in the SESSION layer only.

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import render_profiles  # noqa: E402
import scene_look  # noqa: E402
import store_lights  # noqa: E402
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade  # noqa: E402


def preview_material(stage, path, asset_layer, texture="Textures/Shelf_BaseColor.png"):
    """Unreal-export style material: references a material asset, UsdPreviewSurface whose diffuseColor comes from a
    UsdUVTexture."""
    mat = UsdShade.Material.Define(stage, path)
    mat.GetPrim().GetReferences().AddReference(asset_layer.identifier)
    surf = UsdShade.Shader.Define(stage, path + "/SurfaceShader")
    surf.CreateIdAttr("UsdPreviewSurface")
    tex = UsdShade.Shader.Define(stage, path + "/diffuseTexture")
    tex.CreateIdAttr("UsdUVTexture")
    tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(texture))
    rgb = tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
    surf.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(rgb)
    surf.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.35)
    mat.CreateSurfaceOutput().ConnectToSource(surf.CreateOutput("surface", Sdf.ValueTypeNames.Token))
    return mat


def material_asset(name):
    """In-memory stand-in for an exported material file (identifier ends with `name`, has a default prim)."""
    layer = Sdf.Layer.CreateAnonymous(name)
    Sdf.CreatePrimInLayer(layer, "/Material").specifier = Sdf.SpecifierDef
    layer.defaultPrim = "Material"
    return layer


def small_store():
    """Z-up cm stage like the export: building box, two dome lights, white + tinted indoor lamps, an outdoor lamp,
    two gondolas + a bread shelf + a fridge on the shelf material, a product on its own material. ROOT layer only."""
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 0.01)
    UsdGeom.Cube.Define(stage, "/Root/SM_SMBuilding").CreateSizeAttr(2000.0)          # -10 m .. 10 m
    sky = UsdLux.DomeLight.Define(stage, "/Root/SkyLight")
    sky.CreateIntensityAttr(0.0)
    sky.CreateColorAttr(Gf.Vec3f(0.87, 0.9, 1.0))
    dome = UsdLux.DomeLight.Define(stage, "/Root/DomeLight")
    dome.CreateIntensityAttr(1000.0)
    dome.CreateExposureAttr(1.0)
    for name, pos, color in (("SpotLight14", (100, 100, 300), (1, 1, 1)),
                             ("PointLight", (-200, 50, 240), (1, 1, 1)),
                             ("SpotLight6", (0, -900, 410), (1.0, 0.96, 0.61)),      # accent row: tinted
                             ("SpotLight2", (0, -3200, 990), (1, 1, 1))):          # outdoor
        light = UsdLux.SphereLight.Define(stage, f"/Root/{name}")
        light.CreateIntensityAttr(16000.0)
        light.CreateColorAttr(Gf.Vec3f(*color))
        UsdGeom.Xformable(light.GetPrim()).AddTranslateOp().Set(Gf.Vec3d(*pos))
    shelf_asset, product_asset = material_asset("MI_Shelf01_Inst.usd"), material_asset("MI_CP1Spray.usd")
    for top, mesh in (("SM_Shelf_1A", "LOD0"), ("SM_Shelf_6B", "LOD0"), ("SM_BreadShelf", None),
                      ("SM_Refrigerator_01", "LOD0"), ("SM_CP1Spray", None)):
        mpath = f"/Root/{top}/{mesh}" if mesh else f"/Root/{top}"
        if mesh:
            UsdGeom.Xform.Define(stage, f"/Root/{top}")
        m = UsdGeom.Mesh.Define(stage, mpath)
        asset = product_asset if top == "SM_CP1Spray" else shelf_asset
        mat = preview_material(stage, mpath + "/UnrealMaterial", asset)
        UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(mat)
    return stage


def shader_input(stage, path):
    return UsdShade.Shader(stage.GetPrimAtPath(path)).GetInput("diffuseColor")


class LookDevTest(unittest.TestCase):
    def setUp(self):
        self.stage = small_store()
        self.root_before = self.stage.GetRootLayer().ExportToString()

    def assertRootUntouched(self):
        self.assertEqual(self.stage.GetRootLayer().ExportToString(), self.root_before)

    # -------------------------------------------------------------- black background
    def test_domes_hidden_from_camera_only_in_session_layer(self):
        domes = scene_look.dome_lights(self.stage)
        self.assertEqual(domes, ["/Root/SkyLight", "/Root/DomeLight"])
        intensity_before = [UsdLux.DomeLight(self.stage.GetPrimAtPath(p)).GetIntensityAttr().Get() for p in domes]
        self.assertEqual(scene_look.set_dome_background(self.stage, domes + ["/Root/SpotLight14", "/Nope"], False),
                         domes)                                                  # lamps / missing prims skipped
        for p in domes:
            attr = self.stage.GetPrimAtPath(p).GetAttribute(scene_look.PRIMARY_RAY_ATTR)
            self.assertIs(attr.Get(), False)
            self.assertEqual(attr.GetTypeName(), Sdf.ValueTypeNames.Bool)
            self.assertIsNotNone(self.stage.GetSessionLayer().GetPropertyAtPath(f"{p}.{scene_look.PRIMARY_RAY_ATTR}"))
        # lighting unchanged: no intensity / exposure / colour opinion anywhere
        self.assertEqual([UsdLux.DomeLight(self.stage.GetPrimAtPath(p)).GetIntensityAttr().Get() for p in domes],
                         intensity_before)
        self.assertRootUntouched()
        scene_look.clear_properties(self.stage, domes, [scene_look.PRIMARY_RAY_ATTR])
        self.assertFalse(self.stage.GetPrimAtPath(domes[0]).GetAttribute(scene_look.PRIMARY_RAY_ATTR).IsValid())
        self.assertEqual(len(self.stage.GetSessionLayer().rootPrims), 0)          # empty overs removed

    def test_sky_background_setting(self):
        self.assertEqual(scene_look.sky_background("black"), "black")
        self.assertEqual(scene_look.sky_background(" Sky "), "sky")
        self.assertEqual(scene_look.sky_background(""), "black")
        self.assertEqual(scene_look.sky_background(None), "black")

    def test_clear_keeps_set_sky_intensity(self):
        """set_sky (sky_light_intensity) and the background flag live on the same prim: clearing one keeps the other."""
        scene_look.set_sky(self.stage, "/Root/SkyLight", 1000.0)
        scene_look.set_dome_background(self.stage, ["/Root/SkyLight"], False)
        scene_look.clear_properties(self.stage, ["/Root/SkyLight"], [scene_look.PRIMARY_RAY_ATTR])
        self.assertEqual(UsdLux.DomeLight(self.stage.GetPrimAtPath("/Root/SkyLight")).GetIntensityAttr().Get(), 1000.0)

    # -------------------------------------------------------------- lamp colour temperature
    def test_white_indoor_lamps_get_temperature_and_dimmer_still_works(self):
        indoor, outdoor, _off = store_lights.split_lamps(self.stage, "/Root/SM_SMBuilding")
        self.assertEqual(outdoor, ["/Root/SpotLight2"])
        white = scene_look.white_lamps(self.stage, indoor)
        self.assertEqual(sorted(white), ["/Root/PointLight", "/Root/SpotLight14"])   # tinted accent lamp left out
        self.assertEqual(scene_look.set_lamp_temperature(self.stage, white, 4500.0), white)
        for p in white:
            light = UsdLux.LightAPI(self.stage.GetPrimAtPath(p))
            self.assertIs(light.GetEnableColorTemperatureAttr().Get(), True)
            self.assertEqual(light.GetColorTemperatureAttr().Get(), 4500.0)
            self.assertEqual(light.GetIntensityAttr().Get(), 16000.0)               # brightness untouched
        self.assertRootUntouched()
        # dimmer: reads the authored intensity, scales it, and its clear keeps our colour temperature
        originals = {p: store_lights.authored_intensity(self.stage, p) for p in indoor}
        store_lights.apply_level(self.stage, originals, 30.0)
        self.assertAlmostEqual(UsdLux.LightAPI(self.stage.GetPrimAtPath(white[0])).GetIntensityAttr().Get(), 4800.0)
        store_lights.clear(self.stage, originals)
        self.assertEqual(UsdLux.LightAPI(self.stage.GetPrimAtPath(white[0])).GetColorTemperatureAttr().Get(), 4500.0)
        # our clear removes only the temperature, never the dimmer's intensity
        store_lights.apply_level(self.stage, originals, 50.0)
        scene_look.clear_properties(self.stage, white, scene_look.LAMP_TEMPERATURE_PROPS)
        light = UsdLux.LightAPI(self.stage.GetPrimAtPath(white[0]))
        self.assertAlmostEqual(light.GetIntensityAttr().Get(), 8000.0)
        self.assertIs(light.GetEnableColorTemperatureAttr().Get(), False)          # schema fallback again
        store_lights.clear(self.stage, originals)
        self.assertEqual(len(self.stage.GetSessionLayer().rootPrims), 0)
        self.assertRootUntouched()

    def test_lamp_temperature_setting(self):
        self.assertEqual(scene_look.lamp_temperature(4500), 4500.0)
        self.assertEqual(scene_look.lamp_temperature("4000"), 4000.0)
        self.assertEqual(scene_look.lamp_temperature(50000), 10000.0)             # UsdLux valid range 1000..10000
        self.assertEqual(scene_look.lamp_temperature(500), 1000.0)
        for off in (0, "", None, "abc", -1, float("nan")):
            self.assertIsNone(scene_look.lamp_temperature(off))

    # -------------------------------------------------------------- shelf colour
    def test_shelf_shaders_found_products_and_fridges_not(self):
        found = scene_look.shelf_surface_shaders(self.stage)
        self.assertEqual(sorted(found), ["/Root/SM_BreadShelf/UnrealMaterial/SurfaceShader",
                                         "/Root/SM_Shelf_1A/LOD0/UnrealMaterial/SurfaceShader",
                                         "/Root/SM_Shelf_6B/LOD0/UnrealMaterial/SurfaceShader"])

    def test_shelf_color_session_layer_and_clear(self):
        shaders = scene_look.shelf_surface_shaders(self.stage)
        rgb = scene_look.shelf_color("0.72,0.72,0.72")
        self.assertEqual(scene_look.set_shelf_color(self.stage, shaders, rgb), shaders)
        for p in shaders:
            inp = shader_input(self.stage, p)
            self.assertEqual(inp.GetAttr().GetConnections(), [])                     # texture no longer feeds it
            self.assertFalse(inp.HasConnectedSource())
            self.assertTrue(Gf.IsClose(inp.Get(), Gf.Vec3f(*rgb), 1e-6))
            # roughness etc. untouched
            self.assertAlmostEqual(UsdShade.Shader(self.stage.GetPrimAtPath(p)).GetInput("roughness").Get(), 0.35,
                                   places=6)
        product = shader_input(self.stage, "/Root/SM_CP1Spray/UnrealMaterial/SurfaceShader")
        self.assertTrue(product.HasConnectedSource())                                # product keeps its texture
        fridge = shader_input(self.stage, "/Root/SM_Refrigerator_01/LOD0/UnrealMaterial/SurfaceShader")
        self.assertTrue(fridge.HasConnectedSource())
        self.assertRootUntouched()
        scene_look.clear_properties(self.stage, shaders, [scene_look.SHELF_COLOR_PROP])
        for p in shaders:
            self.assertTrue(shader_input(self.stage, p).HasConnectedSource())        # texture back
        self.assertEqual(len(self.stage.GetSessionLayer().rootPrims), 0)
        self.assertRootUntouched()

    def test_shelf_color_setting(self):
        r, g, b = scene_look.shelf_color("0.72,0.72,0.72")
        self.assertAlmostEqual(r, 0.4767, places=3)                                 # sRGB 0.72 -> linear
        self.assertEqual(scene_look.shelf_color("0.5"), scene_look.shelf_color("0.5,0.5,0.5"))
        self.assertEqual(scene_look.shelf_color("2,0,-1"), (1.0, 0.0, 0.0))         # clamped
        for off in ("", None, "a,b,c", "0.1,0.2", "nan,1,1"):
            self.assertIsNone(scene_look.shelf_color(off))

    # -------------------------------------------------------------- shelf finish (metallic / roughness)
    def _texture_finish(self, shaders):
        """Like MI_Shelf01_Inst: metallic and roughness fed by UsdUVTexture .r outputs (root layer)."""
        for p in shaders:
            mat = p.rsplit("/", 1)[0]
            for name in ("metallic", "roughness"):
                tex = UsdShade.Shader.Define(self.stage, f"{mat}/{name}Texture")
                tex.CreateIdAttr("UsdUVTexture")
                r = tex.CreateOutput("r", Sdf.ValueTypeNames.Float)
                inp = UsdShade.Shader(self.stage.GetPrimAtPath(p)).CreateInput(name, Sdf.ValueTypeNames.Float)
                inp.ConnectToSource(r)
        self.root_before = self.stage.GetRootLayer().ExportToString()

    def _finish(self, path, name):
        return UsdShade.Shader(self.stage.GetPrimAtPath(path)).GetInput(name)

    def test_shelf_finish_session_layer_and_clear(self):
        shaders = scene_look.shelf_surface_shaders(self.stage)
        self._texture_finish(shaders)
        done, names = scene_look.set_shelf_finish(self.stage, shaders, metallic=0.4, roughness=0.45)
        self.assertEqual(done, shaders)
        self.assertEqual(names, ["inputs:metallic", "inputs:roughness"])
        layer = self.stage.GetSessionLayer()
        for p in shaders:
            for name, v in (("metallic", 0.4), ("roughness", 0.45)):
                inp = self._finish(p, name)
                self.assertFalse(inp.HasConnectedSource())                           # texture no longer feeds it
                self.assertAlmostEqual(inp.Get(), v, places=6)
                self.assertIsNotNone(layer.GetAttributeAtPath(f"{p}.inputs:{name}"))
            self.assertTrue(shader_input(self.stage, p).HasConnectedSource())       # colour untouched
        fridge = "/Root/SM_Refrigerator_01/LOD0/UnrealMaterial/SurfaceShader"
        self.assertFalse(self._finish(fridge, "metallic"))                           # fridge / product not touched
        self.assertIsNone(layer.GetPrimAtPath(fridge))
        self.assertRootUntouched()
        scene_look.clear_properties(self.stage, done, names)
        for p in shaders:
            self.assertTrue(self._finish(p, "metallic").HasConnectedSource())        # textures back
            self.assertTrue(self._finish(p, "roughness").HasConnectedSource())
        self.assertEqual(len(layer.rootPrims), 0)
        self.assertRootUntouched()

    def test_shelf_finish_only_what_is_set(self):
        shaders = scene_look.shelf_surface_shaders(self.stage)
        self._texture_finish(shaders)
        self.assertEqual(scene_look.set_shelf_finish(self.stage, shaders), ([], []))   # both "" -> nothing at all
        self.assertEqual(len(self.stage.GetSessionLayer().rootPrims), 0)
        done, names = scene_look.set_shelf_finish(self.stage, shaders, roughness=0.5)
        self.assertEqual(names, ["inputs:roughness"])
        for p in shaders:
            self.assertTrue(self._finish(p, "metallic").HasConnectedSource())        # metallic map kept
            self.assertFalse(self._finish(p, "roughness").HasConnectedSource())
        self.assertRootUntouched()

    def test_shelf_scalar_setting(self):
        self.assertEqual(scene_look.shelf_scalar("0.4"), 0.4)
        self.assertEqual(scene_look.shelf_scalar(0.45), 0.45)
        self.assertEqual(scene_look.shelf_scalar(" 0 "), 0.0)                        # 0 is a value, not "off"
        self.assertEqual(scene_look.shelf_scalar("1.7"), 1.0)
        self.assertEqual(scene_look.shelf_scalar(-2), 0.0)
        for off in ("", "  ", None, "abc", float("nan"), True):
            self.assertIsNone(scene_look.shelf_scalar(off))

    def test_session_snapshot_restore(self):
        """Capture: a shot's shelf look is undone to the twin's own session state (its colour stays)."""
        shaders = scene_look.shelf_surface_shaders(self.stage)
        self._texture_finish(shaders)
        twin_rgb = scene_look.shelf_color("0.72")
        scene_look.set_shelf_color(self.stage, shaders, twin_rgb)                   # what the twin applied at start
        props = [scene_look.SHELF_COLOR_PROP] + list(scene_look.SHELF_FINISH_PROPS)
        before = self.stage.GetSessionLayer().ExportToString()
        snap = scene_look.session_snapshot(self.stage, shaders, props)
        self.assertIsNone(snap[(shaders[0], "inputs:metallic")])
        self.assertEqual(snap[(shaders[0], "inputs:diffuseColor")]["connections"], [])
        scene_look.set_shelf_color(self.stage, shaders, scene_look.shelf_color("0.22,0.24,0.26"))
        scene_look.set_shelf_finish(self.stage, shaders, 0.3, 0.45)
        scene_look.session_restore(self.stage, snap)
        self.assertEqual(self.stage.GetSessionLayer().ExportToString(), before)
        for p in shaders:
            self.assertTrue(Gf.IsClose(shader_input(self.stage, p).Get(), Gf.Vec3f(*twin_rgb), 1e-6))
            self.assertTrue(self._finish(p, "metallic").HasConnectedSource())
        self.assertRootUntouched()
        # and from an empty session layer back to empty
        scene_look.clear_properties(self.stage, shaders, props)
        snap = scene_look.session_snapshot(self.stage, shaders, props)
        scene_look.set_shelf_finish(self.stage, shaders, 0.4, 0.4)
        scene_look.session_restore(self.stage, snap)
        self.assertEqual(len(self.stage.GetSessionLayer().rootPrims), 0)
        self.assertRootUntouched()


class RenderProfilesTest(unittest.TestCase):
    # carb paths verified in Kit 107.3 (omni.usd.schema.render_settings.rtx generatedSchema.usda "deprecated carb
    # setting path", omni.rtx.settings.core rt_widgets.py). A new key must be verified and added here first.
    VERIFIED = {
        "/rtx/post/dlss/execMode", "/rtx/indirectDiffuse/enabled", "/rtx/indirectDiffuse/fetchSampleCount",
        "/rtx/indirectDiffuse/maxBounces", "/rtx/ambientOcclusion/enabled", "/rtx/reflections/maxRoughness",
        "/rtx/reflections/sampledLighting/samplesPerPixel", "/rtx/directLighting/sampledLighting/samplesPerPixel",
        "/rtx/shadows/enabled",
    }

    def test_only_verified_keys(self):
        for name, values in render_profiles.PROFILES.items():
            self.assertLessEqual(set(values), self.VERIFIED, name)

    def test_fast_unchanged(self):
        self.assertEqual(render_profiles.FAST_PROFILE, {
            "/rtx/post/dlss/execMode": 0, "/rtx/indirectDiffuse/enabled": False,
            "/rtx/ambientOcclusion/enabled": False, "/rtx/reflections/maxRoughness": 0.3,
            "/rtx/reflections/sampledLighting/samplesPerPixel": 1,
            "/rtx/directLighting/sampledLighting/samplesPerPixel": 1})

    def test_showcase_values_in_window_ranges(self):
        s = render_profiles.SHOWCASE_PROFILE
        self.assertIn(s["/rtx/post/dlss/execMode"], (0, 1, 2, 3))                 # Perf / Balanced / Quality / Auto
        self.assertEqual(s["/rtx/post/dlss/execMode"], 2)
        self.assertTrue(0 <= s["/rtx/indirectDiffuse/fetchSampleCount"] <= 4)
        self.assertTrue(0 <= s["/rtx/indirectDiffuse/maxBounces"] <= 16)
        self.assertTrue(0.0 <= s["/rtx/reflections/maxRoughness"] <= 1.0)
        for k in ("/rtx/reflections/sampledLighting/samplesPerPixel", "/rtx/directLighting/sampledLighting/samplesPerPixel"):
            self.assertIn(s[k], (1, 2, 4, 8))

    def test_names(self):
        self.assertEqual(render_profiles.profile_name("Showcase"), "showcase")
        self.assertEqual(render_profiles.profile_name("fast"), "fast")
        self.assertEqual(render_profiles.profile_name("whatever"), "default")
        self.assertEqual(render_profiles.profile_settings("default"), {})
        d = render_profiles.profile_settings("fast")
        d["/rtx/shadows/enabled"] = False                                           # a copy, not the module dict
        self.assertNotIn("/rtx/shadows/enabled", render_profiles.FAST_PROFILE)


if __name__ == "__main__":
    unittest.main()
