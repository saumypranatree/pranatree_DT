"""Draw PROPOSED virtual CCTV camera positions and their floor footprints on the store plan, and print how much of
the walkable floor they cover. Needs the stage (paths.py; falls back to the legacy copy under
/home/saumy/Works/Unreal/For_Digitaltwin/ when <repo>/stage/ is missing). No Isaac Sim needed.

    ./scripts/kit_python.sh scripts/preview_cctv_cameras.py [docs/live_heat_cameras/cameras_proposed.png]

PROPOSAL ONLY: camera positions are for the owner's approval; specs (height, tilt, FOV, resolution, max range,
fixture heights) are ASSUMED; everything is simulated. Store frame: metres, X/Y = stage cm / 100, north (+Y) up.
"""

import argparse
import json
import math
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "exts", "hover.extension.python", "hover_extension_python_python"))

import cctv_cam  # noqa: E402
import paths  # noqa: E402
import store_layout  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pxr import Usd  # noqa: E402

import cctv_layout  # noqa: E402
from cctv_layout import (CAMERAS as PROPOSED_CAMERAS, MAX_RANGE_M, MIN_RANGE_M, MOUNT_PAD_M, cell_masks,  # noqa: E402
                         line_of_sight, make_cameras, occluder_maps)

# The camera list now lives in ONE place: exts/.../cctv_layout.py (CAMERAS, approved by the owner).
# ASSUMED fallback heights (m) - used ONLY for a fixture whose bounding box cannot be read from the stage.
FIXTURE_HEIGHT_M = {"shelf": 1.8, "fridge": 2.0, "wall_fridge": 2.0, "meat_fridge": 1.2, "bakery": 1.2,
                    "produce": 1.0, "vending": 1.9, "checkout": 1.0}
PERSON_H = cctv_cam.PERSON_HEIGHT_M
COLOURS = [(230, 60, 60), (40, 150, 60), (50, 90, 230), (230, 150, 0), (170, 50, 200), (0, 170, 190),
           (140, 100, 40), (230, 60, 160), (120, 120, 0), (0, 120, 120), (200, 100, 100), (90, 90, 160),
           (60, 200, 120), (200, 60, 255)]


# ------------------------------------------------------------------ real fixture heights from the stage
def read_occluders(stage, data, lay):
    """Real occluder boxes from the USD stage, read exactly like store_layout.read_layout does: world bounding box
    (BBoxCache, default + render purposes) of every data-file fixture prim, plus the auto-obstacle prims (other
    floor-standing props directly under /Root with the same filters as store_layout). Returns (occluders, missing):
    occluders = [(path, kind, (x0, y0, x1, y1) m, z_lo_m, z_hi_m)] with z relative to the floor; missing = fixture
    paths in the data file that are not in the stage (nothing can be read for them)."""
    from pxr import Sdf, UsdGeom
    a0, a1, up = lay.axes
    u = lay.units_per_m
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])

    def box(prim):
        r = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if r.IsEmpty():
            return None
        mn, mx = r.GetMin(), r.GetMax()
        return ((mn[a0] / u, mn[a1] / u, mx[a0] / u, mx[a1] / u), (mn[up] - lay.floor) / u, (mx[up] - lay.floor) / u)

    occ, missing, used = [], [], set()
    for path, e in data.get("objects", {}).items():
        if not isinstance(e, dict) or e.get("type") not in store_layout.FIXTURE_TYPES:
            continue
        prim = stage.GetPrimAtPath(path) if Sdf.Path.IsValidPathString(path) else None
        b = box(prim) if prim and prim.IsValid() else None
        if b is None:
            missing.append(path)
            continue
        used.add(path)
        occ.append((path, e["type"], b[0], b[1], b[2]))
    over = data.get("heatmap", {}) if isinstance(data.get("heatmap"), dict) else {}
    excluded = set(over.get("exclude_obstacles", []))
    bnd = tuple(v / u for v in lay.grid.b)
    root = stage.GetDefaultPrim() or stage.GetPrimAtPath("/Root")
    for child in root.GetChildren() if root else []:
        path = str(child.GetPath())
        if path in used or path in excluded:
            continue
        b = box(child)
        if b is None:
            continue
        (r0, r1, r2, r3), lo, hi = b
        area = (r2 - r0) * (r3 - r1)
        near_floor = abs(lo) < 0.3
        inside = r0 < bnd[2] and r2 > bnd[0] and r1 < bnd[3] and r3 > bnd[1]
        if near_floor and inside and 0.25 <= area <= 25.0 and 0.4 <= hi - lo <= 3.0:
            occ.append((path, "obstacle", (r0, r1, r2, r3), lo, hi))
    return occ, missing


