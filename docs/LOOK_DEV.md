# Look dev - store appearance (extension 1.17.0)

Everything here is authored in the **session layer** (or is a carb render setting) and removed again when the
extension shuts down. `Supermarket_Map.usd` is never changed. Code: `scene_look.py` (pxr only, unit tested in
`tests/test_look_dev.py`), `render_profiles.py`, wiring in `extension.py` (`_apply_look_dev`).
Settings live in `exts/hover.extension.python/config/extension.toml`; override any of them on the command line with
`--/exts/hover.extension.python/<name>=<value>`.

## Settings

| Setting | Default | What it does | Cost |
|---|---|---|---|
| `sky_background` | `"black"` | The dome lights stay lights but the camera does not see them: black backdrop around the store. `"sky"` = as authored (flat white). | none |
| `lamp_color_temperature` | `4500` | Colour temperature (K) on the 10 plain-white indoor lamps. `0` = off. | none |
| `shelf_color` | `"0.72,0.72,0.72"` | Constant neutral grey on the shelf bodies (sRGB 0..1, like a colour picker). `""` = off. | none (one texture less) |
| `shelf_metallic` / `shelf_roughness` | `""` / `""` | Constant metallic / roughness (0..1) on the same shelf bodies instead of their texture maps. `""` = unchanged. | none |
| `stream_render_profile` | `"fast"` | `"fast"` (stream, laptop) / `"showcase"` (full quality) / `"default"` (app settings). | see below |

Existing look settings (unchanged): `hide_ceiling_glass`, `sky_light_intensity` (1000), `sun_*` (3500, 40 deg,
240 deg), `hide_prims`.

## 1. Black sky

**What the white was.** Offline inspection of the stage found no sky sphere and no oversized ground mesh (the largest
meshes are the parking lot 55 x 104 m and its perimeter wall). The stage has **two dome lights, both without a
texture**, so the camera sees them as a flat uniform colour:

* `/Root/DomeLight`: intensity 1000, exposure 1 (so 2000), white;
* `/Root/SkyLight`: intensity 0 in the file, raised to 1000 by `sky_light_intensity`, light blue.

**Fix.** We author `bool visibleInPrimaryRay = false` on both domes. Kit reads this light attribute: primary
(camera) rays skip the dome, while lighting, shadows and reflections still use it. Store brightness is unchanged
because intensity, exposure and colour are untouched. The camera then sees the RTX background colour,
`/rtx/background/source/color`, which defaults to black. If an app config had changed it, the extension sets it to
black and restores it on shutdown.

Verified in the installed Kit 107.3:

* `omni.kit.viewport.menubar.lighting-107.3.1+107.3.0/data/usd/Default.usda` line 23: Kit's own "Default" lighting
  rig authors `bool visibleInPrimaryRay = 0` on its DomeLight. `Grey_Studio.usda` line 108 has `= 1`.
* `omni.kit.property.light-*/omni/kit/property/light/scripts/prim_light_widget.py` lines 133-137 and 267: the light
  property panel shows "Visible In Primary Ray" for lights and defaults it to true for Dome / Distant lights. It is not
  a UsdLux schema attribute (`usdLux/resources/generatedSchema.usda` does not contain it), so we create it as a plain
  bool attribute.
* `omni.usd.schema.render_settings.rtx-*/usd_plugins/generatedSchema.usda` lines 54-85:
  `omni:rtx:background:source:type` defaults to "DomeLight", `omni:rtx:background:source:color` defaults to (0, 0, 0)
  (carb path `/rtx/background/source/color`). In `omni.rtx.settings.core .../widgets/common_widgets.py` line 81, the
  tooltip reads: "the background is sourced from a dome light if one is rendered, otherwise ... the Background Color".

## 2. Shelf grey

How the shelf bodies were identified, offline from the stage:

* The dt_data.json shelves `/Root/SM_Shelf_1A ... 6B` (12 gondolas) each reference `SM_MERGED_SM_Shelf.usd`. Each is a
  single `LOD0` mesh (6368 points, 1.3 x 5.3 x 2.2 m), with no products merged in. Products are separate top-level
  prims (`SM_CP1Spray*`, `SM_CFCan*`, ...) with their own materials.
* The material is `/Root/SM_Shelf_*/LOD0/UnrealMaterial`, which references `../Materials/MI_Shelf01_Inst.usd`. Its
  surface is a `UsdPreviewSurface` (`.../UnrealMaterial/SurfaceShader`), with `diffuseColor` fed by
  `MI_Shelf01_Inst_BaseColor.png`, a light grey with a mint tint (mean sRGB 0.74 / 0.76 / 0.73), a green strip and
  black slot holes. Roughness is about 0.35 and metallic about 0.
