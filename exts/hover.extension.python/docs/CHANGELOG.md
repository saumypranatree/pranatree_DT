# Changelog

## [Unreleased]
### Added
- The 12 virtual CCTV cameras as REAL USD cameras (`dt_cctv.py`, pure geometry in `cctv_scene.py`, `tests/test_cctv_scene.py`
  18 tests): `/DT_Cctv/C1..C12` in the SESSION layer, built once (removed on stop), `UsdGeom.Camera` 16:9, hFOV 90 deg
  (focal 18 mm / aperture 36 mm), pose from `cctv_layout.CAMERAS`. Each has a visible body (dark housing, lens cylinder,
  red status light, vertical mount pole + ceiling plate; `cctv_body_scale` 2.0 so it is visible from the overview cameras)
  and a wireframe VIEW CONE (thin bars to 18 m / the floor) hidden until the dashboard asks. Only ONE camera renders at a
  time: `cctv_view` just sets the viewport's camera path (like Camera 1/2/3) and remembers the previous one; inactive
  cameras are plain prims. Settings `cctv_cameras` (true), `cctv_bodies` (true), `cctv_body_scale` (2.0). Not yet seen in
  Isaac Sim.
- Dashboard contract: commands `cctv_view` / `cctv_cones` / `cctv_bodies`, state block `cctv` (optional). Dashboard page
  Overview > Cameras (`#/overview/cameras`): camera list with status, floor plan with coverage, click to look through a
  camera, "Back" action. `scripts/gen_cctv_dashboard_data.py` writes the static copy used by `?demo`.
- Live NOW glow + ~20 s trail in the 3D twin (design doc phase P4, simulated CCTV chain, PERFECT noise by default). A soft
  glow under every shopper (colour on a FIXED 0..0.5 persons/m2 scale from `LiveHeat.now`, not percentile-normalised) and
  8 fading ghost discs along the reported path. Session layer only (`/DT_Heatmap/Live`), prims + 14 tiny shared dynamic
  textures created once, afterwards only translate / visibility change in one `Sdf.ChangeBlock`; the floor heat texture
  and `HEAT_REDRAW_S = 2.0` are unchanged. Settings `live_heat` (default true; false = previous behaviour) and
  `live_heat_noise` (PERFECT | REALISTIC); "Live" switch in Store Insights; label "Live: shoppers now + trail ~20 s
  (simulated); floor heat: last ~3 min". An exception disables only the live layer (logged once). `[perf]` timers
  `hm.live`, `hm.live.chain`, `hm.live.draw`. Not yet seen in Isaac Sim.
- `live_glow.py` (pure, `tests/test_live_glow.py`, 17 tests), `scripts/preview_live_glow.py`,
  docs/live_heat_before_after/p4_now_trail_preview.png (offline preview, not Isaac Sim).
### Changed
- `cctv_*.py` / `live_heat.py` imports work inside the Kit package (relative with top-level fallback).
- Live floor heat: `store_sim.HEAT_HALF_LIFE_S` 1800 -> 90 (simulated seconds; ~25 % left after 3 min, ~6 % after 6
  min; 120 is the fallback if 90 flickers), so heat builds under shoppers and fades after they leave. The heat
  texture is redrawn every 2 s (`dt_heatmap.HEAT_REDRAW_S` 10 -> 2; not yet measured in Isaac Sim, watch the `[perf]`
  `hm.heat.upload` timer, fallback 3-5 s). `PREWARM_S` stays 3600 so cumulative KPIs stay accurate. Dashboard unchanged.
- `store_sim.heat_image(..., prev_ref=, return_ref=)`: the 97th-percentile colour scale is smoothed across redraws
  (`HEAT_REF_KEEP = 0.8` EMA) so colours do not pump; defaults unchanged.
- Store Insights: label "Live heat - last ~N min, simulated data" (N from the half-life).
- Tests: decay after one half-life, heat gone after 5 min, queued customer cell stays hot, ref smoothing.
- docs/live_heat_before_after/: offline before/after preview renders.

