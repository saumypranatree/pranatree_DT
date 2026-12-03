"""Unit tests for live_heat.py (numpy only: no Kit, no stage, no Isaac Sim).
Each test names the design-doc line (docs/LIVE_HEATMAP_DESIGN.md) it checks. They prove the arithmetic of the
accumulators / counters on a synthetic grid; they say nothing about Isaac Sim or about accuracy on real footage.
Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import math
import os
import sys
import tempfile
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import cctv_sim  # noqa: E402
import live_heat as lh  # noqa: E402
import store_sim  # noqa: E402
from cctv_sim import Detection, Frame, FusedPoint, Fusion  # noqa: E402


def make_grid(u=100.0, nx=40, ny=30, blocked=()):
    """Open 0.5 m grid starting at (0, 0) m; blocked = rects in METRES."""
    rects = [tuple(v * u for v in r) for r in blocked]
    return store_sim.StoreGrid(rects, (0.0, 0.0, nx * 0.5 * u, ny * 0.5 * u), u)


def fp(x, y, conf=1.0, cam=0, tid=1):
    return FusedPoint(x, y, cam, conf, 0.0, tid)


def run(heat, points_at, seconds, dt=0.2, t0=0.0, **kw):
    t = t0
    for _ in range(int(round(seconds / dt))):
        t += dt
        heat.step(points_at(t), dt, t, **kw)
    return t


class KernelTest(unittest.TestCase):
    def test_sigma_values_s0_s1(self):
        """Design doc line 74/86: sigma(d)=s0+s1 d^2 (0.10 + 0.002 d^2); sigma_total = sqrt(meas^2 + display^2)."""
        self.assertAlmostEqual(lh.sigma_meas(0.0), 0.10)
        self.assertAlmostEqual(lh.sigma_meas(10.0), 0.30)
        self.assertAlmostEqual(lh.sigma_meas(20.0), 0.90)
        self.assertAlmostEqual(lh.sigma_total(0.3, 0.4), 0.5)
        n = cctv_sim.NoiseConfig()
        self.assertEqual((lh.sigma_meas(0, n), lh.HOLD_S, lh.FADE_S), (n.pos_s0_m, 2.0, 3.0))

    def test_constants(self):
        """Design doc lines 42-44, 92: 2 s tau, 20 s half-life, scale 0.5, 300 s snapshot, 5 frames, 0.5 m cell, 1.2 m reach."""
        self.assertEqual((lh.NOW_TAU_S, lh.TRAIL_HALF_LIFE_S, lh.SCALE_MAX_PER_M2, lh.LONG_SNAPSHOT_S,
                          lh.QUEUE_MEDIAN_FRAMES), (2.0, 20.0, 0.5, 300.0, 5))
        self.assertEqual((lh.SIGMA_DISPLAY_STAFF_M, lh.SIGMA_DISPLAY_SHOPPER_M), (0.75, 1.5))
        self.assertEqual((lh.CELL_M, lh.ACCESS_REACH_M), (0.5, 1.2))

    def test_mass_sums_to_one_over_walkable_cells_only(self):
        """Design doc line 86: renormalised over walkable cells; mass <= 1 person."""
        g = make_grid(blocked=[(8, 5, 10, 10)])
        k = lh.deposit_kernel(g, 9.0, 7.0, 1.0, 1.0)          # centre inside the blocked rect
        self.assertAlmostEqual(k.sum(), 1.0, places=12)
        self.assertEqual(k[~g.walkable].sum(), 0.0)
        self.assertAlmostEqual(lh.deposit_kernel(g, 15, 7, 1.0, 0.4).sum(), 0.4, places=12)
        self.assertAlmostEqual(lh.deposit_kernel(g, 15, 7, 1.0, 3.0).sum(), 1.0, places=12)   # capped at one person
        self.assertEqual(lh.deposit_kernel(g, 15, 7, 1.0, -1.0).sum(), 0.0)

    def test_point_without_walkable_cell_in_reach_snaps_to_nearest_walkable(self):
        """Design doc line 86 (documented choice): no walkable cell within 4 sigma -> whole mass on the nearest one."""
        g = make_grid(blocked=[(0, 0, 8, 15)])                 # big wall block, point deep inside it
        x, y = 2.0, 7.0
        k = lh.deposit_kernel(g, x, y, 0.3, 1.0)
        self.assertAlmostEqual(k.sum(), 1.0)
        i, j = np.unravel_index(k.argmax(), k.shape)
        self.assertTrue(g.walkable[i, j])
        self.assertEqual(np.count_nonzero(k), 1)
        self.assertAlmostEqual(g.ga[i, j] / 100.0, 8.25, places=6)   # first walkable column right of the block (pad 0 m?)
        far = lh.deposit_kernel(g, -50.0, 7.0, 0.3, 1.0)       # outside the grid altogether
        self.assertAlmostEqual(far.sum(), 1.0)

    def test_units_per_m_not_100(self):
        """Units trap: FusedPoint is metres, grid is stage units. Same scene at 100 and 10 units/m must agree."""
        a, b = make_grid(100.0), make_grid(10.0)
        ka, kb = (lh.deposit_kernel(g, 7.3, 6.1, 0.9, 1.0) for g in (a, b))
        np.testing.assert_allclose(ka, kb, atol=1e-12)
        ha, hb = lh.LiveHeat(a, 0.75), lh.LiveHeat(b, 0.75)
        run(ha, lambda t: [(fp(7.3, 6.1), 1.0)], 6.0)
        run(hb, lambda t: [(fp(7.3, 6.1), 1.0)], 6.0)
        np.testing.assert_allclose(ha.now, hb.now, atol=1e-12)
        ci = b.cell_of(7.3 * 10, 6.1 * 10)
        self.assertGreater(hb.now[ci], 0.05)


class AccumulatorTest(unittest.TestCase):
    def setUp(self):
        self.g = make_grid()

    def test_now_time_constant_2s(self):
        """Design doc line 42/87: NOW is an EMA with tau 2 s: after 2 s on a steady input it is 1-1/e of it."""
        h = lh.LiveHeat(self.g, 0.75)
        run(h, lambda t: [(fp(10, 7), 1.0)], 2.0)
        steady = lh.deposit_kernel(self.g, 10, 7, lh.sigma_total(lh.sigma_meas(0), 0.75), 1.0) / 0.25
        np.testing.assert_allclose(h.now, steady * (1 - math.exp(-1)), rtol=1e-9)

    def test_empty_list_decays_with_tau_no_snap(self):
        """Approved default 3 (line 31): empty list, dropped=false -> NOW decays with tau 2 s, no jump to zero."""
        h = lh.LiveHeat(self.g, 0.75)
        run(h, lambda t: [(fp(10, 7), 1.0)], 10.0)
        before = h.now.copy()
        h.step([], 0.2, 10.2)
        np.testing.assert_allclose(h.now, before * math.exp(-0.1), rtol=1e-9)
        self.assertGreater(h.now.max(), 0)

    def test_trail_half_life_20s(self):
        """Design doc line 43/89: TRAIL max-hold, half-life 20 s (value halves in 20 s once nobody is there)."""
        h = lh.LiveHeat(self.g, 0.75)
        t = run(h, lambda t: [(fp(10, 7), 1.0)], 10.0)
        cell = np.unravel_index(h.trail.argmax(), h.trail.shape)
        t1 = run(h, lambda t: [], 0.2, t0=t)                   # one empty step first so NOW has started to fall
        v0 = h.trail[cell]
        run(h, lambda t: [], 20.0, t0=t1)
        self.assertAlmostEqual(h.trail[cell] / v0, 0.5, places=6)

    def test_fixed_scale_and_lone_walker_has_heat_under_feet(self):
        """Design doc line 42 + section 1: a lone walker gives non-zero NOW at their feet on the fixed 0..0.5 scale."""
        g = make_grid(nx=120)                                  # 60 m wide so the walker stays on the grid
        h = lh.LiveHeat(g, lh.SIGMA_DISPLAY_STAFF_M)
        x = 5.0
        peak = 0.0
        for k in range(1, 150):                                # 1.2 m/s for 30 s
            x = 5.0 + 1.2 * 0.2 * k
            h.step([(fp(x, 7.0), 1.0)], 0.2, 0.2 * k)
            ci = g.cell_of(x * 100, 7.0 * 100)
            self.assertGreater(h.now[ci], 0.0)
            peak = max(peak, h.now.max())
        ci = g.cell_of(x * 100, 700)
        self.assertGreater(h.now[ci], 0.05)                    # visible on a 0..0.5 scale (well above the ramp foot)
        self.assertLessEqual(peak, lh.SCALE_MAX_PER_M2)
        self.assertGreater(peak, 0.1)

    def test_trail_peak_equals_now_peak_for_passing_walker(self):
        """Design doc line 89: max-hold, so the trail of a passing walker peaks exactly where/what NOW peaked."""
        h = lh.LiveHeat(self.g, 0.75)
        pn = pt = 0.0
        for k in range(1, 200):
            h.step([(fp(3.0 + 0.1 * k, 7.0), 1.0)], 0.2, 0.2 * k)
            pn, pt = max(pn, h.now.max()), max(pt, h.trail.max())
        self.assertAlmostEqual(pn, pt, places=12)
        self.assertTrue((h.trail >= h.now - 1e-15).all())

    def test_fade_weight_scales_mass(self):
        """Approved default 1: the fade weight multiplies each detection's mass; conf too (<= 1 person)."""
        a, b = lh.LiveHeat(self.g, 0.75), lh.LiveHeat(self.g, 0.75)
        run(a, lambda t: [(fp(10, 7, conf=0.8), 0.5)], 5.0)
        run(b, lambda t: [(fp(10, 7, conf=1.0), 1.0)], 5.0)
        np.testing.assert_allclose(a.now, b.now * 0.4, rtol=1e-9)

    def test_track_ids_and_camera_ids_change_nothing(self):
        """Design doc line 93: counts / heat never use track ids (robust to ID switches)."""
        a, b = lh.LiveHeat(self.g, 0.75), lh.LiveHeat(self.g, 0.75)
        for k in range(1, 30):
            a.step([(fp(8, 7, tid=1), 1.0), (fp(8.4, 7, tid=2), 1.0)], 0.2, 0.2 * k)
            b.step([(fp(8, 7, tid=77 + k), 1.0), (fp(8.4, 7, tid=5 * k), 1.0)], 0.2, 0.2 * k)
        np.testing.assert_array_equal(a.now, b.now)
        np.testing.assert_array_equal(a.trail, b.trail)
        poly = [(7, 6), (9, 6), (9, 8), (7, 8)]
        self.assertEqual(lh.count_in_polygon([fp(8, 7, tid=1), fp(8.4, 7, tid=2)], poly),
                         lh.count_in_polygon([fp(8, 7, tid=9), fp(8.4, 7, tid=9)], poly))

    def test_input_not_mutated_and_finite(self):
        """Determinism / robustness: inputs untouched, NaN / inf points ignored, outputs finite."""
        pts = [(fp(10, 7), 1.0), (fp(float("nan"), 7), 1.0), (fp(3, float("inf")), 1.0), (fp(5, 5, conf=float("nan")), 1.0)]
        before = [(p.x, p.y, p.conf, w) for p, w in pts if math.isfinite(p.x + p.y)]
        h = lh.LiveHeat(self.g, 0.75)
        h.step(pts, 0.2, 0.2)
        h.step(pts, float("nan"), 0.4)
        self.assertEqual(before, [(p.x, p.y, p.conf, w) for p, w in pts if math.isfinite(p.x + p.y)])
        for a in (h.now, h.trail, h.long, h.observed_s, h.long_mean()):
            self.assertTrue(np.isfinite(a).all())
        h2 = lh.LiveHeat(self.g, 0.75)
        h2.step(pts, 0.2, 0.2)
        h2.step(pts, 0.0, 0.4)
        np.testing.assert_array_equal(h.now, h2.now)           # nan dt behaves as dt = 0

    def test_long_is_person_seconds_and_stops_in_offline_cells(self):
        """Approved default 2 (line 44): L += N dt only while observed; L / observed seconds = mean persons/m2."""
        h = lh.LiveHeat(self.g, 0.75)
        off = np.zeros(self.g.walkable.shape, bool)
        off[:, :15] = True                                     # south half offline
        run(h, lambda t: [(fp(10, 7.2), 1.0)], 10.0)           # observed everywhere (y = 7.2 m is row 14)
        self.assertTrue((h.observed_s == 10.0).all() or np.allclose(h.observed_s, 10.0))
        l_before = h.long.copy()
        run(h, lambda t: [(fp(10, 7.2), 1.0)], 5.0, t0=10.0, offline=off)
        np.testing.assert_allclose(h.long[off], l_before[off])            # frozen where offline
        self.assertTrue((h.long[~off] > l_before[~off] - 1e-15).all())
        np.testing.assert_allclose(h.observed_s[off], 10.0)
        np.testing.assert_allclose(h.observed_s[~off], 15.0)
        self.assertTrue(np.isfinite(h.long_mean()).all())
        # steady input: mean ~ NOW-steady value diluted by the 2 s ramp
        k = self.g.cell_of(1000, 720)
        self.assertLess(h.long_mean()[k], h.now[k] + 1e-9)

    def test_long_reset_at_local_midnight_by_day_key(self):
        """Approved default 6: LONG resets when the caller's local-day key changes (no wall clock read here)."""
        h = lh.LiveHeat(self.g, 0.75)
        run(h, lambda t: [(fp(10, 7), 1.0)], 4.0, day_key="2026-11-23")
        self.assertGreater(h.long.max(), 0)
        h.step([(fp(10, 7), 1.0)], 0.2, 5.0, day_key="2026-11-23")
        self.assertGreater(h.long.max(), 0)
        h.step([], 0.0, 5.2, day_key="2026-11-24")
        self.assertEqual((h.long.max(), h.observed_s.max()), (0.0, 0.0))

    def test_step_real_grid_size_runs(self):
        """80x67 real-size grid: arrays have the grid shape."""
        g = make_grid(nx=80, ny=67)
        h = lh.LiveHeat(g, 0.75)
        h.step([(fp(10, 10), 1.0)], 0.2, 0.2)
        self.assertEqual(h.now.shape, (80, 67))


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.g = make_grid()
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "live_heat_long.npz")

    def tearDown(self):
        self.dir.cleanup()

    def test_snapshot_due_every_300s(self):
        """Design doc line 44: snapshot every 300 s of module clock; 299.9 s not yet, 300 s yes."""
        h = lh.LiveHeat(self.g, 0.75, self.path)
        self.assertFalse(h.snapshot_due(1000.0))               # first call starts the clock
        self.assertFalse(h.snapshot_due(1299.9))
        self.assertTrue(h.snapshot_due(1300.0))
        h.save_snapshot(1300.0)
        self.assertFalse(h.snapshot_due(1599.9))
        self.assertTrue(h.snapshot_due(1600.0))
        self.assertFalse(lh.LiveHeat(self.g, 0.75).snapshot_due(1e9))   # no path -> never due

    def test_save_load_roundtrip_atomic(self):
        """Snapshot = npz via temp file + rename; no .tmp left; restored LONG equals saved; other day / shape refused."""
        h = lh.LiveHeat(self.g, 0.75, self.path)
        run(h, lambda t: [(fp(10, 7), 1.0)], 6.0, day_key="d1")
        h.save_snapshot(6.0)
        self.assertTrue(os.path.isfile(self.path))
        self.assertFalse(os.path.exists(self.path + ".tmp"))
        r = lh.LiveHeat(self.g, 0.75, self.path)
        self.assertTrue(r.load_snapshot(day_key="d1"))
        np.testing.assert_array_equal(r.long, h.long)
        np.testing.assert_array_equal(r.observed_s, h.observed_s)
        r2 = lh.LiveHeat(self.g, 0.75, self.path)
        self.assertFalse(r2.load_snapshot(day_key="d2"))
        self.assertEqual(r2.long.max(), 0.0)
        self.assertFalse(lh.LiveHeat(make_grid(nx=20), 0.75, self.path).load_snapshot())
        self.assertFalse(lh.LiveHeat(self.g, 0.75).load_snapshot(path=self.path + ".missing"))
        with open(self.path, "wb") as f:
            f.write(b"junk")
        self.assertFalse(lh.LiveHeat(self.g, 0.75, self.path).load_snapshot())


