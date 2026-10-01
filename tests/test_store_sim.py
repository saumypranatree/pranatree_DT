"""Unit tests for store_sim.py (pure numpy - no Isaac Sim needed).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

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


class HeatStripsTest(unittest.TestCase):
    def test_strips_only_on_walkable_blocks(self):
        _, grid, _, _ = small_store()
        t = np.where(grid.walkable, 0.9, 0.0)
        strips = store_sim.heat_strips(grid, t)
        self.assertTrue(strips)
        for i0, i1, j, level in strips:
            self.assertLessEqual(i0, i1)
            self.assertEqual(level, store_sim.HEAT_LEVELS - 1)


if __name__ == "__main__":
    unittest.main()