## [1.18.0] - 2026-10-21
### Added
- Low-stock red frame in 3D: every shelf / produce stand whose live `stock_percent` (the info panels' value, drift
  included) is below `store_env.LOW_STOCK_PERCENT = 30` (same number as the dashboard's `ALERTS.lowStockPercent`) gets
  the glowing red frame of the temperature alerts (12 emissive bars around its bounding box, no beacon - a beacon
  still means temperature). Session layer only, `/DT_Environment/LowStock/<fixture name>`; a frame is built the first
  time its fixture is low and afterwards only shown / hidden (visibility), removed with /DT_Environment on stop.
  With the placeholder data Shelf 4B (22 % +- 3) is framed, 2B (41 %) and 5B (35 %) are not. Setting
  `low_stock_markers` (default true, needs `environment_enabled`).
- `store_env.is_low_stock`, `low_stock_paths`, `marker_changes` (pure, unit tested); `dt_environment._frame` shared by
  temperature and low-stock frames.
### Changed
- Aisle ranking = 50 % footfall + 50 % sales: `score = 0.5 x visits / max visits + 0.5 x sales_units / max
  sales_units` across the shelf aisles (`store_sim.rank_aisles`, `ShopSim.aisle_scores`; `top_aisles` now ranks by
  it). Units sold are counted per destination (`Destination.sales_units`). Weights: setting `aisle_rank_weights`
  (default `[0.5, 0.5]`, `store_sim.AISLE_RANK_WEIGHTS`). Used by the twin's #1 / #2 / #3 badges, the Store Insights
  list ("Top aisles", bar = score, value = visits / h + units sold) and the bridge.
- Contract: `TwinState.aisles[]` gains optional `sales_units` and `score` (0..1); `visits_per_hour` stays. Order = by
  score. Dashboard Zones page "Most visited aisles" -> "Top aisles (footfall + sales)" with visits / h, units sold and
  the score; the `?demo` client ranks with the same formula (`demoClient.ts rankAisles`, `AISLE_RANK_WEIGHTS` in
  types.ts). Older twins without `score` still display (bars by visits).

## [1.17.0] - 2026-10-15
### Added
- Look dev (docs/LOOK_DEV.md), all in the session layer and removed on shutdown, no render cost:
  - `sky_background` ("black" default | "sky"): the flat white backdrop was the two untextured dome lights
    (/Root/DomeLight 1000 x 2^1, /Root/SkyLight raised to 1000 by sky_light_intensity). They get Kit's light
    attribute `visibleInPrimaryRay = false` (as Kit's own "Default" lighting rig): they still light the store and
    show in reflections, the camera sees the RTX background colour instead (`/rtx/background/source/color`, black by
    default; set to black if an app config changed it, restored on shutdown).
  - `lamp_color_temperature` (4500 K default, 0 = off): `inputs:enableColorTemperature` + `inputs:colorTemperature` on
    the 10 plain-white indoor lamps; the blue / yellow accent row behind the entrance facade and the 8 outdoor lamps
    keep their colours. Hue only (UsdLux normalises the blackbody colour to luminance 1); the store-lights dimmer
    still scales `inputs:intensity` and its clear keeps the temperature (and vice versa).
  - `shelf_color` ("0.72,0.72,0.72" sRGB default, "" = off): the 12 gondolas /Root/SM_Shelf_* + 2 bread shelves
    (material MI_Shelf01_Inst, a mint-tinted light grey texture with a green strip) get a constant neutral grey:
    their UsdPreviewSurface `inputs:diffuseColor` gets an explicit empty connection list + the linear colour.
    Roughness / metallic / normal maps stay; products (own prims and materials) and the fridges (same material, not
    under the shelf prefixes) are unchanged.
- Render profile "showcase" (`stream_render_profile`, `render_profiles.py`): DLSS quality, indirect diffuse GI (2
  samples, 2 bounces), ambient occlusion, reflections up to roughness 0.6, 2 reflection / 4 direct-light samples,
  shadows on. Applied when streaming and also in windowed runs (screenshots). "fast" unchanged (streaming only).
- tests/test_look_dev.py: session-layer-only edits, clear, dimmer interplay, setting parsing, profile keys.

## [1.16.0] - 2026-10-09
### Added
- Camera 3 (parking lot + store): default = high view from the front right (south-east, 150 deg compass, 38 deg down)
  at the centre of /Root/SM_ParkingLot_Base + /Root/SM_SMBuilding, distance so both boxes fit a 24 mm lens, then the
  lens fitted to the viewport (`camera_rig.overview_pose` + `fit_focal`, 92 % fill; 16:9 -> eye ~(81, -162, 131) m,
  22.1 mm). Same behaviour as Camera 1 / 2 (1.5 s glide, clicks ignored while moving, moves remembered, Reset cameras).
  Store Insights gets a "Camera 3" button.
- dtCommand `save_camera {name}`: the view on screen becomes that camera's pose (data/cameras.json,
  `CameraRig.save_view`, ignored while gliding). Dashboard: "Cam 3" button + camera menu ("Save current view as
  Cam 1 / 2 / 3", each with a confirmation).
- Store lights + outdoor lights (`store_lights.py` pure model + USD helpers, `dt_store_lights.py` Kit side, setting
  `store_lights_enabled`). USD lamps (sky dome / sun excluded) are split by position: inside the footprint of
  /Root/SM_SMBuilding (bounding box, 20 cm inside its edge) = indoor, else outdoor; lamps with authored intensity 0
  (/Root/CinematicLight1) count nowhere. Store stage: 18 indoor (the row behind the entrance facade ~50 cm inside the
  box counts as indoor), 8 outdoor (parking-lot lamps at y -32 / -54 m), 1 off.
  - dtCommand `store_lights {level_pct}`: indoor lamps' intensity = authored x level in the SESSION layer (100 % = no
    override). Lamps = 18 + light grid /Root/SM_Light02 = 19; power = 19 x 60 W x (0.05 + 0.95 x level) while on
    (100 % 1140 W, 30 % 381.9 W, 0 % 0 W), lumen = 19 x 1200 lm x level (22 800 / 6 840 / 0).
  - dtCommand `outdoor_lights {on}`: off = intensity 0 in the SESSION layer, on = as authored; power 8 x 60 W = 480 W
    when on, 0 off. TwinState `outdoor_lights`.
  - Overrides are removed when the extension stops; level + outdoor on/off are remembered in data/store_lights.json
    (per user, ignored by version control). TwinState `store_lights` (+ 30-minute power history, 5 s steps, in the
    first state after a viewer connects; total_w includes the outdoor lights). Light fixtures in the info panels /
    TwinState.fixtures follow the dimmer / switch (power per lamp, 0 for intensity-0 lamps, light-grid lumen); USD
    lamp panels show the changed intensity.
- Dashboard: "Store lights" popover (lamp icon, dimmer presets, watts / lumen / lamps on, Outdoor lights switch),
  Total power = non-light fixtures + store_lights.power_w + outdoor_lights.power_w (KPI, charts, power by group),
  Lighting card (with an Outdoor lights row + switch) + 30-minute store lighting / total power charts on the Fridges
  page, "Store lights (19)" and "Outdoor lights (8)" in Power by group; `?demo` simulates all of it (lightsSim.ts).
  New icons `lamp`, `cameraSave`.
### Not yet
- The light grid's emissive material (Unreal material with an emissive texture) is not dimmed.

## [1.15.0] - 2026-10-08
### Added
- Store environment (SIMULATED placeholder data until real sensors are connected): `store_env.py` (pure Python, unit
  tested) + `dt_environment.py` (Kit side). One store sensor: air temperature, humidity and CO2. CO2 = outdoor
  420 ppm + what the people in the store breathe out, removed by ventilation (30 customers + 8 staff, 1255 m2 x 5 m,
  2 air changes / h -> ~480 ppm); slow drift. Normal values never reach an alert.
- Incidents for demos (dashboard "Incident" menu, extension window buttons, dtCommand `incident`), demo speed:
  fridge failure (a cabinet and its doors, or one fridge / vending: +0.05 deg C/s, past 5 deg C in ~30-50 s),
  door left open (+0.04 deg C/s; a door OPEN in dt_data.json warms the same way), ventilation failure (CO2
  +14 ppm/s: 1000 ppm ~40 s, 1500 ppm ~75 s), AC failure (air +0.06 deg C/s: 26 deg C ~70 s, 28 ~100 s; humidity
  up; bakery counters warm with the air), Reset (all back to normal in 30 s). Fridge incidents use the selected
  fridge / door, else a random one.
- Info panels: temperatures include incident effects (no longer clamped to the safe range) and turn red outside it;
  doors opened by an incident show OPEN.
- 3D markers in the session layer (/DT_Environment, settings `env_markers`, `env_sensor_position`): glowing red frame
  + beacon around every fixture out of range (one per wall-fridge cabinet); store sensor post near the sales floor
  centre with a green / amber / red status light.
- twin_bridge: TwinState `environment` (+ 30-minute history in the first state after a viewer connects).
- Settings `environment_enabled`, `env_markers`, `env_sensor_position`.
### Changed
- dt_data.json: Wall Fridge Door 4 CLOSED (was permanently OPEN - with doors now warming when open it would have been
  a permanent alert).
- Temperature ranges in one place: `store_env.TEMP_RANGE` (dt_info_panels imports it).

## [1.14.0] - 2026-10-07
### Added
- Roof toggle: the store's ceiling is one glass sheet (Section2/3 of SM_SMBuilding, no separate roof). Hidden by default
  (hide_ceiling_glass) so the inside is visible; the dashboard's "Roof" switch shows it as in the model again
  (`layer` command with layer "roof", TwinState.layers.roof). Pressing Cam 2 (top-down) switches the roof off.
  scene_look.set_ceiling_visible() / ceiling_visible(); ceiling sections cached per stage.

## [1.13.0] - 2026-10-06
### Added
- Live lighting control from the dashboard: new dtCommand `light` (sun on/off, intensity 0..20000, elevation 5..90 deg,
  azimuth 0..360 deg, renderer shadows on/off; partial updates, clamped) and TwinState `lighting`.
  `scene_look.update_sun()` / `sun_state()` change the session-layer sun in place (creates it when missing); the
  shadow switch (/rtx/shadows/enabled, affects all lights) is restored when the bridge stops.
- Dashboard: "Sun" button in the twin toolbar with a popover (Sun / Shadows switches, intensity, sun height,
  compass direction); slider drags are throttled to one command per 120 ms.

## [1.12.0] - 2026-10-06
### Changed
- Clean stream: with `stream_layout` the "Store Insights (placeholder)" window is now hidden (new setting
  `stream_show_insights`, default false; true = old floating panel). The window still exists, so twin_bridge
  dashboard commands (camera, reset_cameras, layer heatmap / customers / aisles, glow) keep working - verified
  `layer aisles off` over the stream with the window hidden. Its labels are not refreshed while hidden. Camera
  focus framing uses the full viewport width when the panel is hidden. Windowed runs (run.sh) are unchanged; the
  hover info panels stay.
### Added
- Sun (`scene_look.add_sun`, session layer `/DT_SceneLook/Sun`, removed with the rest of /DT_SceneLook): a
  UsdLux DistantLight at a fixed afternoon direction (west-south-west, 40 deg up, intensity 3500, angle 0.53,
  slightly warm). It lights the facades / car park and falls through the skylight over the shelf block (glass hidden
  by hide_ceiling_glass), giving diagonal shelf shadows on the aisle floor; 7000+ washed the heatmap out.
  Settings `sun_enabled`, `sun_intensity`, `sun_elevation_deg`, `sun_azimuth_deg` (clockwise from +Y, 180 = -Y /
  entrance side), `sun_angle_deg`. Logs the sun and `/rtx/shadows/enabled` when the store opens.
  Measured with the "fast" profile, Camera 1, viewer connected: ~15.3 FPS with the sun vs ~15.5 without
  (longest stall ~70-90 ms in both).
- Tests: sun direction / orientation maths, sun settings parsing, sun authored only in the session layer.

## [1.10.0] - 2026-10-06
### Added
- `perf_monitor.py`: every 5 s logs "[perf]" renderer FPS (viewport_api.fps), app-loop FPS, longest stall and the
  extension's per-step work time; Store Insights shows a "Render ... FPS" line.
- Stream render profile "fast" (default for run_stream.sh, setting `stream_render_profile`): DLSS performance, no
  indirect diffuse / AO, cheaper reflections and sampled lighting. Measured 4.1 -> ~15 FPS with stage lighting;
  previous values restored on shutdown.
### Changed
- Heat texture refreshed every 10 s (was 2 s): each DynamicTextureProvider upload blocks Kit ~150-170 ms
  regardless of texture size (raw-bytes upload used; it did not change that), visible as a stall in the stream.

## [1.9.0] - 2026-10-05
### Fixed
- Stream: dark grey rectangle over the shelf block was Kit's viewport grid (on in the Isaac-Sim Streaming
  profile, drawn on the floor plane around the origin). The stream layout hides the grid and the axis gizmo.
