"""BEFORE/AFTER of the "live heat" change, rendered offline (PREVIEW, not Isaac Sim).

    ./scripts/kit_python.sh docs/live_heat_before_after/render_before_after.py [--only before|after]

Same seed, 3600 s prewarm as in production (dt_heatmap.PREWARM_S), then frames at +0, +20, +40 s and +5 min.
  before: HEAT_HALF_LIFE_S = 1800, texture redrawn every 10 s, no colour-reference smoothing (old behaviour)
  after : HEAT_HALF_LIFE_S = 90,   texture redrawn every  2 s, EMA-smoothed colour reference (new behaviour)
The half-life is overridden at runtime here, so this script gives the same 'before' whatever the code says.
Rendering mirrors scripts/preview_heatmap.py (floor + heat_image + customers).
"""
import argparse, inspect, json, os, sys
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "exts", "hover.extension.python", "hover_extension_python_python"))
import paths, store_layout, store_sim  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pxr import Usd  # noqa: E402

OUT = os.path.dirname(os.path.abspath(__file__))
PREWARM = 3600
FRAMES = [0, 20, 40, 300]
CONFIGS = {"before": dict(half=1800.0, redraw=10, ema=False), "after": dict(half=90.0, redraw=2, ema=True)}
S = 6


def build():
    stage = Usd.Stage.Open(paths.default_stage())
    data = json.load(open(paths.default_data_file(), encoding="utf-8"))
    lay = store_layout.read_layout(stage, data, log=lambda m: None)
    return lay, store_sim.ShopSim(lay.grid, lay.destinations, lay.checkouts, zone_weights=lay.zone_weights)


def compose(lay, sim, rgba):
    g = lay.grid
    base = Image.new("RGBA", (g.nx * S, g.ny * S), (40, 40, 40, 255))
    d = ImageDraw.Draw(base)
    for i, j in zip(*np.nonzero(g.walkable)):
        y = (g.ny - 1 - j) * S
        d.rectangle([i * S, y, i * S + S - 1, y + S - 1], fill=(200, 200, 200, 255))
    img = Image.alpha_composite(base, Image.fromarray(rgba, "RGBA").resize(base.size, Image.BILINEAR)).convert("RGB")
    d = ImageDraw.Draw(img)
    for c in sim.customers:
        x, y = (c.pos[0] - g.b[0]) / g.cell * S, (g.b[3] - c.pos[1]) / g.cell * S
        d.rectangle([x - S / 3, y - S / 3, x + S / 3, y + S / 3], fill=(0, 90, 255))
    return img


def run(name, cfg):
    store_sim.HEAT_HALF_LIFE_S = cfg["half"]
    lay, sim = build()
    has_ref = "prev_ref" in inspect.signature(store_sim.heat_image).parameters
    use_ema = cfg["ema"] and has_ref
    if cfg["ema"] and not has_ref:
        print("WARNING: heat_image has no EMA support yet")
    state = {"ref": None}

    def redraw():
        if use_ema:
            rgba, state["ref"] = store_sim.heat_image(lay.grid, sim.heat, prev_ref=state["ref"], return_ref=True)
        else:
            rgba = store_sim.heat_image(lay.grid, sim.heat)
        return rgba

    sim.prewarm(PREWARM - 60)
    for t in range(60):                      # last minute of prewarm: lets the EMA settle like in production
        sim.step(1.0)
        if t % cfg["redraw"] == 0:
            redraw()
    frames, redraws = {}, []
    rgba = redraw()
    for t in range(0, FRAMES[-1] + 1):
        if t > 0:
            sim.step(1.0)
            if t % cfg["redraw"] == 0:
                rgba = redraw()
        if t <= 40 and t % cfg["redraw"] == 0:
            redraws.append(compose(lay, sim, rgba))
        if t in FRAMES:
            frames[t] = compose(lay, sim, rgba)
    return frames, redraws


def mad(a, b):
    return float(np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).mean())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--only", choices=list(CONFIGS)); args = ap.parse_args()
    res = {n: run(n, c) for n, c in CONFIGS.items() if not args.only or n == args.only}
    for n, (frames, redraws) in res.items():
        d20 = [mad(frames[a], frames[b]) for a, b in [(0, 20), (20, 40)]]
        dr = [mad(a, b) for a, b in zip(redraws, redraws[1:])]
        print(f"{n}: mean abs diff +0->+20 {d20[0]:.3f}, +20->+40 {d20[1]:.3f}; "
              f"between consecutive redraws ({CONFIGS[n]['redraw']} s apart): mean {np.mean(dr):.3f}, max {np.max(dr):.3f}")
        for t, im in frames.items():
            im.save(os.path.join(OUT, f"{n}_t{t:03d}.png"))
    if len(res) == 2:
        for t in FRAMES:
            b, a = res["before"][0][t], res["after"][0][t]
            W, H = b.size
            sheet = Image.new("RGB", (2 * W + 10, H + 28), (20, 20, 20))
            sheet.paste(b, (0, 28)); sheet.paste(a, (W + 10, 28))
            d = ImageDraw.Draw(sheet)
            d.text((6, 8), f"BEFORE half-life 1800 s, redraw 10 s  |  +{t} s", fill=(255, 255, 255))
            d.text((W + 16, 8), f"AFTER half-life 90 s, redraw 2 s, EMA  |  +{t} s   PREVIEW render, not Isaac Sim", fill=(255, 255, 255))
            p = os.path.join(OUT, f"before_after_t{t:03d}.png"); sheet.save(p); print("saved", p)


if __name__ == "__main__":
    main()
