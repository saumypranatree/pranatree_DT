"""Unit tests for store_env.py (simulated store environment + incidents - pure Python, no Isaac Sim needed).

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import store_env as se  # noqa: E402

OBJECTS = {
    "/Root/SM_WallRefrigerator": {"type": "wall_fridge", "door_status": "CLOSED", "temperature_c": 3.4},
    "/Root/SM_WallRefrigerator_Door": {"type": "wall_fridge", "door_status": "CLOSED", "temperature_c": 3.1,
                                       "cabinet": "/Root/SM_WallRefrigerator"},
    "/Root/SM_WallRefrigerator_Door2": {"type": "wall_fridge", "door_status": "CLOSED", "temperature_c": 4.2,
                                        "cabinet": "/Root/SM_WallRefrigerator"},
    "/Root/SM_Refrigerator_01": {"type": "fridge", "door_status": "CLOSED", "temperature_c": 2.7},
    "/Root/SM_BakeryCounter01": {"type": "bakery", "temperature_c": 20.5},
    "/Root/SM_Shelf_1A": {"type": "shelf", "stock_percent": 80},
}
DOOR = "/Root/SM_WallRefrigerator_Door"
CAB = "/Root/SM_WallRefrigerator"


def model():
    m = se.EnvModel(seed=1)
    m.set_objects(OBJECTS)
    m.update(0.0)
    return m


class TestLevels(unittest.TestCase):
    def test_env_levels(self):
        self.assertEqual(se.level("air_temp_c", 22.0), "ok")
        self.assertEqual(se.level("air_temp_c", 26.5), "warning")
        self.assertEqual(se.level("air_temp_c", 17.0), "warning")
        self.assertEqual(se.level("air_temp_c", 28.5), "critical")
        self.assertEqual(se.level("air_temp_c", 15.0), "critical")
        self.assertEqual(se.level("humidity_pct", 45.0), "ok")
        self.assertEqual(se.level("humidity_pct", 65.0), "warning")
        self.assertEqual(se.level("humidity_pct", 18.0), "critical")
        self.assertEqual(se.level("co2_ppm", 900.0), "ok")
        self.assertEqual(se.level("co2_ppm", 1200.0), "warning")
        self.assertEqual(se.level("co2_ppm", 1600.0), "critical")

    def test_temp_range(self):
        self.assertFalse(se.temp_out_of_range("wall_fridge", 4.9))
        self.assertTrue(se.temp_out_of_range("wall_fridge", 5.1))
        self.assertTrue(se.temp_out_of_range("bakery", 24.5))
        self.assertFalse(se.temp_out_of_range("produce", 30.0))   # produce has no temperature alert


class TestNormal(unittest.TestCase):
    def test_normal_values_stay_ok_for_hours(self):
        m = model()
        for t in range(0, 4 * 3600, 37):
            v = m.values(float(t))
            for key in se.ENV_LIMITS:
                self.assertEqual(se.level(key, v[key]), "ok", (t, key, v[key]))
            self.assertGreater(v["co2_ppm"], 440)
            self.assertLess(v["co2_ppm"], 560)

    def test_co2_grows_with_people(self):
        self.assertAlmostEqual(se.steady_co2(0), se.OUTDOOR_CO2)
        self.assertGreater(se.steady_co2(60), se.steady_co2(30))

    def test_no_offsets_without_incidents(self):
        m = model()
        for p, e in OBJECTS.items():
            self.assertEqual(m.fixture_offset(p, e["type"], 100.0), 0.0)


class TestIncidents(unittest.TestCase):
    def test_fridge_failure_whole_cabinet_from_a_door(self):
        m = model()
        inc = m.trigger(0.0, "fridge_failure", DOOR)
        self.assertEqual(inc["target"], CAB)
        for p in (CAB, DOOR, "/Root/SM_WallRefrigerator_Door2"):
            self.assertAlmostEqual(m.fixture_offset(p, "wall_fridge", 40.0), 40 * se.FRIDGE_FAIL_RATE)
            self.assertAlmostEqual(m.fixture_offset(p, "wall_fridge", 1000.0), se.FRIDGE_FAIL_C)
        self.assertEqual(m.fixture_offset("/Root/SM_Refrigerator_01", "fridge", 1000.0), 0.0)
        # a 3.1 deg C door is out of its 2..5 range after ~40 s (demo speed)
        self.assertTrue(se.temp_out_of_range("wall_fridge", 3.1 + m.fixture_offset(DOOR, "wall_fridge", 40.0)))
        self.assertFalse(se.temp_out_of_range("wall_fridge", 3.1 + m.fixture_offset(DOOR, "wall_fridge", 30.0)))

    def test_fridge_failure_random_target(self):
        m = model()
        inc = m.trigger(0.0, "fridge_failure")
        self.assertIn(inc["target"], (CAB, "/Root/SM_Refrigerator_01"))
        self.assertGreater(m.fixture_offset(inc["target"], "wall_fridge", 10.0), 0.0)

    def test_door_open_warms_and_shows_open(self):
        m = model()
        inc = m.trigger(0.0, "door_open", DOOR)
        self.assertEqual(inc["target"], DOOR)
        self.assertEqual(m.door_status(DOOR, "CLOSED"), "OPEN")
        self.assertAlmostEqual(m.fixture_offset(DOOR, "wall_fridge", 50.0), 50 * se.DOOR_OPEN_RATE)
        self.assertAlmostEqual(m.fixture_offset(DOOR, "wall_fridge", 1000.0), se.DOOR_OPEN_C)

    def test_door_open_never_picks_a_cabinet(self):
        m = model()
        for _ in range(3):   # 3 doors: two wall-fridge doors + one fridge
            inc = m.trigger(0.0, "door_open", CAB)
            self.assertNotEqual(inc["target"], CAB)
        self.assertIsNone(m.trigger(0.0, "door_open"))   # all doors already open

    def test_open_door_in_data_warms(self):
        objs = dict(OBJECTS)
        objs[DOOR] = dict(objs[DOOR], door_status="OPEN")
        m = se.EnvModel(seed=1)
        m.set_objects(objs)
        m.update(0.0)
        self.assertGreater(m.fixture_offset(DOOR, "wall_fridge", 30.0), 1.0)
        objs[DOOR] = dict(objs[DOOR], door_status="CLOSED")   # closed in the data file -> cools down again
        m.set_objects(objs)
        m.update(100.0)
        self.assertAlmostEqual(m.fixture_offset(DOOR, "wall_fridge", 100.0 + se.RESET_S), 0.0)

    def test_ventilation_failure_co2_timing(self):
        m = model()
        m.trigger(0.0, "ventilation_failure")
        co2 = lambda t: m.values(t)["co2_ppm"]   # noqa: E731
        self.assertEqual(se.level("co2_ppm", co2(20.0)), "ok")
        self.assertEqual(se.level("co2_ppm", co2(60.0)), "warning")
        self.assertEqual(se.level("co2_ppm", co2(100.0)), "critical")

    def test_ac_failure_air_and_bakery(self):
        m = model()
        m.trigger(0.0, "ac_failure")
        self.assertEqual(m.worst_level(30.0), "ok")
        self.assertIn(se.level("air_temp_c", m.values(90.0)["air_temp_c"]), ("warning", "critical"))
        self.assertEqual(se.level("air_temp_c", m.values(130.0)["air_temp_c"]), "critical")
        self.assertTrue(se.temp_out_of_range("bakery", 20.5 + m.fixture_offset("/Root/SM_BakeryCounter01", "bakery", 90.0)))
        self.assertEqual(m.fixture_offset("/Root/SM_Refrigerator_01", "fridge", 90.0), 0.0)

    def test_both_air_incidents_add_humidity(self):
        m = model()
        m.trigger(0.0, "ventilation_failure")
        m.trigger(0.0, "ac_failure")
        base = m.normal(1000.0)["humidity_pct"]
        self.assertAlmostEqual(m.values(1000.0)["humidity_pct"] - base, se.VENT_HUM + se.AC_HUM)

    def test_same_incident_twice_is_one(self):
        m = model()
        m.trigger(0.0, "ac_failure")
        m.trigger(5.0, "ac_failure")
        self.assertEqual(len(m.incidents), 1)

    def test_unknown_incident(self):
        self.assertIsNone(model().trigger(0.0, "meteor"))

    def test_reset_returns_to_normal(self):
        m = model()
        m.trigger(0.0, "fridge_failure", CAB)
        m.trigger(0.0, "door_open", "/Root/SM_Refrigerator_01")
        m.trigger(0.0, "ventilation_failure")
        m.trigger(0.0, "ac_failure")
        m.update(200.0)
        m.trigger(200.0, "reset")
        self.assertEqual(m.incidents, [])
        self.assertEqual(m.door_status("/Root/SM_Refrigerator_01", "CLOSED"), "CLOSED")
        self.assertGreater(m.fixture_offset(CAB, "wall_fridge", 210.0), 0.0)     # still cooling down
        t = 200.0 + se.RESET_S
        m.update(t)
        self.assertEqual(m.values(t), m.normal(t))
        for p, e in OBJECTS.items():
            self.assertAlmostEqual(m.fixture_offset(p, e["type"], t), 0.0)


class TestState(unittest.TestCase):
    def test_state_and_history(self):
        m = model()
        m.trigger(0.0, "ac_failure")
        for t in range(1, 61):
            m.update(float(t))
        st = m.state(60.0)
        self.assertTrue(st["simulated"])
        self.assertNotIn("history", st)
        self.assertEqual(st["incidents"][0]["kind"], "ac_failure")
        self.assertEqual(st["incidents"][0]["since_s"], 60.0)
        h = m.state(60.0, with_history=True)["history"]
        self.assertEqual(len(h["age_s"]), len(h["co2_ppm"]))
        self.assertEqual(len(h["age_s"]), 13)        # samples at 0, 5, ..., 60 s
        self.assertEqual(h["age_s"][-1], 0.0)

    def test_history_keeps_30_minutes(self):
        m = model()
        for t in range(0, 3600, 5):
            m.update(float(t))
        self.assertEqual(len(m.history), se.HISTORY_LEN)


class TestLowStock(unittest.TestCase):
    """Low-stock red frames (dt_environment): which fixtures, and the create-once / show / hide plan."""

    def test_threshold_matches_dashboard(self):
        types_ts = os.path.join(os.path.dirname(__file__), "..", "dashboard", "src", "twin", "types.ts")
        with open(types_ts, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(f"lowStockPercent: {se.LOW_STOCK_PERCENT:g},", text)   # ALERTS.lowStockPercent = same number

    def test_is_low_stock(self):
        self.assertTrue(se.is_low_stock("shelf", 22.0))
        self.assertTrue(se.is_low_stock("produce", 29.9))
        self.assertFalse(se.is_low_stock("shelf", 30.0))          # "below" the threshold, like the dashboard
        self.assertFalse(se.is_low_stock("shelf", 42.0))
        self.assertFalse(se.is_low_stock("shelf", None))
        self.assertFalse(se.is_low_stock("wall_fridge", 5.0))     # only shelves / produce

    def test_low_stock_paths_use_live_values(self):
        objects = {
            "/Root/SM_Shelf_2B": {"type": "shelf", "stock_percent": 41},
            "/Root/SM_Shelf_4B": {"type": "shelf", "stock_percent": 22},
            "/Root/SM_Shelf_5B": {"type": "shelf", "stock_percent": 35},
            "/Root/SM_WoodStand_01": {"type": "produce", "stock_percent": 74},
            "/Root/SM_WallRefrigerator": {"type": "wall_fridge", "temperature_c": 3.4},
        }
        for drift in (-3.0, 0.0, 3.0):    # info panel drift is +-3 %: 4B (19..25 %) framed, 2B / 5B never
            low = se.low_stock_paths(objects, lambda p, e: e["stock_percent"] + drift)
            self.assertEqual(low, frozenset({"/Root/SM_Shelf_4B"}))
        live = {"/Root/SM_Shelf_5B": 28.0}    # a live value below the threshold counts, not the file value
        low = se.low_stock_paths(objects, lambda p, e: live.get(p, e["stock_percent"]))
        self.assertEqual(low, frozenset({"/Root/SM_Shelf_4B", "/Root/SM_Shelf_5B"}))

    def test_marker_changes_create_once_then_show_hide(self):
        A, B = "/Root/SM_Shelf_4B", "/Root/SM_Shelf_5B"
        self.assertEqual(se.marker_changes({}, {A}), ([A], [], []))                 # first time low: build
        self.assertEqual(se.marker_changes({A: True}, {A}), ([], [], []))           # nothing to do
        self.assertEqual(se.marker_changes({A: True}, set()), ([], [], [A]))        # restocked: hide
        self.assertEqual(se.marker_changes({A: False}, set()), ([], [], []))
        self.assertEqual(se.marker_changes({A: False}, {A, B}), ([B], [A], []))     # low again: show, B new


if __name__ == "__main__":
    unittest.main()
