"""Unit tests for cctv_sim.py / cctv_layout.py (numpy only, no stage, no Isaac Sim).

Statistical tests use a FIXED seed; the tolerance of each is stated in its docstring (about 3 standard errors).
Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import copy
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import cctv_cam  # noqa: E402
import cctv_layout  # noqa: E402
import cctv_sim  # noqa: E402
from cctv_sim import CctvSimulator, Fusion, NoiseConfig, PERFECT, REALISTIC  # noqa: E402


class FakeGrid:
    """Just what compute_ownership needs: cell centres in stage cm, 0.5 m cells, x -5..25 m, y -15..15 m."""

    def __init__(self, x0=-5.0, y0=-15.0, nx=60, ny=60, cell=0.5):
        self.x0, self.y0, self.cell = x0, y0, cell
        ca = (x0 + (np.arange(nx) + 0.5) * cell) * 100.0
        cb = (y0 + (np.arange(ny) + 0.5) * cell) * 100.0
        self.ga, self.gb = np.meshgrid(ca, cb, indexing="ij")


def quiet(**kw):
    """NoiseConfig with every noise source off except what the test sets."""
    base = dict(pos_s0_m=0.0, pos_s1_m_per_m2=0.0, miss_open=0.0, miss_partial=0.0, dropouts_per_hour=0.0,
                fp_per_min=0.0, id_switch_prob=0.0, track_mean_len_s=1e12, latency_s=0.0, latency_jitter_s=0.0,
                drift_deg_per_day=0.0, jumps_per_day=0.0, integer_pixels=False)
    base.update(kw)
    return NoiseConfig(**base)


def cam_a():
    return cctv_cam.VirtualCamera(0, 0, 4.5, 0, 30, name="A")


def run(sim, people, seconds, t0=0.0, dt=0.2):
    frames = []
    for k in range(int(round(seconds / dt))):
        frames += sim.capture(t0 + k * dt, people)
    return frames


class PerfectTest(unittest.TestCase):
    def test_ground_truth_within_1cm_for_visible_people(self):
        cams = [cam_a(), cctv_cam.VirtualCamera(20, 0, 4.5, 180, 30, name="B")]
        grid = FakeGrid()
        maps_empty = []
        owner = cctv_layout.compute_ownership(cams, grid, cctv_layout.occluder_maps(maps_empty, (-10, -20, 30, 20)))
        sim = CctvSimulator(cams, maps_empty, PERFECT)
        fu = Fusion(cams, owner, (grid.x0, grid.y0), grid.cell)
        rng = np.random.default_rng(5)
        people = [(i, float(rng.uniform(2, 18)), float(rng.uniform(-8, 8))) for i in range(40)]
        for fr in sim.capture(0.0, people):
            fu.ingest(fr)
        pts = fu.points(0.0)
        truth = {i: (x, y) for i, x, y in people}
        self.assertGreater(len(pts), 20)
        for p, w in pts:
            gx, gy = truth[p.track_id]       # PERFECT: track id = customer id
            self.assertLess(math.hypot(p.x - gx, p.y - gy), 0.01)
        self.assertEqual(len({p.track_id for p, _ in pts}), len(pts))   # nobody counted twice

    def test_invisible_people_not_reported(self):
        cam = cam_a()
        sim = CctvSimulator([cam], [], PERFECT)
        fr = sim.capture(0.0, [(1, -10.0, 0.0), (2, 10.0, 0.0), (3, 10.0, 40.0)])[0]   # behind / ahead / far side
        self.assertEqual([d.track_id for d in fr.detections], [2])
        self.assertEqual((fr.t_send, fr.latency_ms, fr.dropped), (0.0, 0.0, False))


class NoiseStatsTest(unittest.TestCase):
    def test_position_sigma_vs_distance(self):
        """Fixed seed, 600 frames per distance (1200 samples): measured std within +-12 % of s0 + s1 d^2
        (standard error of a std from 1200 samples is ~2 %)."""
        cfg = quiet(pos_s0_m=0.10, pos_s1_m_per_m2=0.002)
        for d in (5.0, 10.0, 15.0):
            cam = cam_a()
            sim = CctvSimulator([cam], [], REALISTIC, seed=3, cfg=cfg)
            errs = []
            for fr in run(sim, [(1, d, 0.0)], 120.0):
                for det in fr.detections:
                    p = cam.box_to_floor(det.box)
                    errs += [p[0] - d, p[1] - 0.0]
            sigma = 0.10 + 0.002 * d * d
            self.assertGreater(len(errs), 1000)
            self.assertAlmostEqual(float(np.std(errs)) / sigma, 1.0, delta=0.12, msg=f"d={d}")
            self.assertLess(abs(float(np.mean(errs))), 0.12 * sigma + 0.01)   # unbiased on open floor

    def test_miss_rates_open_and_partial(self):
        """4000 frames: detection rate within +-0.012 of 0.95 (open, 3.4 sd = 0.012) and +-0.03 of 0.70 (partial).
        Partial = a 1.0 m high fixture hides the feet; the fused foot is pushed OUTWARD by H/(H-h) (design doc)."""
        cfg = quiet(miss_open=0.05, miss_partial=0.30)
        cam = cam_a()
        sim = CctvSimulator([cam], [], REALISTIC, seed=4, cfg=cfg)
        fr = run(sim, [(1, 10.0, 0.0)], 800.0)
        self.assertAlmostEqual(sum(1 for f in fr if f.detections) / len(fr), 0.95, delta=0.012)

        shelf = [("s", "shelf", (8.5, -2.0, 9.0, 2.0), 0.0, 1.0)]
        sim = CctvSimulator([cam], shelf, REALISTIC, seed=4, cfg=cfg)
        fr = run(sim, [(1, 10.0, 0.0)], 800.0)
        hit = [f for f in fr if f.detections]
        self.assertAlmostEqual(len(hit) / len(fr), 0.70, delta=0.03)
        xs = [cam.box_to_floor(f.detections[0].box)[0] for f in hit]
        self.assertGreater(np.mean(xs), 10.8)          # pushed beyond 10 m ( 10*4.5/(4.5-h) with h ~0.5 -> 11.25 )
        self.assertLess(np.mean(xs), 12.2)

    def test_fully_hidden_person_never_detected(self):
        wall = [("w", "shelf", (8.5, -2.0, 9.0, 2.0), 0.0, 2.6)]
        sim = CctvSimulator([cam_a()], wall, REALISTIC, seed=1, cfg=quiet())
        fr = run(sim, [(1, 10.0, 0.0)], 20.0)
        self.assertTrue(all(not f.detections for f in fr))
        self.assertTrue(all(not f.dropped for f in fr))

    def test_dropout_rate_and_duration(self):
        """Test-only rate 60/h over 2 h with no people: expected events ~ 7200 / (60 + 3) = 114, accept +-25 %;
        every dropped run lasts 1..5 s (5..25 frames +-1) and carries no detections."""
        cfg = quiet(dropouts_per_hour=60.0)
        sim = CctvSimulator([cam_a()], [], REALISTIC, seed=2, cfg=cfg)
        fr = run(sim, [], 7200.0)
        runs, cur = [], 0
        for f in fr:
            if f.dropped:
                cur += 1
                self.assertEqual(f.detections, [])
            elif cur:
                runs.append(cur)
                cur = 0
        self.assertAlmostEqual(len(runs), 114, delta=0.25 * 114)
        self.assertGreaterEqual(min(runs), 4)
        self.assertLessEqual(max(runs), 27)
        self.assertEqual(sim.stats["dropout_events"], len(runs))

    def test_false_positive_rate(self):
        """6 h, default 0.5 / min / camera, no people: expected 180 events (sd ~13), accept +-25 %; ghosts are
        flagged None in the debug truth and have low confidence."""
        cfg = quiet(fp_per_min=0.5)
        sim = CctvSimulator([cam_a()], [], REALISTIC, seed=6, cfg=cfg)
        fr = run(sim, [], 6 * 3600.0)
        self.assertAlmostEqual(sim.stats["false_positive_events"], 180, delta=0.25 * 180)
        ghosts = [(f, d) for f in fr for d in f.detections]
        self.assertTrue(ghosts)
        self.assertTrue(all(f.debug_truth[d.track_id] is None and d.conf <= 0.60 for f, d in ghosts))

    def test_track_fragmentation_and_latency(self):
        """One stationary person for 1 h: ~ 3600 / 20 = 180 track ids (+-25 %); latency mean 1.0 s +-0.05."""
        cfg = quiet(track_mean_len_s=20.0, latency_s=1.0, latency_jitter_s=0.2)
        sim = CctvSimulator([cam_a()], [], REALISTIC, seed=8, cfg=cfg)
        fr = run(sim, [(1, 8.0, 1.0)], 3600.0)
        ids = {d.track_id for f in fr for d in f.detections}
        self.assertAlmostEqual(len(ids), 180, delta=0.25 * 180)
        self.assertAlmostEqual(float(np.mean([f.latency_ms for f in fr])) / 1000.0, 1.0, delta=0.06)
        sends = [f.t_send for f in fr]
        self.assertTrue(all(b > a for a, b in zip(sends, sends[1:])))   # FIFO: jitter never reorders a camera's frames

    def test_id_switch_happens_only_at_crossings(self):
        cfg = quiet(id_switch_prob=1.0)
        sim = CctvSimulator([cam_a()], [], REALISTIC, seed=2, cfg=cfg)
        people = [(1, 10.0, 0.0), (2, 14.0, 3.0)]
        run(sim, people, 5.0)
        self.assertEqual(sim.stats["id_switches"], 0)      # far apart: no crossing
        sim.capture(5.0, [(1, 10.0, 0.0), (2, 10.3, 0.0)])  # now closer than 0.6 m
        self.assertEqual(sim.stats["id_switches"], 1)

    def test_calibration_jump_shifts_positions(self):
        """0.5 deg yaw jump at 15 m moves the fused point sideways by ~15 * tan(0.5 deg) = 0.13 m (accept 0.08-0.20)."""
        cam = cam_a()
        sim = CctvSimulator([cam], [], REALISTIC, seed=1, cfg=quiet())
        before = cam.box_to_floor(sim.capture(0.0, [(1, 12.0, 0.0)])[0].detections[0].box)
        sim.inject_jump(0, dyaw_deg=0.5)
        after = cam.box_to_floor(sim.capture(0.2, [(1, 12.0, 0.0)])[0].detections[0].box)
        shift = math.hypot(after[0] - before[0], after[1] - before[1])
        self.assertGreater(shift, 0.08 * 12 / 15)
        self.assertLess(shift, 0.20)


class SemanticsTest(unittest.TestCase):
    def make(self):
        cams = [cam_a()]
        grid = FakeGrid()
        owner = cctv_layout.compute_ownership(cams, grid, cctv_layout.occluder_maps([], (-10, -20, 30, 20)))
        sim = CctvSimulator(cams, [], PERFECT)
        return cams, sim, Fusion(cams, owner, (grid.x0, grid.y0), grid.cell)

    def test_empty_frame_means_zero_dropped_frame_means_unknown(self):
        cams, sim, fu = self.make()
        fu.ingest(sim.capture(0.0, [(1, 10.0, 0.0)])[0])
        self.assertEqual(len(fu.points(0.0)), 1)
        fu.ingest(sim.capture(0.2, [])[0])                       # looked, nobody there
        self.assertEqual(fu.camera_state(0, 0.2)[0], "live")
        self.assertEqual(fu.points(0.2), [])                      # heat goes to zero in this region

        fu2 = self.make()[2]
        fu2.ingest(sim.capture(0.0, [(1, 10.0, 0.0)])[0])
        fr = sim.capture(0.2, [(1, 10.0, 0.0)])[0]
        fr.dropped, fr.detections = True, []                      # camera silent
        fu2.ingest(fr)
        self.assertEqual(len(fu2.points(0.2)), 1)                 # held, NOT emptied
        self.assertEqual(fu2.camera_state(0, 1.0)[0], "holding")  # 1 s after the last good frame
        state, w = fu2.camera_state(0, 3.5)
        self.assertEqual(state, "fading")
        self.assertAlmostEqual(w, (5.0 - 3.5) / 3.0, places=6)    # last good frame arrived at t = 0
        self.assertEqual(fu2.camera_state(0, 5.5), ("offline", 0.0))
        self.assertEqual(fu2.points(5.5), [])
        self.assertEqual(fu2.camera_state(0, 5.5)[0], "offline")  # offline, not "empty"

    def test_no_frames_for_two_seconds_is_not_live(self):
        cams, sim, fu = self.make()
        fu.ingest(sim.capture(0.0, [(1, 10.0, 0.0)])[0])
        self.assertEqual(fu.camera_state(0, 1.9)[0], "live")
        self.assertEqual(fu.camera_state(0, 2.5)[0], "fading")   # silent > 2 s: starts to fade (hold is 2 s)

    def test_ownership_removes_double_counts(self):
        """Two cameras facing each other: people in the 6..14 m overlap strip are seen by both; raw detections
        = 2x truth, fused = truth, and the rejected ones are counted."""
        cams = [cam_a(), cctv_cam.VirtualCamera(20, 0, 4.5, 180, 30, name="B")]
        grid = FakeGrid()
        maps = cctv_layout.occluder_maps([], (-10, -20, 30, 20))
        owner = cctv_layout.compute_ownership(cams, grid, maps)
        sim = CctvSimulator(cams, [], PERFECT)
        fu = Fusion(cams, owner, (grid.x0, grid.y0), grid.cell)
        rng = np.random.default_rng(2)
        people = [(i, float(rng.uniform(8, 12)), float(rng.uniform(-2, 2))) for i in range(15)]
        frames = sim.capture(0.0, people)
        raw = sum(len(f.detections) for f in frames)
        for f in frames:
            fu.ingest(f)
        self.assertEqual(raw, 30)                                 # all 15 seen twice
        self.assertEqual(len(fu.points(0.0)), 15)
        self.assertEqual(fu.stats["ignored_other_owner"], 15)
        self.assertEqual(fu.stats["accepted"], 15)
        self.assertEqual(len({p.track_id for p, _ in fu.points(0.0)}), 15)

    def test_ownership_is_deterministic_and_covers_seen_cells(self):
        cams = [cam_a(), cctv_cam.VirtualCamera(20, 0, 4.5, 180, 30, name="B")]
        grid = FakeGrid()
        maps = cctv_layout.occluder_maps([], (-10, -20, 30, 20))
        o1 = cctv_layout.compute_ownership(cams, grid, maps)
        o2 = cctv_layout.compute_ownership(cams, grid, maps)
        self.assertTrue((o1 == o2).all())
        self.assertEqual(o1[int((9 + 5) / 0.5), int((0 + 15) / 0.5)], 0)    # x 9.25: 9.25 m from A, 10.75 m from B
        self.assertEqual(o1[int((11 + 5) / 0.5), int((0 + 15) / 0.5)], 1)   # x 11.25: nearer to B
        self.assertEqual(o1[int((3 + 5) / 0.5), int((0 + 15) / 0.5)], 0)
        self.assertEqual(o1[int((17 + 5) / 0.5), int((0 + 15) / 0.5)], 1)
        self.assertEqual(o1[0, 0], -1)                                       # corner nobody sees


class DeterminismTest(unittest.TestCase):
    def frames(self, seed):
        sim = CctvSimulator([cam_a()], [("s", "shelf", (8.5, -2.0, 9.0, 2.0), 0.0, 1.0)], REALISTIC, seed=seed,
                            cfg=NoiseConfig(fp_per_min=20.0, dropouts_per_hour=600.0))
        out = []
        for k in range(300):
            for f in sim.capture(k * 0.2, [(1, 10.0, 0.0), (2, 12.0, 3.0), (3, 7.0, -2.0)]):
                out.append((f.t_send, f.dropped, [(d.track_id, d.conf, d.box) for d in f.detections]))
        return out

    def test_same_seed_same_output(self):
        self.assertEqual(self.frames(5), self.frames(5))
        self.assertNotEqual(self.frames(5), self.frames(6))


class NoMutationTest(unittest.TestCase):
    def test_shopsim_untouched(self):
        import store_sim
        from test_store_sim import small_store
        _, grid, dests, checkouts = small_store()
        sim = store_sim.ShopSim(grid, dests, checkouts, num_customers=10, seed=3)
        sim.prewarm(120)
        snap = [(c.id, c.pos, c.state, c.heading, len(c.waypoints), c.dwell_left) for c in sim.customers]
        rng_state, t = sim.rng.getstate(), sim.sim_time
        cs = CctvSimulator([cam_a()], [], REALISTIC, seed=1)
        for k in range(50):
            cs.capture(t + k * 0.2, cctv_sim.truth_from_shopsim(sim, 100.0))
        self.assertEqual(snap, [(c.id, c.pos, c.state, c.heading, len(c.waypoints), c.dwell_left) for c in sim.customers])
        self.assertEqual(rng_state, sim.rng.getstate())
        self.assertEqual(t, sim.sim_time)

    def test_truth_in_metres(self):
        class C:
            def __init__(self, i, p):
                self.id, self.pos = i, p

        class S:
            customers = [C(2, (1000.0, -250.0)), C(1, (0.0, 50.0))]
        self.assertEqual(cctv_sim.truth_from_shopsim(S, 100.0), [(1, 0.0, 0.5), (2, 10.0, -2.5)])


class LayoutTest(unittest.TestCase):
    def test_nine_approved_cameras(self):
        cams = cctv_layout.make_cameras()
        self.assertEqual(len(cams), 9)           # C4, C6, C8 removed by the owner
        self.assertEqual(len({c.name for c in cams}), 9)
        self.assertFalse(any(c.name.split()[0] in ("C4", "C6", "C8") for c in cams))
        self.assertTrue(all(abs(c.pos[2] - 4.5) < 1e-9 and abs(c.pitch_deg - 30.0) < 1e-9 for c in cams))

    def test_cached_occluders_if_present(self):
        occ = cctv_layout.load_occluders()
        if not occ:
            self.skipTest("data/cctv_occluders.json not generated (run scripts/preview_cctv_cameras.py)")
        self.assertGreater(len(occ), 50)
        tops = [o[4] for o in occ if o[1] == "checkout"]
        self.assertTrue(tops and abs(max(tops) - 2.35) < 0.02)   # owner kept the 2.35 m counter height


if __name__ == "__main__":
    unittest.main()
