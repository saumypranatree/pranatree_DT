# Install and run: step by step

This guide takes you from a clean Ubuntu machine to the digital twin running in your browser with the dashboard.
Do the steps in order. After each step there is a **Check** line: if it does not match, stop and fix it before going on.

What you will end up with: Isaac Sim 5.0 streaming the supermarket twin (no window) + the React dashboard at
`http://localhost:5174/`. All store data is simulated.

> Two ways to run it. **Full demo** (steps 1 to 9) needs an NVIDIA RTX GPU and Isaac Sim. **Dashboard only with demo
> data** (step 10) needs only Node.js and works on any computer.

---

## Step 0. What you need

| Item | Requirement |
|---|---|
| Operating system | Ubuntu 24.04 (Linux only; the scripts are bash) |
| GPU | NVIDIA RTX GPU. Tested: RTX 5060 Laptop, 8 GB. Smaller GPUs may not run Isaac Sim |
| NVIDIA driver | A driver that NVIDIA's Isaac Sim 5.0 requirements page lists. Tested: 580.178.04 |
| Disk | About 1 GB for the 3D stage, plus Isaac Sim itself (many GB), plus extension downloads on the first start |
| RAM | 16 GB or more recommended (tested: 23 GB) |
| Isaac Sim | Version **5.0.0**, standalone package (Kit 107.3) |
| Node.js and npm | Node 20 or newer (tested 22) and npm 10 or newer |
| Git and GitHub CLI | `git`, and `gh` to download the stage |
| Browser | Chrome or Chromium (Brave works) |
| GitHub access | An account that can open `https://github.com/saumypranatree/pranatree_DT` (it is a private repository) |

## Step 1. Check the GPU and driver

```bash
nvidia-smi
```
**Check:** it prints a table with your GPU name, a driver version and memory. If it says "command not found" or
"failed", install the NVIDIA driver first (Ubuntu: "Additional Drivers" or `sudo ubuntu-drivers install`), reboot,
and run `nvidia-smi` again.

## Step 2. Install git, GitHub CLI and Node.js

```bash
sudo apt update
sudo apt install -y git curl unzip
```
GitHub CLI: follow GitHub's official instructions for Debian/Ubuntu at <https://github.com/cli/cli/blob/trunk/docs/install_linux.md>
(or `sudo apt install gh` if your Ubuntu has it).

