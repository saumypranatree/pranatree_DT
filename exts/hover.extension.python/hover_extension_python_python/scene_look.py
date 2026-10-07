"""Look of the store for the digital twin view. pxr only (no omni / Kit), so it is unit tested without Isaac Sim.
Everything is authored in the SESSION layer and removed again by clear(): the user's USD file is never changed.

    * hide_ceiling_glass: the building mesh has glass sections in the ceiling (a skylight 7 m up over the shelf
      block). Real glass reflects its surroundings, so from above it shows as a dark mirror over the aisles and
      darkens the heatmap / customers under it. Those sections get a fully transparent material.
    * set_sky: optional intensity override for the store's sky dome light (/Root/SkyLight is 0 in the export).
    * hide: make any prim invisible (setting hide_prims).
    * add_sun: a distant light (sun) at a fixed afternoon direction, so the store gets daylight with shadows
      (the export has no sun, only the sky dome lights).
"""

import math

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade

ROOT = "/DT_SceneLook"                  # session-layer prims of this module
INVISIBLE_MATERIAL = ROOT + "/Looks/Invisible"
SUN = ROOT + "/Sun"

# Sun settings (extension.toml sun_*) -> add_sun() keyword, default
SUN_DEFAULTS = {
    "intensity": 3500.0,        # sun_intensity (UsdLux intensity; the sky domes are 1000)
    "elevation_deg": 40.0,      # sun_elevation_deg: height above the horizon (90 = straight down)
    "azimuth_deg": 240.0,       # sun_azimuth_deg: compass direction OF the sun, clockwise from +Y ("north"):
                                #   90 = +X (east), 180 = -Y (south, the entrance side), 270 = -X (west)
    "angle_deg": 0.53,          # sun_angle_deg: angular size -> shadow softness (the real sun is 0.53)
}
SUN_COLOR = (1.0, 0.94, 0.86)   # slightly warm afternoon light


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
        if not mat or ("glass" not in mat.GetPath().name.lower() and str(mat.GetPath()) != INVISIBLE_MATERIAL):
            continue   # glass, or glass we already made invisible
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


_CEILING_CACHE = {}   # root layer identifier -> ceiling glass subset paths (finding them reads every point)


def _ceiling_paths(stage, building_path):
    key = (stage.GetRootLayer().identifier, building_path)
    if key not in _CEILING_CACHE:
        _CEILING_CACHE[key] = [str(p.GetPath()) for p in ceiling_glass_subsets(stage, building_path)]
    return _CEILING_CACHE[key]


def ceiling_visible(stage, building_path):
    """True if the ceiling glass is shown (not overridden by the invisible material), None if there is none."""
    paths = _ceiling_paths(stage, building_path) if stage is not None else []
    if not paths:
        return None
    layer = stage.GetSessionLayer()
    for path in paths:
        spec = layer.GetPrimAtPath(path)
        if spec is None or "material:binding" not in spec.properties:
            return True
    return False


def set_ceiling_visible(stage, building_path, visible):
    """Roof toggle: show the ceiling glass as in the model (remove our session-layer override) or hide it again.
    Returns the paths it changed."""
    paths = _ceiling_paths(stage, building_path)
    if not paths:
        return []
    if not visible:
        with _session(stage):
            mat = _invisible_material(stage)
            for path in paths:
                UsdShade.MaterialBindingAPI.Apply(stage.GetPrimAtPath(path)).Bind(mat)
        return paths
    layer = stage.GetSessionLayer()
    with Sdf.ChangeBlock():
        for path in paths:
            spec = layer.GetPrimAtPath(path)
            if spec is not None and "material:binding" in spec.properties:
                spec.RemoveProperty(spec.properties["material:binding"])
    return paths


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


def _number(value, default, lo, hi):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return default if not math.isfinite(v) else max(lo, min(hi, v))


def sun_settings(get):
    """Read the sun_* settings with get(key, default) -> {"enabled", "intensity", "elevation_deg", "azimuth_deg",
    "angle_deg"}; bad values fall back to the defaults, out-of-range values are clamped."""
    enabled = get("sun_enabled", True)
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() in ("1", "true", "yes", "on")
    d = SUN_DEFAULTS
    return {
        "enabled": bool(enabled),
        "intensity": _number(get("sun_intensity", d["intensity"]), d["intensity"], 0.0, 1e6),
        "elevation_deg": _number(get("sun_elevation_deg", d["elevation_deg"]), d["elevation_deg"], 1.0, 90.0),
        "azimuth_deg": _number(get("sun_azimuth_deg", d["azimuth_deg"]), d["azimuth_deg"], -360.0, 720.0) % 360.0,
        "angle_deg": _number(get("sun_angle_deg", d["angle_deg"]), d["angle_deg"], 0.0, 30.0),
    }


def sun_vector(elevation_deg, azimuth_deg, up_axis="Z"):
    """Unit vector from the scene TOWARDS the sun. Azimuth clockwise from north = +Y (Z-up) / -Z (Y-up),
    east = +X."""
    el, az = math.radians(elevation_deg), math.radians(azimuth_deg)
    east, north, up = math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)
    if str(up_axis).upper() == "Y":
        return Gf.Vec3d(east, up, -north)
    return Gf.Vec3d(east, north, up)


