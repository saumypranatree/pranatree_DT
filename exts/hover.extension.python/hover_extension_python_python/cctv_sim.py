"""Simulated CCTV detections from ShopSim ground truth, plus the fusion (ownership) step.
Pure Python + numpy: no omni / pxr. See docs/LIVE_HEATMAP_DESIGN.md sections 2-4 (decisions final).

    ShopSim truth (metres) -> CctvSimulator.capture() -> Frame per camera (pixel boxes, like a real edge box)
                           -> CctvSimulator.deliver(t) (after latency)
                           -> Fusion.ingest(frame): box -> feet point -> floor metres (cctv_cam.pixel_to_floor)
                              -> keep only detections inside the camera's OWN region (cctv_layout.compute_ownership)

Everything here is SIMULATION. Every noise number is ASSUMED (design doc section 4) and lives in NoiseConfig below.
Not modelled: people hiding other people, motion blur, lens distortion, night, detector confusion with objects.
"""

import collections
import heapq
import math
from dataclasses import dataclass, field, replace
from typing import List, Optional, Tuple

import numpy as np

try:
    from . import cctv_cam, cctv_layout
except ImportError:  # imported as a top-level module (offline scripts / tests)
    import cctv_cam
    import cctv_layout

PERFECT = "PERFECT"
REALISTIC = "REALISTIC"
SEED = 11


# ======================================================================================================
# ASSUMED NOISE VALUES (design doc section 4 table) - to be replaced by measurements on real footage (phase 7).
# ======================================================================================================
@dataclass
class NoiseConfig:
    frame_dt_s: float = 0.2                # ASSUMED 5 fps
    fps: float = 5.0
    # position error: Gaussian on the floor position, sigma(d) = s0 + s1 * d^2 (d = ground distance to camera, m)
    pos_s0_m: float = 0.10                 # ASSUMED  -> 0.15 m @ 5 m, 0.30 @ 10 m, 0.90 @ 20 m
    pos_s1_m_per_m2: float = 0.002         # ASSUMED
    # misses (Bernoulli per person per frame per camera)
    miss_open: float = 0.05                # ASSUMED, feet fully visible
    miss_partial: float = 0.30             # ASSUMED, feet clipped by a fixture but a clear upper body is visible
    undetectable_visible_bottom_m: float = 1.4   # ASSUMED: lowest visible body point above this -> not detected at all
    # dropout: camera silent for 1-5 s (frame.dropped = True)
    dropouts_per_hour: float = 1.0         # ASSUMED
    dropout_s: Tuple[float, float] = (1.0, 5.0)  # ASSUMED
    # false positives: per camera; half at fixed hot spots, half anywhere; each lives a short time
    fp_per_min: float = 0.5                # ASSUMED
    fp_hotspot_share: float = 0.5          # ASSUMED
    fp_hotspots_per_camera: int = 2        # ASSUMED
    fp_hotspot_jitter_m: float = 0.15      # ASSUMED
    fp_life_s: Tuple[float, float] = (0.5, 2.0)  # ASSUMED
    fp_conf: Tuple[float, float] = (0.30, 0.60)  # ASSUMED
    # tracker
    id_switch_prob: float = 0.02           # ASSUMED per crossing (two people closer than crossing_dist_m)
    crossing_dist_m: float = 0.6           # ASSUMED
    track_mean_len_s: float = 20.0         # ASSUMED (fragmentation: track ends, a new id starts)
    track_lost_s: float = 1.0              # ASSUMED: not detected this long -> tracker forgets the person
    # transport
    latency_s: float = 1.0                 # ASSUMED, t_send - t_capture
    latency_jitter_s: float = 0.2          # ASSUMED (Gaussian sigma)
    # calibration drift (slow rotation) and jump events
    drift_deg_per_day: float = 0.1         # ASSUMED
    jump_deg: float = 0.5                  # ASSUMED size
    jumps_per_day: float = 1.0             # ASSUMED rate per camera (the design doc gives no rate)
    # confidence of true detections
    conf_mean: float = 0.90                # ASSUMED
    conf_sigma: float = 0.05               # ASSUMED
    integer_pixels: bool = True            # REALISTIC boxes are whole pixels (a real detector's output)


# ------------------------------------------------------------------ data model (design doc section 2)
@dataclass
class Detection:
    t: float                                # capture time
    track_id: int
    conf: float
    foot_quality: float                     # 1 = feet fully visible, 0 = only the head visible
    box: Tuple[float, float, float, float]  # x1, y1, x2, y2 pixels


