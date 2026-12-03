"""Unit tests for store_sim.py (pure numpy - no Isaac Sim needed).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import store_sim  # noqa: E402
from store_sim import Fixture  # noqa: E402

U = 100.0  # stage units per metre (cm, like the supermarket stage)


def small_store():
    """20 x 14 m room: one shelf aisle, a wall fridge, produce, bakery, one open + one closed checkout."""
    fixtures = [
        Fixture("SM_Shelf_1A", "shelf", (400, 600, 1000, 700), ["Cola", "Chips"]),
        Fixture("SM_Shelf_1B", "shelf", (400, 900, 1000, 1000), ["Rice"]),
        Fixture("SM_WallRefrigerator", "wall_fridge", (200, 1300, 800, 1390)),
        Fixture("SM_WoodStand_01", "produce", (1500, 800, 1700, 1000), ["Apples"]),
        Fixture("SM_BakeryCounter01", "bakery", (1200, 1300, 1600, 1390), ["Bread"]),
        Fixture("SM_CheckoutCounter_01", "checkout", (700, 200, 830, 430), status="OPEN"),
        Fixture("SM_CheckoutCounter_02", "checkout", (920, 200, 1050, 430), status="CLOSED"),
    ]
    grid, dests, checkouts = store_sim.build_store(fixtures, [], (0, 0, 2000, 1400), U, entrance=(900, 50))
    return fixtures, grid, dests, checkouts


class StoreGridTest(unittest.TestCase):
    def test_fixtures_block_walking(self):
        fixtures, grid, _, _ = small_store()
        for f in fixtures:
            inside = (grid.ga > f.rect[0]) & (grid.ga < f.rect[2]) & (grid.gb > f.rect[1]) & (grid.gb < f.rect[3])
            self.assertFalse((inside & grid.walkable).any(), f.name)

    def test_entrance_and_checkouts(self):
        _, grid, _, checkouts = small_store()
        self.assertTrue(grid.entrance_cells)
        for i, j in grid.entrance_cells:
            a, b = grid.center_of(i, j)
            self.assertLess(np.hypot(a - 900, b - 50), 1.6 * U)
        open_co, closed_co = checkouts
        self.assertTrue(open_co.usable)
        self.assertFalse(closed_co.usable)
        self.assertGreaterEqual(len(open_co.slot_cells), 2)
        # queue runs away from the entrance (entrance is at low b, so slots go to higher b)
        self.assertGreater(open_co.slot_cells[1][1], open_co.pay_cell[1])

    def test_destinations_per_zone(self):
        _, _, dests, _ = small_store()
        zones = {d.zone for d in dests}
        self.assertEqual(zones, {"aisle", "fridge", "produce", "bakery"})
        aisle = next(d for d in dests if d.zone == "aisle")
        self.assertEqual(aisle.name, "Aisle 1")
        self.assertEqual(sorted(aisle.fixtures), ["SM_Shelf_1A", "SM_Shelf_1B"])

    def test_customer_area_limits_floor(self):
        fixtures = [Fixture("SM_Shelf_1A", "shelf", (400, 600, 1000, 700))]
        grid, _, _ = store_sim.build_store(fixtures, [], (0, 0, 2000, 1400), U,
                                           area_rects=[(0, 0, 2000, 1000)], entrance=(900, 50))
        self.assertFalse(grid.walkable[grid.gb > 1000].any())


class ShopSimTest(unittest.TestCase):
    def run_sim(self, seconds=1800, seed=3):
        fixtures, grid, dests, checkouts = small_store()
        sim = store_sim.ShopSim(grid, dests, checkouts, num_customers=12, seed=seed)
        solid = [f.rect for f in fixtures]
        margin = 0.1 * U
        for _ in range(int(seconds)):
            sim.step(1.0)
            for c in sim.customers:
                for r in solid:  # nobody walks through a fixture
                    self.assertFalse(r[0] + margin < c.pos[0] < r[2] - margin and r[1] + margin < c.pos[1] < r[3] - margin)
            for co in checkouts:
                self.assertEqual(len(co.queue), len({id(c) for c in co.queue}))
        return sim, dests, checkouts

    def test_full_trips(self):
        sim, dests, checkouts = self.run_sim()
        self.assertEqual(len(sim.customers), 12)
        self.assertGreater(sim.trip_count, 5)
        self.assertGreater(sim.avg_trip_s(), 60)
        for zone in ("aisle", "fridge", "produce", "bakery", "checkout"):
            self.assertGreater(sim.zone_visits[zone], 0, zone)
        open_co, closed_co = checkouts
        self.assertGreater(open_co.served, 0)
        self.assertEqual(closed_co.served, 0)
        self.assertEqual(closed_co.queue, [])

    def test_heat_reaches_every_destination(self):
        sim, dests, _ = self.run_sim()
        for d in dests:
            self.assertGreater(sum(sim.heat[c] for c in d.cells), 0, d.name)
        t = sim.heat_normalized()
        self.assertTrue((t[~sim.g.walkable] == 0).all())
        self.assertLessEqual(t.max(), 1.0)

    # ---- short heat memory (live heatmap): HEAT_HALF_LIFE_S = 90 simulated seconds
    def _empty_sim(self):
        _, grid, dests, checkouts = small_store()
        return store_sim.ShopSim(grid, dests, checkouts, num_customers=0, seed=3)

    def test_single_visit_halves_after_one_half_life(self):
        sim = self._empty_sim()
        cell = tuple(np.argwhere(sim.g.walkable)[0])
        sim.heat[cell] = 100.0                      # one visit's worth of heat, nobody else around
        for _ in range(int(store_sim.HEAT_HALF_LIFE_S)):
            sim.step(1.0)
        self.assertAlmostEqual(sim.heat[cell] / 100.0, 0.5, delta=0.05 * 0.5)   # +-5 % of the expected 50 %

    def test_heat_gone_five_minutes_after_last_visit(self):
        sim = self._empty_sim()
        cell = tuple(np.argwhere(sim.g.walkable)[0])
        sim.heat[cell] = 100.0
        sim.prewarm(300)                            # ~3.3 half-lives -> about 10 %; assert below 10 %
        self.assertLess(sim.heat[cell] / 100.0, 0.10)

    def test_queued_customer_cell_stays_hot(self):
        """Shoppers standing at the checkout (heat x2 per second) keep the top of the normalised range even
        with the short memory, because they keep re-heating the same cells."""
        for seed in (3, 4, 5):
            _, grid, dests, checkouts = small_store()
            sim = store_sim.ShopSim(grid, dests, checkouts, num_customers=12, seed=seed)
            sim.prewarm(1800)
            t = sim.heat_normalized()
            open_co = checkouts[0]
            self.assertGreaterEqual(t[open_co.pay_cell], 0.9, seed)

    def test_heat_image_ref_smoothing(self):
        _, grid, _, _ = small_store()
        heat = np.where(grid.walkable, np.random.RandomState(1).rand(*grid.walkable.shape), 0.0)
        plain, ref = store_sim.heat_image(grid, heat, return_ref=True)
        np.testing.assert_array_equal(plain, store_sim.heat_image(grid, heat))      # default behaviour unchanged
        _, ref2 = store_sim.heat_image(grid, heat, prev_ref=ref * 2.0, return_ref=True)
        self.assertAlmostEqual(ref2, 0.8 * ref * 2.0 + 0.2 * ref, places=9)

    def test_deterministic(self):
        a, _, _ = self.run_sim(600, seed=5)
        b, _, _ = self.run_sim(600, seed=5)
        np.testing.assert_allclose(a.heat, b.heat)

    def test_new_sim_resets_shared_layout(self):
        _, grid, dests, checkouts = small_store()
        first = store_sim.ShopSim(grid, dests, checkouts, num_customers=12, seed=1)
        first.prewarm(900)
        self.assertTrue(any(co.queue or co.served for co in checkouts))
        second = store_sim.ShopSim(grid, dests, checkouts, num_customers=12, seed=2)
        self.assertTrue(all(c in second.customers for co in checkouts for c in co.queue))
        self.assertEqual(sum(co.served for co in checkouts), 0)
        second.prewarm(900)
        self.assertGreater(second.trip_count, 0)
        self.assertTrue(all(c in second.customers for co in checkouts for c in co.queue))

    def test_kinds_mix(self):
        sim, _, _ = self.run_sim(1800, seed=11)
        self.assertEqual(set(sim.kinds()) | {"cart", "basket"}, {"cart", "basket"})


class AisleRankTest(unittest.TestCase):
    """Aisle ranking: score = 0.5 * footfall_norm + 0.5 * sales_norm (store_sim.rank_aisles)."""

    @staticmethod
    def aisle(name, visits, units):
        d = store_sim.Destination(name, "aisle", [], (0, 0, 1, 1), [])
        d.visits, d.sales_units = visits, units
        return d

    def test_score_is_half_footfall_half_sales(self):
        a = self.aisle("Aisle 1", 100, 10)      # most visited, sells little
        b = self.aisle("Aisle 2", 60, 50)       # fewer visits, best seller
        c = self.aisle("Aisle 3", 80, 20)
        ranked = store_sim.rank_aisles([a, b, c])
        self.assertEqual([r.dest.name for r in ranked], ["Aisle 2", "Aisle 1", "Aisle 3"])
        r2 = ranked[0]
        self.assertAlmostEqual(r2.footfall_norm, 0.6)
        self.assertAlmostEqual(r2.sales_norm, 1.0)
        self.assertAlmostEqual(r2.score, 0.8)
        self.assertEqual((r2.visits, r2.sales_units), (60, 50))
        self.assertAlmostEqual(ranked[1].score, 0.5 * 1.0 + 0.5 * 0.2)
        self.assertAlmostEqual(ranked[2].score, 0.5 * 0.8 + 0.5 * 0.4)
        # equal scores (0.6 each, float noise aside) -> more visits first
        self.assertAlmostEqual(ranked[1].score, ranked[2].score)

    def test_weights(self):
        a, b = self.aisle("Aisle 1", 100, 10), self.aisle("Aisle 2", 60, 50)
        self.assertEqual(store_sim.rank_aisles([a, b], (1.0, 0.0))[0].dest.name, "Aisle 1")   # footfall only
        self.assertEqual(store_sim.rank_aisles([a, b], (0.0, 1.0))[0].dest.name, "Aisle 2")   # sales only
        self.assertEqual(store_sim.AISLE_RANK_WEIGHTS, (0.5, 0.5))

    def test_parse_rank_weights(self):
        self.assertEqual(store_sim.parse_rank_weights([0.7, 0.3]), (0.7, 0.3))
        self.assertEqual(store_sim.parse_rank_weights("0.6, 0.4"), (0.6, 0.4))
        for bad in (None, [], [1.0], [0.5, 0.5, 0.0], "x,y", [-1.0, 2.0], [0.0, 0.0], [float("nan"), 1.0]):
            self.assertEqual(store_sim.parse_rank_weights(bad), (0.5, 0.5), bad)

    def test_nothing_yet_and_ties(self):
        a, b = self.aisle("Aisle 1", 0, 0), self.aisle("Aisle 2", 0, 0)
        ranked = store_sim.rank_aisles([a, b])
        self.assertEqual([r.score for r in ranked], [0.0, 0.0])
        self.assertEqual([r.dest.name for r in ranked], ["Aisle 1", "Aisle 2"])   # given order kept
        self.assertEqual(store_sim.rank_aisles([]), [])
        c, d = self.aisle("Aisle 3", 10, 0), self.aisle("Aisle 4", 0, 0)
        self.assertEqual([r.dest.name for r in store_sim.rank_aisles([d, c])], ["Aisle 3", "Aisle 4"])

    def test_sim_counts_units_per_aisle(self):
        fixtures = [
            Fixture("SM_Shelf_1A", "shelf", (400, 600, 1000, 700), ["Cola", "Chips"]),
            Fixture("SM_Shelf_1B", "shelf", (400, 900, 1000, 1000), ["Rice"]),
            Fixture("SM_Shelf_2A", "shelf", (1200, 600, 1800, 700), ["Soap"]),
            Fixture("SM_CheckoutCounter_01", "checkout", (700, 200, 830, 430), status="OPEN"),
        ]
        grid, dests, checkouts = store_sim.build_store(fixtures, [], (0, 0, 2000, 1400), U, entrance=(900, 50))
        sim = store_sim.ShopSim(grid, dests, checkouts, num_customers=12, seed=4)
        sim.prewarm(1800)
        aisles = [d for d in dests if d.zone == "aisle"]
        self.assertEqual(len(aisles), 2)
        self.assertEqual(sum(d.sales_units for d in aisles), sum(sim.sales.values()))
        for d in aisles:
            self.assertEqual(d.sales_units, sum(sim.sales[i] for i in d.items))
        ranked = sim.aisle_scores()
        self.assertEqual(sim.top_aisles(), [r.dest for r in ranked])
        self.assertEqual(sim.top_aisles(1), [ranked[0].dest])
        self.assertGreaterEqual(ranked[0].score, ranked[1].score)
        self.assertAlmostEqual(max(r.footfall_norm for r in ranked), 1.0)
        self.assertAlmostEqual(max(r.sales_norm for r in ranked), 1.0)
        # a new simulation on the same layout starts from zero units
        store_sim.ShopSim(grid, dests, checkouts, num_customers=12, seed=5)
        self.assertEqual([d.sales_units for d in aisles], [0, 0])


class MovementTest(unittest.TestCase):
    """Real walking pace, gentle stops, smooth turning, straight paths that stay on the floor."""

    def setUp(self):
        _, self.grid, dests, checkouts = small_store()
        self.sim = store_sim.ShopSim(self.grid, dests, checkouts, num_customers=10, seed=5)

    def test_speed_and_turn_limits(self):
        dt = 0.1
        max_turn = math.radians(store_sim.TURN_RATE_DPS) * dt + 1e-6
        prev = {c.id: (c.pos, c.heading) for c in self.sim.customers}
        for _ in range(3000):                       # 5 simulated minutes
            self.sim.step(dt)
            for c in self.sim.customers:
                if c.id in prev:
                    (pa, pb), h = prev[c.id]
                    moved = math.hypot(c.pos[0] - pa, c.pos[1] - pb) / U
                    self.assertLessEqual(moved, store_sim.WALK_SPEED_MPS[c.kind] * dt * 1.001)
                    self.assertLessEqual(abs(store_sim._angle_diff(c.heading, h)), max_turn)
            prev = {c.id: (c.pos, c.heading) for c in self.sim.customers}

    def test_eases_in(self):
        """Nobody jumps to full speed: speed grows by at most ACCEL_MPS2 * dt per step."""
        dt = 0.1
        last = {c.id: c.speed for c in self.sim.customers}
        for _ in range(600):
            self.sim.step(dt)
            for c in self.sim.customers:
                if c.id in last:
                    self.assertLessEqual(c.speed - last[c.id], store_sim.ACCEL_MPS2 * U * dt + 1e-6)
            last = {c.id: c.speed for c in self.sim.customers}

    def test_straight_paths_stay_on_floor(self):
        g = self.grid
        for c in self.sim.customers:
            pts = [c.pos] + list(c.waypoints)
            for p, q in zip(pts, pts[1:]):
                self.assertTrue(g.line_clear(p, q, 0.0), (p, q))

    def test_astar_matches_bfs_length(self):
        """A* returns a shortest path: same length as a plain breadth-first search."""
        g = self.grid
        cells = [tuple(c) for c in np.argwhere(g.walkable)]
        rng = np.random.default_rng(1)
        for _ in range(20):
            s, t = (cells[k] for k in rng.choice(len(cells), 2, replace=False))
            dist = {s: 0}
            q = [s]
            while q:
                a, b = q.pop(0)
                for n in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                    if 0 <= n[0] < g.nx and 0 <= n[1] < g.ny and g.walkable[n] and n not in dist:
                        dist[n] = dist[(a, b)] + 1
                        q.append(n)
            route = g.path(s, t)
            self.assertEqual(route is None, t not in dist)
            if route is not None:
                self.assertEqual(len(route), dist[t])


class HeatImageTest(unittest.TestCase):
    def image(self, heat_fn):
        _, grid, _, _ = small_store()
        heat = np.where(grid.walkable, heat_fn(grid), 0.0)
        return grid, store_sim.heat_image(grid, heat)

    def test_size_and_type(self):
        grid, img = self.image(lambda g: 1.0)
        px = store_sim.HEAT_IMAGE_PX_PER_CELL
        self.assertEqual(img.shape, (grid.ny * px, grid.nx * px, 4))
        self.assertEqual(img.dtype, np.uint8)

    def test_no_heat_faint_floor_tint(self):
        """No traffic anywhere: the customer floor is only the faint tint, nothing more."""
        _, img = self.image(lambda g: 0.0)
        expected = round(store_sim.HEAT_FLOOR_ALPHA * 255)
        self.assertEqual(int(img[..., 3].max()), expected)
        tinted = img[..., 3] == expected
        self.assertTrue(tinted.any())
        np.testing.assert_array_equal(img[tinted][0, :3], np.round(np.asarray(store_sim.HEAT_FLOOR_TINT) * 255))

    def test_transparent_on_fixtures(self):
        grid, img = self.image(lambda g: 1.0)
        px = store_sim.HEAT_IMAGE_PX_PER_CELL
        i, j = grid.cell_of(700, 650)              # middle of shelf SM_Shelf_1A
        self.assertFalse(grid.walkable[i, j])
        row, col = (grid.ny - 1 - j) * px + px // 2, i * px + px // 2   # north up
        self.assertEqual(int(img[row, col, 3]), 0)

    def test_soft_edges(self):
        """A single hot spot fades out gradually: many distinct opacity levels, no hard step."""
        def spot(g):
            i, j = g.cell_of(1300, 600)
            h = np.zeros((g.nx, g.ny))
            h[i, j] = 100.0
            return h
        _, img = self.image(spot)
        alpha = img[..., 3]
        self.assertGreater(int(alpha.max()), 100)
        self.assertGreater(len(np.unique(alpha[alpha > 0])), 20)

    def test_colour_scale(self):
        np.testing.assert_allclose(store_sim.heat_color(0.0), store_sim.HEAT_STOPS[0][1])
        np.testing.assert_allclose(store_sim.heat_color(1.0), store_sim.HEAT_STOPS[-1][1])
        r, g, b = store_sim.heat_color(1.0)
        self.assertGreater(r, b)                    # hot = red
        r, g, b = store_sim.heat_color(0.0)
        self.assertGreater(b, r)                    # cold = blue


if __name__ == "__main__":
    unittest.main()
