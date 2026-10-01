# hover.extension.python - Digital Twin Info Panels

When this extension loads, info panels start working in the viewport:

- Hover a shelf, refrigerator, vending machine or light -> a panel with its data appears above it.
- Click (select) it -> the panel stays, titled "(SELECTED)". Ctrl+click for several. Esc or clicking empty space clears.
- Data comes from `<repo>/data/dt_data.json` (setting `data_file`). Saving the JSON updates the panels.
- When Isaac Sim starts with no stage open, `<repo>/stage/Supermarket_Map.usd` is opened (setting `stage_path`).

## Load it automatically every time Isaac Sim starts
From the repo root: `./scripts/run.sh`

Or: Window > Extensions > ☰ > Settings > add `<repo>/exts` to Extension Search Paths, then search
"hover.extension.python" and turn on **ENABLED** and **AUTOLOAD**.

The menu item "hover.extension.python" opens a small window with the on/off switches.
