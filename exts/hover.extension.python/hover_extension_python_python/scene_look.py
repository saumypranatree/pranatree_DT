"""Look of the store for the digital twin view. pxr only (no omni / Kit), so it is unit tested without Isaac Sim.
Everything is authored in the SESSION layer and removed again by clear(): the user's USD file is never changed.

    * hide_ceiling_glass: the building mesh has glass sections in the ceiling (a skylight 7 m up over the shelf
      block). Real glass reflects its surroundings, so from above it shows as a dark mirror over the aisles and
      darkens the heatmap / customers under it. Those sections get a fully transparent material.
    * set_sky: optional intensity override for the store's sky dome light (/Root/SkyLight is 0 in the export).
    * hide: make any prim invisible (setting hide_prims).
"""

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade

ROOT = "/DT_SceneLook"                  # session-layer prims of this module
INVISIBLE_MATERIAL = ROOT + "/Looks/Invisible"


def _session(stage):
    return Usd.EditContext(stage, stage.GetSessionLayer())


def ceiling_glass_subsets(stage, building_path, min_height_m=4.0):
    """GeomSubsets of the building mesh bound to a glass material whose lowest point is at least
    `min_height_m` above the building's lowest point (ceiling / skylight glass, not shop windows)."""
    prim = stage.GetPrimAtPath(building_path)
    if not prim or not prim.IsA(UsdGeom.Mesh):
        return []
    mesh = UsdGeom.Mesh(prim)
    pts = mesh.GetPointsAttr().Get()
    counts = mesh.GetFaceVertexCountsAttr().Get()
    indices = mesh.GetFaceVertexIndicesAttr().Get()
    if not pts or not counts or not indices:
        return []
    up = 2 if UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z else 1
    units_per_m = 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)
    world = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    heights = [world.Transform(Gf.Vec3d(*p))[up] for p in pts]
    floor = min(heights)
    offsets, o = [], 0
    for c in counts:
        offsets.append(o)
        o += c
    out = []
    for subset in UsdGeom.Subset.GetAllGeomSubsets(UsdGeom.Imageable(prim)):
        mat = UsdShade.MaterialBindingAPI(subset.GetPrim()).ComputeBoundMaterial()[0]
        if not mat or "glass" not in mat.GetPath().name.lower():
            continue
        faces = subset.GetIndicesAttr().Get() or []
        low = min((heights[indices[offsets[f] + k]] for f in faces for k in range(counts[f])), default=None)
        if low is not None and low - floor >= min_height_m * units_per_m:
            out.append(subset.GetPrim())
    return out


def _invisible_material(stage):
    mat = UsdShade.Material.Define(stage, INVISIBLE_MATERIAL)
    shader = UsdShade.Shader.Define(stage, INVISIBLE_MATERIAL + "/Shader")
    shader.SetSourceAsset(Sdf.AssetPath("OmniPBR.mdl"), "mdl")
    shader.SetSourceAssetSubIdentifier("OmniPBR", "mdl")
    shader.CreateInput("enable_opacity", Sdf.ValueTypeNames.Bool).Set(True)
    shader.CreateInput("opacity_constant", Sdf.ValueTypeNames.Float).Set(0.0)
    shader.CreateInput("opacity_threshold", Sdf.ValueTypeNames.Float).Set(0.5)   # cut-out: fully invisible
    out = shader.CreateOutput("out", Sdf.ValueTypeNames.Token)
    for o in ("surface", "displacement", "volume"):
        mat.CreateOutput(f"mdl:{o}", Sdf.ValueTypeNames.Token).ConnectToSource(out)
    return mat


def hide_ceiling_glass(stage, building_path, min_height_m=4.0):
    """Bind a fully transparent material to the ceiling glass sections (session layer). Returns their paths."""
    subsets = ceiling_glass_subsets(stage, building_path, min_height_m)
    if not subsets:
        return []
    with _session(stage):
        mat = _invisible_material(stage)
        for s in subsets:
            UsdShade.MaterialBindingAPI.Apply(s).Bind(mat)
    return [str(s.GetPath()) for s in subsets]


def set_sky(stage, path, intensity):
    """Session-layer intensity for a dome light. Returns the previous (composed) intensity, or None."""
    prim = stage.GetPrimAtPath(path)
    if not prim or not prim.IsA(UsdLux.DomeLight):
        return None
    light = UsdLux.DomeLight(prim)
    before = light.GetIntensityAttr().Get()
    with _session(stage):
        light.GetIntensityAttr().Set(float(intensity))
    return before


def hide(stage, path):
    """Make a prim invisible (session layer). Returns True if it exists."""
    prim = stage.GetPrimAtPath(path)
    if not prim or not prim.IsA(UsdGeom.Imageable):
        return False
    with _session(stage):
        UsdGeom.Imageable(prim).MakeInvisible()
    return True


def clear(stage, touched_paths):
    """Remove everything this module authored in the session layer (prims + overrides on `touched_paths`)."""
    layer = stage.GetSessionLayer()
    with Sdf.ChangeBlock():
        for path in list(touched_paths) + [ROOT]:
            spec = layer.GetPrimAtPath(path)
            if spec is None:
                continue
            if path == ROOT:
                parent = spec.nameParent
                if parent:
                    del parent.nameChildren[spec.name]
                else:
                    del layer.rootPrims[spec.name]
                continue
            for name in ("material:binding", "intensity", "inputs:intensity", "visibility"):
                if name in spec.properties:
                    spec.RemoveProperty(spec.properties[name])
            if "apiSchemas" in spec.ListInfoKeys():
                spec.ClearInfo("apiSchemas")
