# Pranatree Supermarket Digital Twin

A live 3D digital twin of a supermarket, running in **NVIDIA Isaac Sim 5.0** and streamed into a **React web
dashboard**. Simulated shoppers walk the store and build a heatmap. The dashboard shows stock, fridges and cold chain,
store climate (temperature / humidity / CO2), checkouts, lighting power, alerts and incidents. It also has camera
views (Cam 1 / 2 / 3), an IoT Sensors page and a "How it works" page.

> **All values are simulated placeholders** until real sensors are connected
> (see `docs/research/IOT_SENSORS.md` and `docs/SENSOR_INGESTION.md`).

**To install and run it, follow `INSTALL.md` (every step, with a check after each).**

New to the code? Read **`docs/GUIDE.md`**. It explains the whole system in plain language: modules, data flow,
settings and FAQ.

---

## What it does

<table>
<tr>
<td width="50%"><img src="docs/sim_live_twin.png" alt="Live 3D twin"><br><b>Live 3D twin in a browser.</b> Isaac Sim renders the store with RTX; the dashboard shows the video and sends commands back.</td>
<td width="50%"><img src="docs/sim_store_day.png" alt="Heatmaps"><br><b>Live and static heatmaps.</b> Footfall heat on the floor plus a live glow and fading trail under each shopper. A simulated store day (6 AM to 11 PM in 3 minutes) sets the crowd and the heat.</td>
</tr>
<tr>
<td><img src="docs/sim_people_detection.png" alt="People detection"><br><b>People detection (simulated).</b> 2D person boxes over the virtual CCTV views, with range, fixture occlusion and hidden-behind-people handling.</td>
<td><img src="docs/sim_empty_shelf.png" alt="Empty-shelf detection"><br><b>Empty-shelf detection (simulated).</b> Marks empty shelf space: "about N items would fit", measured from the store model's product geometry.</td>
</tr>
</table>

Also: nine virtual CCTV cameras, shelf and fridge info panels, store climate and cold-chain incidents, checkouts and queues,
lighting power with a dimmer, aisle ranking, zones and alerts. Detections, shoppers, air readings and stock are
**simulated**; the processing chain is built so real camera feeds and sensors can replace the simulated sources.

---

## 1. Requirements

| | Tested with | Notes |
|---|---|---|
| OS | Ubuntu 24.04 | Linux only (the scripts are bash) |
| GPU | NVIDIA RTX (tested: RTX 5060 Laptop, 8 GB) | Isaac Sim needs an RTX GPU. 8 GB runs the stream at ~15-20 FPS with the "fast" profile |
| NVIDIA driver | 580.178.04 | Use a driver that NVIDIA's Isaac Sim 5.0 requirements page supports |
| Isaac Sim | **5.0.0** (standalone, Kit 107.3) | Must contain `isaac-sim.sh` and `isaac-sim.streaming.sh` |
| Node.js / npm | Node 22, npm 10 | `dashboard/package.json` needs Node >= 20, npm >= 10 |
| GitHub CLI | `gh` | Only to download the 3D stage from the private repo's release |
| Browser | Chrome / Chromium (Brave works) | For the WebRTC stream |

Disk: ~1 GB for the stage, plus Isaac Sim itself. The first streaming start also downloads extensions.

## 2. Setup (one time)

```bash
# 1. Clone (private repo: your GitHub account needs access)
gh auth login                       # once, if not logged in yet
git clone https://github.com/saumypranatree/pranatree_DT.git
cd pranatree_DT

# 2. Download the 3D store (~825 MB zip from the GitHub release "stage-v1") into stage/
./scripts/get_stage.sh

# 3. Tell the scripts where Isaac Sim is (skip if it is in ~/isaacsim, ~/isaac-sim or ~/Desktop)
export ISAACSIM_PATH=~/isaacsim     # folder that contains isaac-sim.sh

# 4. Dashboard packages (start_all.sh also does this on its first run)
cd dashboard && npm install && cd ..
```

