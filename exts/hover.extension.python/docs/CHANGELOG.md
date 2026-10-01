# Changelog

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