Node.js 20 or newer: install it with your preferred method, for example nvm (<https://github.com/nvm-sh/nvm>):
```bash
nvm install 22
```
**Check:**
```bash
git --version      # any recent version
gh --version       # prints a version
node -v            # v20 or higher
npm -v             # 10 or higher
```

## Step 3. Sign in to GitHub with the right account

```bash
gh auth login      # GitHub.com, HTTPS, log in with the browser
gh auth status     # shows which account is active
```
Use the account that has access to `saumypranatree/pranatree_DT`. If you have several accounts:
```bash
gh auth switch
```
**Check:**
```bash
gh repo view saumypranatree/pranatree_DT
```
It prints the repository description. If it says "Could not resolve to a Repository", you are signed in with an account
without access. Ask the owner to add you, or switch account, and repeat. Do not go on until this works.

## Step 4. Install Isaac Sim 5.0.0

1. Download the **Isaac Sim 5.0.0 standalone (workstation) package for Linux** from NVIDIA:
   <https://developer.nvidia.com/isaac/sim> and the documentation at <https://docs.omniverse.nvidia.com/isaacsim/latest/>.
   Use the exact download link on NVIDIA's installation page; it can change.
2. Unzip it to `~/isaacsim` so that the file `~/isaacsim/isaac-sim.sh` exists:
   ```bash
   mkdir -p ~/isaacsim
   unzip ~/Downloads/<the-isaac-sim-zip-you-downloaded>.zip -d ~/isaacsim
   ```
3. If the package contains a `post_install.sh`, run it as NVIDIA's instructions say:
   ```bash
   cd ~/isaacsim && ./post_install.sh
   ```
4. Accept the NVIDIA Omniverse licence agreement when Isaac Sim asks on its first start.

**Check:**
```bash
ls ~/isaacsim/isaac-sim.sh ~/isaacsim/isaac-sim.streaming.sh
```
Both files must exist. (Folder names `~/isaac-sim`, `~/Desktop` and `/isaac-sim` are also found automatically.)
If you installed elsewhere, you tell the scripts in step 7.

## Step 5. Clone this repository

```bash
cd ~
git clone https://github.com/saumypranatree/pranatree_DT.git
cd pranatree_DT
```
**Check:** `ls` shows `dashboard`, `exts`, `scripts`, `data`, `docs`, `README.md`, `INSTALL.md`.

## Step 6. Download the 3D store (the USD stage)

The store model (about 825 MB) is not stored in git. It is a release asset of the repository.
```bash
./scripts/get_stage.sh
```
It uses `gh release download` for the release `stage-v1` and unzips it into `stage/`.
Without `gh`: open <https://github.com/saumypranatree/pranatree_DT/releases>, download `supermarket_stage_v1.zip`, and
```bash
mkdir -p stage && unzip ~/Downloads/supermarket_stage_v1.zip -d stage
```
**Check:**
```bash
ls stage/Supermarket_Map.usd
```
The file must exist. The stage contains third-party Unreal assets: do not redistribute it.

## Step 7. Tell the scripts where Isaac Sim is

Skip this step only if Isaac Sim is in `~/isaacsim`, `~/isaac-sim`, `~/Desktop` or `/isaac-sim`.
```bash
export ISAACSIM_PATH=~/isaacsim      # the folder that contains isaac-sim.sh
echo 'export ISAACSIM_PATH=~/isaacsim' >> ~/.bashrc     # optional: keep it for new terminals
```
**Check:** `ls "$ISAACSIM_PATH/isaac-sim.sh"` prints the path.

## Step 8. Install the dashboard packages

```bash
cd dashboard
npm install
cd ..
```
**Check:** the folder `dashboard/node_modules` exists and `npm install` ended without `ERR!` lines.
(`start_all.sh` would do this on its first run too, but doing it now shows problems early.)

## Step 9. Start the twin and the dashboard

```bash
./scripts/start_all.sh
```
What it does: stops old instances, starts Isaac Sim without a window (streaming), starts the dashboard server on port
5174, waits until the twin has opened the store, then opens `http://localhost:5174/` in your browser.

- The first start downloads Isaac Sim extensions and can take several minutes. Later starts take about 30 seconds to 2 minutes.
- Use `./scripts/start_all.sh --no-open` if you do not want the browser to open by itself.

**Check:**
1. The terminal prints that the twin is ready, and `logs/twin.log` contains the line `placeholder data:`:
   ```bash
   grep "placeholder data:" logs/twin.log
   ```
2. The dashboard at <http://localhost:5174/> shows the **Overview** page with the live 3D store in the centre, KPIs on
   top, and a left menu (Overview, Cameras, Shelves, Fridges, Environment, Checkouts, Zones, IoT Sensors).
3. The 3D view shows moving shoppers and the toolbar under it (Cam 1, Cam 2, Cam 3, heatmaps, time slider).

Important: **only one browser tab can watch the twin at a time.** Close other tabs or previews of the dashboard.
Your GPU can run only one Isaac Sim at a time.

**Stop everything:**
```bash
./scripts/stop_all.sh
```
Logs: `logs/twin.log` (Isaac Sim) and `logs/dashboard.log` (dashboard server).

## Step 10. Alternative: dashboard only, no GPU needed

For a quick look without Isaac Sim, the dashboard has a demo mode with simulated data:
```bash
cd dashboard
npm install            # once
npm run dev            # starts on port 5174
```
Open <http://localhost:5174/?demo>. There is no live 3D video in this mode; panels, charts and alerts use demo data.

## Step 11. Check that everything works (tests)

```bash
./scripts/kit_python.sh -m unittest discover -s tests -v      # Python tests, uses Isaac Sim's own Python, no window
cd dashboard && npm run build && cd ..                         # TypeScript type check and production build
```
**Check:** the Python tests end with `OK`, and `npm run build` ends without errors.

## Run Isaac Sim with its normal window (for developing)

```bash
./scripts/stop_all.sh         # the GPU can run only one Isaac Sim
./scripts/run.sh              # Isaac Sim with the extension; the stage opens by itself
```
Always use `run.sh`: opening `Supermarket_Map.usd` from a plain `isaac-sim.sh` does not load the extension, so
there would be no heatmap, shoppers or dashboard link.

## Open the dashboard from another computer

Open these ports on the machine that runs the twin: `5174/tcp` (dashboard), `49100/tcp` (stream signalling) and
`47998/udp` (video). Then browse to `http://<that-machine>:5174/`. For the cloud setup (HTTPS and a password), see
`docs/deploy/AWS_DEPLOYMENT.md`.

## If something goes wrong

| Problem | What to do |
|---|---|
| `gh repo view` says repository not found | You are signed in with an account without access. `gh auth switch` or `gh auth login` with the right account |
| `get_stage.sh` fails | Same cause as above, or download the zip by hand (step 6) |
| "Isaac Sim not found" | `export ISAACSIM_PATH=/path/to/folder-with-isaac-sim.sh` (step 7) |
| Dashboard says "waiting for stream" or "busy" | Another tab (or VS Code preview) holds the single viewer slot. Close it and reload |
| Store looks very dark | The lamp (dimmer) button in the dashboard toolbar is at 0 %. Raise it |
| Isaac Sim crashed on start | Run `./scripts/start_all.sh` again (it restarts cleanly) and read `logs/twin.log` |
| Isaac Sim re-downloads all extensions when started from VS Code | VS Code installed as a Snap changes the `XDG_*` paths. The scripts unset them; if you start Isaac Sim by hand, run `unset XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME XDG_STATE_HOME` first |
| Stream looks softer than the Isaac Sim window | Expected: streaming uses the "fast" render profile (`docs/LOOK_DEV.md`) |
| Port 5174 is busy | `./scripts/stop_all.sh`, then start again |

More: `README.md` (overview, settings, layout), `docs/GUIDE.md` (the system in plain language),
`docs/DASHBOARD_CONTRACT.md` (messages between Isaac Sim and the dashboard).
