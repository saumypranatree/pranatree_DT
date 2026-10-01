# Supermarket Digital Twin (Isaac Sim extension)

Hover or select shelves, refrigerators, the vending machine and lights in the viewport to see their data,
plus a placeholder customer heatmap with the most visited aisles. All data is placeholder for now.

Requires **Isaac Sim 5.0.0** (Kit 107.3) on Linux with an NVIDIA RTX GPU.

## Quick start
```bash
git clone https://github.com/saumy007/DigitalTwin_FactoryFloor-Demo.git
cd DigitalTwin_FactoryFloor-Demo
./scripts/get_stage.sh                      # downloads the USD stage (~825 MB) into stage/
ISAACSIM_PATH=~/isaacsim ./scripts/run.sh   # starts Isaac Sim with the extension; the stage opens by itself
```
`run.sh` also finds Isaac Sim by itself in `~/isaacsim`, `~/isaac-sim` or `~/Desktop`.
The repo is private: `get_stage.sh` needs the [GitHub CLI](https://cli.github.com/) logged in (`gh auth login`)
with an account that has access to the repo. The stage contains third-party Unreal assets - do not redistribute.

**Without the scripts:** download `supermarket_stage_v1.zip` from the
[Releases](https://github.com/saumy007/DigitalTwin_FactoryFloor-Demo/releases) page, unzip it into `stage/`, and start
`isaac-sim.sh --ext-folder <repo>/exts --enable hover.extension.python`. To have it every time, add `<repo>/exts` under
Window > Extensions > ☰ > Settings > Extension Search Paths and turn on AUTOLOAD for `hover.extension.python`.

## Repository layout
```
exts/hover.extension.python/   the Isaac Sim extension (config/extension.toml, python module, docs)
data/dt_data.json              placeholder data, keyed by prim path (hot-reloaded when saved)
stage/                         the USD stage - NOT in git, downloaded by scripts/get_stage.sh
scripts/run.sh                 start Isaac Sim with the extension
scripts/get_stage.sh           download + unzip the stage from the GitHub release
scripts/floor_size.py          Script Editor tool: measure and highlight the store floor
docs/ARCHITECTURE.md           target architecture and refactor plan
```

## Settings
All paths can be changed without editing code (relative paths are relative to the repo root):

| Setting | Default |
|---|---|
| `/exts/hover.extension.python/data_file` | `data/dt_data.json` |
| `/exts/hover.extension.python/stage_path` | `stage/Supermarket_Map.usd` |
| `/exts/hover.extension.python/open_stage_on_startup` | `true` (only when Isaac Sim starts with no stage open) |
| `/exts/hover.extension.python/panels_autostart` | `true` |
| `/exts/hover.extension.python/heatmap_autostart` | `true` |

Example: `./scripts/run.sh --/exts/hover.extension.python/stage_path=/data/OtherStore.usd`

## The USD stage
Unreal Engine export: Z-up, centimetres, all prims under `/Root`. All references inside it are relative, so the
unzipped folder works from any location. The stage is shipped as a release zip instead of git because of its size.
