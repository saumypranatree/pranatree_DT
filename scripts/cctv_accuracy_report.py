"""Accuracy of the SIMULATED CCTV chain against ShopSim ground truth (phase 2). No Isaac Sim needed.

    ./scripts/kit_python.sh scripts/cctv_accuracy_report.py [--minutes 30] [--prewarm 600] [--no-ablation]

Runs ShopSim once (after a prewarm), records the true positions every 0.2 s, then replays the SAME truth through
CctvSimulator + Fusion in PERFECT and REALISTIC mode (and, unless --no-ablation, REALISTIC with one noise source
switched off at a time). Writes docs/live_heat_cameras/accuracy_report.md and accuracy_report.png.
Needs the stage once (paths.py; legacy fallback) and data/cctv_occluders.json (written by preview_cctv_cameras.py).
ALL NOISE VALUES ARE ASSUMED; the numbers say how the simulated chain behaves, not how a real camera would.
"""

import argparse
import collections
import json
import math
import os
import sys
import time
from dataclasses import replace

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "exts", "hover.extension.python", "hover_extension_python_python"))

import cctv_layout  # noqa: E402
import cctv_sim  # noqa: E402
import numpy as np  # noqa: E402
import paths  # noqa: E402
import store_layout  # noqa: E402
import store_sim  # noqa: E402
from pxr import Usd  # noqa: E402

DT = 0.2
LANE_HALF_WIDTH_M = 0.6          # ASSUMED lane polygon: bounding box of the queue slot points padded by 0.6 m (~1.2 m wide)
WARMUP_S = 10.0                  # skip the first seconds of a replay (cameras have no frames yet)
MEDIAN_FRAMES = 5                # queue count = median of the last 5 frames (design doc section 4)
TARGET = 90.0                    # owner's target: % of time within +-1 person (REALISTIC)


def build_world(args):
    stage = Usd.Stage.Open(args.stage)
    with open(args.data, "r", encoding="utf-8") as f:
        data = json.load(f)
    lay = store_layout.read_layout(stage, data, log=lambda m: None)
    sim = store_sim.ShopSim(lay.grid, lay.destinations, lay.checkouts, zone_weights=lay.zone_weights)
    sim.prewarm(args.prewarm)
    u = lay.units_per_m
    # polygons in metres: zones = destination rect + ACCESS_REACH_M; lanes = slot points bbox +- LANE_HALF_WIDTH_M
    zones = []
    for d in lay.destinations:
        r = [v / u for v in d.rect]
        reach = store_sim.ACCESS_REACH_M
        zones.append((d.name, d.zone, (r[0] - reach, r[1] - reach, r[2] + reach, r[3] + reach)))
    lanes = []
    for c in sim.checkouts:
        xs = [p[0] / u for p in c.slot_points]
        ys = [p[1] / u for p in c.slot_points]
        lanes.append((c.label, (min(xs) - LANE_HALF_WIDTH_M, min(ys) - LANE_HALF_WIDTH_M,
                                max(xs) + LANE_HALF_WIDTH_M, max(ys) + LANE_HALF_WIDTH_M), c))
    steps = int(args.minutes * 60 / DT)
    truth = []
    for _ in range(steps):
        sim.step(DT)
        truth.append((sim.sim_time, cctv_sim.truth_from_shopsim(sim, u), {l[0]: len(l[2].queue) for l in lanes}))
    return lay, zones, lanes, truth


def in_rect(x, y, r):
    return (x >= r[0]) & (x <= r[2]) & (y >= r[1]) & (y <= r[3])