* `MI_Shelf01_Inst` is also the body material of the fridges (`SM_Refrigerator_*`, `SM_MeatRefrigerator_*`, every
  subset except the glass). We only touch prims under `/Root/SM_Shelf_` and `/Root/SM_BreadShelf` (the 2 bakery bread
  shelves use the same material), so fridges and products are unchanged.

The 14 shaders changed:
`/Root/SM_Shelf_{1A,1B,2A,2B,3A,3B,4A,4B,5A,5B,6A,6B}/LOD0/UnrealMaterial/SurfaceShader`,
`/Root/SM_BreadShelf/UnrealMaterial/SurfaceShader`, `/Root/SM_BreadShelf2/UnrealMaterial/SurfaceShader`.

**Edit.** This is the least invasive option: one session-layer opinion per shader. `inputs:diffuseColor` gets an
explicit empty connection list, which overrides the texture connection, plus a constant colour. Nothing is rebound,
and the roughness, metallic and normal maps are kept, so the surface still has its fine detail.

**Value.** `0.72` sRGB (linear 0.477) is a neutral light grey. It is about as bright as the original texture (linear
about 0.51), so exposure and the balance against the heatmap do not change, but it no longer has the mint tint and the
green strip. A lighter value such as 0.78 can read as off-white under the 16 000-50 000 intensity lamps above the
aisles, and a darker one stops looking "light grey". The saturated product packaging stands out better against a
neutral body.

**Finish (`shelf_metallic`, `shelf_roughness`, twin 1.18+).** Offline inspection (legacy stage, read-only) of all 14
shaders: `inputs:metallic` is connected to `metallicTexture.outputs:r` (`MI_Shelf01_Inst_Metallic.png`, mean 0.03,
median 0) and `inputs:roughness` to `roughnessTexture.outputs:r` (`MI_Shelf01_Inst_Roughness.png`, 5 / 50 / 95 %
= 0.29 / 0.35 / 0.39); `specular` is a constant 0.498, `normal` comes from a normal map. A constant therefore needs
the same treatment as `diffuseColor`: an explicit empty connection list plus the value, in the session layer
(`scene_look.set_shelf_finish`, removed on shutdown with `clear_properties`). Each input is only touched when its
setting is not `""`, so the default look is unchanged. The normal map stays. Comparison renders of four candidate
finishes with the setting values to use: `digital_twin_video/previews/lookdev/README.md`.

## 3. Lighting

### Lamp colour temperature (all profiles, free)

The indoor lamps are pure white `(1, 1, 1)`, which is about D65 / 6500 K: a cold, clinical white. 10 of them, the
sales-floor spots and the point lights in the back, get `inputs:enableColorTemperature = true` and
`inputs:colorTemperature = 4500`. That is a neutral retail-LED white with a little warmth (4000 K would read
noticeably cream on a D65 display). The schema is `usdLux/resources/generatedSchema.usda` lines 44-65: the valid
range is 1000-10000 K and the result multiplies the colour. `UsdLux.BlackbodyTemperatureAsRgb` is normalised to
luminance 1.0 (checked offline: 3000-6500 K all give luminance 1.000), so this changes hue, not brightness.

Left alone:

* the 8 tinted lamps of the row behind the entrance facade (alternating blue `0.6, 0.81, 1` and yellow
  `1, 0.96, 0.61`, accent lighting);
* the 8 outdoor parking-lot lamps (cyan / amber);
* the sun (`1, 0.94, 0.86`, about 5000 K afternoon).

**Store-lights dimmer.** The dimmer only writes `inputs:intensity` and reads the authored value with the session
layer ignored. We never write intensity, and each module's clear removes only its own properties. The unit tests check
this both ways.

### "fast" profile (streaming, RTX 5060 laptop, about 15 FPS)

The RTX settings are unchanged (`render_profiles.FAST_PROFILE`). Every look change above is a material or light
attribute with no extra rays, so the expected FPS change is about 0. The black background may be slightly cheaper,
because the dome is no longer evaluated for primary rays.