@dataclass
class Frame:
    source_id: str
    t_capture: float
    t_send: float
    fps: float
    latency_ms: float
    calib_ver: int
    dropped: bool                           # True = "unknown" (camera silent); False + [] = "looked, nobody there"
    detections: List[Detection] = field(default_factory=list)
    # SIMULATOR-ONLY debug side channel (a real edge box has none; fusion never reads it):
    # track_id -> ground-truth customer id, or None for a false positive.
    debug_truth: dict = field(default_factory=dict)


def truth_from_shopsim(sim, units_per_m):
    """READ-ONLY ground truth: [(customer id, x_m, y_m)] sorted by id. Does not touch the sim."""
    return sorted((c.id, c.pos[0] / units_per_m, c.pos[1] / units_per_m) for c in sim.customers)


# ------------------------------------------------------------------ simulator
class _Cam:
    """One camera's simulator state."""

    def __init__(self, nominal, index, seed, cfg):
        self.nominal = nominal
        self.index = index
        self.rng = np.random.default_rng([seed, index])
        self.actual = nominal
        ang = self.rng.uniform(0, 2 * math.pi)
        self.drift_dir = (math.cos(ang), math.sin(ang))   # drift mixes yaw and pitch
        self.built = (0.0, 0.0)
        self.last_send = -1e18      # transport is FIFO per camera: latency jitter never reorders frames
        self.jump_yaw = 0.0         # accumulated jump events (deg)
        self.jump_pitch = 0.0
        self.dropout_until = -1.0
        self.tracks = {}            # gt id -> [track_id, last_seen_t]
        self.next_track = 1
        self.prev_pairs = set()
        self.fps_active = []        # [x, y, remaining_s, track_id, conf]
        self.hotspots = []
        self.cfg = cfg

    def new_track_id(self):
        self.next_track += 1
        return self.next_track - 1

    def random_floor_point(self):
        """Random floor point inside this camera's image, within range (via inverse homography)."""
        cam = self.nominal
        for _ in range(200):
            u = self.rng.uniform(0.1 * cam.w, 0.9 * cam.w)
            v = self.rng.uniform(0.3 * cam.h, 0.95 * cam.h)
            p = cam.pixel_to_floor(u, v)
            if p and cctv_layout.MIN_RANGE_M <= cam.ground_distance(*p) <= cctv_layout.MAX_RANGE_M:
                if cctv_layout.view_mask(cam, np.array([p[0]]), np.array([p[1]]))[0]:
                    return p
        return None

    def set_drift(self, dyaw, dpitch):
        if abs(dyaw - self.built[0]) + abs(dpitch - self.built[1]) > 1e-3:
            n = self.nominal
            self.actual = cctv_cam.VirtualCamera(n.pos[0], n.pos[1], n.pos[2], n.yaw_deg + dyaw, n.pitch_deg + dpitch,
                                                 n.w, n.h, n.hfov_deg, n.name)
            self.built = (dyaw, dpitch)