def replay(lay, zones, lanes, truth, cams, occ, owner, mode, cfg=None, occluders=None):
    """Replay the recorded truth through the chain. Returns a dict of raw per-step / per-person results."""
    sim = cctv_sim.CctvSimulator(cams, occ if occluders is None else occluders, mode, cfg=cfg)
    g = lay.grid
    fu = cctv_sim.Fusion(cams, owner, (g.b[0] / 100.0, g.b[1] / 100.0), g.cell / 100.0)
    res = collections.defaultdict(list)
    by_step = {}
    step_of = lambda t: int(round(t / DT))            # noqa: E731
    first_t = truth[0][0]
    truth_at = {step_of(t): (people, q) for t, people, q in truth}
    recs = collections.defaultdict(dict)              # step -> cam -> (dropped, detected gts, accepted gts)
    lane_hist = {l[0]: collections.deque(maxlen=MEDIAN_FRAMES) for l in lanes}
    pos_err = []                                      # (ground distance m, error m)
    for t, people, logical in truth:
        sim.capture(t, people)
        for fr in sim.deliver(t):
            out = fu.ingest(fr)
            gts = {fr.debug_truth.get(d.track_id) for d, _, _ in out}
            acc = collections.Counter(fr.debug_truth.get(d.track_id) for d, fp, why in out if why == "accepted")
            recs[step_of(fr.t_capture)][fr.source_id] = (fr.dropped, {fr.debug_truth.get(d.track_id) for d in fr.detections}, acc)
            tp = {i: (x, y) for i, x, y in truth_at[step_of(fr.t_capture)][0]}
            cam = cams[fu.idx[fr.source_id]]
            for d, fp, why in out:
                gt = fr.debug_truth.get(d.track_id)
                if why == "accepted" and gt is not None:
                    pos_err.append((float(cam.ground_distance(*tp[gt])), math.hypot(fp.x - tp[gt][0], fp.y - tp[gt][1])))
        if t - first_t < WARMUP_S:
            continue
        pts = fu.points(t)
        w = np.array([p[1] for p in pts])
        px = np.array([p[0].x for p in pts])
        py = np.array([p[0].y for p in pts])
        tx = np.array([p[1] for p in people])
        ty = np.array([p[2] for p in people])
        res["total"].append((len(people), float(w.sum()) if len(w) else 0.0))
        covered = owner[np.clip(((tx - g.b[0] / 100.0) / (g.cell / 100.0)).astype(int), 0, owner.shape[0] - 1),
                        np.clip(((ty - g.b[1] / 100.0) / (g.cell / 100.0)).astype(int), 0, owner.shape[1] - 1)] >= 0
        res["covered_total"].append((int(covered.sum()), float(w.sum()) if len(w) else 0.0))
        for name, zone, r in zones:
            res["zone:" + zone + ":" + name].append((int(in_rect(tx, ty, r).sum()),
                                                     float(w[in_rect(px, py, r)].sum()) if len(w) else 0.0))
        for label, r, _ in lanes:
            rep = float(w[in_rect(px, py, r)].sum()) if len(w) else 0.0
            lane_hist[label].append(rep)
            res["lane:" + label].append((int(in_rect(tx, ty, r).sum()), float(np.median(lane_hist[label])),
                                         logical[label]))
    # per-person capture attribution (independent of latency)
    cats = collections.Counter()
    for t, people, _ in truth:
        if t - first_t < WARMUP_S:
            continue
        s = step_of(t)
        for gid, x, y in people:
            i = min(max(int((x - g.b[0] / 100.0) / (g.cell / 100.0)), 0), owner.shape[0] - 1)
            j = min(max(int((y - g.b[1] / 100.0) / (g.cell / 100.0)), 0), owner.shape[1] - 1)
            o = owner[i, j]
            cats["person_frames"] += 1
            if o < 0:
                cats["blind_cell"] += 1
                continue
            name = cams[o].name
            cam_recs = recs.get(s, {})
            if name not in cam_recs:
                cats["owner_frame_not_delivered"] += 1
                continue
            dropped, detected, _ = cam_recs[name]
            n_acc = sum(r[2].get(gid, 0) for r in cam_recs.values())
            if n_acc >= 2:
                cats["duplicate_counted"] += 1
            elif n_acc == 1:
                cats["counted_once"] += 1
            elif dropped:
                cats["lost_owner_camera_dropped"] += 1
            elif any(gid in r[1] for r in cam_recs.values() if r is not cam_recs[name]) and gid not in detected:
                cats["lost_seam_other_camera_saw_outside_its_region"] += 1
            elif gid in detected:
                cats["lost_seam_owner_saw_but_point_left_region"] += 1
            else:
                cats["lost_owner_did_not_detect_miss_or_hidden"] += 1
    fp_acc = sum(1 for rec in recs.values() for _, (_, _, acc) in rec.items() for k in acc if k is None for _ in range(acc[k]))
    cats["false_positives_accepted"] = fp_acc
    return dict(res=res, cats=cats, pos_err=np.array(pos_err) if pos_err else np.zeros((0, 2)), fusion=dict(fu.stats),
                sim=dict(sim.stats), frames=len(truth))