### Added
- Store look (`scene_look.py`, session layer only, removed on shutdown): the skylight glass over the shelf block
  (building sections 2 + 3, OmniGlass, 5-7 m up) is made invisible (`hide_ceiling_glass`), `/Root/SkyLight`
  (intensity 0 in the export) is raised to 1000 (`sky_light_intensity`), extra prims can be hidden (`hide_prims`).
  Stream default lighting is now "stage" (store lights + sky): daylight exterior, interior not over-bright.
- Stream layout (setting `stream_layout`, turned on by `scripts/run_stream.sh`): all panels except the viewport are
  hidden so the docked viewport fills the streamed picture; main menu bar, status bar, viewport toolbar / tab and the
  FPS / GPU HUD are hidden; Store Insights floats top-right (420 px, follows stream resizes, stays where the user
  drags it). Kit's /app/window/hideUi is NOT used - it also hides floating windows.
- Setting `stream_lighting` (default "camera"): lighting mode for the stream, because the store's sky light has
  intensity 0 and "stage" lighting looks almost black.

## [1.8.0] - 2026-10-01
### Changed
- Most visited aisles: floor outline + small "#1 / #2 / #3" badge instead of large floating labels that
  overlapped for neighbouring aisles; details (top item, visits / hour) are in the Store Insights list.
  Badges are redrawn only when the ranking changes.
