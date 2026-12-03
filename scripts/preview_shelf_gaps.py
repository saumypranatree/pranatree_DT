"""Front view of one shelf face with its products (grey) and the detected gaps (amber = items missing, red = row empty).
No Isaac Sim needed - reads the stage with pxr and runs shelf_scan / shelf_gaps.

    ./scripts/kit_python.sh scripts/preview_shelf_gaps.py out.png [SM_Shelf_4B]
"""

import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "exts", "hover.extension.python", "hover_extension_python_python"))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from pxr import Usd  # noqa: E402

import paths  # noqa: E402
import shelf_gaps as sg  # noqa: E402
import shelf_scan  # noqa: E402


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "shelf_gaps_preview.png"
    name = sys.argv[2] if len(sys.argv) > 2 else "SM_Shelf_4B"
    stage = Usd.Stage.Open(paths.default_stage())
    with open(paths.default_data_file(), "r", encoding="utf-8") as f:
        objects = json.load(f)["objects"]
    fixtures = {p: e["type"] for p, e in objects.items() if e.get("type") in ("shelf", "produce")}
    results, levels, _ = shelf_scan.scan_stage(stage, sorted(fixtures), fixtures)
    path = "/Root/" + name
    res = results[path]
    items = shelf_scan.collect_items(stage)
    cache = shelf_scan._bbox_cache()
    box = shelf_scan._box(cache, stage.GetPrimAtPath(path))
    lo, hi = box
    ax_l, ax_d = res.axis, 1 - res.axis
    sides = (0,) if res.single else (0, 1)
    fig, axes = plt.subplots(len(sides), 1, figsize=(15, 4.5 * len(sides)), squeeze=False)
    for side, ax in zip(sides, axes[:, 0]):
        for it in items:
            c = [0.5 * (it.lo[i] + it.hi[i]) for i in range(3)]
            if not (lo[ax_l] - 8 <= c[ax_l] <= hi[ax_l] + 8 and lo[ax_d] - 8 <= c[ax_d] <= hi[ax_d] + 8):
                continue
            if (not res.single and it.lo[2] >= hi[2] - sg.ABOVE_SHELF_CM and path.find('Stand') < 0) or \
                    (0 if (res.single or c[ax_d] < res.mid) else 1) != side:
                continue
            ax.add_patch(Rectangle((it.lo[ax_l], it.lo[2]), it.hi[ax_l] - it.lo[ax_l], it.hi[2] - it.lo[2],
                                   fc="#9aa0a6", ec="#444", lw=0.4, alpha=0.8))
        for g in res.gaps:
            if g.side != side:
                continue
            col = "#d93025" if g.kind == "row_empty" else "#ffb020"
            ax.add_patch(Rectangle((g.lo[ax_l], g.lo[2]), g.hi[ax_l] - g.lo[ax_l], g.hi[2] - g.lo[2],
                                   fc=col, ec=col, lw=1.5, alpha=0.28))
            ax.add_patch(Rectangle((g.lo[ax_l], g.lo[2]), g.hi[ax_l] - g.lo[ax_l], g.hi[2] - g.lo[2],
                                   fc="none", ec=col, lw=1.8))
            label = "row empty" if g.kind == "row_empty" else f"~{g.items}"
            ax.text(0.5 * (g.lo[ax_l] + g.hi[ax_l]), 0.5 * (g.lo[2] + g.hi[2]), label, ha="center", va="center",
                    fontsize=8, fontweight="bold")
        for z in levels:
            ax.axhline(z, color="#1a73e8", lw=0.5, ls=":")
        ax.set_xlim(lo[ax_l], hi[ax_l])
        ax.set_ylim(lo[2], max(hi[2], max((g.hi[2] for g in res.gaps), default=hi[2])) + 5)
        ax.set_aspect("equal")
        n = sum(1 for g in res.gaps if g.side == side)
        ax.set_title(f"{name} - face {side + 1}: {n} gaps, about {sum(g.items for g in res.gaps if g.side == side)} items missing "
                     f"(grey = products, amber = gap, blue dotted = board levels)", fontsize=10)
        ax.set_xlabel("along the shelf (cm)")
        ax.set_ylabel("height (cm)")
    fig.tight_layout()
    fig.savefig(out, dpi=110)
    print("wrote", out)


if __name__ == "__main__":
    main()
