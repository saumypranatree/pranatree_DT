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

## Start the whole demo with one command
```bash
./scripts/start_all.sh     # Isaac Sim twin (no window) + dashboard, opens http://localhost:5174 when ready (~30 s - 2 min)
./scripts/stop_all.sh      # stop both again
```
Both run detached in the background (closing the terminal does not stop them); logs in `logs/twin.log` and
`logs/dashboard.log`. Running `start_all.sh` again restarts both cleanly. Only one browser tab can watch the twin.
`./scripts/start_all.sh --no-open` skips opening the browser.

## View it in a web browser (local streaming)
Isaac Sim runs without its own window and streams the viewport over WebRTC; a small web page shows the stream.
```bash
./scripts/run_stream.sh            # terminal 1: Isaac Sim streaming (close any other Isaac Sim first)
cd web && npm install && npm run dev   # terminal 2: web client
```
Open **http://localhost:5173** in Chrome once terminal 1 has finished loading (first start downloads the streaming
extensions - can take a few minutes). From another device on the same network: `npm run dev -- --host`, then open
`http://<this-laptop-ip>:5173` (ports 49100/tcp and 47998/udp must be reachable). `?server=<ip>` in the URL streams
from another machine. The web client was generated with NVIDIA's `npx @nvidia/create-ov-web-rtc-app` (local sample).

## Repository layout
```
exts/hover.extension.python/   the Isaac Sim extension (config/extension.toml, python module, docs)
data/dt_data.json              placeholder data, keyed by prim path (hot-reloaded when saved)
data/cameras.json              camera views (Camera 1 / 2 / 3) remembered by the camera buttons or saved from the dashboard
data/store_lights.json         store-lights dimmer level + outdoor lights on/off (per user, not in version control; created on first use)
stage/                         the USD stage - NOT in git, downloaded by scripts/get_stage.sh
scripts/run.sh                 start Isaac Sim with the extension
scripts/start_all.sh           start twin + dashboard with one command (stop_all.sh stops them)
scripts/run_stream.sh          start Isaac Sim headless, streaming to the web client (web/)
web/                           browser client for the stream (Vite + @nvidia/ov-web-rtc)
scripts/get_stage.sh           download + unzip the stage from the GitHub release
scripts/floor_size.py          Script Editor tool: measure and highlight the store floor
scripts/kit_python.sh          Isaac Sim's python with USD + numpy (tests, offline tools)
scripts/preview_heatmap.py     render the placeholder heatmap to a PNG without starting Isaac Sim
tests/                         unit tests for the shopper simulation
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

## Heatmap placeholder data
All customer behaviour is simulated (nothing is real yet) and configured in `data/dt_data.json`:
- `heatmap.customer_area` - floor rectangles customers may use (stage units, cm). Staff areas are left out.
- `heatmap.entrance` - where customers enter and leave (the south doors).
- `heatmap.zone_weights` - how often shelf aisles, fridges, produce, bakery and vending are visited.
- checkout objects - `"status": "OPEN"` / `"CLOSED"` decides which counters customers queue at.

After editing, press "Reset placeholder data" in Store Insights, or check it first without Isaac Sim:
`./scripts/kit_python.sh scripts/preview_heatmap.py heatmap.png`

## Tests
`./scripts/kit_python.sh -m unittest discover -s tests -v`

## The USD stage
Unreal Engine export: Z-up, centimetres, all prims under `/Root`. All references inside it are relative, so the
unzipped folder works from any location. The stage is shipped as a release zip instead of git because of its size.
