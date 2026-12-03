"""Unit tests for live_glow.py (pure numpy: fixed-scale colour / opacity, NOW level, trail sampling, textures).
They prove the arithmetic only. The Kit drawing in dt_heatmap.py (session-layer glow discs) cannot be tested here."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import live_glow as lg  # noqa: E402
import store_sim  # noqa: E402
from cctv_sim import FusedPoint  # noqa: E402


class FixedScale(unittest.TestCase):
    def test_scale_is_absolute_not_percentile(self):
        self.assertEqual(lg.fixed_scale_t(0.0), 0.0)
        self.assertAlmostEqual(lg.fixed_scale_t(0.25), 0.5)
        self.assertEqual(lg.fixed_scale_t(5.0), 1.0)
        self.assertEqual(lg.fixed_scale_t(float("nan")), 0.0)
        self.assertEqual(lg.glow_color(0.25), store_sim.heat_color(0.5))   # same ramp as the floor heat

    def test_lone_shopper_is_clearly_visible_and_yellow_green(self):
        r, g, b = lg.glow_color(lg.LONE_PEAK_PER_M2)
        self.assertGreater(g, 0.8)
        self.assertGreater(r, 0.3)
        self.assertLess(b, 0.3)
        self.assertGreater(lg.glow_alpha(lg.LONE_PEAK_PER_M2), 0.75 * lg.ALPHA_MAX)

    def test_alpha_monotonic_and_bounded(self):
        a = [lg.glow_alpha(v) for v in np.linspace(0, 1, 50)]
        self.assertEqual(a[0], 0.0)
        self.assertTrue(all(y >= x - 1e-12 for x, y in zip(a, a[1:])))
        self.assertLessEqual(max(a), lg.ALPHA_MAX + 1e-12)


class TrailLengthTest(unittest.TestCase):
    def test_ages_follow_the_one_variable(self):
        # TRAIL_LENGTH_S is the only number to edit: ghosts stay ordered, inside the length, and the span is the length
        self.assertEqual(lg.TRAIL_SPAN_S, float(lg.TRAIL_LENGTH_S))
        self.assertEqual(len(lg.TRAIL_AGES_S), 8)
        self.assertEqual(list(lg.TRAIL_AGES_S), sorted(lg.TRAIL_AGES_S))
        self.assertGreater(lg.TRAIL_AGES_S[0], 0.0)
        self.assertLess(lg.TRAIL_AGES_S[-1], lg.TRAIL_LENGTH_S)
        ratio = [a / lg.TRAIL_LENGTH_S for a in lg.TRAIL_AGES_S]                       # same spacing as the 20 s design
        for r, a in zip(ratio, lg._TRAIL_DESIGN_AGES_S):
            self.assertAlmostEqual(r, a / lg._TRAIL_DESIGN_SPAN_S, places=2)

    def test_default_is_shorter_than_the_original(self):
        self.assertLess(lg.TRAIL_LENGTH_S, lg._TRAIL_DESIGN_SPAN_S)


class Levels(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(lg.now_level(0.0), -1)
        self.assertEqual(lg.now_level(0.03), -1)
        self.assertEqual(lg.now_level(0.1), 0)
        self.assertEqual(lg.now_level(lg.LONE_PEAK_PER_M2), 1)
        self.assertEqual(lg.now_level(0.6), 2)
        self.assertEqual(lg.now_level(float("nan")), -1)

    def test_hysteresis(self):
        e = lg.NOW_LEVEL_EDGES[0]
        self.assertEqual(lg.now_level(e * 1.05, prev=0), 0)       # just above the edge: stays
        self.assertEqual(lg.now_level(e * 1.05, prev=-1), 1)
        self.assertEqual(lg.now_level(e * 1.3, prev=0), 1)        # clearly above: changes
        self.assertEqual(lg.now_level(e * 0.95, prev=1), 1)
        self.assertEqual(lg.now_level(e * 0.7, prev=1), 0)
        self.assertEqual(lg.now_level(0.035, prev=0), 0)          # below NOW_MIN but within the margin

    def test_trail_value_fades_to_zero(self):
        sp = lg.TRAIL_SPAN_S        # fractions of the span, so the test holds for any TRAIL_LENGTH_S
        v = [lg.trail_value(a) for a in (0, 0.25 * sp, 0.5 * sp, 0.75 * sp, sp, 1.5 * sp)]
        self.assertAlmostEqual(v[0], lg.LONE_PEAK_PER_M2)
        self.assertTrue(all(y < x for x, y in zip(v, v[1:-1])))
        self.assertEqual(v[-2], 0.0)
        self.assertEqual(v[-1], 0.0)
        # coloured: young trail warm, old trail towards blue and almost transparent
        self.assertGreater(lg.glow_color(v[1])[1], 0.6)
        self.assertLess(lg.glow_alpha(lg.trail_value(lg.TRAIL_AGES_S[-1])), 0.5 * lg.ALPHA_MAX)

    def test_look_values_order(self):
        vals = lg.look_values()
        self.assertEqual(len(vals), len(lg.NOW_LEVEL_VALUES) + len(lg.TRAIL_AGES_S))
        self.assertEqual(vals[:len(lg.NOW_LEVEL_VALUES)], list(lg.NOW_LEVEL_VALUES))


class Texture(unittest.TestCase):
    def test_profile_soft_edge(self):
        p = lg.radial_profile(33)
        self.assertEqual(p.shape, (33, 33))
        self.assertAlmostEqual(p[16, 16], 1.0, places=2)
        self.assertEqual(p[0, 0], 0.0)
        self.assertLess(p[16, 1], 0.1)
        self.assertTrue((np.diff(p[16, 16:]) <= 1e-12).all())      # monotone outwards

    def test_texture(self):
        t = lg.glow_texture(0.28)
        self.assertEqual(t.shape, (lg.TEX_SIZE, lg.TEX_SIZE, 4))
        self.assertEqual(t.dtype, np.uint8)
        self.assertEqual(len(np.unique(t[..., :3].reshape(-1, 3), axis=0)), 1)
        self.assertGreater(t[lg.TEX_SIZE // 2, lg.TEX_SIZE // 2, 3], 180)
        self.assertEqual(t[0, 0, 3], 0)
        self.assertEqual(lg.glow_texture(0.0)[..., 3].max(), 0)


class Tracks(unittest.TestCase):
    def test_nearest_point(self):
        pts = [(FusedPoint(1.0, 1.0, 0, 1.0, 0, 1), 1.0), (FusedPoint(3.0, 3.0, 0, 1.0, 0, 2), 0.5)]
        self.assertEqual(lg.nearest_point(pts, 1.2, 1.1), (1.0, 1.0))
        self.assertEqual(lg.nearest_point(pts, 3.1, 2.9), (3.0, 3.0))
        self.assertIsNone(lg.nearest_point(pts, 10.0, 10.0))
        self.assertEqual(lg.nearest_point([(2.0, 2.0)], 2.5, 2.0), (2.0, 2.0))
        self.assertIsNone(lg.nearest_point([], 0, 0))

    def test_sample_grid(self):
        g = store_sim.StoreGrid([], (0.0, 0.0, 1000.0, 1000.0), 100.0)
        arr = np.zeros(g.walkable.shape)
        arr[3, 5] = 0.4
        self.assertAlmostEqual(lg.sample_grid(g, arr, 1.75, 2.75), 0.4)
        self.assertEqual(lg.sample_grid(g, arr, -1.0, 2.0), 0.0)
        self.assertEqual(lg.sample_grid(g, arr, 99.0, 2.0), 0.0)

    def walk(self, speed=1.2, secs=30.0):
        h = lg.TrailHistory()
        t = 0.0
        while t <= secs + 1e-9:
            h.push(t, speed * t, 5.0)
            t += 0.1                    # pushes faster than HISTORY_DT_S: only every 0.2 s is kept
        return h

    def test_history_is_thinned_and_pruned(self):
        h = self.walk(secs=60.0)
        self.assertLessEqual(len(h.t), int((lg.TRAIL_SPAN_S + 1.0) / lg.HISTORY_DT_S) + 2)
        self.assertGreaterEqual(h.t[1] - h.t[0], lg.HISTORY_DT_S - 1e-6)

    def test_ghosts_follow_the_path(self):
        # a walker fast enough that every ghost is at least TRAIL_MIN_SEP_M from its neighbour for ANY TRAIL_LENGTH_S (on a very
        # short trail the ghosts are only a fraction of a second apart and the slow ones are hidden on purpose)
        ages = (0.0,) + tuple(lg.TRAIL_AGES_S)
        speed = max(1.2, 1.3 * lg.TRAIL_MIN_SEP_M / min(b - a for a, b in zip(ages, ages[1:])))
        h = self.walk(speed=speed, secs=30.0)
        now = (speed * 30.0, 5.0)
        gh = h.ghosts(30.0, now)
        self.assertEqual(len(gh), len(lg.TRAIL_AGES_S))
        for age, p in zip(lg.TRAIL_AGES_S, gh):
            self.assertIsNotNone(p)
            self.assertAlmostEqual(p[0], speed * (30.0 - age), delta=0.05)     # interpolated between samples
        xs = [p[0] for p in gh]
        self.assertTrue(all(b < a for a, b in zip(xs, xs[1:])))              # older = further back

    def test_slow_shopper_hides_the_ghosts_that_would_sit_on_top_of_them(self):
        # TRAIL_MIN_SEP_M: a ghost closer than this to the shopper (or the previous ghost) is hidden - no stack under someone
        # who barely moves
        h = self.walk(speed=0.1, secs=30.0)
        gh = h.ghosts(30.0, (0.1 * 30.0, 5.0))
        self.assertTrue(any(p is None for p in gh))

    def test_new_shopper_has_no_old_ghosts(self):
        h = lg.TrailHistory()
        for k in range(10):
            h.push(100.0 + 0.2 * k, k * 0.2, 0.0)
        gh = h.ghosts(101.8, (1.8, 0.0))
        self.assertIsNone(gh[-1])                                            # 17 s ago: before the first sample

    def test_standing_still_shows_no_stack(self):
        h = lg.TrailHistory()
        for k in range(150):
            h.push(0.2 * k, 4.0, 4.0)
        self.assertTrue(all(p is None for p in h.ghosts(29.8, (4.0, 4.0))))

    def test_gap_hides_ghosts(self):
        h = lg.TrailHistory()
        for k in range(20):
            h.push(0.2 * k, 0.2 * k, 0.0)
        for k in range(60, 80):                      # detections lost for ~8 s
            h.push(0.2 * k, 0.2 * k, 0.0)
        gh = h.ghosts(15.8, (15.8, 0.0), ages=(2.0, 9.0))
        self.assertIsNotNone(gh[0])
        self.assertIsNone(gh[1])

    def test_clock_going_back_resets(self):
        h = self.walk(secs=10.0)
        h.push(1.0, 0.0, 0.0)
        self.assertEqual(len(h.t), 1)


if __name__ == "__main__":
    unittest.main()


class CometTest(unittest.TestCase):
    def _walk(self, speed=1.2, secs=30.0):
        h = lg.TrailHistory()
        t = 0.0
        while t <= secs:
            h.push(t, speed * t, 0.0)
            t += 0.2
        return h, secs, (speed * secs, 0.0)

    def test_same_span_and_ages_as_ghosts(self):
        self.assertEqual(lg.COMET_AGES_S[0], 0.0)
        self.assertEqual(lg.COMET_AGES_S[1:-1], lg.TRAIL_AGES_S)
        self.assertEqual(lg.COMET_AGES_S[-1], lg.TRAIL_SPAN_S)
        self.assertEqual(len(lg.comet_look_values()), len(lg.COMET_AGES_S) - 1)
        self.assertEqual(lg.comet_look_values()[-1][1], 0.0)        # the tip fades out completely

    def test_taper_and_texture(self):
        self.assertGreater(lg.comet_half_width(0.0), lg.comet_half_width(0.5 * lg.TRAIL_SPAN_S))
        self.assertGreater(lg.comet_half_width(0.5 * lg.TRAIL_SPAN_S), lg.comet_half_width(lg.TRAIL_SPAN_S))
        t = lg.comet_texture(0.28, 0.1)
        self.assertEqual(t.dtype, np.uint8)
        self.assertGreater(int(t[..., 3][:, 0].max()), int(t[..., 3][:, -1].max()))   # fades along the piece
        self.assertGreater(int(t[8, 10, 3]), int(t[0, 10, 3]))                        # soft across the width

    def test_walking_shopper_has_continuous_ribbon(self):
        h, now, xy = self._walk()
        pieces = lg.comet_pieces(h, now, xy)
        self.assertEqual(len(pieces), len(lg.COMET_AGES_S) - 1)
        self.assertTrue(all(p is not None and len(p) == lg.COMET_SUBDIV + 1 for p in pieces))
        for a, b in zip(pieces[:-1], pieces[1:]):                  # shared edge: no gap between pieces
            self.assertEqual(a[-1], b[0])
        (l, r) = pieces[0][0]                                      # head: width = 2 x head half width, across the walk
        self.assertAlmostEqual(abs(l[1] - r[1]), 2 * lg.COMET_HEAD_HALF_WIDTH_M, places=3)
        self.assertAlmostEqual(l[0], r[0], places=3)

    def test_standing_still_or_no_position_draws_nothing(self):
        h = lg.TrailHistory()
        for k in range(150):
            h.push(k * 0.2, 5.0, 5.0)
        self.assertTrue(all(p is None for p in lg.comet_pieces(h, 29.8, (5.0, 5.0))))
        self.assertTrue(all(p is None for p in lg.comet_pieces(h, 29.8, None)))

    def test_path_gap_hides_only_that_piece(self):
        now = 29.8
        a0 = lg.TRAIL_AGES_S[1] + 0.1            # the hole starts just behind the second ghost and lasts 2 s (> TRAIL_MAX_GAP_S)
        h = lg.TrailHistory()
        for k in range(150):
            t = k * 0.2
            if not (now - a0 - 2.0 < t < now - a0):
                h.push(t, 1.2 * t, 0.0)
        pieces = lg.comet_pieces(h, now, (1.2 * now, 0.0))
        self.assertIsNotNone(pieces[0])
        self.assertTrue(any(p is None for p in pieces))


class FloorImageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = store_sim.StoreGrid([], (0.0, 0.0, 1000.0, 1000.0), 100.0)

    def test_image_is_organic_and_fixed_scale(self):
        g = self.grid
        quiet, busy = np.zeros(g.walkable.shape), np.zeros(g.walkable.shape)
        quiet[8:13, 6:11] = 0.1
        busy[8:13, 6:11] = 0.4
        a, b = lg.live_floor_image(g, quiet), lg.live_floor_image(g, busy)
        self.assertEqual(a.dtype, np.uint8)
        self.assertEqual(a.shape[2], 4)
        self.assertLess(int(a[..., 3].max()), int(b[..., 3].max()))          # fixed scale: busier = stronger
        self.assertEqual(int(lg.live_floor_image(g, np.zeros(g.walkable.shape))[..., 3].max()), 0)
        ys, xs = np.nonzero(b[..., 3] > 40)
        self.assertGreater(len(xs), 4)
        self.assertLess(len(xs), b.shape[0] * b.shape[1] // 2)       # a patch, not the whole floor
