"""Unit tests for store_day.py and the day target of store_sim.ShopSim (pure Python / numpy, no Isaac Sim needed)."""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
sys.path.insert(0, os.path.dirname(__file__))
import store_day  # noqa: E402
import store_sim  # noqa: E402
from test_store_sim import small_store  # noqa: E402


class Curve(unittest.TestCase):
    def test_empty_at_6am_and_few_at_9am_busiest_at_6pm(self):
        self.assertEqual(store_day.target_customers(6.0, 40), 0)
        self.assertEqual(store_day.target_customers(9.0, 40), 6)
        self.assertEqual(store_day.target_customers(18.0, 40), 40)
        self.assertLess(store_day.target_customers(23.0, 40), store_day.target_customers(21.0, 40))

    def test_order_of_the_demo_hours(self):
        n = [store_day.target_customers(h, 40) for h in (6, 9, 12, 15, 18)]
        self.assertEqual(n, sorted(n))
        self.assertEqual(len(set(n)), 5)

    def test_clamped(self):
        self.assertEqual(store_day.target_customers(3.0, 40), 0)
        self.assertEqual(store_day.target_customers(30.0, 40), store_day.target_customers(23.0, 40))
        self.assertEqual(store_day.target_customers(18.0, 0), 0)

    def test_format(self):
        self.assertEqual(store_day.format_hour(6), "6:00 AM")
        self.assertEqual(store_day.format_hour(12), "12:00 PM")
        self.assertEqual(store_day.format_hour(23), "11:00 PM")
        self.assertEqual(store_day.format_hour(18.5), "6:30 PM")


class Clock(unittest.TestCase):
    def test_three_minute_day(self):
        c = store_day.DayClock()
        c.step(store_day.DAY_REAL_S / 2)
        self.assertAlmostEqual(c.hour, store_day.DAY_START_H + store_day.DAY_HOURS / 2, places=6)

    def test_wraps_to_6am(self):
        c = store_day.DayClock(23.0)
        self.assertTrue(c.step(store_day.HOUR_REAL_S * 0.5))
        self.assertGreaterEqual(c.hour, store_day.DAY_START_H)
        self.assertLess(c.hour, 7.0)

    def test_paused_and_set(self):
        c = store_day.DayClock(12.0, playing=False)
        c.step(100.0)
        self.assertEqual(c.hour, 12.0)
        self.assertEqual(c.set_hour(99), store_day.DAY_END_H)
        self.assertEqual(c.set_hour(float("nan")), store_day.DAY_START_H)


class DayTarget(unittest.TestCase):
    def make(self, n=12):
        _, grid, dests, checkouts = small_store()
        return store_sim.ShopSim(grid, dests, checkouts, num_customers=n, seed=7)

    def test_default_is_the_old_fixed_crowd(self):
        sim = self.make()
        sim.prewarm(300)
        self.assertEqual(len(sim.customers), 12)

    def test_jump_sets_exact_count(self):
        sim = self.make()
        sim.apply_target_now(3)
        self.assertEqual(len(sim.customers), 3)
        sim.apply_target_now(12)
        self.assertEqual(len(sim.customers), 12)
        sim.apply_target_now(99)
        self.assertEqual(len(sim.customers), 12)           # never above the maximum
        sim.apply_target_now(0)
        self.assertEqual(len(sim.customers), 0)
        sim.prewarm(60)                                    # an empty store steps without error
        self.assertEqual(len(sim.customers), 0)

    def test_crowd_follows_a_falling_and_rising_target(self):
        sim = self.make()
        sim.set_target(2)
        sim.prewarm(900)
        self.assertLessEqual(len(sim.customers), 2)
        sim.set_target(10)
        sim.prewarm(300)
        self.assertEqual(len(sim.customers), 10)
        ids = [c.id for c in sim.customers]
        self.assertEqual(len(ids), len(set(ids)))

    def test_empty_store_has_no_heat_once_it_decayed(self):
        sim = self.make()
        sim.heat_half_life_s = store_day.HEAT_HALF_LIFE_S
        sim.apply_target_now(0)
        sim.heat[:] = 0.0
        sim.prewarm(60)
        self.assertEqual(float(sim.heat.max()), 0.0)

    def test_more_shoppers_more_heat(self):
        def total(n):
            sim = self.make(12)
            sim.heat_half_life_s = store_day.HEAT_HALF_LIFE_S
            sim.apply_target_now(n)
            sim.heat[:] = 0.0
            sim.prewarm(int(3 * store_day.HEAT_HALF_LIFE_S))
            return float(sim.heat.sum())
        self.assertLess(total(2), total(12))


