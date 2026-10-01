# hover.extension.python - Digital Twin Info Panels

When this extension loads, info panels start working in the viewport:

- Hover a shelf, refrigerator, vending machine or light -> a panel with its data appears above it.
- Click (select) it -> the panel stays, titled "(SELECTED)". Ctrl+click for several. Esc or clicking empty space clears.
- Data comes from the JSON file set in `config/extension.toml` (`data_file`). Saving the JSON updates the panels.

## Load it automatically every time Isaac Sim starts
Window > Extensions > search "hover.extension.python" > turn on **ENABLED** and **AUTOLOAD**.

Or from the terminal:
`./isaac-sim.sh --ext-folder <folder that contains this extension folder> --enable <this extension folder name>`

The menu item "hover.extension.python" opens a small window with an on/off switch.