def sun_orientation(elevation_deg, azimuth_deg, up_axis="Z"):
    """Quaternion for a UsdLux.DistantLight (which shines along its local -Z) so that its light comes from
    the sun direction."""
    to_sun = sun_vector(elevation_deg, azimuth_deg, up_axis)
    rot = Gf.Rotation(Gf.Vec3d(0, 0, 1), to_sun)      # local +Z -> towards the sun, so -Z = light direction
    return Gf.Quatf(rot.GetQuat())


def add_sun(stage, intensity=SUN_DEFAULTS["intensity"], elevation_deg=SUN_DEFAULTS["elevation_deg"],
            azimuth_deg=SUN_DEFAULTS["azimuth_deg"], angle_deg=SUN_DEFAULTS["angle_deg"], color=SUN_COLOR):
    """Distant light SUN in the session layer (removed by clear()). Returns its path."""
    up = "Y" if UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.y else "Z"
    with _session(stage):
        light = UsdLux.DistantLight.Define(stage, SUN)
        light.CreateIntensityAttr().Set(float(intensity))
        light.CreateAngleAttr().Set(float(angle_deg))
        light.CreateColorAttr().Set(Gf.Vec3f(*color))
        xf = UsdGeom.Xformable(light.GetPrim())
        xf.ClearXformOpOrder()
        op = xf.AddOrientOp(UsdGeom.XformOp.PrecisionFloat)
        op.Set(sun_orientation(elevation_deg, azimuth_deg, up))
        _store_direction(light.GetPrim(), elevation_deg, azimuth_deg)
    return SUN


SUN_LIMITS = {"intensity": (0.0, 20000.0), "elevation_deg": (5.0, 90.0), "azimuth_deg": (0.0, 360.0)}


def _store_direction(prim, elevation_deg, azimuth_deg):
    """Keep elevation / azimuth on the prim (the orient quaternion alone is awkward to read back)."""
    prim.CreateAttribute("dt:elevation_deg", Sdf.ValueTypeNames.Float).Set(float(elevation_deg))
    prim.CreateAttribute("dt:azimuth_deg", Sdf.ValueTypeNames.Float).Set(float(azimuth_deg))


def sun_state(stage):
    """{"sun", "intensity", "elevation_deg", "azimuth_deg"} of the session-layer sun (sun False if missing / hidden)."""
    prim = stage.GetPrimAtPath(SUN) if stage is not None else None
    d = SUN_DEFAULTS
    if not prim or not prim.IsValid():
        return {"sun": False, "intensity": d["intensity"], "elevation_deg": d["elevation_deg"],
                "azimuth_deg": d["azimuth_deg"]}
    light = UsdLux.DistantLight(prim)
    el = prim.GetAttribute("dt:elevation_deg").Get()
    az = prim.GetAttribute("dt:azimuth_deg").Get()
    return {
        "sun": UsdGeom.Imageable(prim).ComputeVisibility() != UsdGeom.Tokens.invisible,
        "intensity": float(light.GetIntensityAttr().Get() or 0.0),
        "elevation_deg": float(el if el is not None else d["elevation_deg"]),
        "azimuth_deg": float(az if az is not None else d["azimuth_deg"]),
    }


def update_sun(stage, sun=None, intensity=None, elevation_deg=None, azimuth_deg=None):
    """Change the session-layer sun live; None = keep. Creates it (defaults + given values) when it does not exist.
    Values are clamped to SUN_LIMITS. Returns the new sun_state()."""
    cur = sun_state(stage)
    def pick(key, value):
        if value is None:
            return cur[key]
        lo, hi = SUN_LIMITS[key]
        value = float(value)
        return value % 360.0 if key == "azimuth_deg" else max(lo, min(hi, value))
    new_i, new_el, new_az = pick("intensity", intensity), pick("elevation_deg", elevation_deg), pick("azimuth_deg", azimuth_deg)
    prim = stage.GetPrimAtPath(SUN)
    if not prim or not prim.IsValid():
        if sun is False:
            return cur
        add_sun(stage, intensity=new_i, elevation_deg=new_el, azimuth_deg=new_az)
        prim = stage.GetPrimAtPath(SUN)
    up = "Y" if UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.y else "Z"
    with _session(stage):
        light = UsdLux.DistantLight(prim)
        if intensity is not None:
            light.GetIntensityAttr().Set(new_i)
        if elevation_deg is not None or azimuth_deg is not None:
            ops = UsdGeom.Xformable(prim).GetOrderedXformOps()
            if ops:
                ops[0].Set(sun_orientation(new_el, new_az, up))
            _store_direction(prim, new_el, new_az)
        if sun is not None:
            img = UsdGeom.Imageable(prim)
            img.MakeVisible() if sun else img.MakeInvisible()
    return sun_state(stage)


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
