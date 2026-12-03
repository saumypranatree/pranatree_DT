"""Add a flat picture (poster / sign / banner) to the stage: a plane with your image on it.

Paste into Isaac Sim's Script Editor (Window > Script Editor), change the settings at the bottom, press Run.
Works on the stage that is open. The plane is a normal prim: move / rotate / scale it with the gizmo afterwards.

  IMAGE      full path of a .png / .jpg
  PRIM_PATH  where it goes in the Stage panel
  WIDTH_CM / HEIGHT_CM  size (the stage is in centimetres)
  POSITION   (x, y, z) in cm;  ROTATE_X_DEG = 90 stands it up like a wall poster (it then faces -Y); 0 = lies flat on the floor
  KEEP_IN    "session" = only while Isaac Sim is open, not saved with the USD (safe to try);
             "root"    = written into the USD, saved with File > Save (make a backup of the .usd first)

The picture keeps its shape if WIDTH_CM / HEIGHT_CM have the same ratio as the image.
"""

from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt


def add_picture_plane(stage, prim_path, image, width_cm, height_cm, position=(0.0, 0.0, 0.0), rotate_x_deg=90.0,
                      keep_in="session"):
    layer = stage.GetSessionLayer() if keep_in == "session" else stage.GetRootLayer()
    with Usd.EditContext(stage, layer):
        # 1. the plane: one quad lying in the XY plane, facing +Z, with picture coordinates (UVs) 0..1
        mesh = UsdGeom.Mesh.Define(stage, prim_path)
        w, h = width_cm / 2.0, height_cm / 2.0
        mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(-w, -h, 0), Gf.Vec3f(w, -h, 0), Gf.Vec3f(w, h, 0), Gf.Vec3f(-w, h, 0)]))
        mesh.CreateFaceVertexCountsAttr([4])
        mesh.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
        mesh.CreateNormalsAttr(Vt.Vec3fArray([Gf.Vec3f(0, 0, 1)] * 4))
        mesh.SetNormalsInterpolation("vertex")
        mesh.CreateDoubleSidedAttr(True)
        st = UsdGeom.PrimvarsAPI(mesh).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.vertex)
        st.Set(Vt.Vec2fArray([Gf.Vec2f(0, 0), Gf.Vec2f(1, 0), Gf.Vec2f(1, 1), Gf.Vec2f(0, 1)]))
        mesh.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(-w, -h, 0), Gf.Vec3f(w, h, 0)]))
        xf = UsdGeom.Xformable(mesh)
        xf.AddTranslateOp().Set(Gf.Vec3d(*position))
        xf.AddRotateXOp().Set(float(rotate_x_deg))

        # 2. the material: the image as the surface colour
        mat = UsdShade.Material.Define(stage, prim_path + "/Picture")
        surf = UsdShade.Shader.Define(stage, prim_path + "/Picture/Surface")
        surf.CreateIdAttr("UsdPreviewSurface")
        surf.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.8)
        surf.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
        reader = UsdShade.Shader.Define(stage, prim_path + "/Picture/UV")
        reader.CreateIdAttr("UsdPrimvarReader_float2")
        reader.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
        tex = UsdShade.Shader.Define(stage, prim_path + "/Picture/Image")
        tex.CreateIdAttr("UsdUVTexture")
        tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(image))
        tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
        tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(reader.CreateOutput("result", Sdf.ValueTypeNames.Float2))
        surf.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3))
        mat.CreateSurfaceOutput().ConnectToSource(surf.CreateOutput("surface", Sdf.ValueTypeNames.Token))
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(mat)
    return mesh.GetPrim()


if __name__ == "__main__":
    # ------------------------------------------------------------------ change these
    IMAGE = "/home/saumy/Pictures/my_picture.png"
    PRIM_PATH = "/Root/MyPicture"
    WIDTH_CM, HEIGHT_CM = 120.0, 80.0
    POSITION = (0.0, 0.0, 120.0)
    ROTATE_X_DEG = 90.0
    KEEP_IN = "session"
    # ------------------------------------------------------------------
    import omni.usd

    add_picture_plane(omni.usd.get_context().get_stage(), PRIM_PATH, IMAGE, WIDTH_CM, HEIGHT_CM, POSITION, ROTATE_X_DEG, KEEP_IN)
    print(f"added {PRIM_PATH} with {IMAGE}")