class CounterTest(unittest.TestCase):
    def test_zone_reach_1p2m_boundary(self):
        """Design doc line 93: zone = fixture rect + ACCESS_REACH_M (1.2 m): 1.19 m in, 1.21 m out; any units/m."""
        for u in (100.0, 10.0):
            r = (10 * u, 5 * u, 12 * u, 6 * u)
            z = lh.zone_rect(r, u)
            self.assertEqual(lh.count_in_rect([(12 + 1.19, 5.5)], z), 1)
            self.assertEqual(lh.count_in_rect([(12 + 1.21, 5.5)], z), 0)
            self.assertEqual(lh.count_in_rect([(10 - 1.19, 5.5), (10.5, 5 - 1.21), (10.5, 6 + 1.19)], z), 2)

    def test_overlapping_zones_count_in_each_and_total_counts_all(self):
        """Approved default 7: a point in overlapping zones counts in each; total in store = all accepted points."""
        pts = [fp(11.5, 5.5), fp(30, 20)]
        a, b = lh.zone_rect((1000, 500, 1200, 600), 100), lh.zone_rect((1100, 500, 1300, 600), 100)
        self.assertEqual((lh.count_in_rect(pts, a), lh.count_in_rect(pts, b)), (1, 1))
        self.assertEqual(lh.total_in_store([(p, 0.5) for p in pts]), 2)

    def test_lane_polygon_slot_bbox_padded_0p6(self):
        """Approved default 7 (accuracy_report.md): slot-point bbox padded 0.6 m; same in metres for 100 and 10 u/m."""
        for u in (100.0, 10.0):
            co = types.SimpleNamespace(slot_points=[(5 * u, 4 * u), (8 * u, 4.2 * u), (9 * u, 4 * u)])
            poly = lh.lane_polygon(co, u)
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            self.assertAlmostEqual(min(xs), 4.4)
            self.assertAlmostEqual(max(xs), 9.6)
            self.assertAlmostEqual(min(ys), 3.4)
            self.assertAlmostEqual(max(ys), 4.8)
            self.assertEqual(lh.count_in_polygon([(5, 4), (9.59, 4.79), (9.61, 4), (7, 3.39)], poly), 2)

    def test_queue_median_of_last_5_frames(self):
        """Design doc line 92: queue = median of the last 5 frames; one 9-person spike frame does not show."""
        poly = [(0, 0), (10, 0), (10, 1), (0, 1)]
        q = lh.QueueCounter(poly)
        self.assertIsNone(q.count())
        for n in (1, 1, 9, 1, 1):
            q.update([(i * 1.0, 0.5) for i in range(n)])
        self.assertEqual(q.count(), 1.0)
        for n in (3, 3, 3):                                    # window now [1, 3, 3, 3, 3]... oldest dropped
            q.update([(i * 1.0, 0.5) for i in range(n)])
        self.assertEqual(q.count(), 3.0)

    def test_queue_fewer_than_5_frames_uses_those_available(self):
        """Approved acceptance: fewer than 5 frames -> median of the frames available."""
        q = lh.QueueCounter([(0, 0), (10, 0), (10, 1), (0, 1)])
        q.update([(1, .5)] * 4)
        self.assertEqual(q.count(), 4.0)
        q.update([(1, .5)] * 2)
        q.update([(1, .5)] * 2)
        self.assertEqual(q.count(), 2.0)

    def test_offline_lane_returns_none_not_zero(self):
        """Design doc line 31/46: an offline lane is unknown (None), never an empty queue (0); history not reused."""
        q = lh.QueueCounter([(0, 0), (10, 0), (10, 1), (0, 1)])
        for _ in range(5):
            q.update([(1, .5)] * 3)
        q.update([], offline=True)
        self.assertIsNone(q.count())
        q.update([])                                           # back online and really empty
        self.assertEqual(q.count(), 0.0)
        self.assertIsNotNone(q.count())

    def test_service_time_and_wait_range(self):
        """Approved default 4: wait = queue x rolling-median service time, as (queue-1 .. queue+1); None until enough."""
        s = lh.ServiceTime()
        self.assertIsNone(s.wait_range(3))
        for v in (30.0, 90.0, 60.0):
            s.add(v)
        s.add(float("nan"))
        s.add(-5)
        self.assertEqual(s.median(), 60.0)
        self.assertEqual(s.wait_range(3), (120.0, 240.0))
        self.assertEqual(s.wait_range(0), (0.0, 60.0))
        self.assertIsNone(s.wait_range(None))                  # offline lane