### Added
- Cameras in Store Insights: "Camera 1" (view of /Root/Camera), "Camera 2" (top-down, 93.6 m above the store, lens
  fitted so the building fills the viewport) and "Reset cameras". A button glides Kit's perspective camera to the
  view in 1.5 s (smootherstep ease-in-out; position + lens linear, rotation slerp); clicks during a glide are
  ignored; from the free view a glide to Camera 2 starts at Camera 1. The view you leave is remembered in
  `data/cameras.json`. Only the session-layer camera /OmniverseKit_Persp moves - /Root/Camera and the USD file
  are never changed.
- `camera_rig.py` (pure pxr: poses, easing, interpolation, lens fit, remembered views) + `tests/test_camera_rig.py`.

## [1.7.0] - 2026-10-01
### Changed
- In-scene mode is now the default ("Heatmap + customers inside the scene"): heat floor quad and customer discs are
  real geometry in the session layer, so walls and shelves in front hide them. Overlay mode stays as an option.
- Customers in the scene are flat discs (`UsdGeom.Cylinder`, blue cart / purple basket) with a white notch; one
  prim per customer slot, only translate / rotate updated per frame inside one `Sdf.ChangeBlock`.
- Hiding heat / customers in the scene uses USD visibility instead of deleting prims.
### Added
- Glow slider in Store Insights (emissive intensity of the heat and customer materials, default 150), so they stay
  readable under dim scene lighting.

