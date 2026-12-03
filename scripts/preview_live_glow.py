"""Offline PREVIEW (not Isaac Sim) of the live NOW glow + trail of dt_heatmap (phase P4), on the real store grid.

    ./scripts/kit_python.sh scripts/preview_live_glow.py [out.png] [--noise PERFECT|REALISTIC] [--seconds 40]

Left = before (floor heat only + dark shopper discs), right = after (same moment, NOW glow + ~20 s trail under the
shoppers, fixed 0..0.5 persons/m2 scale). The glow is composited with the same live_glow helpers the extension uses;
the real thing is OmniPBR quads in the session layer. Also prints the cost of the pure chain per frame.
"""
import argparse
import json
import os
import sys
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "exts", "hover.extension.python", "hover_extension_python_python"))

import live_glow  # noqa: E402
import paths  # noqa: E402
import store_layout  # noqa: E402
import store_sim  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pxr import Usd  # noqa: E402

S = 8


def floor(lay, rgba):
    g = lay.grid
    base = Image.new("RGBA", (g.nx * S, g.ny * S), (40, 40, 40, 255))
    d = ImageDraw.Draw(base)
    for i, j in zip(*np.nonzero(g.walkable)):
        y = (g.ny - 1 - j) * S
        d.rectangle([i * S, y, i * S + S - 1, y + S - 1], fill=(200, 200, 200, 255))
    return Image.alpha_composite(base, Image.fromarray(rgba, "RGBA").resize(base.size, Image.BILINEAR))


def px(g, x_m, y_m):
    return (x_m * 100.0 - g.b[0]) / g.cell * S, (g.b[3] - y_m * 100.0) / g.cell * S


def glow(img, g, x_m, y_m, value, radius_m):
    tex = Image.fromarray(live_glow.glow_texture(value), "RGBA")
    d = max(2, int(2 * radius_m / 0.5 * S))
    cx, cy = px(g, x_m, y_m)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    layer.paste(tex.resize((d, d), Image.BILINEAR), (int(cx - d / 2), int(cy - d / 2)))
    return Image.alpha_composite(img, layer)


def comet(img, g, states, blur=1.2):
    """Draw every comet piece: SUBDIV quads per piece, colour / opacity from the value at the quad's middle (PREVIEW of
    what the Kit ribbons show; Kit interpolates smoothly with the piece texture)."""
    from PIL import ImageFilter
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    looks = live_glow.comet_look_values()
    sub = live_glow.COMET_SUBDIV
    for s in states:
        for piece, (v0, v1) in zip(s.comet or (), looks):
            if piece is None:
                continue
            for i in range(sub):
                v = v0 + (v1 - v0) * (i + 0.5) / sub
                r, gg, b = live_glow.glow_color(v)
                a = int(255 * live_glow.glow_alpha(v) * 0.85)
                (l0, r0), (l1, r1) = piece[i], piece[i + 1]
                d.polygon([px(g, *l0), px(g, *l1), px(g, *r1), px(g, *r0)],
                          fill=(round(r * 255), round(gg * 255), round(b * 255), a))
    return Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(blur)))


def dots(img, g, customers):
    d = ImageDraw.Draw(img)
    for c in customers:
        x, y = (c.pos[0] - g.b[0]) / g.cell * S, (g.b[3] - c.pos[1]) / g.cell * S
        d.ellipse([x - S * 0.7, y - S * 0.7, x + S * 0.7, y + S * 0.7], fill=(6, 26, 77, 255), outline=(255, 255, 255, 255))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=os.path.join(REPO, "docs", "live_heat_before_after", "p4_comet_trail_preview.png"))
    ap.add_argument("--noise", default="PERFECT")
    ap.add_argument("--seconds", type=float, default=40.0)
    args = ap.parse_args()
    stage = Usd.Stage.Open(paths.default_stage())
    data = json.load(open(paths.default_data_file(), encoding="utf-8"))
    lay = store_layout.read_layout(stage, data, log=lambda m: None)
    sim = store_sim.ShopSim(lay.grid, lay.destinations, lay.checkouts, zone_weights=lay.zone_weights)
    sim.prewarm(3600)
    t0 = time.perf_counter()
    chain = live_glow.LiveChain(lay.grid, args.noise)
    print(f"chain built in {time.perf_counter() - t0:.2f} s ({chain.n_occluders} occluders, mode {chain.mode})")
    ref, dt = None, 1.0 / 30.0
    tu, ts, n = 0.0, 0.0, 0
    for _ in range(int(args.seconds / dt)):
        sim.step(dt)
        a = time.perf_counter()
        chain.update(sim.customers, dt)
        b = time.perf_counter()
        st = chain.states(sim.customers)
        tu += b - a
        ts += time.perf_counter() - b
        n += 1
    print(f"per frame: chain.update {1000 * tu / n:.2f} ms, states {1000 * ts / n:.2f} ms ({len(sim.customers)} shoppers)")
    rgba, ref = store_sim.heat_image(lay.grid, sim.heat, prev_ref=None, return_ref=True)
    g = lay.grid
    before = floor(lay, rgba)       # BEFORE = the previous look: NOW glow + separate trail discs
    for s in st:
        for p, age in zip(s.ghosts, live_glow.TRAIL_AGES_S):
            if p:
                before = glow(before, g, p[0], p[1], live_glow.trail_value(age), 0.6)
    t1 = time.perf_counter()
    for _ in range(10):
        live_rgba = live_glow.live_floor_image(g, chain.heat.trail)
    print(f"live_floor_image: {(time.perf_counter() - t1) * 100:.1f} ms per image, {live_rgba.shape[1]}x{live_rgba.shape[0]} px")
    after = comet(floor(lay, live_rgba), g, st)
    shown = 0
    for s in st:
        if s.xy and s.level >= 0:
            before = glow(before, g, s.xy[0], s.xy[1], live_glow.NOW_LEVEL_VALUES[s.level], live_glow.NOW_RADIUS_M)
            shown += 1
    before = dots(before, g, sim.customers)
    after = dots(after, g, sim.customers)
    print(f"NOW glow shown for {shown} of {len(sim.customers)} shoppers; levels {sorted(s.level for s in st)}")
    W, H = before.size
    sheet = Image.new("RGB", (2 * W + 10, H + 30), (20, 20, 20))
    sheet.paste(before.convert("RGB"), (0, 30))
    sheet.paste(after.convert("RGB"), (W + 10, 30))
    dr = ImageDraw.Draw(sheet)
    dr.text((6, 10), "BEFORE: trail = separate discs  |  same moment, same shoppers", fill=(255, 255, 255))
    dr.text((W + 16, 10), f"AFTER: organic floor heat + comet trail, same ~20 s ({chain.mode})  PREVIEW, not Isaac Sim",
            fill=(255, 255, 255))
    sheet.save(args.out)
    print("saved", args.out)


if __name__ == "__main__":
    main()