# ------------------------------------------------------------------ summaries
def pct_within(pairs, tol=1.0, nonempty=False):
    a = np.array(pairs, dtype=float)
    truth_, rep = a[:, 0], a[:, 1]
    m = truth_ > 0 if nonempty else np.ones(len(a), bool)
    if not m.any():
        return float("nan")
    return 100.0 * float((np.abs(np.round(rep[m]) - truth_[m]) <= tol).mean())


def lane_table(r, lanes):
    rows = []
    for label, _, _ in lanes:
        a = np.array(r["res"]["lane:" + label], dtype=float)
        truth_, rep, logical = a[:, 0], np.round(a[:, 1]), a[:, 2]
        rows.append(dict(lane=label, within1=100.0 * float((np.abs(rep - truth_) <= 1).mean()),
                         within1_busy=100.0 * float((np.abs(rep - truth_)[truth_ > 0] <= 1).mean()) if (truth_ > 0).any() else float("nan"),
                         within0=100.0 * float((rep == truth_).mean()), mae=float(np.abs(rep - truth_).mean()),
                         bias=float((rep - truth_).mean()), mean_truth=float(truth_.mean()),
                         busy_share=100.0 * float((truth_ > 0).mean()), logical_mean=float(logical.mean()),
                         within1_logical=100.0 * float((np.abs(rep - logical) <= 1).mean())))
    return rows


def zone_table(r, zones):
    by = collections.defaultdict(list)
    for name, zone, _ in zones:
        a = np.array(r["res"]["zone:" + zone + ":" + name], dtype=float)
        by[zone].append((name, 100.0 * float((np.abs(np.round(a[:, 1]) - a[:, 0]) <= 1).mean()), float(a[:, 0].mean()),
                         float((a[:, 1] - a[:, 0]).mean())))
    rows = []
    for zone, items in sorted(by.items()):
        w = [x[1] for x in items]
        worst = min(items, key=lambda x: x[1])
        rows.append((zone, len(items), float(np.mean(w)), worst[0], worst[1], float(np.mean([x[3] for x in items]))))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default=paths.default_stage())
    ap.add_argument("--data", default=paths.default_data_file())
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--prewarm", type=float, default=600.0)
    ap.add_argument("--no-ablation", action="store_true")
    ap.add_argument("--out", default=os.path.join(REPO, "docs", "live_heat_cameras", "accuracy_report.md"))
    args = ap.parse_args()
    occ = cctv_layout.load_occluders()
    if not occ:
        sys.exit("data/cctv_occluders.json missing - run scripts/preview_cctv_cameras.py once (needs the stage)")
    t0 = time.time()
    lay, zones, lanes, truth = build_world(args)
    print(f"ShopSim {args.prewarm:.0f}s prewarm + {args.minutes:.0f} min recorded in {time.time() - t0:.0f}s; "
          f"stage {args.stage}", flush=True)
    cams = cctv_layout.make_cameras()
    g = lay.grid
    maps = cctv_layout.occluder_maps(occ, tuple(v / 100.0 for v in g.b))
    owner = cctv_layout.compute_ownership(cams, g, maps)
    cfg = cctv_sim.NoiseConfig()
    variants = [("PERFECT", cctv_sim.PERFECT, None, None), ("REALISTIC", cctv_sim.REALISTIC, cfg, None)]
    if not args.no_ablation:
        variants += [
            ("REALISTIC, no position noise", cctv_sim.REALISTIC, replace(cfg, pos_s0_m=0.0, pos_s1_m_per_m2=0.0), None),
            ("REALISTIC, no random misses", cctv_sim.REALISTIC, replace(cfg, miss_open=0.0, miss_partial=0.0), None),
            ("REALISTIC, no false positives", cctv_sim.REALISTIC, replace(cfg, fp_per_min=0.0), None),
            ("REALISTIC, no dropouts", cctv_sim.REALISTIC, replace(cfg, dropouts_per_hour=0.0), None),
            ("REALISTIC, no latency", cctv_sim.REALISTIC, replace(cfg, latency_s=0.0, latency_jitter_s=0.0), None),
            ("REALISTIC, no occlusion (no fixtures)", cctv_sim.REALISTIC, cfg, []),
        ]
    results = {}
    for name, mode, c, occl in variants:
        t0 = time.time()
        results[name] = replay(lay, zones, lanes, truth, cams, occ, owner, mode, c, occl)
        print(f"  replayed {name} in {time.time() - t0:.0f}s", flush=True)
    write_report(args, lay, zones, lanes, truth, cams, owner, results)