class CctvSimulator:
    """Turns ground-truth positions into per-camera Frames.

    capture(t, people): people = [(id, x_m, y_m)]; call it every cfg.frame_dt_s of simulated time. It queues one
    Frame per camera. deliver(t_now) returns the frames whose t_send <= t_now (oldest first).
    PERFECT: pinhole geometry only (people inside the image + range are detected exactly, track id = customer id,
    no latency, no noise, float pixels). REALISTIC: all NoiseConfig effects. Deterministic for a given seed."""

    def __init__(self, cameras, occluders, mode=REALISTIC, seed=SEED, cfg: Optional[NoiseConfig] = None,
                 bounds_m=None):
        if mode not in (PERFECT, REALISTIC):
            raise ValueError(mode)
        self.mode = mode
        self.cfg = cfg or NoiseConfig()
        self.cams = [_Cam(c, k, seed, self.cfg) for k, c in enumerate(cameras)]
        if bounds_m is None:   # occluder raster must cover every occluder and every camera, plus a margin
            xs = [o[2][0] for o in occluders] + [o[2][2] for o in occluders] + [c.pos[0] for c in cameras]
            ys = [o[2][1] for o in occluders] + [o[2][3] for o in occluders] + [c.pos[1] for c in cameras]
            bounds_m = (min(xs) - 5.0, min(ys) - 5.0, max(xs) + 5.0, max(ys) + 5.0)
        self.maps = cctv_layout.occluder_maps(occluders, bounds_m)
        self.stats = collections.Counter()
        self._queue = []          # heap of (t_send, seq, Frame)
        self._seq = 0
        if self.mode == REALISTIC:
            for cs in self.cams:
                for _ in range(self.cfg.fp_hotspots_per_camera):
                    p = cs.random_floor_point()
                    if p:
                        cs.hotspots.append(p)

    # ---- public
    def capture(self, t, people):
        people = sorted(people)
        ids = np.array([p[0] for p in people], dtype=int)
        X = np.array([p[1] for p in people], dtype=float)
        Y = np.array([p[2] for p in people], dtype=float)
        out = []
        for cs in self.cams:
            fr = self._camera_frame(cs, t, ids, X, Y)
            heapq.heappush(self._queue, (fr.t_send, self._seq, fr))
            self._seq += 1
            out.append(fr)
        return out

    def deliver(self, t_now):
        res = []
        while self._queue and self._queue[0][0] <= t_now + 1e-9:
            res.append(heapq.heappop(self._queue)[2])
        return res

    def inject_jump(self, cam_index, dyaw_deg=0.0, dpitch_deg=0.0):
        """Calibration jump event (camera bumped): the true camera rotates, the stored calibration does not."""
        cs = self.cams[cam_index]
        cs.jump_yaw += dyaw_deg
        cs.jump_pitch += dpitch_deg

    # ---- one camera, one instant
    def _camera_frame(self, cs, t, ids, X, Y):
        cfg, rng = self.cfg, cs.rng
        nom = cs.nominal
        perfect = self.mode == PERFECT
        if perfect:
            vis = cctv_layout.view_mask(nom, X, Y) if len(ids) else np.zeros(0, bool)
            dets, truth = [], {}
            for g, x, y in zip(ids[vis], X[vis], Y[vis]):
                box = nom.person_box(x, y)
                dets.append(Detection(t, int(g), 1.0, 1.0, box))
                truth[int(g)] = int(g)
            self.stats["visible_person_frames"] += int(vis.sum())
            return Frame(nom.name, t, t, cfg.fps, 0.0, 1, False, dets, truth)

        # ---- calibration drift / jump (the TRUE camera moves, the stored calibration `nom` does not)
        if rng.random() < cfg.jumps_per_day * cfg.frame_dt_s / 86400.0:
            j = cfg.jump_deg * rng.choice([-1.0, 1.0])
            if rng.random() < 0.5:
                cs.jump_yaw += j
            else:
                cs.jump_pitch += j
            self.stats["calibration_jumps"] += 1
        drift = cfg.drift_deg_per_day * t / 86400.0
        cs.set_drift(cs.jump_yaw + cs.drift_dir[0] * drift, cs.jump_pitch + cs.drift_dir[1] * drift)
        cam = cs.actual

        latency = max(0.05, rng.normal(cfg.latency_s, cfg.latency_jitter_s))
        t_send = max(t + latency, cs.last_send + 1e-3)
        cs.last_send = t_send
        latency = t_send - t

        # ---- dropout: camera silent for a while
        if t < cs.dropout_until:
            self.stats["dropout_frames"] += 1
            return Frame(nom.name, t, t_send, cfg.fps, latency * 1000.0, 1, True, [], {})
        if rng.random() < cfg.dropouts_per_hour * cfg.frame_dt_s / 3600.0:
            cs.dropout_until = t + rng.uniform(*cfg.dropout_s)
            self.stats["dropout_events"] += 1
            self.stats["dropout_frames"] += 1
            return Frame(nom.name, t, t_send, cfg.fps, latency * 1000.0, 1, True, [], {})

        dets, truth = [], {}
        # ---- tracker bookkeeping: forget people not detected for track_lost_s; fragmentation
        p_end = 1.0 - math.exp(-cfg.frame_dt_s / cfg.track_mean_len_s)
        for g in list(cs.tracks):
            tr = cs.tracks[g]
            if t - tr[1] > cfg.track_lost_s:
                del cs.tracks[g]
            elif rng.random() < p_end:
                del cs.tracks[g]
                self.stats["track_fragmentations"] += 1

        detected = []   # (gt id, x, y, box, foot_quality, conf)
        if len(ids):
            vis = cctv_layout.view_mask(cam, X, Y)
            idx = np.nonzero(vis)[0]
            self.stats["visible_person_frames"] += int(len(idx))
            if len(idx):
                h_vis = self._visible_bottom(cam, X[idx], Y[idx])
            for n, i in enumerate(idx):
                h = float(h_vis[n])
                if h > cfg.undetectable_visible_bottom_m:
                    self.stats["hidden_person_frames"] += 1
                    continue
                p_miss = cfg.miss_open if h <= 0.0 else cfg.miss_partial
                if rng.random() < p_miss:
                    self.stats["missed_person_frames"] += 1
                    self.stats["missed_open" if h <= 0.0 else "missed_partial"] += 1
                    continue
                d = float(cam.ground_distance(X[i], Y[i]))
                sigma = cfg.pos_s0_m + cfg.pos_s1_m_per_m2 * d * d
                x = X[i] + rng.normal(0.0, sigma)
                y = Y[i] + rng.normal(0.0, sigma)
                box = self._box(cam, x, y, h)
                if box is None:
                    continue
                q = 1.0 - min(h, cctv_cam.PERSON_HEIGHT_M) / cctv_cam.PERSON_HEIGHT_M
                conf = float(np.clip(rng.normal(cfg.conf_mean, cfg.conf_sigma) * (0.6 + 0.4 * q), 0.05, 1.0))
                detected.append((int(ids[i]), X[i], Y[i], box, q, conf))
                self.stats["open_person_frames" if h <= 0.0 else "partial_person_frames"] += 1

        # ---- id switches: two detected people that just came closer than crossing_dist_m may swap track ids
        pairs = set()
        for a in range(len(detected)):
            for b in range(a + 1, len(detected)):
                if math.hypot(detected[a][1] - detected[b][1], detected[a][2] - detected[b][2]) < cfg.crossing_dist_m:
                    pairs.add((detected[a][0], detected[b][0]))
        for ga, gb in sorted(pairs - cs.prev_pairs):
            ta, tb = cs.tracks.get(ga), cs.tracks.get(gb)
            self.stats["crossings"] += 1
            if ta and tb and rng.random() < cfg.id_switch_prob:
                ta[0], tb[0] = tb[0], ta[0]
                self.stats["id_switches"] += 1
        cs.prev_pairs = pairs

        for g, _, _, box, q, conf in detected:
            tr = cs.tracks.get(g)
            if tr is None:
                tr = cs.tracks[g] = [cs.new_track_id(), t]
            tr[1] = t
            if cfg.integer_pixels:
                box = tuple(float(round(v)) for v in box)
            dets.append(Detection(t, tr[0], conf, q, box))
            truth[tr[0]] = g

        # ---- false positives (short-lived ghosts)
        cs.fps_active = [f for f in cs.fps_active if f[2] - cfg.frame_dt_s > 0]
        for f in cs.fps_active:
            f[2] -= cfg.frame_dt_s
        if rng.random() < 1.0 - math.exp(-cfg.fp_per_min / 60.0 * cfg.frame_dt_s):
            if cs.hotspots and rng.random() < cfg.fp_hotspot_share:
                hx, hy = cs.hotspots[rng.integers(len(cs.hotspots))]
                p = (hx + rng.normal(0, cfg.fp_hotspot_jitter_m), hy + rng.normal(0, cfg.fp_hotspot_jitter_m))
            else:
                p = cs.random_floor_point()
            if p:
                cs.fps_active.append([p[0], p[1], rng.uniform(*cfg.fp_life_s), cs.new_track_id(),
                                      rng.uniform(*cfg.fp_conf)])
                self.stats["false_positive_events"] += 1
        for x, y, _, tid, conf in cs.fps_active:
            box = self._box(cam, x, y, 0.0)
            if box is None:
                continue
            if cfg.integer_pixels:
                box = tuple(float(round(v)) for v in box)
            dets.append(Detection(t, tid, conf, 1.0, box))
            truth[tid] = None
            self.stats["false_positive_frames"] += 1
        return Frame(nom.name, t, t_send, cfg.fps, latency * 1000.0, 1, False, dets, truth)

    # ---- geometry helpers
    def _visible_bottom(self, cam, X, Y):
        """Lowest body height (m) whose straight ray to the camera is free, per person (cctv_layout.visible_bottom)."""
        return cctv_layout.visible_bottom(cam.pos, X, Y, self.maps)

    @staticmethod
    def _box(cam, x, y, h_vis):
        """Pixel box of a person at (x, y) whose lowest visible point is h_vis m up: top = head, bottom = that point.
        The bottom-centre pixel therefore back-projects to the foot position scaled by H/(H-h) (design doc sec. 4)."""
        ub, vb, db = cam.project([x, y, h_vis])
        uh, vh, dh = cam.project([x, y, cctv_cam.PERSON_HEIGHT_M])
        if not (db[0] > cctv_cam.MIN_DEPTH_M and dh[0] > cctv_cam.MIN_DEPTH_M):
            return None
        half = 0.5 * cctv_cam.PERSON_SHOULDER_M * cam.f / db[0]
        return (float(ub[0] - half), float(vh[0]), float(ub[0] + half), float(vb[0]))


