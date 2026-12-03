"""What people detection does in one CCTV camera view (offline, no Isaac Sim).

Left: the camera image - the fixtures (data/cctv_occluders.json, real heights) and the people (simple figures, 1.7 m).
Right: the same image with the detections (people_view.people_boxes): cyan box = whole person, dashed = partly hidden behind a
fixture; red cross + reason = a person that is NOT detected (out of range, behind the camera, mostly outside the image, hidden by a
fixture, hidden behind nearer people).

    ./scripts/kit_python.sh scripts/preview_people_view.py out.png [camera id, default C12] [people, default 45] [seed]
"""

import math
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "exts", "hover.extension.python", "hover_extension_python_python"))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

import cctv_layout  # noqa: E402
import cctv_scene  # noqa: E402
import people_view as pv  # noqa: E402


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "people_view_preview.png"
    cam_id = sys.argv[2] if len(sys.argv) > 2 else "C12"
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 45
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 3
    recs = cctv_scene.camera_records()
    idx = next(i for i, r in enumerate(recs) if r["id"] == cam_id)
    cam = cctv_layout.make_cameras()[idx]
    occ = cctv_layout.load_occluders()
    xs = [o[2][0] for o in occ] + [o[2][2] for o in occ] + [c.pos[0] for c in cctv_layout.make_cameras()]
    ys = [o[2][1] for o in occ] + [o[2][3] for o in occ] + [c.pos[1] for c in cctv_layout.make_cameras()]
    maps = cctv_layout.occluder_maps(occ, (min(xs) - 5, min(ys) - 5, max(xs) + 5, max(ys) + 5))
    project = pv.virtual_camera_project(cam)

    rng = np.random.default_rng(seed)
    people = []
    yaw = math.radians(cam.yaw_deg)
    while len(people) < n:                       # people on the floor in front of / around the camera, not inside fixtures
        d, a = rng.uniform(0.5, 24.0), yaw + rng.uniform(-1.1, 1.1)
        x, y = cam.pos[0] + d * math.cos(a), cam.pos[1] + d * math.sin(a)
        if any(r[0] - 0.2 <= x <= r[2] + 0.2 and r[1] - 0.2 <= y <= r[3] + 0.2 for _, _, r, lo, hi in occ):
            continue
        people.append((len(people) + 1, float(x), float(y)))
    boxes = {b["id"]: b for b in pv.people_boxes(project, cam, maps, people)}

    def why(pid, x, y):
        d = float(cam.ground_distance(x, y))
        if not (cctv_layout.MIN_RANGE_M <= d <= cctv_layout.MAX_RANGE_M):
            return "range"
        h = float(cctv_layout.visible_bottom(cam.pos, np.array([x]), np.array([y]), maps)[0])
        if h > pv.HIDDEN_BELOW_M:
            return "behind fixture"
        pts = np.array([(x, y, 0.0), (x, y, pv.PERSON_HEIGHT_M)])
        uv = project(pts)
        if not np.all(np.isfinite(uv)):
            return "behind camera"
        if not (0 <= uv[0][0] <= 1 and 0 <= uv[0][1] <= 1):
            return "outside image"
        return "behind people"

    fig, axes = plt.subplots(1, 2, figsize=(20, 5.9))
    for k, ax in enumerate(axes):
        ax.set_xlim(0, 1)
        ax.set_ylim(1, 0)
        ax.set_aspect(cam.w / cam.h * 0 + (1.0 / (cam.w / cam.h)))
        ax.set_facecolor("#1b1b1b")
        for _, _, (a, b, c, d), lo, hi in occ:                  # fixtures: box edges
            corners = [(x, y, z) for x in (a, c) for y in (b, d) for z in (lo, hi)]
            uv = project(np.array(corners, float))
            if not np.all(np.isfinite(uv)):
                continue
            for i0 in range(8):
                for i1 in range(i0 + 1, 8):
                    if bin(i0 ^ i1).count("1") == 1:
                        ax.plot([uv[i0][0], uv[i1][0]], [uv[i0][1], uv[i1][1]], color="#6b6b6b", lw=0.6)
        for pid, x, y in people:                                 # people: a grey body from feet to head
            h = 0.0
            f = project(np.array([(x, y, 0.0), (x, y, pv.PERSON_HEIGHT_M)]))
            if not np.all(np.isfinite(f)):
                continue
            ax.plot([f[0][0], f[1][0]], [f[0][1], f[1][1]], color="#d0d0d0", lw=3.2, solid_capstyle="round")
            ax.plot([f[1][0]], [f[1][1]], "o", color="#e8e8e8", ms=3.5)
        if k == 1:
            for pid, x, y in people:
                b = boxes.get(pid)
                if b:
                    col = "#8fe6ff" if b["occ"] else "#35d6c8"
                    ax.add_patch(Rectangle((b["x"], b["y"]), b["w"], b["h"], fc="none", ec=col, lw=1.6,
                                           ls="--" if b["occ"] else "-"))
                    ax.text(b["x"], b["y"] - 0.004, f"#{pid}" + (" partly hidden" if b["occ"] else ""), color=col, fontsize=6,
                            va="bottom")
                else:
                    r = why(pid, x, y)
                    f = project(np.array([(x, y, pv.PERSON_HEIGHT_M * 0.5)]))[0]
                    if np.all(np.isfinite(f)) and 0 <= f[0] <= 1 and 0 <= f[1] <= 1:
                        ax.plot([f[0]], [f[1]], "x", color="#ff5a4f", ms=6)
                        ax.text(f[0] + 0.006, f[1], r, color="#ff8c85", fontsize=6, va="center")
        ax.set_title(("without detection" if k == 0 else f"{cam_id}: {len(boxes)} of {len(people)} people detected") +
                     f"  ({cam.name}, {cam.pos[2]:.1f} m, pitch {cam.pitch_deg:.0f})", fontsize=10)
        ax.set_xticks([])
        ax.set_yticks([])
    fig.tight_layout()
    fig.savefig(out, dpi=80)
    print("wrote", out, "-", len(boxes), "of", len(people), "detected")


if __name__ == "__main__":
    main()