def print_heights(occ, missing):
    print("\nREAL fixture heights read from the stage (m above floor; bounding boxes):")
    kinds = sorted({o[1] for o in occ})
    for k in kinds:
        lo = np.array([o[3] for o in occ if o[1] == k])
        hi = np.array([o[4] for o in occ if o[1] == k])
        print(f"  {k:12s} n={len(hi):3d}  top min/median/max = {hi.min():.2f}/{np.median(hi):.2f}/{hi.max():.2f}   "
              f"bottom min/max = {lo.min():.2f}/{lo.max():.2f}")
    print(f"  fixtures in the data file but NOT in the stage (assumed-height fallback, no rect to place it): "
          f"{missing if missing else 'none'}")
    print("  note: an axis-aligned bounding box is treated as a solid block from bottom to top")


def lean_error_m(cam, X, Y, seen):
    """Floor error when a REAL detector's axis-aligned box (union of head and foot extents, so it includes the
    perspective lean of the body) is used and its bottom-centre taken as the feet. Our simulated box is centred
    on the feet and hides this effect; steeper tilt makes the lean larger."""
    P = np.stack([X[seen], Y[seen]], 1)
    err = []
    for x, y in P:
        uf, vf, df = cam.project([x, y, 0.0])
        uh, vh, dh = cam.project([x, y, PERSON_H])
        hf, hh = 0.5 * cctv_cam.PERSON_SHOULDER_M * cam.f / df[0], 0.5 * cctv_cam.PERSON_SHOULDER_M * cam.f / dh[0]
        mid = 0.5 * (min(uf[0] - hf, uh[0] - hh) + max(uf[0] + hf, uh[0] + hh))
        q = cam.pixel_to_floor(mid, float(vf[0]))
        err.append(math.hypot(q[0] - x, q[1] - y) if q else np.nan)
    return np.array(err)


def analyse(lay, cams, maps):
    g = lay.grid
    cx, cy = g.ga / 100.0, g.gb / 100.0
    walk = g.walkable
    I, J = np.nonzero(walk)
    X, Y = cx[I, J], cy[I, J]
    seen = np.zeros((len(cams),) + walk.shape, bool)
    clear = np.zeros_like(seen)
    head = np.zeros_like(seen)
    for k, cam in enumerate(cams):
        s, c, h = cell_masks(cam, X, Y, maps)
        seen[k][I, J], clear[k][I, J], head[k][I, J] = s, c, h
    return seen, clear, head


def summarise(lay, seen, clear, head):
    """Coverage numbers (percent of walkable cells) + queue slots of the open lanes."""
    walk = lay.grid.walkable
    n = int(walk.sum())
    any_seen, any_clear = seen.any(0), clear.any(0)
    head_only = head.any(0) & ~any_clear
    r = {"blind": 100.0 * (walk & ~any_seen).sum() / n, "clear": 100.0 * any_clear.sum() / n,
         "head_only": 100.0 * head_only.sum() / n, "occluded": 100.0 * (any_seen & ~any_clear & ~head_only).sum() / n,
         "seen": 100.0 * any_seen.sum() / n, "overlap": 100.0 * (seen.sum(0) >= 2).sum() / n, "lanes": {}}
    for c in lay.checkouts:
        if c.usable and c.slot_cells:
            r["lanes"][c.label] = (sum(bool(any_clear[i, j]) for i, j in c.slot_cells),
                                   sum(bool(any_seen[i, j] and not any_clear[i, j] and head.any(0)[i, j]) for i, j in c.slot_cells),
                                   sum(bool(any_seen[i, j]) for i, j in c.slot_cells), len(c.slot_cells))
    return r


