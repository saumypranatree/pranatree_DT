"""Unit tests for dt_clock.py (twin clock, freezable for video capture - pure Python).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import dt_clock  # noqa: E402


class DtClockTest(unittest.TestCase):
    def setUp(self):
        dt_clock.reset()

    def tearDown(self):
        dt_clock.reset()

    def test_running_matches_monotonic(self):
        a = time.monotonic()
        t = dt_clock.now()
        b = time.monotonic()
        self.assertFalse(dt_clock.is_frozen())
        self.assertTrue(a <= t <= b)

    def test_freeze_holds_value(self):
        t = dt_clock.freeze()
        time.sleep(0.02)
        self.assertTrue(dt_clock.is_frozen())
        self.assertEqual(dt_clock.now(), t)

    def test_freeze_at_value_set_and_advance(self):
        dt_clock.freeze(100.0)
        self.assertEqual(dt_clock.now(), 100.0)
        dt_clock.set(250.5)
        self.assertEqual(dt_clock.now(), 250.5)
        dt_clock.advance(1.0 / 30.0)
        self.assertAlmostEqual(dt_clock.now(), 250.5 + 1.0 / 30.0, places=12)

    def test_frame_stepping_exact(self):
        t0 = 1000.0
        dt_clock.freeze(t0)
        for f in range(90):
            dt_clock.set(t0 + f / 30.0)
            self.assertEqual(dt_clock.now(), t0 + f / 30.0)

    def test_release_is_continuous(self):
        dt_clock.freeze(5000.0)
        dt_clock.release()
        self.assertFalse(dt_clock.is_frozen())
        t = dt_clock.now()
        self.assertGreaterEqual(t, 5000.0)
        self.assertLess(t, 5000.5)
        time.sleep(0.02)
        self.assertGreater(dt_clock.now(), t)

    def test_running_set_and_advance(self):
        dt_clock.set(10.0)
        self.assertAlmostEqual(dt_clock.now(), 10.0, delta=0.05)
        dt_clock.advance(40.0)
        self.assertAlmostEqual(dt_clock.now(), 50.0, delta=0.05)

    def test_release_when_running_is_noop(self):
        a = dt_clock.now()
        dt_clock.release()
        self.assertAlmostEqual(dt_clock.now(), a, delta=0.05)


if __name__ == "__main__":
    unittest.main()