## [1.6.0] - 2026-10-01
### Changed
- Customers are round dots lying flat on the floor (`sc.Arc`; blue = cart 0.35 m, purple = basket 0.24 m) with a
  white notch pointing where they walk, instead of screen-space squares. Created once, moved every frame.
- Real-time movement (`SIM_SPEED` 1.0): carts 0.8 m/s, baskets 1.0 m/s; customers ease in (0.5 m/s²), slow down
  before stopping and in sharp turns, and turn smoothly (max 180°/s).
- Paths are straightened (line of sight with 0.2 m clearance), so customers walk diagonally across open floor
  instead of grid zig-zags; path search is A* (same shortest paths, faster).
- Store Insights: customer legend (cart / basket colours).

## [1.5.0] - 2026-10-01
### Changed
- Smooth heatmap: one soft image (`store_sim.heat_image`, ~1 m gaussian blur, normalised over the customer floor,
  soft 0.2 m edge at fixtures / walls) instead of ~500 square tiles. Colour scale blue -> cyan -> green -> yellow
  -> red; opacity grows with traffic, so quiet floor fades out and there are no hard edges.
- Overlay mode draws it with one `sc.Image` + `ui.ByteImageProvider`; "inside the scene" mode uses one floor quad
  in the session layer with an OmniPBR material reading the in-memory texture `dynamic://dt_heatmap`
  (RTX fractional cutout opacity is switched on while that mode is active and restored afterwards).
  Updates only upload pixels (~8 ms every 2 s); nothing is rebuilt and nothing is written to USD.