# ------------------------------------------------------------------ candidate search
WALL_ONLY = False         # --wall-only: no interior (ceiling / pole) mounts in the search


def candidate_positions(lay, rects_m, wall_step=3.0):
    """Wall mounts (every 3 m along the walkable bounding box, inset 0.5 m) and ceiling mounts (4 m grid over the
    floor, not on a fixture row). The wall line is the edge of the walkable area, NOT a read building wall."""
    g = lay.grid
    ii, jj = np.nonzero(g.walkable)
    x0, x1 = g.b[0] / 100 + ii.min() * 0.5 + 0.5, g.b[0] / 100 + (ii.max() + 1) * 0.5 - 0.5
    y0, y1 = g.b[1] / 100 + jj.min() * 0.5 + 0.5, g.b[1] / 100 + (jj.max() + 1) * 0.5 - 0.5
    out = []
    for x in np.arange(x0, x1 + 0.01, wall_step):
        out += [(x, y0, "wall"), (x, y1, "wall")]
    for y in np.arange(y0 + wall_step, y1 - wall_step + 0.1, wall_step):
        out += [(x0, y, "wall"), (x1, y, "wall")]
    for x in np.arange(x0 + 2.0, x1 - 1.9, 4.0):
        for y in np.arange(y0 + 2.0, y1 - 1.9, 4.0):
            if not WALL_ONLY and not on_fixture_row(x, y, rects_m):
                out.append((x, y, "ceiling"))
    return out


def on_fixture_row(x, y, rects_m):
    return any(a - MOUNT_PAD_M <= x <= c + MOUNT_PAD_M and b - MOUNT_PAD_M <= y <= d + MOUNT_PAD_M
               for a, b, c, d in rects_m)


def run_search(lay, maps, rects_m, tilts=(30.0, 40.0, 50.0), ns=(8, 10, 12, 14), yaw_step=20, wall_step=3.0):
    g = lay.grid
    I, J = np.nonzero(g.walkable)
    X, Y = (g.ga / 100.0)[I, J], (g.gb / 100.0)[I, J]
    idx = -np.ones(g.walkable.shape, int)
    idx[I, J] = np.arange(len(I))
    results = {}
    for tilt in tilts:
        cands = []
        for x, y, kind in candidate_positions(lay, rects_m, wall_step):
            for yaw in range(0, 360, yaw_step):
                if kind == "wall":  # look into the store only
                    cxm, cym = X.mean() - x, Y.mean() - y
                    if math.cos(math.radians(yaw)) * cxm + math.sin(math.radians(yaw)) * cym <= 0:
                        continue
                cam = cctv_cam.VirtualCamera(x, y, cctv_cam.DEFAULT_HEIGHT_M, yaw, tilt)
                s, c, h = cell_masks(cam, X, Y, maps)
                if s.sum() >= 150:
                    cands.append(((round(float(x), 1), round(float(y), 1), float(yaw), kind), s, c, h))
        print(f"tilt {tilt:.0f}: {len(cands)} candidates", flush=True)
        seen_n = np.zeros(len(X), int)
        clear_n = np.zeros(len(X), int)
        chosen = []
        for k in range(max(ns)):
            best = None
            for ci, (_, s, c, h) in enumerate(cands):
                sc = (s & (seen_n == 0)).sum() + 0.6 * (c & (clear_n == 0)).sum() + 0.1 * (c & (clear_n == 1)).sum()
                if best is None or sc > best[0]:
                    best = (sc, ci)
            _, ci = best
            _, s, c, h = cands[ci]
            seen_n += s
            clear_n += c
            chosen.append(ci)
            if k + 1 in ns:
                sel = [cands[i] for i in chosen]
                cams = [cctv_cam.VirtualCamera(p[0], p[1], cctv_cam.DEFAULT_HEIGHT_M, p[2], tilt) for p, *_ in sel]
                S = np.zeros((len(sel),) + g.walkable.shape, bool)
                C, H = np.zeros_like(S), np.zeros_like(S)
                for q, (_, s2, c2, h2) in enumerate(sel):
                    S[q][I, J], C[q][I, J], H[q][I, J] = s2, c2, h2
                res = summarise(lay, S, C, H)
                res["cams"] = [p for p, *_ in sel]
                res["lean"] = lean_stats(cams, S, X, Y, I, J)
                results[(tilt, k + 1)] = res
    return results


