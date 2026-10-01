# Supermarket Digital Twin - target architecture & refactor plan

Status today (v1.2.0): one Isaac Sim extension (`hover.extensio.python`) with three large files
(`dt_info_panels.py`, `dt_heatmap.py`, `extension.py` + `ui_builder.py`), placeholder data in one
JSON file keyed by prim path, absolute asset paths in the USD. It works, but everything lives in a
few 800-1000 line modules and duplicates helpers (colours, LAYOUT_SCALE, label drawing,
update subscription, global `builtins` handles).

## 1. Target repository (one git repo)
```
supermarket-dt/
├── CLAUDE.md                      # context for Claude Code
├── README.md                      # how to run, how to develop
├── docs/  ARCHITECTURE.md  DATA_SCHEMA.md  DEPLOY.md  DECISIONS.md
├── assets/                        # NOT in git (git-lfs or S3): Supermarket_Map.usd + Assets/, collected with relative paths
├── data/
│   ├── dt_data.json               # placeholder data (later: only fixtures / config)
│   └── dt_data.schema.json        # JSON schema, validated at load
├── exts/                          # every extension is small and does ONE thing
│   ├── pranatree.dt.core/         # pure Python + numpy, NO omni/pxr imports -> unit tested with pytest
│   │   └── pranatree/dt/core/  models.py (Fixture, Aisle, Reading)  grid.py (StoreGrid, paths)
│   │                           sim.py (ShopSim)  heat.py (blur, strips)  geometry.py (building_samples)
│   ├── pranatree.dt.data/         # data providers behind one interface
│   │   └── .../ provider.py (DataProvider ABC)  json_file.py (hot reload)  http.py / mqtt.py (later)
│   ├── pranatree.dt.viz/          # shared viewport drawing kit (the only place that touches omni.ui.scene)
│   │   └── .../ colors.py  overlay.py (SceneView lifecycle)  widgets.py (panel, label, box, marker)
│   │                           picking.py (hover query, selection)  constants.py (LAYOUT_SCALE ...)
│   ├── pranatree.dt.info_panels/  # feature: hover / select panels   (depends on core, data, viz)
│   ├── pranatree.dt.heatmap/      # feature: customers + heatmap + Store Insights window
│   └── pranatree.dt.app/          # glue: opens stage, menu/window, web messaging, feature on/off
├── apps/                          # kit-app-template apps (.kit files) for streaming / deployment
├── scripts/                       # one-off tools (floor_size.py, asset checks)
├── tests/
│   ├── unit/                      # pytest on pranatree.dt.core (runs without Isaac Sim, in CI)
│   └── kit/                       # omni.kit.test tests run headless inside Isaac Sim / Kit
└── .github/workflows/ci.yml       # ruff + pytest on every push
```
Rename `pranatree.dt.*` to your company prefix if needed; keep one prefix for all extensions.

## 2. Rules for the codebase
- **Layers:** `core` (no omni) <- `data` <- `viz` <- features <- `app`. Never import upwards.
- **One owner per resource:** only `viz.overlay` creates/destroys SceneViews; features ask it for a layer.
- **No `builtins` globals** in extensions - the extension object owns feature instances. Keep a thin
  `start()/stop()` only in `scripts/` for Script Editor use.
- **Settings, not constants:** every tunable (paths, NUM_CUSTOMERS, CELL_M, autostart) is a
  `[settings]` entry read through one helper.
- **Prim identity:** do not rely on prim names like `SM_WallRefrigerator_Door` / `Door2`. Put
  `dt:id` and `dt:type` custom attributes (or `semantics`) on the fixture prims once, and key data by `dt:id`.
- **Known Isaac Sim 5.0 / omni.ui.scene limits (keep in viz/constants.py docs):** no `sc.Widget`
  (GPU texture leak -> crash), no `sc.Points` (random colours), no `sc.PolygonMesh` (segfault),
  screen-space shapes need `LAYOUT_SCALE = 2.0`.
- **Logging:** `carb.log_*` with one prefix per extension; no `print`.
- **Style:** ruff (lint + format), type hints on public functions, docstrings on modules.

## 3. Refactor in phases (each phase ends with a working Isaac Sim + a git commit/tag)
| Phase | What | Done when |
|---|---|---|
| 0 | `git init`, move the extension into `exts/`, add `.gitignore` (`__pycache__`, `all_files.txt`), rename folder typo `hover.extensio.python` | Isaac Sim loads it from the repo via `--ext-folder` |
| 1 | Extract pure logic (`StoreGrid`, `ShopSim`, heat, `building_samples`, value drift, formatting) into `pranatree.dt.core` + pytest | tests pass, behaviour unchanged |
| 2 | Extract shared drawing/picking into `pranatree.dt.viz`; features use it | duplicated helpers deleted |
| 3 | `DataProvider` interface + JSON schema validation; `dt:id` attributes on prims | data errors reported clearly on load |
| 4 | Split features into their own extensions + `pranatree.dt.app` glue (window, messaging, stage open) | each feature can be enabled alone |
| 5 | kit-app-template app + container + CI | `docker run` shows the twin in the browser |

## 4. Production-readiness checklist (before calling it "production")
**Scene / assets**
- [ ] Collect assets with relative paths (today: absolute `/home/saumy/...` references).
- [ ] Verify scale against the real store (tape-measure 3-4 distances); units = cm, Z-up, documented.
- [ ] Performance: current viewport runs ~5-17 FPS. Make repeated products instanceable, check
      material count (Unreal materials), profile with the Kit profiler; set an FPS target (e.g. 30).
- [ ] Layer the stage: base building / fixtures / products / session overlays (never write overlays to the base file).
- [ ] Stable IDs on every fixture (`dt:id`), matching the store's real asset / planogram IDs.

**Data**
- [ ] Data schema with units and timestamps; validation on load.
- [ ] Clear split between simulated (placeholder) and real data - label it in the UI.
- [ ] Real sources decided: POS (sales), planogram (products per shelf), sensors (fridge temperature,
      door, energy), people counting (heatmap). Adapter per source.
- [ ] History store (time-series DB) for heatmaps over time; retention policy.
- [ ] Privacy: people tracking must be anonymous (no faces / IDs stored); check India's DPDP Act 2023.

**Software**
- [ ] One repo, version tags, CHANGELOG, code review.
- [ ] Unit tests for core logic; headless Kit tests for extension start/stop.
- [ ] Pin versions: Isaac Sim 5.0.0 / Kit 107.3 - write it in README and extension.toml.
- [ ] Error handling: a bad data file or missing prim must never crash the app (already mostly true).
- [ ] Decide Isaac Sim vs a lighter Kit app: Isaac Sim only if robots / physics / sensor simulation are planned.

**Deployment**
- [ ] Containerised app, config via settings/env, secrets outside the repo.
- [ ] Monitoring: logs shipped (CloudWatch), GPU memory / FPS watched, auto-restart.
- [ ] Access control before any customer link.