- Customer floor without traffic keeps a very faint white tint (`HEAT_FLOOR_TINT` / `HEAT_FLOOR_ALPHA` = 0.14),
  so the heatmap visibly covers the whole store; heat blends into it without an edge.

## [1.4.0] - 2026-10-01
### Changed
- Heatmap covers the whole customer floor (`heatmap.customer_area` in dt_data.json): bakery front, checkout and
  entrance zone, south wall-fridge aisle. Staff areas (behind the bakery counter, storage, offices) stay excluded.
- Simulated customers now enter and leave through the south doors (`heatmap.entrance`), visit shelf aisles, fridges,
  produce, bakery and vending (`heatmap.zone_weights`), queue at OPEN checkouts and pay before leaving.
- FPS: the overlay is split into heat / label / customer layers; customer markers are created once and only moved,
  heat and labels are redrawn only when they change (checked every 5 s) instead of rebuilding everything every second.
- The initial heatmap fill (1 simulated hour) is spread over frames instead of freezing the UI.
### Added
- dt_data.json: checkout counters (status OPEN / CLOSED), bakery counters, bread shelves, the 8 wall-fridge cabinets,
  produce stands - with hover panels (new types checkout, bakery, produce).
- Store Insights: carts vs baskets, average time in store, visits per zone, checkout queues and waiting times.
- `store_sim.py` (pure numpy simulation) and `store_layout.py` (USD reading) split out of dt_heatmap.py;
  unit tests in `tests/`, `scripts/kit_python.sh`, `scripts/preview_heatmap.py` (heatmap PNG without Isaac Sim).

## [1.3.0] - 2026-10-01
### Changed
- Repo layout: extension moved to `exts/hover.extension.python/` (folder name now matches the extension name).
- Data file defaults to `<repo>/data/dt_data.json` instead of a hardcoded absolute path (`paths.py`);
  relative setting values are resolved against the repo root.
### Added
- Settings `stage_path` / `open_stage_on_startup`: opens `<repo>/stage/Supermarket_Map.usd` when Isaac Sim starts
  with no stage open.
- `scripts/run.sh` (start Isaac Sim with the extension) and `scripts/get_stage.sh` (download the stage release).

## [1.2.0] - 2026-09-30
### Added
- Heatmap + placeholder customers (dt_heatmap.py) now part of the extension; "Show Heatmap" switch in the window.
- Settings panels_autostart / heatmap_autostart.
### Fixed
- Settings are found even when the extension folder name differs from the name in extension.toml.

## [1.1.0] - 2026-09-23
### Changed
- Replaced the articulation / joint-control template with the Digital Twin Info Panels.
- Info panels start automatically when the extension loads; the window only has an on/off switch.
- Data file path is an extension setting (`config/extension.toml`).

## [1.0.1] - 2025-01-21
### Changed
- Update extension description and add extension specific test settings

## [0.1.0] - 2026-09-10
### Added
- Initial version of hover.extension.python Extension
