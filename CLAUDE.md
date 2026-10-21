# Supermarket Digital Twin - Isaac Sim extension (context for Claude Code)

- Isaac Sim 5.0.0 (Kit 107), Ubuntu 24.04, RTX 5060 Laptop GPU (8 GB).
- Repo: `/home/saumy/pranatree_work/hover.extensio.python` -> github.com/saumypranatree/pranatree_DT (old copy: saumy007/DigitalTwin_FactoryFloor-Demo).
  Extension: `exts/hover.extension.python/` (python module `hover_extension_python_python`). Start with `scripts/run.sh`.
- Stage: `<repo>/stage/Supermarket_Map.usd` (not in git; GitHub release zip via `scripts/get_stage.sh`). Unreal export,
  Z-up, cm, all prims under `/Root`, building mesh `/Root/SM_SMBuilding`. All USD references are RELATIVE
  (only `info:unreal:sourceAsset` metadata holds `/Game/...` names; never loaded). Original copy:
  `/home/saumy/Works/Unreal/For_Digitaltwin/` (legacy fallback in `paths.py`).
- Data: `<repo>/data/dt_data.json` (placeholder values keyed by prim path, hot-reloaded). Paths resolved in `paths.py`.

## Modules
- `dt_info_panels.py` - hover/select info panels (shelves, fridges, vending, lights) drawn with omni.ui.scene.
- `dt_heatmap.py` - Isaac Sim side of the heatmap: overlay layers (heat / labels / customers), "Store Insights" window.
- `store_sim.py` - pure numpy: walkable grid, destinations, checkout queues, shopper simulation, heat (unit tested).
  Aisle rank (rank_aisles / ShopSim.aisle_scores / top_aisles) = 0.5 x visits/max + 0.5 x sales_units/max
  (AISLE_RANK_WEIGHTS, setting aisle_rank_weights): #1/#2/#3 badges, Store Insights, bridge `aisles` (+ sales_units,
  score), dashboard Zones page; demoClient.ts rankAisles = same formula (keep in step).
- `store_layout.py` - pxr only: reads fixtures, customer area, entrance from stage + dt_data.json -> StoreLayout.
- `extension.py` - starts both on load (settings `panels_autostart`, `heatmap_autostart`), opens the stage on startup
  (`stage_path`, `open_stage_on_startup`), menu + window.
- `camera_rig.py` - pure pxr: Camera 1 / 2 / 3 poses, glide (ease + slerp), lens fit, data/cameras.json (unit tested).
  dt_heatmap.py drives /OmniverseKit_Persp with TransformPrimCommand inside a SESSION-layer EditContext.
- `store_env.py` - pure Python: SIMULATED store air (temperature / humidity / CO2 from people + drift), fixture
  temperature incidents (fridge failure, door open, ventilation, AC, reset; demo speed), thresholds incl.
  LOW_STOCK_PERCENT = 30 (= types.ts ALERTS.lowStockPercent) (unit tested).
  `dt_environment.py` - Kit side: runs it ~1/s, offsets for panels + bridge, session-layer markers under
  /DT_Environment (red frame + beacon on fixtures out of range, red frame only on shelves / produce with live stock
  below 30 % under /DT_Environment/LowStock - built once per fixture, then only visibility toggled; setting
  low_stock_markers; store sensor post with status light).
  dashboard/src/twin/envSim.ts = the same model for `?demo` (keep both in step).
- `store_lights.py` - pure Python model (+ pxr-only session-layer helpers): USD lamps (not dome / distant, authored
  intensity > 0) split by the /Root/SM_SMBuilding footprint (20 cm margin): 18 indoor + light grid /Root/SM_Light02 =
  store lights (dimmer 0..100 %, power = lamps x 60 W x (0.05 + 0.95 x level) while on), 8 outdoor = outdoor lights
  (on/off, lamps x 60 W); CinematicLight1 (intensity 0) counts nowhere; 30-min power history (unit tested).
  `dt_store_lights.py` - Kit side: dims indoor lamps / switches outdoor lamps to 0 in the SESSION layer (overrides
  removed on stop), remembers level + outdoor on/off in data/store_lights.json (not in version control), light
  fixtures' power follows it (panels + bridge). dashboard/src/twin/lightsSim.ts = same
  model for `?demo` (keep in step). Camera 3 default = camera_rig.overview_pose(parking lot + building boxes).
- `paths.py` - repo-relative locations of data file, stage, cameras.json and store_lights.json (no omni
  imports).
- `twin_bridge.py` - dashboard link over the stream: dtState (~1 s) / dtSelection out, dtCommand in
  (docs/DASHBOARD_CONTRACT.md). `perf_monitor.py` - [perf] FPS / stall log, stream render profile.
- `dashboard/` - React + Vite web dashboard (port 5174, `?demo` = no Isaac Sim needed); `web/` = bare viewer (5173).
- `ui_builder.py` - window: "Show Info Panels" / "Show Heatmap" switches, data file path.

## Hard rules (learned from crashes in Isaac Sim 5.0)
- Do NOT use `sc.Widget` (GPU texture per widget -> descriptor pool exhaustion crash),
  `sc.Points` (random colours) or `sc.PolygonMesh` (segfault). Use sc.Rectangle / sc.Label / sc.Line.
  The heatmap uses ONE `sc.Image` with a `ui.ByteImageProvider`, created once and only re-uploaded (not re-created).
  Customer dots are `sc.Arc` (filled + ring) + `sc.Line` notch, created once per slot; only transforms/colours change.
- Screen-space shapes render at half the size of sc.Label text -> multiply geometry by `LAYOUT_SCALE = 2.0`.
- Hover uses carb.input polling + `viewport_api.request_query()`; omni.ui mouse-move needs a pressed button.
- Nothing is written to the user's USD; overlays live in the viewport or the session layer.
- Default heatmap mode is "usd": everything under /DT_Heatmap in the SESSION layer (heat quad with OmniPBR +
  `dynamic://dt_heatmap`, customer discs). Always author there via `Usd.EditContext(stage, session_layer)` or Sdf
  specs of the session layer - never the root layer.

## Plan
Follow `docs/ARCHITECTURE.md` phase by phase. Keep Isaac Sim working after every phase; the user tests
visually in Isaac Sim and reports back (Claude cannot see the viewport - ask for screenshots / logs).
Run tests with `./scripts/kit_python.sh -m unittest discover -s tests -v` (Isaac Sim python, no Kit UI);
preview the heatmap without Isaac Sim: `./scripts/kit_python.sh scripts/preview_heatmap.py out.png`; never claim something works in Isaac Sim without the user's confirmation.
