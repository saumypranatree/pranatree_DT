"""RTX render profiles (carb setting -> value). Pure Python (no carb / omni), so it is unit tested without Isaac Sim;
perf_monitor.apply_profile() applies them and restores the previous values on stop.

Every key was checked against the installed Kit 107.3 / Isaac Sim 5.0 (see docs/LOOK_DEV.md):
    * omni.usd.schema.render_settings.rtx  usd_plugins/generatedSchema.usda  - each RenderSettings attribute names its
      carb path ("deprecated carb setting path: '/rtx/...'"), still the path the Render Settings window writes;
    * omni.rtx.settings.core  omni/rtx/settings/core/widgets/rt_widgets.py  - the Render Settings window (ranges, the
      DLSS mode enum Performance 0 / Balanced 1 / Quality 2 / Auto 3, samples-per-pixel choices 1 / 2 / 4 / 8).

    "fast"      stream on the RTX 5060 laptop (~15 FPS measured): DLSS performance, no indirect diffuse / AO, cheaper
                reflections and sampled lighting. Unchanged since 1.12 - the look work of 1.17 is free of render cost
                (scene_look: black background, lamp colour temperature, shelf colour).
    "showcase"  screenshots / stronger GPUs (AWS): DLSS quality, indirect diffuse GI (2 samples, 2 bounces), ambient
                occlusion, ray-traced reflections up to roughness 0.6, more light samples, shadows on.
    "default"   leave the app's RTX settings alone.
"""

FAST_PROFILE = {
    "/rtx/post/dlss/execMode": 0,                               # DLSS: performance (render smaller, upscale)
    "/rtx/indirectDiffuse/enabled": False,                      # no bounced light (largest RT cost)
    "/rtx/ambientOcclusion/enabled": False,
    "/rtx/reflections/maxRoughness": 0.3,                       # ray-traced reflections only on shiny surfaces
    "/rtx/reflections/sampledLighting/samplesPerPixel": 1,
    "/rtx/directLighting/sampledLighting/samplesPerPixel": 1,   # 27 store lights -> sampled lighting
}

SHOWCASE_PROFILE = {
    "/rtx/post/dlss/execMode": 2,                               # DLSS: quality
    "/rtx/indirectDiffuse/enabled": True,                       # bounced light: shelves / floor pick up each other
    "/rtx/indirectDiffuse/fetchSampleCount": 2,                 # GI samples per pixel (window range 0..4)
    "/rtx/indirectDiffuse/maxBounces": 2,                       # (window range 0..16; schema default 2)
    "/rtx/ambientOcclusion/enabled": True,                      # contact shadows under shelves / products
    "/rtx/reflections/maxRoughness": 0.6,                       # traced reflections on semi-glossy floor / fridges too
    "/rtx/reflections/sampledLighting/samplesPerPixel": 2,
    "/rtx/directLighting/sampledLighting/samplesPerPixel": 4,   # cleaner shadows from the 27 store lamps
    "/rtx/shadows/enabled": True,
}

PROFILES = {"fast": FAST_PROFILE, "showcase": SHOWCASE_PROFILE}


def profile_name(value):
    """Setting value -> "fast" | "showcase" | "default" (anything unknown = "default")."""
    name = str(value or "").strip().lower()
    return name if name in PROFILES else "default"


def profile_settings(value):
    """{carb path: value} for a profile name ({} for "default")."""
    return dict(PROFILES.get(profile_name(value), {}))