The stage contains third-party Unreal assets. Do not redistribute it outside the project.
Without `gh`: download `supermarket_stage_v1.zip` from the repo's
[Releases](https://github.com/saumypranatree/pranatree_DT/releases) page and unzip it into `stage/`, so that
`stage/Supermarket_Map.usd` exists.

## 3. Run

### a) Full demo: twin + web dashboard (one command)
```bash
./scripts/start_all.sh      # Isaac Sim (no window, streaming) + dashboard; opens http://localhost:5174 when ready
./scripts/stop_all.sh       # stop both
```
- Start-up takes ~30 s to 2 min. The very first start downloads the streaming extensions and takes longer.
- Logs are in `logs/twin.log` and `logs/dashboard.log`.
- **Only one browser tab can watch the twin at a time.** Close other tabs or previews of the dashboard.
- `--no-open` skips opening the browser.
- Optional shell shortcuts (add to `~/.bashrc`):
  ```bash
  alias twin='<repo>/scripts/start_all.sh'
  alias twin-stop='<repo>/scripts/stop_all.sh'
  ```

### b) Dashboard only, with demo data (no Isaac Sim, no GPU needed)
```bash
cd dashboard && npx vite --port 5174
# open http://localhost:5174/?demo
```
This is good for UI work. `?demo` runs the same models in the browser.

### c) Isaac Sim with its normal window (develop / inspect the scene)
```bash
./scripts/run.sh            # Isaac Sim + this extension; the stage opens by itself
```
> Opening `Supermarket_Map.usd` from a plain `isaac-sim.sh` does **not** load the extension. You would then see the
> original file: no heatmap, no shoppers, no look changes (black sky, grey shelves, sun), no dashboard link.
> Use `scripts/run.sh`. Or add `<repo>/exts` under Window > Extensions > ☰ > Settings > Extension Search Paths and
> enable `hover.extension.python`.

Your GPU can run only one Isaac Sim at a time. Stop the stream (`./scripts/stop_all.sh`) before `run.sh`.

### d) Bare stream viewer (no dashboard)
```bash
./scripts/run_stream.sh                    # terminal 1
cd web && npm install && npm run dev       # terminal 2, then open http://localhost:5173
```

## 4. Tests

```bash
./scripts/kit_python.sh -m unittest discover -s tests -v    # Python (Isaac Sim's python, no UI needed)
cd dashboard && npm run build                                # TypeScript type check + production build
./scripts/kit_python.sh scripts/preview_heatmap.py out.png   # heatmap preview without Isaac Sim
```

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| Dashboard says "waiting for stream" / busy | Another tab (or a VS Code preview) holds the single viewer slot. Close it and reload |
| `get_stage.sh` fails | `gh auth login` with an account that can see the repo, or download the zip by hand (section 2) |
| Isaac Sim not found | `export ISAACSIM_PATH=/path/to/isaac-sim` (the folder with `isaac-sim.sh`) |
| Isaac Sim re-downloads all extensions when started from VS Code's terminal | VS Code installed as a Snap changes `XDG_*` paths. The scripts already unset them. If you start Isaac Sim by hand, run `env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_CACHE_HOME -u XDG_STATE_HOME ...` |
| Stream looks softer / flatter than the Isaac Sim window | Expected: streaming uses the "fast" render profile (`docs/LOOK_DEV.md`). For full quality: `./scripts/run_stream.sh --/exts/hover.extension.python/stream_render_profile=default` (lower FPS) |
| Store very dark inside | The store-lights dimmer (lamp button in the dashboard toolbar) is at 0 %. It is remembered in `data/store_lights.json` |
| Twin crashed on start | Run `./scripts/start_all.sh` again (it restarts cleanly); see `logs/twin.log` |

## 6. Repository layout

```
exts/hover.extension.python/   Isaac Sim extension (config/extension.toml = all settings, python module, CHANGELOG)
dashboard/                     React + TypeScript + Vite web dashboard (port 5174; ?demo = no Isaac Sim)
web/                           bare WebRTC stream viewer (port 5173)
data/dt_data.json              placeholder store data keyed by USD prim path (hot-reloaded when saved)
data/cameras.json              saved camera views (Cam 1 / 2 / 3); per user
data/store_lights.json         dimmer level + outdoor lights (per user, not in git, created on first use)
stage/                         the USD stage - NOT in git (scripts/get_stage.sh)
scripts/                       start_all / stop_all / run / run_stream / get_stage / kit_python / tools
tests/                         Python unit tests
deploy/aws/                    AWS deployment package (Terraform, instance scripts, Caddy) - docs/deploy/
docs/GUIDE.md                  the digital twin explained (start here)
docs/DASHBOARD_CONTRACT.md     messages between Isaac Sim and the dashboard
docs/LOOK_DEV.md               lighting / look settings and render profiles
docs/SENSOR_INGESTION.md       how real sensors would feed the twin
docs/research/IOT_SENSORS.md   researched sensor / computer-vision options (with sources)
docs/deploy/AWS_DEPLOYMENT.md  cloud deployment design + runbook (ap-south-1, GPU on demand)
docs/Digital_Twin_Technology_Overview_2page.pdf   2-page technology overview (HTML source next to it)
docs/presentation/             customer deck, sourced research findings and their validation reports
digital_twin_video/            narrated demo film pipeline (git-ignored; see the demo-film-production skill)
.claude/agents/                Claude Code agents: research, creative lead, validator, GitHub expert, GitHub push, README writer
```

## 7. Settings

All settings are in `exts/hover.extension.python/config/extension.toml`, with a comment on each one. Override any
of them on the command line without editing code, for example:
```bash
./scripts/run.sh --/exts/hover.extension.python/stage_path=/data/OtherStore.usd
./scripts/run_stream.sh --/exts/hover.extension.python/stream_render_profile=showcase
```
`docs/GUIDE.md` has a table of all settings.

## 8. The USD stage

The stage is an Unreal Engine export: Z-up, centimetres, all prims under `/Root`. All references inside it are
relative, so the unzipped folder works from any location. **The extension never writes to the USD file.** All its
changes (heatmap, shoppers, lights, look) live in the session layer and disappear when the extension stops.

## 9. Cloud deployment

`docs/deploy/AWS_DEPLOYMENT.md` describes how to run the twin on an AWS GPU instance (g6e.2xlarge, ap-south-1).
The dashboard is served over HTTPS with a password. The account owner runs it with Terraform +
`deploy/aws/scripts/twin-ctl.sh`.

## 10. Demo materials

| What | Where |
|---|---|
| Technology overview (2 pages, PDF) | `docs/Digital_Twin_Technology_Overview_2page.pdf` |
| Customer deck (PowerPoint, 11 MB) | `docs/presentation/PranaTree_Supermarket_Digital_Twin.pptx`: not stored in git, ask the team for the file |
| Research behind the deck | `docs/presentation/research_findings.md` (public sources) and `validation_report.md` (what held up) |
| Demo film | built by `digital_twin_video/` (not in git); rebuild notes in the `demo-film-production` skill |

Every number in the customer deck comes from `docs/presentation/validated_findings.md`. Public figures are labelled
(vendor-reported, survey, simulation); nothing in the deck is a PranaTree customer result. Store data in all demos is
simulated.

## 11. Contributing

- Keep Kit-specific code thin and the logic in pure modules with tests (`tests/`).
- The "Hard rules" in `CLAUDE.md` list what crashes Isaac Sim 5.0 (`sc.Widget`, `sc.Points`, `sc.PolygonMesh`); read them before touching overlays.
- Nothing is verified in Isaac Sim until someone has looked at the viewport: attach a screenshot or log to a change.
- The dashboard and the Kit side share one contract: change `docs/DASHBOARD_CONTRACT.md` and `dashboard/src/twin/types.ts` together.
