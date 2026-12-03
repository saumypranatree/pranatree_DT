"""What the dashboard overlay will show: the 2D empty-space boxes in the image of ONE camera standing in front of a shelf.
Products (grey) are projected with the same view-projection matrix as the boxes (shelf_view.view_boxes), so the amber
rectangles must sit exactly on the empty board space between the grey products. No Isaac Sim needed.

    ./scripts/kit_python.sh scripts/preview_shelf_view.py out.png [SM_Shelf_4B] [face 0|1] [along_cm] [distance_cm]
    ./scripts/kit_python.sh scripts/preview_shelf_view.py out.png SM_Shelf_3B 0 focus     # the dashboard's shelf view (focus_pose)

"focus" uses camera_rig.focus_pose (what clicking a shelf in the dashboard does): the camera looks down at the shelf from
the given face side, about 8 m away; all products of the stage are drawn, boxes only for the named shelf's front face.
"""

import json
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "exts", "hover.extension.python", "hover_extension_python_python"))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from pxr import Usd  # noqa: E402

import camera_rig  # noqa: E402
import paths  # noqa: E402
import shelf_scan  # noqa: E402
import shelf_view  # noqa: E402

FOCAL_OVER_APERTURE = 18.147 / 20.955      # Kit's default perspective camera: fx = 2 * f / aperture
ASPECT = 16.0 / 9.0