Not done blind: exposure and tonemapping. The default tone mapper is ACES (`omni:rtx:post:tonemap:operator =
"acesApproximation"`, carb `/rtx/post/tonemap/op`), and auto exposure is off by default
(`omni:rtx:autoExposure:enabled = 0`, carb `/rtx/post/histogram/enabled`). Because exposure is fixed, the black
background does not brighten the store. If the live test shows the store too bright or too dark, the free knob is
`/rtx/post/tonemap/filmIso` (Render Settings > Post Processing > Tone Mapping, range 50-1600; lower = darker). Try it
live, then we make it a setting.

### "showcase" profile (screenshots, AWS / stronger GPU)

`render_profiles.SHOWCASE_PROFILE`. Each carb path is from `omni.usd.schema.render_settings.rtx generatedSchema.usda`
("deprecated carb setting path"), and each range is from `omni.rtx.settings.core .../widgets/rt_widgets.py`:

| Setting | Value | Verified |
|---|---|---|
| `/rtx/post/dlss/execMode` | 2 (Quality) | schema line 182; enum Auto 3 / Performance 0 / Balanced 1 / Quality 2 in rt_widgets.py line 63; Isaac `apps/isaacsim.exp.base.kit` sets 3 |
| `/rtx/indirectDiffuse/enabled` | true | schema line 232, rt_widgets.py line 148 |
| `/rtx/indirectDiffuse/fetchSampleCount` | 2 | schema line 252, range 0-4 (rt_widgets.py line 150) |
| `/rtx/indirectDiffuse/maxBounces` | 2 | schema line 242, range 0-16 (line 152) |
| `/rtx/ambientOcclusion/enabled` | true | schema line 202, rt_widgets.py line 154 |
| `/rtx/reflections/maxRoughness` | 0.6 | schema line 262, range 0-1 (line 96) |
| `/rtx/reflections/sampledLighting/samplesPerPixel` | 2 | schema line 267, choices 1/2/4/8 (line 10) |
| `/rtx/directLighting/sampledLighting/samplesPerPixel` | 4 | schema line 212, choices 1/2/4/8 |
| `/rtx/shadows/enabled` | true | schema line 2970, rt_widgets.py line 85 |

The profile applies when streaming and also in windowed runs (`run.sh`) when you set it. "fast" applies only when
streaming, as before. Every value is restored on shutdown (`perf_monitor.stop`).

## Live test (please send screenshots)

1. **Windowed, default settings** (`scripts/run.sh`), Camera 1, 2 and 3:
   * Is the backdrop black (Camera 3 shows the most sky)?
   * Is the store as bright as before (compare with an older screenshot)?
   * Do the windows / glass still show reflections?
   * Are the shelves neutral light grey while the products keep their colours?
   * Are the fridges unchanged?
   * Is the light warmer than before but not orange?
   * Is the heatmap still readable?
2. **Store lights dimmer**: 30 % and then back to 100 % from the dashboard. Is the store darker and then back, with no
   colour change?
3. **Stream** (`scripts/run_stream.sh`): please send the `[perf] render ... FPS` lines from the log (before / after
   if you have them). The target is about 15 FPS, the same as 1.16.
4. **Showcase**: `scripts/run.sh --/exts/hover.extension.python/stream_render_profile=showcase` (or edit the toml).
   Screenshots from the same cameras. Look for soft contact shadows under the shelves, bounce light, and cleaner floor
   reflections. FPS here is informational only.
5. Log lines to check: `sky background black: visibleInPrimaryRay = false on ['/Root/SkyLight', '/Root/DomeLight']`,
   `lamp colour temperature 4500 K on 10 white indoor lamps`, `shelf colour ... on 14 shelf materials`,
   `[perf] render profile 'showcase'`.

## Rollback

| Undo | Setting |
|---|---|
| White sky back | `sky_background = "sky"` |
| Lamps pure white again | `lamp_color_temperature = 0` |
| Original shelf texture | `shelf_color = ""` |
| App's RTX settings | `stream_render_profile = "default"` (stream) or anything but `"showcase"` (windowed) |

Disabling the extension also removes every session-layer edit and restores the RTX settings.

## Risks

* **"fast" FPS**: no change expected, since none of the look changes adds rays or samples. The constant shelf colour
  drops one texture fetch on 14 materials.
* **"showcase" FPS**: indirect diffuse plus AO plus DLSS quality plus 4 direct-light samples is a multiple of the
  fast profile's cost. Expect it to be far below 15 FPS on the RTX 5060 laptop. Use it for screenshots and on AWS
  GPUs, not for the laptop stream.
* **visibleInPrimaryRay is a Kit attribute, not UsdLux.** We verified that Kit authors and shows it in 107.3. Whether
  the RTX renderer honours it on these two untextured domes still needs your screenshot.