def lean_stats(cams, S, X, Y, I, J):
    """Median / 95th percentile floor error from the box-lean effect, over cells seen by each camera (sampled)."""
    errs = []
    rng = np.random.default_rng(1)
    for cam, s in zip(cams, S):
        m = s[I, J]
        if m.sum() == 0:
            continue
        pick = rng.choice(np.nonzero(m)[0], size=min(60, int(m.sum())), replace=False)
        sel = np.zeros(len(X), bool)
        sel[pick] = True
        errs.append(lean_error_m(cam, X, Y, sel))
    e = np.concatenate(errs)
    e = e[~np.isnan(e)]
    return float(np.median(e)), float(np.percentile(e, 95))


def flag_mounts(cams, rects_m, bld):
    print("\nMount checks (building = axis-aligned bounding box of /Root/SM_SMBuilding; a camera is flagged if outside it "
          f"or within {MOUNT_PAD_M} m of a fixture/obstacle rectangle; walls/pillars are NOT read):")
    for cam in cams:
        x, y = cam.pos[0], cam.pos[1]
        inside = bld[0] <= x <= bld[2] and bld[1] <= y <= bld[3]
        row = on_fixture_row(x, y, rects_m)
        print(f"  {cam.name}: ({x:.1f}, {y:.1f}) inside building bbox: {inside}; on a fixture row: {row}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=os.path.join(REPO, "docs", "live_heat_cameras", "cameras_proposed.png"))
    ap.add_argument("--stage", default=paths.default_stage())
    ap.add_argument("--data", default=paths.default_data_file())
    ap.add_argument("--scale", type=int, default=24, help="pixels per metre")
    ap.add_argument("--search", action="store_true", help="greedy search N = 8/10/12/14 cameras at tilt 30/40/50")
    ap.add_argument("--wall-only", action="store_true")
    ap.add_argument("--tilts", default="30,40,50")
    ap.add_argument("--ns", default="8,10,12,14")
    ap.add_argument("--yaw-step", type=int, default=20)
    ap.add_argument("--wall-step", type=float, default=3.0)
    args = ap.parse_args()
    print("stage:", args.stage)
    stage = Usd.Stage.Open(args.stage)
    with open(args.data, "r", encoding="utf-8") as f:
        data = json.load(f)
    lay = store_layout.read_layout(stage, data, log=lambda m: print("  " + m))
    g = lay.grid
    occ, missing = read_occluders(stage, data, lay)
    print_heights(occ, missing)
    rects_m = [o[2] for o in occ]
    cctv_layout.save_occluders(occ, source=args.stage)
    print('occluder cache written:', cctv_layout.OCCLUDER_CACHE)
    maps = occluder_maps(occ, tuple(v / 100.0 for v in g.b))
    W, _ = store_layout.mesh_world(store_layout.find_building(stage))
    bld = (W[:, 0].min() / 100, W[:, 1].min() / 100, W[:, 0].max() / 100, W[:, 1].max() / 100)
    print(f"building bbox (m): x {bld[0]:.1f}..{bld[2]:.1f}, y {bld[1]:.1f}..{bld[3]:.1f}")

    if args.search:
        global WALL_ONLY
        WALL_ONLY = args.wall_only
        res = run_search(lay, maps, rects_m, tuple(float(v) for v in args.tilts.split(',')),
                         tuple(int(v) for v in args.ns.split(',')), args.yaw_step, args.wall_step)
        n = int(g.walkable.sum())
        print(f"\nSEARCH (walkable cells {n}; % of walkable cells; assumed specs; range {MIN_RANGE_M:.0f}-{MAX_RANGE_M:.0f} m)")
        print("tilt  N | blind% clear% head-only% occluded% >=2cams% | lane clear/headonly/seen of 5 (L2, L3, L4) | "
              "lean err median/p95 m")
        for (tilt, k), r in sorted(res.items()):
            lanes = " ".join(f"{v[0]}/{v[1]}/{v[2]}" for _, v in sorted(r["lanes"].items()))
            print(f"{tilt:4.0f} {k:2d} | {r['blind']:5.1f} {r['clear']:6.1f} {r['head_only']:8.1f} {r['occluded']:8.1f} "
                  f"{r['overlap']:8.1f} | {lanes} | {r['lean'][0]:.2f}/{r['lean'][1]:.2f}")
        for (tilt, k), r in sorted(res.items()):
            print(f"\n# tilt {tilt:.0f}, N={k}")
            for q, (x, y, yaw, kind) in enumerate(r["cams"]):
                print(f'    ("C{q + 1}", {x}, {y}, 4.5, {yaw}, {tilt}),   # {kind}')
        return

    cams = make_cameras()
    flag_mounts(cams, rects_m, bld)
    seen, clear, head = analyse(lay, cams, maps)
    walk = g.walkable
    n = int(walk.sum())
    r = summarise(lay, seen, clear, head)
    any_seen, any_clear = seen.any(0), clear.any(0)
    any_partial = head.any(0) & ~any_clear
    occluded_only = any_seen & ~any_clear & ~any_partial
    blind = walk & ~any_seen
    print(f"\nwalkable cells {n} ({n * 0.25:.0f} m2), cameras {len(cams)}")
    print(f"  seen by >=1 camera (in image + {MIN_RANGE_M:.0f}..{MAX_RANGE_M:.0f} m, occlusion ignored): {r['seen']:.1f}%")
    print(f"  clear line of sight to the feet (REAL fixture heights): {r['clear']:.1f}%")
    print(f"  feet hidden but head visible in every seeing camera: {r['head_only']:.1f}%")
    print(f"  in view but feet AND head blocked in every camera: {r['occluded']:.1f}%")
    print(f"  seen by >=2 cameras (overlap): {r['overlap']:.1f}%")
    print(f"  BLIND cells (no camera): {int(blind.sum())} = {r['blind']:.2f}%")
    for k, cam in enumerate(cams):
        print(f"  {cam.name}: sees {int(seen[k].sum())} cells ({100.0 * seen[k].sum() / n:.1f}%), clear {int(clear[k].sum())}")
    if blind.any():
        print("  blind cells (centre x, y m):", [(round(g.b[0] / 100 + (i + .5) * .5, 2), round(g.b[1] / 100 + (j + .5) * .5, 2))
                                                for i, j in zip(*np.nonzero(blind))][:40])
    for lab, (c_, h_, s_, tot) in sorted(r["lanes"].items()):
        print(f"  {lab}: queue slots clear {c_}/{tot}, head-only {h_}, seen {s_}")

    # ---------------- picture ----------------
    S = args.scale
    X0, Y0, X1, Y1 = (v / 100.0 for v in g.b)
    pad = 3
    W, Hh = int((X1 - X0 + 2 * pad) * S), int((Y1 - Y0 + 2 * pad) * S) + 90
    img = Image.new("RGBA", (W, Hh), (30, 30, 30, 255))
    d = ImageDraw.Draw(img, "RGBA")

    def P(x, y):
        return (x - X0 + pad) * S, (Y1 + pad - y) * S + 40

    for i, j in zip(*np.nonzero(walk)):
        x, y = g.b[0] / 100 + i * 0.5, g.b[1] / 100 + j * 0.5
        a, b = P(x, y + 0.5)
        c, e = P(x + 0.5, y)
        d.rectangle([a, b, c - 1, e - 1], fill=(205, 205, 205, 255))
    # Colour = OWNER camera (design doc: each camera owns one floor region): nearest camera that sees the cell,
    # preferring one with a clear feet line of sight. Where views overlap, the other cameras also see the cell.
    score = np.stack([np.where(seen[k], cams[k].ground_distance(g.ga / 100.0, g.gb / 100.0) + np.where(clear[k], 0.0, 100.0), np.inf)
                      for k in range(len(cams))])
    owner = score.argmin(0)
    for i, j in zip(*np.nonzero(any_seen)):
        x, y = g.b[0] / 100 + i * 0.5, g.b[1] / 100 + j * 0.5
        a, b = P(x, y + 0.5)
        c, e = P(x + 0.5, y)
        d.rectangle([a, b, c - 1, e - 1], fill=COLOURS[owner[i, j] % len(COLOURS)] + (150,))
    for i, j in zip(*np.nonzero(blind)):
        x, y = g.b[0] / 100 + i * 0.5, g.b[1] / 100 + j * 0.5
        a, b = P(x, y + 0.5)
        c, e = P(x + 0.5, y)
        d.rectangle([a, b, c - 1, e - 1], fill=(0, 0, 0, 230))
    for i, j in zip(*np.nonzero(occluded_only)):
        x, y = g.b[0] / 100 + i * 0.5, g.b[1] / 100 + j * 0.5
        a, b = P(x, y + 0.5)
        c, e = P(x + 0.5, y)
        d.rectangle([a + 4, b + 4, c - 5, e - 5], outline=(255, 0, 0, 255))
    for f in lay.fixtures:
        a, b, c, e = (v / lay.units_per_m for v in f.rect)
        p0, p1 = P(a, e), P(c, b)
        d.rectangle([p0[0], p0[1], p1[0], p1[1]], outline=(0, 200, 255, 255) if f.kind == "checkout" else (60, 60, 255, 255))
    for k, cam in enumerate(cams):
        col = COLOURS[k % len(COLOURS)]
        px, py = P(cam.pos[0], cam.pos[1])
        r = 7
        d.ellipse([px - r, py - r, px + r, py + r], fill=col + (255,), outline=(0, 0, 0, 255))
        ex, ey = P(cam.pos[0] + 2.5 * math.cos(math.radians(cam.yaw_deg)), cam.pos[1] + 2.5 * math.sin(math.radians(cam.yaw_deg)))
        d.line([px, py, ex, ey], fill=(0, 0, 0, 255), width=3)
        d.text((px + 9, py - 14), cam.name.split()[0], fill=(255, 255, 255, 255))
        d.text((12 + 150 * (k % 7), Hh - 44 + 16 * (k // 7)), cam.name.split()[0] + " " + " ".join(cam.name.split()[1:]), fill=col + (255,))
    d.rectangle([0, 0, W, 38], fill=(120, 0, 0, 255))
    d.text((8, 4), "PROPOSAL - ASSUMED camera specs (4.5 m high, 30 deg tilt, 90 deg hFOV, 1920x1080, range "
                   f"{MIN_RANGE_M:.0f}-{MAX_RANGE_M:.0f} m), simulated", fill=(255, 255, 255, 255))
    d.text((8, 20), f"{len(cams)} cameras: walkable floor seen {100.0 * any_seen.sum() / n:.0f}%, "
                    f"clear feet view {100.0 * any_clear.sum() / n:.0f}%, blind {100.0 * blind.sum() / n:.1f}% (black). "
                    "Colour = owning camera (nearest that sees the cell). Red outline = blocked (real fixture heights). Grey = walkable.",
           fill=(255, 255, 255, 255))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    img.convert("RGB").save(args.out)
    print("saved", os.path.abspath(args.out))


if __name__ == "__main__":
    main()