def view_projection(eye, target, up=(0, 0, 1), near=10.0, far=20000.0):
    """view * projection, USD row-vector convention (what viewport_api.world_to_ndc returns)."""
    eye, target, up = (np.array(v, dtype=float) for v in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    c2w = np.eye(4)
    c2w[0, :3], c2w[1, :3], c2w[2, :3], c2w[3, :3] = r, u, -f, eye
    fx = 2.0 * FOCAL_OVER_APERTURE
    fy = fx * ASPECT
    proj = np.array([[fx, 0, 0, 0], [0, fy, 0, 0], [0, 0, -(far + near) / (far - near), -1],
                     [0, 0, -2 * far * near / (far - near), 0]])
    return np.linalg.inv(c2w) @ proj


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "shelf_view_preview.png"
    name = sys.argv[2] if len(sys.argv) > 2 else "SM_Shelf_4B"
    side = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    along = float(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "focus" else 690.0
    focus = len(sys.argv) > 4 and sys.argv[4] == "focus"
    dist = float(sys.argv[5]) if len(sys.argv) > 5 and not focus else 330.0
    stage = Usd.Stage.Open(paths.default_stage())
    with open(paths.default_data_file(), "r", encoding="utf-8") as f:
        objects = json.load(f)["objects"]
    shelves = sorted(p for p, e in objects.items() if e.get("type") == "shelf")
    results, _, _ = shelf_scan.scan_stage(stage, shelves)
    path = "/Root/" + name
    res = results[path]
    ax, dp = res.axis, 1 - res.axis
    if focus:
        cache0 = shelf_scan._bbox_cache()
        slo, shi = shelf_scan._box(cache0, stage.GetPrimAtPath(path))
        c = [(slo[i] + shi[i]) / 2 for i in range(3)]
        e = list(c)
        e[dp] += (-800 if side == 0 else 800)
        e[2] = 300
        pose = camera_rig.focus_pose(slo, shi, eye=e, aspect=ASPECT, up_axis="Z", min_distance=250)
        m_pose = pose.matrix
        t = m_pose.ExtractTranslation()
        eye = [float(t[0]), float(t[1]), float(t[2])]
        view = m_pose.GetInverse()
        fx = 2.0 * pose.focal_length / pose.h_aperture
        near, far = 10.0, 100000.0
        proj = np.array([[fx, 0, 0, 0], [0, fx * ASPECT, 0, 0], [0, 0, -(far + near) / (far - near), -1],
                         [0, 0, -2 * far * near / (far - near), 0]])
        m = np.array([[view[i][j] for j in range(4)] for i in range(4)]) @ proj
        boxes = shelf_view.view_boxes(m, tuple(eye), results, only=path)     # the ONE shelf the camera was sent to
        dist = float(np.linalg.norm(np.array(eye) - np.array(c)))
    else:
        eye = [0.0, 0.0, 120.0]
        eye[ax] = along
        eye[dp] = (res.dep_lo - dist) if side == 0 else (res.dep_hi + dist)
        target = [0.0, 0.0, 105.0]
        target[ax], target[dp] = along, res.dep_lo if side == 0 else res.dep_hi
        m = view_projection(eye, target)
        boxes = [b for b in shelf_view.view_boxes(m, tuple(eye), {path: res}) if b["shelf"] == path]

    fig, ax_ = plt.subplots(figsize=(14, 14 / ASPECT))
    items = shelf_scan.collect_items(stage)
    cache = shelf_scan._bbox_cache()
    lo, hi = shelf_scan._box(cache, stage.GetPrimAtPath(path))
    near = []
    shelf_boxes = {p: shelf_scan._box(cache, stage.GetPrimAtPath(p)) for p in results}
    for it in items:
        c = [0.5 * (it.lo[i] + it.hi[i]) for i in range(3)]
        if not focus:
            if not (lo[ax] - 8 <= c[ax] <= hi[ax] + 8 and lo[dp] - 8 <= c[dp] <= hi[dp] + 8):
                continue
            if (0 if c[dp] < res.mid else 1) != side:
                continue
        elif not any(b[0][0] - 8 <= c[0] <= b[1][0] + 8 and b[0][1] - 8 <= c[1] <= b[1][1] + 8 for b in shelf_boxes.values()):
            continue
        pts = [(x, y, z) for x in (it.lo[0], it.hi[0]) for y in (it.lo[1], it.hi[1]) for z in (it.lo[2], it.hi[2])]
        ndc = shelf_view.project(m, pts)
        if any(p is None for p in ndc):
            continue
        us = [0.5 * (p[0] + 1) for p in ndc]
        vs = [1 - 0.5 * (p[1] + 1) for p in ndc]
        near.append((float(np.linalg.norm(np.array(c) - np.array(eye))), min(us), min(vs), max(us) - min(us), max(vs) - min(vs)))
    for _, x, y, w, h in sorted(near, reverse=True):
        ax_.add_patch(Rectangle((x, y), w, h, fc="#9aa0a6", ec="#333", lw=0.5, alpha=0.85))
    for b in boxes:
        col = "#d93025" if b["kind"] == "row_empty" else "#ffb020"
        ax_.add_patch(Rectangle((b["x"], b["y"]), b["w"], b["h"], fc=col, ec=col, lw=2.0, alpha=0.18))
        ax_.add_patch(Rectangle((b["x"], b["y"]), b["w"], b["h"], fc="none", ec=col, lw=2.0))
        label = "Row empty" if b["kind"] == "row_empty" else f"~{b['items']} x {b['product']}"
        ax_.text(b["x"] + 0.004, b["y"] - 0.006, label, fontsize=7, fontweight="bold", color="black",
                 bbox=dict(fc=col, ec="none", pad=1.2), va="bottom")
    ax_.set_xlim(0, 1)
    ax_.set_ylim(1, 0)
    ax_.set_aspect(1.0 / ASPECT)
    shelves_seen = sorted({b["shelf"].rsplit("/", 1)[-1] for b in boxes})
    where = (f"dashboard shelf view, camera {dist / 100:.1f} m from the shelf" if focus
             else f"{dist / 100:.1f} m in front, aimed at {along:.0f} cm along the shelf")
    ax_.set_title(f"{name}, face {side + 1}: image of ONE camera ({where}) - {len(boxes)} boxes on {shelves_seen}", fontsize=10)
    ax_.set_xlabel("image x (fraction of the frame)")
    ax_.set_ylabel("image y")
    fig.tight_layout()
    fig.savefig(out, dpi=100)
    print("wrote", out, "-", len(boxes), "boxes")


if __name__ == "__main__":
    main()