# ------------------------------------------------------------------ fusion (ownership)
@dataclass
class FusedPoint:
    x: float
    y: float
    camera: int
    conf: float
    t_capture: float
    track_id: int


HOLD_S = 2.0      # design doc: hold last state 2 s ...
FADE_S = 3.0      # ... fade over 3 s, then "offline" (never shown as empty)


class Fusion:
    """Back-projects detections with the NOMINAL calibration (what a real chain knows) and keeps only those whose
    floor point lies in the owning camera's region. No re-identification: nothing links people across cameras.

    OWNERSHIP RULE: owner[i, j] from cctv_layout.compute_ownership (nearest seeing camera, clear feet view preferred).
    A detection from camera k is kept iff the cell under its floor point is owned by k. Points in a cell nobody
    owns, or owned by another camera, are dropped and counted (stats). At region seams a person may therefore be
    missed or (with position noise) counted by neighbours - that under-/over-count is measured by the accuracy report.

    STATE per camera: 'live' = last frame arrived <= 2 s ago and was not dropped; otherwise 'holding' (weight 1) for
    HOLD_S after the last good frame, 'fading' (weight 1 -> 0) for FADE_S, then 'offline' (weight 0, shown grey)."""

    def __init__(self, cameras, owner, grid_b_m, cell_m):
        self.cams = list(cameras)
        self.idx = {c.name: k for k, c in enumerate(self.cams)}
        self.owner = owner
        self.b = grid_b_m                  # (x0, y0) metres of cell (0, 0)
        self.cell = cell_m
        self.stats = collections.Counter()
        self.state = [dict(points=[], last_arrival=None, last_good=None, last_capture=-1e18, dropped=False,
                           frames=0) for _ in self.cams]

    def ingest(self, frame):
        """Back-project and filter one frame. Returns [(Detection, FusedPoint or None, reason)] with reason one of
        'accepted', 'no_floor_hit', 'no_owner', 'other_owner' (for the accuracy report; [] for dropped / stale)."""
        results = []
        k = self.idx[frame.source_id]
        st = self.state[k]
        if frame.t_capture < st["last_capture"]:
            self.stats["out_of_order_frames"] += 1
            return results
        st["last_capture"] = frame.t_capture
        st["last_arrival"] = frame.t_send
        st["frames"] += 1
        if frame.dropped:
            st["dropped"] = True
            self.stats["dropped_frames"] += 1
            return results
        st["dropped"] = False
        st["last_good"] = frame.t_send
        pts = []
        for d in frame.detections:
            p = self.cams[k].box_to_floor(d.box)
            if p is None:
                self.stats["no_floor_hit"] += 1
                results.append((d, None, "no_floor_hit"))
                continue
            i = int(math.floor((p[0] - self.b[0]) / self.cell))
            j = int(math.floor((p[1] - self.b[1]) / self.cell))
            if not (0 <= i < self.owner.shape[0] and 0 <= j < self.owner.shape[1]) or self.owner[i, j] < 0:
                self.stats["ignored_no_owner"] += 1
                results.append((d, None, "no_owner"))
                continue
            if self.owner[i, j] != k:
                self.stats["ignored_other_owner"] += 1
                results.append((d, None, "other_owner"))
                continue
            self.stats["accepted"] += 1
            fp = FusedPoint(p[0], p[1], k, d.conf, frame.t_capture, d.track_id)
            pts.append(fp)
            results.append((d, fp, "accepted"))
        st["points"] = pts
        return results

    def camera_state(self, k, t_now):
        """-> ('live'|'holding'|'fading'|'offline', weight)."""
        st = self.state[k]
        if st["last_good"] is None:
            return "offline", 0.0
        if not st["dropped"] and t_now - st["last_arrival"] <= HOLD_S:
            return "live", 1.0
        age = t_now - st["last_good"]
        if age <= HOLD_S:
            return "holding", 1.0
        if age <= HOLD_S + FADE_S:
            return "fading", (HOLD_S + FADE_S - age) / FADE_S
        return "offline", 0.0

    def points(self, t_now):
        """[(FusedPoint, weight)] of every camera that is not offline."""
        out = []
        for k, st in enumerate(self.state):
            _, w = self.camera_state(k, t_now)
            if w > 0:
                out += [(p, w) for p in st["points"]]
        return out