if __name__ == "__main__":
    unittest.main()


class Separation(unittest.TestCase):
    """Shoppers are DRAWN walking around each other, not through each other (ShopSim._separate / draw_pos). The simulation
    positions (c.pos) are untouched."""

    def make(self, n=12):
        _, grid, dests, checkouts = small_store()
        return store_sim.ShopSim(grid, dests, checkouts, num_customers=n, seed=11)

    @staticmethod
    def gap(sim, a, b):
        pa, pb = sim.draw_pos(a), sim.draw_pos(b)
        return ((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2) ** 0.5 / sim.g.u

    def test_two_shoppers_on_the_same_spot_are_drawn_apart(self):
        sim = self.make(2)
        a, b = sim.customers
        b.pos = (a.pos[0] + 5.0, a.pos[1])                      # 5 cm apart
        a.waypoints, b.waypoints = [], []
        a.state = b.state = "walk"
        pos = (a.pos, b.pos)
        for _ in range(8):
            sim._separate(0.1)
        self.assertGreater(self.gap(sim, a, b), store_sim.MIN_SEPARATION_M * 0.9)
        self.assertEqual((a.pos, b.pos), pos)                    # the simulated positions did not move

    def test_the_offset_fades_when_they_part(self):
        sim = self.make(2)
        a, b = sim.customers
        b.pos = (a.pos[0] + 5.0, a.pos[1])
        a.waypoints, b.waypoints = [], []
        a.state = b.state = "walk"
        for _ in range(8):
            sim._separate(0.1)
        b.pos = (b.pos[0] + 900.0, b.pos[1])                    # far away now
        for _ in range(100):
            sim._separate(0.1)
        self.assertLess(abs(a.off[0]) + abs(a.off[1]), 1.0)

    def test_a_standing_shopper_is_not_pushed(self):
        sim = self.make(2)
        a, b = sim.customers
        b.pos = (a.pos[0] + 10.0, a.pos[1])
        a.state, a.waypoints = "pay", []
        b.state, b.waypoints = "walk", []
        for _ in range(30):
            sim._separate(0.1)
        self.assertEqual(a.off, (0.0, 0.0))
        self.assertNotEqual(b.off, (0.0, 0.0))

    def test_nobody_is_drawn_in_a_blocked_cell_that_the_path_avoids(self):
        sim = self.make(12)
        sim.prewarm(600)
        for _ in range(600):
            sim.step(0.5)
            for c in sim.customers:
                if c.off != (0.0, 0.0):
                    p = sim.draw_pos(c)
                    self.assertTrue(sim.g.walkable[sim.g.cell_of(*p)], f"customer {c.id} drawn in a blocked cell")
                self.assertLessEqual(math.hypot(*c.off), store_sim.MAX_OFFSET_M * sim.g.u + 1e-6)

    def test_drawn_overlap_is_rare(self):
        sim = self.make(12)
        sim.prewarm(300)
        u = sim.g.u
        close = samples = 0
        for k in range(1800):
            sim.step(0.5)
            P = np.array([sim.draw_pos(c) for c in sim.customers]) / u
            D = np.linalg.norm(P[:, None] - P[None], axis=2) + np.eye(len(P)) * 9
            close += int((D < 0.35).any(1).sum())
            samples += len(P)
        self.assertLess(close / samples, 0.10)


if __name__ == "__main__":
    unittest.main()