def write_report(args, lay, zones, lanes, truth, cams, owner, results):
    n_steps = len(truth)
    L = []
    P = L.append
    P("# CCTV chain accuracy report (SIMULATED)\n")
    P(f"Generated by `scripts/cctv_accuracy_report.py`. ShopSim: {args.prewarm:.0f} s prewarm, then {args.minutes:.0f} min "
      f"({n_steps} steps of {DT} s), {cctv_layout.make_cameras().__len__()} virtual cameras, stage `{args.stage}`.")
    P("\n**Everything here is simulation. ALL noise values (cctv_sim.NoiseConfig) are ASSUMED, the camera specs are ASSUMED, "
      "occlusion uses real fixture bounding boxes but NOT people hiding people. These numbers describe how the simulated "
      "chain behaves; they do NOT predict a real installation. Constants were not tuned to hit the target.**\n")
    P("Population: ShopSim keeps a constant number of customers in the store, so 'total in store' truth never changes "
      "(30). Counts are evaluated every 0.2 s after a 10 s warm-up; consecutive samples are strongly correlated, so "
      "percentages have wide effective error bars (a 30-minute run is ONE realisation, not a confidence interval).\n")

    P("## 1. Total people in store (fused count vs truth)\n")
    P("| mode | mean truth | mean reported | bias | within +-1 | within +-2 | within +-3 | truth in covered floor only: within +-1 |")
    P("|---|---|---|---|---|---|---|---|")
    for name, r in results.items():
        a = np.array(r["res"]["total"])
        c = np.array(r["res"]["covered_total"])
        d = np.abs(np.round(a[:, 1]) - a[:, 0])
        P(f"| {name} | {a[:, 0].mean():.1f} | {a[:, 1].mean():.1f} | {(a[:, 1] - a[:, 0]).mean():+.2f} | "
          f"{100 * (d <= 1).mean():.0f}% | {100 * (d <= 2).mean():.0f}% | {100 * (d <= 3).mean():.0f}% | "
          f"{pct_within(c):.0f}% |")

    P("\n## 2. Queue per open lane (median of the last 5 frames vs people truly standing in the lane polygon)\n")
    P("Lane polygon = bounding box of the lane's queue slot points padded by 0.6 m (ASSUMED). Truth = customers whose "
      "TRUE position is inside it. 'busy' = samples with at least one person in the lane (an empty lane is trivially "
      "easy). Target (owner, ASSUMED): within +-1 person 90 % of the time in REALISTIC.\n")
    verdict = {}
    for name, r in results.items():
        P(f"### {name}\n")
        P("| lane | within +-1 | within +-1 (busy samples) | exact | mean abs error | bias | mean truth | lane busy share | "
          "within +-1 of the LOGICAL queue length |")
        P("|---|---|---|---|---|---|---|---|---|")
        rows = lane_table(r, lanes)
        for t in rows:
            P(f"| {t['lane']} | {t['within1']:.1f}% | {t['within1_busy']:.1f}% | {t['within0']:.1f}% | {t['mae']:.2f} | "
              f"{t['bias']:+.2f} | {t['mean_truth']:.2f} | {t['busy_share']:.0f}% | {t['within1_logical']:.1f}% |")
        verdict[name] = rows
        P("")
    P("### Target check (REALISTIC, owner target 90 % within +-1)\n")
    for t in verdict["REALISTIC"]:
        ok = "MET" if t["within1"] >= TARGET else "NOT MET"
        okb = "met" if t["within1_busy"] >= TARGET else "not met"
        P(f"- {t['lane']}: {t['within1']:.1f}% all samples -> **{ok}**; on busy samples only {t['within1_busy']:.1f}% ({okb}).")

    P("\n## 3. Zone occupancy (destination rectangle + 1.2 m reach), REALISTIC vs PERFECT\n")
    P("Mean over the zones of each kind of the % of time the reported count is within +-1 of truth (66 zones; truth "
      "counts people whose true position is inside the rectangle).\n")
    P("| zone kind | zones | PERFECT mean within +-1 | REALISTIC mean within +-1 | worst REALISTIC zone | its within +-1 | REALISTIC mean bias |")
    P("|---|---|---|---|---|---|---|")
    zp = {z[0]: z for z in zone_table(results["PERFECT"], zones)}
    for z in zone_table(results["REALISTIC"], zones):
        P(f"| {z[0]} | {z[1]} | {zp[z[0]][2]:.1f}% | {z[2]:.1f}% | {z[3]} | {z[4]:.1f}% | {z[5]:+.2f} |")

    P("\n## 4. Position error of accepted detections (fused point vs truth at capture time)\n")
    P("| mode | n | mean m | median m | p95 m | by ground distance to the camera (mean m): 0-5 / 5-10 / 10-15 / 15-18 m |")
    P("|---|---|---|---|---|---|")
    for name in ("PERFECT", "REALISTIC"):
        e = results[name]["pos_err"]
        bins = []
        for lo, hi in ((0, 5), (5, 10), (10, 15), (15, 18.01)):
            m = (e[:, 0] >= lo) & (e[:, 0] < hi)
            bins.append(f"{e[m, 1].mean():.2f}" if m.any() else "-")
        P(f"| {name} | {len(e)} | {e[:, 1].mean():.3f} | {np.median(e[:, 1]):.3f} | {np.percentile(e[:, 1], 95):.2f} | "
          f"{' / '.join(bins)} |")

    P("\n## 5. Where a true person goes in the chain (per person per 0.2 s capture; owner camera = region owner)\n")
    P("| outcome | PERFECT | REALISTIC |")
    P("|---|---|---|")
    keys = ["person_frames", "blind_cell", "counted_once", "duplicate_counted", "lost_owner_camera_dropped",
            "lost_owner_did_not_detect_miss_or_hidden", "lost_seam_owner_saw_but_point_left_region",
            "lost_seam_other_camera_saw_outside_its_region", "owner_frame_not_delivered", "false_positives_accepted"]
    for k in keys:
        cells = []
        for name in ("PERFECT", "REALISTIC"):
            c = results[name]["cats"]
            tot = c["person_frames"] or 1
            cells.append(f"{c[k]} ({100.0 * c[k] / tot:.2f}%)" if k != "person_frames" else f"{c[k]}")
        P(f"| {k} | {cells[0]} | {cells[1]} |")
    P("\n'lost_owner_did_not_detect_miss_or_hidden' = misses + feet/head hidden behind fixtures (undetectable below the "
      "1.4 m visible-bottom threshold, ASSUMED). 'lost_seam_*' = under-count at region seams: a camera detected the "
      "person but the back-projected (noisy / occlusion-shifted) point fell outside that camera's own region and was "
      "ignored. 'duplicate_counted' = two cameras both kept the same person (over-count at a seam). "
      "'false_positives_accepted' counts ghost detections that survived fusion (per frame).\n")
    f = results["REALISTIC"]["fusion"]
    P(f"Fusion debug counters (REALISTIC): {json.dumps(f)}\n")
    P(f"Simulator counters (REALISTIC): {json.dumps(results['REALISTIC']['sim'])}\n")

    if len(results) > 2:
        P("## 6. Which noise source drives the lane result? (ablation: REALISTIC with one source off)\n")
        P("Same truth, same seed. % of time within +-1 person per lane (all samples / busy samples).\n")
        names = [t["lane"] for t in verdict["REALISTIC"]]
        P("| variant | " + " | ".join(names) + " | total in store within +-1 |")
        P("|---|" + "---|" * (len(names) + 1))
        for name, rows in verdict.items():
            if name == "PERFECT":
                pass
            a = np.array(results[name]["res"]["total"])
            tot = 100 * (np.abs(np.round(a[:, 1]) - a[:, 0]) <= 1).mean()
            P(f"| {name} | " + " | ".join(f"{t['within1']:.0f}% / {t['within1_busy']:.0f}%" for t in rows) + f" | {tot:.0f}% |")
    P("\n## 7. What these numbers mean and do NOT mean\n")
    P("- They measure the geometry + fusion + the ASSUMED noise models against ShopSim truth. If a noise value changes, so do they.")
    P("- Shoppers hiding each other, carts, baskets, lens distortion, motion blur, detector confusion and night are not simulated; "
      "real queue counts will be worse where people stand close together.")
    P("- Truth is the simulator's point position of each customer; a person standing exactly on a polygon edge can flip in/out.")
    P("- Latency (1 s) means the reported count is compared with the truth NOW, so fast changes count as errors.")
    P("- One 30-minute run is one sample path; no confidence intervals are given.")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print("wrote", args.out)

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 3, figsize=(15, 4.2))
        a = np.array(results["REALISTIC"]["res"]["total"])
        p = np.array(results["PERFECT"]["res"]["total"])
        tt = np.arange(len(a)) * DT / 60.0
        ax[0].plot(tt, a[:, 0], label="truth", color="black")
        ax[0].plot(tt, p[:, 1], label="PERFECT", color="tab:green", lw=0.8)
        ax[0].plot(tt, a[:, 1], label="REALISTIC", color="tab:red", lw=0.8)
        ax[0].set_title("People in store (SIMULATED, ASSUMED noise)")
        ax[0].set_xlabel("minutes")
        ax[0].legend()
        e = results["REALISTIC"]["pos_err"]
        edges = np.arange(0, 19, 2.0)
        mean = [e[(e[:, 0] >= lo) & (e[:, 0] < lo + 2), 1].mean() if ((e[:, 0] >= lo) & (e[:, 0] < lo + 2)).any() else np.nan for lo in edges[:-1]]
        ax[1].bar(edges[:-1] + 1, mean, width=1.8, color="tab:red")
        ax[1].set_title("REALISTIC position error vs distance (m)")
        ax[1].set_xlabel("ground distance to camera (m)")
        rows = {n: lane_table(r, lanes) for n, r in results.items()}
        labels = [t["lane"] for t in rows["REALISTIC"]]
        x = np.arange(len(labels))
        for k, (n, col) in enumerate((("PERFECT", "tab:green"), ("REALISTIC", "tab:red"))):
            ax[2].bar(x + (k - 0.5) * 0.35, [t["within1"] for t in rows[n]], width=0.35, label=n, color=col)
        ax[2].axhline(TARGET, color="black", ls="--", label="target 90 %")
        ax[2].set_xticks(x)
        ax[2].set_xticklabels(labels)
        ax[2].set_ylim(0, 105)
        ax[2].set_title("Queue within +-1 person (% of time)")
        ax[2].legend()
        fig.suptitle("SIMULATION - all noise values ASSUMED", color="darkred")
        fig.tight_layout()
        png = os.path.splitext(args.out)[0] + ".png"
        fig.savefig(png, dpi=110)
        print("wrote", png)
    except Exception as exc:  # noqa: BLE001
        print("chart skipped:", exc)


if __name__ == "__main__":
    main()