class OfflineMaskTest(unittest.TestCase):
    def setUp(self):
        self.g = make_grid()
        cams = [types.SimpleNamespace(name="A"), types.SimpleNamespace(name="B")]
        owner = np.full(self.g.walkable.shape, 0)
        owner[20:, :] = 1
        owner[:, 25:] = -1                                     # not covered
        self.f = Fusion(cams, owner, (0.0, 0.0), 0.5)
        self.f.ingest(Frame("A", 0.0, 0.0, 5.0, 0.0, 1, False, []))   # B never reports

    def test_offline_after_2s_hold_and_3s_fade(self):
        """Design doc line 32/46: camera A: live 2 s, then fade over 3 s (weight 1 -> 0), then offline (grey)."""
        f = self.f
        self.assertEqual(f.camera_state(0, 2.0), ("live", 1.0))
        st, w = f.camera_state(0, 3.5)
        self.assertEqual(st, "fading")
        self.assertAlmostEqual(w, 0.5)
        self.assertFalse(lh.offline_mask(f, 5.0, include_uncovered=False)[:20].any())
        self.assertTrue(lh.offline_mask(f, 5.01, include_uncovered=False)[:20, :25].all())
        self.assertEqual([s for s, _ in lh.region_status(f, 5.01)], ["offline", "offline"])

    def test_never_reported_camera_and_uncovered_cells_are_masked_not_zero(self):
        """Offline cells are a separate mask (B never reported, owner<0 = not covered); values stay untouched."""
        m = lh.offline_mask(self.f, 1.0)
        self.assertTrue(m[20:, :25].all() and m[:, 25:].all())
        self.assertFalse(m[:20, :25].any())
        self.assertFalse(lh.offline_mask(self.f, 1.0, include_uncovered=False)[:, 25:][:20].any())

    def test_dropped_frame_holds_2s_then_fades(self):
        """Dropped frame = unknown: hold 2 s (weight 1), fade 3 s, offline (line 32)."""
        f = self.f
        f.ingest(Frame("A", 10.0, 10.0, 5.0, 0.0, 1, False, []))
        f.ingest(Frame("A", 10.2, 10.2, 5.0, 0.0, 1, True, []))
        self.assertEqual(f.camera_state(0, 11.9), ("holding", 1.0))
        self.assertEqual(f.camera_state(0, 12.0), ("holding", 1.0))
        self.assertEqual(f.camera_state(0, 12.01)[0], "fading")
        self.assertEqual(f.camera_state(0, 15.01)[0], "offline")


if __name__ == "__main__":
    unittest.main()
