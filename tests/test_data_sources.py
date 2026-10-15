"""Unit tests for data_sources.py (sensor ingestion stub: topic + payload parsing) - pure Python, no Isaac Sim.

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import data_sources as ds  # noqa: E402

DATA_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "dt_data.json")
FRIDGE = "/Root/SM_Refrigerator_01"
SHELF = "/Root/SM_Shelf_1A"
CHECKOUT = "/Root/SM_CheckoutCounter_01"
T0 = 1_760_000_000.0


def parse(sensor_type, payload, device="dev-1", **kw):
    return ds.parse_message(ds.make_topic("store-1", sensor_type, device), payload, T0, **kw)


class TestTopic(unittest.TestCase):
    def test_round_trip(self):
        t = ds.make_topic("blr-01", "fridge_temp", "probe_7")
        self.assertEqual(t, "pranatree/blr-01/fridge_temp/probe_7")
        self.assertEqual(ds.parse_topic(t), ("blr-01", "fridge_temp", "probe_7"))

    def test_bad_topics(self):
        for t in [None, "", "pranatree/s/fridge_temp", "other/s/fridge_temp/d", "pranatree/s/unknown/d",
                  "pranatree/s/fridge_temp/d/extra", "pranatree/s/fridge_temp/d e", "pranatree/s/fridge_temp/+"]:
            with self.assertRaises(ds.PayloadError, msg=t):
                ds.parse_topic(t)


class TestPayloads(unittest.TestCase):
    def test_fridge_temp(self):
        r = parse("fridge_temp", {"fixture": FRIDGE, "temperature_c": 3.4, "ts": T0 - 5})
        self.assertEqual((r.target_kind, r.target, r.values, r.ts), ("fixture", FRIDGE, {"temperature_c": 3.4}, T0 - 5))
        self.assertEqual(r.device_id, "dev-1")

    def test_json_text_and_bytes(self):
        text = json.dumps({"fixture": FRIDGE, "temperature_c": -1})
        self.assertEqual(parse("fridge_temp", text).values, {"temperature_c": -1.0})
        self.assertEqual(parse("fridge_temp", text.encode()).values, {"temperature_c": -1.0})

    def test_door_contact(self):
        self.assertEqual(parse("door_contact", {"fixture": FRIDGE, "open": True}).values, {"door_status": "OPEN"})
        self.assertEqual(parse("door_contact", {"fixture": FRIDGE, "open": False}).values, {"door_status": "CLOSED"})
        with self.assertRaises(ds.PayloadError):
            parse("door_contact", {"fixture": FRIDGE, "open": "yes"})

    def test_shelf_stock_percent_and_weight(self):
        r = parse("shelf_stock", {"fixture": SHELF, "stock_percent": 42.5, "num_products": 61})
        self.assertEqual(r.values, {"stock_percent": 42.5, "num_products": 61})
        r = parse("shelf_stock", {"fixture": SHELF, "weight_kg": 30, "full_weight_kg": 120})
        self.assertEqual(r.values, {"stock_percent": 25.0})
        r = parse("shelf_stock", {"fixture": SHELF, "weight_kg": 130, "full_weight_kg": 120})   # over-full: 100 %
        self.assertEqual(r.values, {"stock_percent": 100.0})
        for bad in [{"fixture": SHELF}, {"fixture": SHELF, "weight_kg": 3}, {"fixture": SHELF, "weight_kg": 3, "full_weight_kg": 0}]:
            with self.assertRaises(ds.PayloadError, msg=bad):
                parse("shelf_stock", bad)

    def test_air_quality_maps_to_environment_fields(self):
        r = parse("air_quality", {"temperature_c": 22.1, "humidity_pct": 45, "co2_ppm": 650})
        self.assertEqual((r.target_kind, r.target), ("environment", None))
        self.assertEqual(r.values, {"air_temp_c": 22.1, "humidity_pct": 45.0, "co2_ppm": 650.0})
        self.assertEqual(parse("air_quality", {"co2_ppm": 900}).values, {"co2_ppm": 900.0})   # partial sensor
        with self.assertRaises(ds.PayloadError):
            parse("air_quality", {})

    def test_power_meter_fixture_and_circuit(self):
        self.assertEqual(parse("power_meter", {"fixture": FRIDGE, "power_w": 410}).values, {"power_w": 410.0})
        r = parse("power_meter", {"circuit": "store_lights", "power_w": 900})
        self.assertEqual((r.target_kind, r.target, r.values), ("circuit", "store_lights", {"power_w": 900.0}))
        with self.assertRaises(ds.PayloadError):
            parse("power_meter", {"circuit": "kitchen", "power_w": 1})

    def test_power_estimate_from_current_only_clamp(self):
        """CT101-style clamp: current only -> power_w = V x I x PF, flagged as an estimate."""
        r = parse("power_meter", {"fixture": FRIDGE, "current_a": 2.0, "voltage_v": 230, "power_factor": 0.8})
        self.assertEqual(r.values, {"power_w": 368.0})
        self.assertTrue(r.estimated)
        self.assertFalse(parse("power_meter", {"fixture": FRIDGE, "power_w": 368}).estimated)
        for bad in [{"fixture": FRIDGE}, {"fixture": FRIDGE, "current_a": 2.0},
                    {"fixture": FRIDGE, "current_a": 2.0, "voltage_v": 230},
                    {"fixture": FRIDGE, "current_a": 2.0, "voltage_v": 230, "power_factor": 1.5}]:
            with self.assertRaises(ds.PayloadError, msg=bad):
                parse("power_meter", bad)

    def test_people_counter_in_out(self):
        self.assertEqual(parse("people_counter", {"entered": 120, "exited": 95}).values, {"people": 25})
        self.assertEqual(parse("people_counter", {"entered": 3, "exited": 5}).values, {"people": 0})   # never negative
        with self.assertRaises(ds.PayloadError):
            parse("people_counter", {"entered": 3})

    def test_people_queue_zone_shelf_camera(self):
        self.assertEqual(parse("people_counter", {"occupancy": 37}).values, {"people": 37})
        r = parse("queue_camera", {"checkout": CHECKOUT, "queue": 3, "avg_wait_s": 95})
        self.assertEqual((r.target_kind, r.target, r.values), ("checkout", CHECKOUT, {"queue": 3, "avg_wait_s": 95.0}))
        r = parse("zone_counter", {"zone": "bakery", "visits": 12, "period_s": 600})
        self.assertEqual((r.target_kind, r.target, r.values), ("zone", "bakery", {"visits_per_hour": 72.0}))
        self.assertEqual(parse("shelf_camera", {"fixture": SHELF, "stock_percent": 10}).values, {"stock_percent": 10.0})
        with self.assertRaises(ds.PayloadError):
            parse("zone_counter", {"zone": "roof", "visits": 1, "period_s": 60})

    def test_device_map_supplies_the_target(self):
        r = parse("fridge_temp", {"temperature_c": 4.0}, device="probe-9", device_map={"probe-9": FRIDGE})
        self.assertEqual(r.target, FRIDGE)
        with self.assertRaises(ds.PayloadError):
            parse("fridge_temp", {"temperature_c": 4.0}, device="probe-x")

    def test_rejects(self):
        bad = [
            ("fridge_temp", "not json"),
            ("fridge_temp", "[1, 2]"),
            ("fridge_temp", {"fixture": FRIDGE}),                                   # missing reading
            ("fridge_temp", {"fixture": FRIDGE, "temperature_c": "3"}),             # text, not a number
            ("fridge_temp", {"fixture": FRIDGE, "temperature_c": True}),
            ("fridge_temp", {"fixture": FRIDGE, "temperature_c": float("nan")}),
            ("fridge_temp", {"fixture": FRIDGE, "temperature_c": 500}),             # outside plausible range
            ("fridge_temp", {"fixture": "Root/x", "temperature_c": 3}),             # not a prim path
            ("fridge_temp", {"fixture": "/Root/../x", "temperature_c": 3}),
            ("fridge_temp", {"fixture": FRIDGE, "temperature_c": 3, "schema": 2}),  # newer schema
            ("air_quality", {"humidity_pct": 120}),
            ("queue_camera", {"queue": 2}),                                         # no checkout
            ("fridge_temp", {"fixture": FRIDGE, "temperature_c": 3, "ts": "yesterday"}),
            ("fridge_temp", "x" * (ds.MAX_PAYLOAD_BYTES + 1)),
        ]
        for sensor_type, payload in bad:
            with self.assertRaises(ds.PayloadError, msg=(sensor_type, str(payload)[:60])):
                parse(sensor_type, payload)

    def test_known_fixtures_and_store_filter(self):
        with self.assertRaises(ds.PayloadError):
            parse("fridge_temp", {"fixture": "/Root/SM_Nope", "temperature_c": 3}, known_fixtures={FRIDGE})
        with self.assertRaises(ds.PayloadError):
            parse("fridge_temp", {"fixture": FRIDGE, "temperature_c": 3}, store_id="other-store")

    def test_timestamps(self):
        self.assertEqual(ds.parse_timestamp(None, 5.0), 5.0)
        self.assertEqual(ds.parse_timestamp(1_760_000_000_000, 0), 1_760_000_000.0)     # milliseconds
        self.assertEqual(ds.parse_timestamp("2025-10-09T08:53:20Z", 0), 1_760_000_000.0)
        self.assertEqual(ds.parse_timestamp("2025-10-09T14:23:20+05:30", 0), 1_760_000_000.0)
        self.assertEqual(ds.parse_timestamp("2025-10-09T08:53:20", 0), 1_760_000_000.0)  # no zone: UTC

    def test_data_file_fixtures_accepted(self):
        """Every fixture prim path in data/dt_data.json is a valid target (same path rule as twin_bridge focus)."""
        with open(DATA_FILE, encoding="utf-8") as f:
            objects = json.load(f)["objects"]
        for path in objects:
            self.assertTrue(ds.is_prim_path(path), path)
        r = parse("shelf_camera", {"fixture": SHELF, "stock_percent": 50}, known_fixtures=set(objects))
        self.assertEqual(r.target, SHELF)


class TestMerge(unittest.TestCase):
    def test_newest_wins_and_groups(self):
        a = parse("fridge_temp", {"fixture": FRIDGE, "temperature_c": 3.0, "ts": T0 + 10})
        old = parse("fridge_temp", {"fixture": FRIDGE, "temperature_c": 9.0, "ts": T0})     # arrives late
        door = parse("door_contact", {"fixture": FRIDGE, "open": True})
        air = parse("air_quality", {"co2_ppm": 700})
        light = parse("power_meter", {"circuit": "outdoor_lights", "power_w": 120})
        q = parse("queue_camera", {"checkout": CHECKOUT, "queue": 4})
        snap = ds.merge_readings([a, old, door, air, light, q])
        self.assertEqual(snap["fixtures"][FRIDGE], {"temperature_c": 3.0, "door_status": "OPEN"})
        self.assertEqual(snap["environment"], {"co2_ppm": 700.0})
        self.assertEqual(snap["circuits"], {"outdoor_lights": {"power_w": 120.0}})
        self.assertEqual(snap["checkouts"], {CHECKOUT: {"queue": 4}})
        newer = parse("fridge_temp", {"fixture": FRIDGE, "temperature_c": 6.5, "ts": T0 + 20})
        ds.merge_readings([newer], snap)
        self.assertEqual(snap["fixtures"][FRIDGE]["temperature_c"], 6.5)


class TestSources(unittest.TestCase):
    def test_simulated_source(self):
        s = ds.SimulatedSource()
        s.start()
        self.assertTrue(s.simulated)
        self.assertEqual(s.poll(), [])
        s.stop()

    def test_mqtt_stub(self):
        s = ds.MqttSource("store-1", "localhost", device_map={"p1": FRIDGE}, clock=lambda: T0)
        self.assertEqual(s.subscriptions(), ["pranatree/store-1/+/+"])
        with self.assertRaises(NotImplementedError):
            s.start()
        self.assertTrue(s.handle_message("pranatree/store-1/fridge_temp/p1", b'{"temperature_c": 4.1}'))
        self.assertFalse(s.handle_message("pranatree/store-1/fridge_temp/p1", b'{"temperature_c": "warm"}'))
        self.assertFalse(s.handle_message("pranatree/store-2/fridge_temp/p1", b'{"temperature_c": 4.1}'))
        self.assertEqual((s.received, s.rejected), (1, 2))
        self.assertIn("store-2", s.last_error)
        got = s.poll()
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0].target, got[0].values, got[0].ts), (FRIDGE, {"temperature_c": 4.1}, T0))
        self.assertEqual(s.poll(), [])
        self.assertFalse(s.simulated)

    def test_aws_iot_stub(self):
        s = ds.AwsIotSource("store-1", "example.invalid", "twin-1", "c.pem", "k.pem", "ca.pem")
        self.assertEqual((s.port, s.alpn), (8883, None))
        s443 = ds.AwsIotSource("store-1", "example.invalid", "twin-1", "c.pem", "k.pem", "ca.pem", port=443)
        self.assertEqual(s443.alpn, "x-amzn-mqtt-ca")
        with self.assertRaises(ValueError):
            ds.AwsIotSource("store-1", "example.invalid", "twin-1", "c.pem", "k.pem", "ca.pem", port=1883)
        with self.assertRaises(NotImplementedError):
            s.start()
        self.assertTrue(s.handle_message("pranatree/store-1/air_quality/aq1", {"co2_ppm": 800}, received_ts=T0))
        self.assertEqual(s.poll()[0].values, {"co2_ppm": 800.0})
        self.assertEqual(s.describe()["name"], "aws_iot")

    def test_bad_store_id(self):
        with self.assertRaises(ValueError):
            ds.MqttSource("store/1", "localhost")


if __name__ == "__main__":
    unittest.main()
