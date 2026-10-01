"""Render the placeholder heatmap to a PNG without starting Isaac Sim - to check the customer floor,
destinations and checkout queues after editing dt_data.json.

    ./scripts/kit_python.sh scripts/preview_heatmap.py [out.png] [--stage path/to/Store.usd] [--seconds 3600]

Image: north up. Light grey = walkable floor, dark = blocked, smooth colours = the heat image exactly as the
extension draws it (store_sim.heat_image), blue outlines = fixtures, cyan = checkouts, magenta dot = pay spot,
white dots = queue places, blue squares = customers.
"""

import argparse
import json
import os
import sys
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "exts", "hover.extension.python", "hover_extension_python_python"))

import paths  # noqa: E402
import store_layout  # noqa: E402
import store_sim  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pxr import Usd  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default="heatmap_preview.png")
    ap.add_argument("--stage", default=paths.default_stage())
    ap.add_argument("--data", default=paths.default_data_file())
    ap.add_argument("--seconds", type=float, default=3600, help="simulated seconds")
    ap.add_argument("--scale", type=int, default=8, help="pixels per grid cell")
    args = ap.parse_args()

    stage = Usd.Stage.Open(args.stage)
    with open(args.data, "r", encoding="utf-8") as f:
        data = json.load(f)
    t0 = time.time()
    lay = store_layout.read_layout(stage, data, log=lambda m: print("  " + m))
    sim = store_sim.ShopSim(lay.grid, lay.destinations, lay.checkouts, zone_weights=lay.zone_weights)
    sim.prewarm(args.seconds)
    print(f"layout + {args.seconds:.0f}s simulation in {time.time() - t0:.1f}s")

    g = lay.grid
    heat = sim.heat_normalized()
    hours = sim.sim_time / 3600.0
    print("visits / hour per zone:", {z: round(n / hours) for z, n in sorted(sim.zone_visits.items())})
    print(f"trips {sim.trip_count}, avg time in store {sim.avg_trip_s() / 60:.1f} min, customers {dict(sim.kinds())}")
    for c in sorted(lay.checkouts, key=lambda c: c.label):
        state = f"waiting {len(c.queue)}, served {c.served}, avg wait {c.avg_wait():.0f}s" if c.usable else "closed"
        print(f"  {c.label}: {state}")
    walk = g.walkable
    print(f"walkable {walk.sum()} cells, coloured {100.0 * (heat > 0.04)[walk].mean():.0f}%")

    S = args.scale
    base = Image.new("RGBA", (g.nx * S, g.ny * S), (40, 40, 40, 255))
    d = ImageDraw.Draw(base)
    for i, j in zip(*np.nonzero(walk)):
        y = (g.ny - 1 - j) * S
        d.rectangle([i * S, y, i * S + S - 1, y + S - 1], fill=(200, 200, 200, 255))
    heat_img = Image.fromarray(store_sim.heat_image(g, sim.heat), "RGBA").resize(base.size, Image.BILINEAR)
    img = Image.alpha_composite(base, heat_img).convert("RGB")
    d = ImageDraw.Draw(img)

    def px(a, b):
        return (a - g.b[0]) / g.cell * S, (g.b[3] - b) / g.cell * S

    for f in lay.fixtures:
        x0, y0 = px(f.rect[0], f.rect[3])
        x1, y1 = px(f.rect[2], f.rect[1])
        d.rectangle([x0, y0, x1, y1], outline=(0, 200, 255) if f.kind == "checkout" else (80, 80, 255))
    for c in lay.checkouts:
        for k, (i, j) in enumerate(c.slot_cells):
            y = (g.ny - 1 - j) * S
            d.ellipse([i * S + 1, y + 1, i * S + S - 2, y + S - 2], fill=(255, 0, 255) if k == 0 else (255, 255, 255))
    for c in sim.customers:
        x, y = px(*c.pos)
        d.rectangle([x - S / 3, y - S / 3, x + S / 3, y + S / 3], fill=(0, 90, 255))
    img.save(args.out)
    print("saved", os.path.abspath(args.out))


if __name__ == "__main__":
    main()
