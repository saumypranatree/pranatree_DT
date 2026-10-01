# Changelog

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
