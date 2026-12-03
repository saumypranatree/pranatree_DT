"""Calibrate store_day.DAY_HEAT_REF and preview the static heat over the simulated store day (no Isaac Sim needed).

    ./scripts/kit_python.sh scripts/calibrate_day_heat.py [out.png]

Runs the pure shopper simulation with the day heat memory (about one store hour) at the busiest hour, prints the colour
scale reference heat_image() would pick there, and draws the static heat at 6 AM / 9 AM / 12 PM / 3 PM / 6 PM / 9 PM / 11 PM.
SIMULATED shoppers only.
"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "exts", "hover.extension.python", "hover_extension_python_python"))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pxr import Usd  # noqa: E402

import paths  # noqa: E402
import store_day  # noqa: E402
import store_layout  # noqa: E402
import store_sim  # noqa: E402

HOURS = (6, 9, 12, 15, 18, 21, 23)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "docs", "store_day_preview.png")
    stage = Usd.Stage.Open(paths.default_stage())
    data = json.load(open(paths.default_data_file(), encoding="utf-8"))
    lay = store_layout.read_layout(stage, data, log=lambda m: None)
    sim = store_sim.ShopSim(lay.grid, lay.destinations, lay.checkouts, zone_weights=lay.zone_weights)
    sim.prewarm(600)
    sim.heat_half_life_s = store_day.HEAT_HALF_LIFE_S
    ref = None
    tiles = []
    for pass_ref in (None, "fixed"):
        tiles = []
        for h in HOURS:
            sim.apply_target_now(store_day.target_customers(h, sim.max_customers))
            sim.heat[:] = 0.0
            sim.prewarm(int(3 * store_day.HEAT_HALF_LIFE_S))
            if pass_ref is None and h == 18:
                _, ref = store_sim.heat_image(lay.grid, sim.heat, px_per_cell=2, return_ref=True)
                print(f"peak hour (6 PM, {len(sim.customers)} shoppers): percentile colour reference = {ref:.4f}")
            if pass_ref == "fixed":
                rgba = store_sim.heat_image(lay.grid, sim.heat, px_per_cell=2, fixed_ref=ref, gamma=store_day.DAY_HEAT_GAMMA)
                tiles.append((h, len(sim.customers), rgba))
        if pass_ref is None:
            ref = ref * 1.0           # the busiest hour just reaches full colour, quiet hours stay visibly fainter
    print(f"use store_day.DAY_HEAT_REF = {ref:.4f}")
    w, hgt = tiles[0][2].shape[1], tiles[0][2].shape[0]
    sheet = Image.new("RGB", (w * 4, (hgt + 20) * 2), (40, 40, 40))
    for i, (h, n, rgba) in enumerate(tiles):
        bg = Image.new("RGBA", (w, hgt), (200, 200, 200, 255))
        bg.alpha_composite(Image.fromarray(rgba, "RGBA"))
        d = ImageDraw.Draw(bg)
        sheet.paste(bg.convert("RGB"), ((i % 4) * w, (i // 4) * (hgt + 20) + 20))
        ImageDraw.Draw(sheet).text(((i % 4) * w + 4, (i // 4) * (hgt + 20) + 4), f"{store_day.format_hour(h)}  {n} shoppers", fill=(255, 255, 255))
    sheet.resize((sheet.width * 2, sheet.height * 2)).save(out)
    print("saved", out)


main()
