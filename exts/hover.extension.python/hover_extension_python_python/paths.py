"""Where the extension finds its data file and USD stage. No omni imports.

Repo layout:
    <repo>/exts/hover.extension.python/hover_extension_python_python/paths.py   (this file)
    <repo>/data/dt_data.json
    <repo>/stage/Supermarket_Map.usd   (+ Assets/; downloaded from the GitHub release, not in git)
"""

import os

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
REPO_DATA_FILE = os.path.join(REPO_ROOT, "data", "dt_data.json")
REPO_STAGE = os.path.join(REPO_ROOT, "stage", "Supermarket_Map.usd")

# Locations on the original development machine. Used only when the repo files above are missing.
LEGACY_DATA_FILE = "/home/saumy/Works/Unreal/For_Digitaltwin/dt_data.json"
LEGACY_STAGE = "/home/saumy/Works/Unreal/For_Digitaltwin/Supermarket_Map.usd"


def resolve(path: str) -> str:
    """Relative paths (e.g. from a setting) are taken relative to the repo root."""
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(REPO_ROOT, path))


def _first_existing(*paths: str) -> str:
    """First path that exists, else the first one (so error messages point to the repo location)."""
    return next((p for p in paths if os.path.isfile(p)), paths[0])


def default_data_file() -> str:
    return _first_existing(REPO_DATA_FILE, LEGACY_DATA_FILE)


def default_stage() -> str:
    return _first_existing(REPO_STAGE, LEGACY_STAGE)


def cameras_file() -> str:
    """Remembered camera views (Store Insights camera buttons)."""
    return os.path.join(REPO_ROOT, "data", "cameras.json")


def store_lights_file() -> str:
    """Last store-lights dimmer level (per user, in .gitignore)."""
    return os.path.join(REPO_ROOT, "data", "store_lights.json")


def live_heat_snapshot_file() -> str:
    """LONG live-heat snapshot, written every 300 s (per user, in .gitignore)."""
    return os.path.join(REPO_ROOT, "data", "live_heat_long.npz")


def walking_man_asset() -> str:
    """EXPERIMENT (branch experiment/animated-shoppers): low-poly animated walking man, used for one shopper."""
    return os.path.join(REPO_ROOT, "lowpoly", "Low_Poly_Walking_Man", "scene.usdc")


def character_asset(name="Casual"):
    """EXPERIMENT: converted Quaternius character (scripts/convert_character.py): (walk USD, idle USD)."""
    d = os.path.join(REPO_ROOT, "lowpoly", "characters")
    return os.path.join(d, f"{name}.usdc"), os.path.join(d, f"{name}_Idle.usdc")
