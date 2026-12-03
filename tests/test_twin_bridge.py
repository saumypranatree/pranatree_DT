"""Unit tests for the pure parts of twin_bridge.py (state building, commands, envelopes) and the focus view in
camera_rig.py - no Isaac Sim needed.

Run:  ./scripts/kit_python.sh -m unittest discover -s tests -v
"""

import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
sys.path.insert(0, os.path.dirname(__file__))   # test_store_sim.small_store
import camera_rig  # noqa: E402
import store_sim  # noqa: E402
import twin_bridge as tb  # noqa: E402
from pxr import Gf  # noqa: E402

from test_store_sim import small_store  # noqa: E402

OBJECTS = {
    "/Root/SM_Shelf_1A": {"type": "shelf", "num_products": 99, "stock_percent": 86, "max_product_pickup": 20},
    "/Root/SM_Shelf_1B": {"type": "shelf", "num_products": 50, "stock_percent": 20},
    "/Root/SM_WallRefrigerator": {"type": "wall_fridge", "door_status": "closed", "temperature_c": 3.2, "power_w": 410},
    "/Root/SM_CheckoutCounter_01": {"type": "checkout", "status": "OPEN", "transactions_today": 120,
                                    "avg_basket_inr": 640.4},
    "/Root/SM_CheckoutCounter_02": {"type": "checkout", "status": "CLOSED"},
}
SHOW = {"heat": True, "customers": False, "aisles": True}
PERF = {"render_fps": 58.04, "longest_stall_ms": 21.6, "profile": "fast"}


def make_sim(seconds=900):
    _, grid, dests, checkouts = small_store()
    sim = store_sim.ShopSim(grid, dests, checkouts, num_customers=10, seed=5)
    sim.prewarm(seconds)
    return sim, checkouts


class BuildStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.checkouts = make_sim()
        fixtures = {p: tb.fixture_live(e["type"], tb.static_live(e)) for p, e in OBJECTS.items()}
        cls.state = tb.build_state(cls.sim, cls.checkouts, OBJECTS, SHOW, "usd", 150.0, "Camera 2", False, PERF,
                                   fixtures, zone_titles=store_sim.ZONE_TITLES)

    def test_top_level_keys(self):
        self.assertEqual(set(self.state), {"sim_time_s", "store", "zones", "checkouts", "aisles", "products",
                                           "fixtures", "camera", "layers", "perf"})
        self.assertEqual(set(self.state["store"]), {"customers", "carts", "baskets", "avg_time_in_store_min",
                                                    "visits_total", "avg_stop_s"})

    def test_store_numbers(self):
        st = self.state["store"]
        self.assertEqual(st["customers"], 10)
        self.assertEqual(st["carts"] + st["baskets"], 10)
        self.assertEqual(st["visits_total"], sum(self.sim.zone_visits.values()))
        self.assertGreater(st["visits_total"], 0)
        self.assertAlmostEqual(self.state["sim_time_s"], 900.0, places=0)

    def test_zones_and_checkouts(self):
        zones = [z["zone"] for z in self.state["zones"]]
        self.assertEqual(zones, [z for z in tb.ZONE_ORDER if z in self.sim.zones or z == "checkout"])
        self.assertEqual(self.state["zones"][0]["title"], store_sim.ZONE_TITLES["aisle"])
        cos = self.state["checkouts"]
        self.assertEqual([c["path"] for c in cos], ["/Root/SM_CheckoutCounter_01", "/Root/SM_CheckoutCounter_02"])
        self.assertTrue(cos[0]["open"])
        self.assertFalse(cos[1]["open"])
        self.assertEqual(cos[1]["queue"], 0)
        self.assertGreater(cos[0]["served"], 0)

    def test_aisles_ranked_with_paths(self):
        aisles = self.state["aisles"]
        self.assertTrue(aisles)
        scores = [a["score"] for a in aisles]
        self.assertEqual(scores, sorted(scores, reverse=True))      # ranked by footfall + sales, best first
        for a in aisles:
            self.assertIn("visits_per_hour", a)
            self.assertIsInstance(a["sales_units"], int)
            self.assertTrue(0.0 <= a["score"] <= 1.0)
        ranked = self.sim.aisle_scores()
        self.assertEqual([a["name"] for a in aisles], [r.dest.name for r in ranked])
        self.assertEqual(aisles[0]["sales_units"], ranked[0].sales_units)
        by_name = {a["name"]: a for a in aisles}
        self.assertEqual(sorted(by_name["Aisle 1"]["fixtures"]), ["/Root/SM_Shelf_1A", "/Root/SM_Shelf_1B"])

    def test_products_sorted(self):
        units = [p["units"] for p in self.state["products"]]
        self.assertEqual(units, sorted(units, reverse=True))
        self.assertLessEqual(len(units), tb.TOP_PRODUCTS)

    def test_camera_layers_perf(self):
        self.assertEqual(self.state["camera"], {"current": "Camera 2", "moving": False})
        self.assertEqual(self.state["layers"], {"heatmap": True, "customers": False, "aisles": True,
                                                "trail": False, "in_scene": True, "glow": 150.0})
        self.assertEqual(self.state["perf"], {"render_fps": 58.0, "longest_stall_ms": 22.0, "profile": "fast"})

    def test_fixtures(self):
        f = self.state["fixtures"]
        self.assertEqual(set(f), set(OBJECTS))
        self.assertEqual(f["/Root/SM_WallRefrigerator"]["door_status"], "CLOSED")
        self.assertEqual(f["/Root/SM_CheckoutCounter_01"]["avg_basket_inr"], 640)
        self.assertEqual(f["/Root/SM_Shelf_1A"]["type"], "shelf")

    def test_json_and_size(self):
        text = json.dumps(self.state)
        self.assertNotIn("NaN", text)
        self.assertNotIn("Infinity", text)

    def test_no_store_yet(self):
        st = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, True, {}, {})
        self.assertEqual(st["store"]["customers"], 0)
        self.assertEqual(st["zones"], [])
        self.assertTrue(st["camera"]["moving"])
        self.assertIsNone(st["perf"]["render_fps"])


class FixtureLiveTest(unittest.TestCase):
    def test_rounding_and_filtering(self):
        live = tb.fixture_live("wall_fridge", {"temperature_c": 3.14159, "power_w": 401.26, "door_status": "OPEN",
                                               "intensity": ("lm", 1000.0), "stock_percent": float("nan")})
        self.assertEqual(live, {"type": "wall_fridge", "temperature_c": 3.14, "power_w": 401.3, "door_status": "OPEN"})

    def test_counts_are_ints(self):
        live = tb.fixture_live("shelf", {"num_products": 98.6, "max_product_pickup": 20})
        self.assertEqual(live["num_products"], 99)
        self.assertIsInstance(live["max_product_pickup"], int)

    def test_full_data_file_fits_one_message(self):
        """All objects of the real data file + a state stay below the plugin's message limit."""
        path = os.path.join(os.path.dirname(__file__), "..", "data", "dt_data.json")
        with open(path, encoding="utf-8") as f:
            objects = json.load(f)["objects"]
        fixtures = {p: tb.fixture_live(e["type"], tb.static_live(e)) for p, e in objects.items()}
        sim, checkouts = make_sim(300)
        state = tb.build_state(sim, checkouts, objects, SHOW, "usd", 150.0, None, False, PERF, fixtures)
        msgs = tb.encode(tb.EV_STATE, state)
        self.assertEqual(len(msgs), 1)
        self.assertLess(len(msgs[0].encode("utf-8")), 65535)
        self.assertEqual(tb.unwrap(msgs[0])["payload"]["store"], state["store"])


class CommandTest(unittest.TestCase):
    def test_valid(self):
        v = tb.validate_command
        self.assertEqual(v({"cmd": "focus", "path": "/Root/SM_Shelf_1A"}), {"cmd": "focus", "path": "/Root/SM_Shelf_1A"})
        self.assertEqual(v({"cmd": "select", "path": None}), {"cmd": "select", "path": None})
        self.assertEqual(v({"cmd": "camera", "name": "Camera 2"}), {"cmd": "camera", "name": "Camera 2"})
        self.assertEqual(v({"cmd": "reset_cameras"}), {"cmd": "reset_cameras"})
        self.assertEqual(v({"cmd": "layer", "layer": "heatmap", "on": False}),
                         {"cmd": "layer", "layer": "heatmap", "on": False})
        self.assertEqual(v({"cmd": "glow", "value": 5000}), {"cmd": "glow", "value": 1000.0})
        self.assertEqual(v({"cmd": "glow", "value": -3}), {"cmd": "glow", "value": 0.0})

    def test_invalid(self):
        bad = [None, [], {}, {"cmd": "explode"}, {"cmd": "focus"}, {"cmd": "focus", "path": "Root/x"},
               {"cmd": "focus", "path": "/Root/x;rm"}, {"cmd": "focus", "path": "/Root/../x"},
               {"cmd": "select", "path": 3}, {"cmd": "camera", "name": "Camera 4"},
               {"cmd": "layer", "layer": "walls", "on": True}, {"cmd": "layer", "layer": "heatmap", "on": "yes"},
               {"cmd": "glow", "value": "bright"}, {"cmd": "glow", "value": float("nan")}, {"cmd": "glow", "value": True}]
        for cmd in bad:
            with self.assertRaises(ValueError, msg=repr(cmd)):
                tb.validate_command(cmd)


class DayCommandTest(unittest.TestCase):
    def test_day_time_and_play(self):
        v = tb.validate_command
        self.assertEqual(v({"cmd": "day_time", "hour": 18}), {"cmd": "day_time", "hour": 18.0})
        self.assertEqual(v({"cmd": "day_play", "on": False}), {"cmd": "day_play", "on": False})
        for bad in ({"cmd": "day_time", "hour": "6"}, {"cmd": "day_time", "hour": -1}, {"cmd": "day_time", "hour": 25},
                    {"cmd": "day_time", "hour": True}, {"cmd": "day_time", "hour": float("nan")},
                    {"cmd": "day_play", "on": "yes"}, {"cmd": "day_play"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                v(bad)

    def test_state_carries_the_day_block(self):
        day = {"hour": 12.0, "label": "12:00 PM", "playing": True, "start_h": 6.0, "end_h": 23.0, "people": 24}
        state = tb.build_state(None, [], {}, {}, "usd", 0.0, None, False, {}, {}, day=day)
        self.assertEqual(state["day"], day)
        self.assertNotIn("day", tb.build_state(None, [], {}, {}, "usd", 0.0, None, False, {}, {}))


class PeopleDetectionTest(unittest.TestCase):
    def test_command(self):
        v = tb.validate_command
        self.assertEqual(v({"cmd": "people_detection", "on": True}), {"cmd": "people_detection", "on": True})
        self.assertEqual(v({"cmd": "people_detection", "on": False}), {"cmd": "people_detection", "on": False})
        for bad in ({"cmd": "people_detection"}, {"cmd": "people_detection", "on": 1}, {"cmd": "people_detection", "on": "yes"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                v(bad)

    def test_state_block_is_small_and_optional(self):
        people = {"on": True, "camera": "C3", "count": 7}
        state = tb.build_state(None, [], {}, {}, "usd", 0.0, None, False, {}, {}, people=people)
        self.assertEqual(state["people"], people)
        self.assertNotIn("people", tb.build_state(None, [], {}, {}, "usd", 0.0, None, False, {}, {}))

    def test_detections_message_fits_in_one_message(self):
        # 60 people (the maximum) in one camera view: a ~10 Hz message must stay far below the single-message limit
        msg = {"seq": 12345, "camera": "C12", "t": 1234.56,
               "people": [{"id": 1000 + k, "x": 0.123456, "y": 0.654321, "w": 0.0412, "h": 0.1234, "occ": k % 5 == 0, "d": 12.3}
                          for k in range(60)]}
        self.assertEqual(len(tb.encode(tb.EV_DETECTIONS, msg)), 1)
        env = tb.unwrap(tb.encode(tb.EV_DETECTIONS, msg)[0])
        self.assertEqual(env["event_type"], "dtDetections")
        self.assertEqual(env["payload"]["people"][3]["id"], 1003)


class GapCommandTest(unittest.TestCase):
    def test_gap_detection_command(self):
        v = tb.validate_command
        self.assertEqual(v({"cmd": "gap_detection", "on": True}), {"cmd": "gap_detection", "on": True})
        self.assertEqual(v({"cmd": "gap_detection", "on": False}), {"cmd": "gap_detection", "on": False})
        for bad in ({"cmd": "gap_detection"}, {"cmd": "gap_detection", "on": 1}, {"cmd": "gap_detection", "on": "yes"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                v(bad)

    def test_state_carries_the_gaps_block(self):
        gaps = {"on": True, "shelves": {"/Root/SM_Shelf_4B": {"count": 2, "missing": 5, "row_empty": 0}},
                "total": {"gaps": 2, "missing": 5, "shelves": 1}}
        state = tb.build_state(None, [], {}, {}, "usd", 0.0, None, False, {}, {}, gaps=gaps)
        self.assertEqual(state["gaps"], gaps)
        self.assertNotIn("gaps", tb.build_state(None, [], {}, {}, "usd", 0.0, None, False, {}, {}))


class CctvCommandTest(unittest.TestCase):
    def test_cctv_view(self):
        v = tb.validate_command
        self.assertEqual(v({"cmd": "cctv_view", "camera": "C3 north-west wall"}), {"cmd": "cctv_view", "camera": "C3"})
        self.assertEqual(v({"cmd": "cctv_view", "camera": "C12"}), {"cmd": "cctv_view", "camera": "C12"})
        self.assertEqual(v({"cmd": "cctv_view", "camera": None}), {"cmd": "cctv_view", "camera": None})
        self.assertEqual(v({"cmd": "cctv_view"}), {"cmd": "cctv_view", "camera": None})
        for bad in ("C13", "", 3, "/Root/x", "c3"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                v({"cmd": "cctv_view", "camera": bad})

    def test_cctv_switches(self):
        v = tb.validate_command
        for name in ("cctv_cones", "cctv_bodies"):
            self.assertEqual(v({"cmd": name, "on": True}), {"cmd": name, "on": True})
            for bad in ("yes", 1, None):
                with self.assertRaises(ValueError):
                    v({"cmd": name, "on": bad})
            with self.assertRaises(ValueError):
                v({"cmd": name})

    def test_state_block_is_passed_through_and_small(self):
        import cctv_scene
        cams = [dict(r, status="simulated") for r in cctv_scene.camera_records()]
        cctv = {"active": None, "cones": False, "bodies": True, "range_m": 18.0, "cameras": cams}
        state = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {}, cctv=cctv)
        self.assertEqual(state["cctv"], cctv)
        self.assertNotIn("cctv", tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {}))
        self.assertLess(len(tb.encode(tb.EV_STATE, state)[0]), 20000)


class CameraAndDimmerCommandTest(unittest.TestCase):
    def test_cameras(self):
        self.assertEqual(tb.CAMERA_NAMES, camera_rig.CAMERA_NAMES)
        for name in ("Camera 1", "Camera 2", "Camera 3"):
            self.assertEqual(tb.validate_command({"cmd": "camera", "name": name}), {"cmd": "camera", "name": name})
            self.assertEqual(tb.validate_command({"cmd": "save_camera", "name": name}),
                             {"cmd": "save_camera", "name": name})
        for bad in ({"cmd": "save_camera"}, {"cmd": "save_camera", "name": "Camera 4"},
                    {"cmd": "save_camera", "name": 3}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                tb.validate_command(bad)

    def test_store_lights(self):
        v = tb.validate_command
        self.assertEqual(v({"cmd": "store_lights", "level_pct": 30}), {"cmd": "store_lights", "level_pct": 30.0})
        self.assertEqual(v({"cmd": "store_lights", "level_pct": 140}), {"cmd": "store_lights", "level_pct": 100.0})
        self.assertEqual(v({"cmd": "store_lights", "level_pct": -2.5}), {"cmd": "store_lights", "level_pct": 0.0})
        for bad in ({"cmd": "store_lights"}, {"cmd": "store_lights", "level_pct": "dim"},
                    {"cmd": "store_lights", "level_pct": True}, {"cmd": "store_lights", "level_pct": float("inf")}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                v(bad)

    def test_state_store_lights(self):
        import store_lights

        m = store_lights.StoreLights(lamps=19, level=30)
        out = store_lights.OutdoorLights(lamps=8, on=True)
        m.sample(0.0, 19220.0, out.power_w)
        st = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {},
                            store_lights=m.state(3.0, with_history=True), outdoor_lights=out.state())
        sl = st["store_lights"]
        self.assertEqual((sl["level_pct"], sl["lamps"], sl["lamps_on"], sl["power_w"], sl["lumen"]),
                         (30.0, 19, 19, 381.9, 6840))
        self.assertEqual(sl["history"], {"t_s": [-3.0], "lighting_w": [381.9], "total_w": [20081.9]})
        self.assertEqual(st["outdoor_lights"], {"on": True, "lamps": 8, "power_w": 480.0, "lumen": 9600})
        json.dumps(st, allow_nan=False)
        bare = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {})
        self.assertNotIn("store_lights", bare)
        self.assertNotIn("outdoor_lights", bare)

    def test_outdoor_lights_command(self):
        for on in (True, False):
            self.assertEqual(tb.validate_command({"cmd": "outdoor_lights", "on": on}), {"cmd": "outdoor_lights", "on": on})
        for bad in ({"cmd": "outdoor_lights"}, {"cmd": "outdoor_lights", "on": 1}, {"cmd": "outdoor_lights", "on": "on"}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                tb.validate_command(bad)


class LightCommandTest(unittest.TestCase):
    def test_partial_and_clamped(self):
        self.assertEqual(tb.validate_command({"cmd": "light", "shadows": False}), {"cmd": "light", "shadows": False})
        c = tb.validate_command({"cmd": "light", "intensity": 99999, "elevation_deg": 1, "azimuth_deg": 370, "sun": True})
        self.assertEqual(c, {"cmd": "light", "sun": True, "intensity": 20000.0, "elevation_deg": 5.0, "azimuth_deg": 10.0})

    def test_rejects(self):
        for bad in ({"cmd": "light"}, {"cmd": "light", "sun": "yes"}, {"cmd": "light", "intensity": "x"},
                    {"cmd": "light", "azimuth_deg": float("nan")}, {"cmd": "light", "shadows": 1}):
            with self.assertRaises(ValueError):
                tb.validate_command(bad)

    def test_state_lighting(self):
        st = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {},
                            lighting={"sun": True, "intensity": 3500.0, "elevation_deg": 40.0, "azimuth_deg": 240.0,
                                      "shadows": True})
        self.assertEqual(st["lighting"], {"sun": True, "intensity": 3500.0, "elevation_deg": 40.0,
                                          "azimuth_deg": 240.0, "shadows": True})
        self.assertNotIn("lighting", tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {}))


class RoofCommandTest(unittest.TestCase):
    def test_roof_layer(self):
        self.assertEqual(tb.validate_command({"cmd": "layer", "layer": "roof", "on": True}),
                         {"cmd": "layer", "layer": "roof", "on": True})
        st = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {}, roof=False)
        self.assertIs(st["layers"]["roof"], False)
        self.assertNotIn("roof", tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {})["layers"])


class IncidentCommandTest(unittest.TestCase):
    def test_incident(self):
        self.assertEqual(tb.validate_command({"cmd": "incident", "kind": "fridge_failure",
                                              "target": "/Root/SM_WallRefrigerator_Door4"}),
                         {"cmd": "incident", "kind": "fridge_failure", "target": "/Root/SM_WallRefrigerator_Door4"})
        self.assertEqual(tb.validate_command({"cmd": "incident", "kind": "reset"}),
                         {"cmd": "incident", "kind": "reset", "target": None})
        for bad in ({"cmd": "incident"}, {"cmd": "incident", "kind": "fire"},
                    {"cmd": "incident", "kind": "door_open", "target": "../x"}):
            with self.assertRaises(ValueError):
                tb.validate_command(bad)

    def test_kinds_match_store_env(self):
        import store_env

        self.assertEqual(set(tb.INCIDENT_KINDS), set(store_env.INCIDENTS) | {"reset"})

    def test_state_environment(self):
        import store_env

        m = store_env.EnvModel(seed=1)
        m.set_objects(OBJECTS)
        m.update(0.0)
        st = tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {},
                            environment=m.state(0.0, with_history=True))
        env = json.loads(json.dumps(st))["environment"]
        self.assertTrue(env["simulated"])
        self.assertEqual(set(env["history"]), {"step_s", "age_s", "air_temp_c", "humidity_pct", "co2_ppm"})
        self.assertNotIn("environment", tb.build_state(None, [], OBJECTS, {}, "usd", 0.0, None, False, {}, {}))


class EnvelopeTest(unittest.TestCase):
    def test_parse_incoming_forms(self):
        body = {"cmd": "reset_cameras"}
        for payload in ({"event_type": "dtCommand", "payload": body},
                        {"event_type": "dtCommand", "payload": json.dumps(body)},
                        {"message": json.dumps({"event_type": "dtCommand", "payload": body})},
                        {"data": {"event_type": "dtCommand", "id": "x", "payload": body}}):
            self.assertEqual(tb.parse_incoming(payload), ("dtCommand", body), payload)
        self.assertEqual(tb.parse_incoming({"message": "{not json"}), (None, None))
        self.assertEqual(tb.parse_incoming("text"), (None, None))

    def test_encode_small(self):
        msgs = tb.encode("dtSelection", {"path": None, "type": None})
        outer = json.loads(msgs[0])
        self.assertEqual((outer["messageType"], outer["messageRecipient"]), ("json", "kit"))   # ov-web-rtc routing
        self.assertEqual(tb.unwrap(msgs[0]), {"event_type": "dtSelection", "payload": {"path": None, "type": None}})

    def test_encode_parts_reassemble(self):
        payload = {"blob": "x" * 70000}
        msgs = [tb.unwrap(m) for m in tb.encode("dtState", payload)]
        self.assertGreater(len(msgs), 1)
        self.assertTrue(all(m["numParts"] == len(msgs) and m["id"] == msgs[0]["id"] for m in msgs))
        self.assertEqual([m["part"] for m in msgs], list(range(1, len(msgs) + 1)))
        self.assertEqual(json.loads("".join(m["payload"] for m in msgs)), payload)

    def test_resolve_and_selection(self):
        reg = {"/Root/SM_Shelf_1A": {"type": "shelf"}}
        self.assertEqual(tb.resolve_fixture("/Root/SM_Shelf_1A/Mesh/Part", reg), "/Root/SM_Shelf_1A")
        self.assertIsNone(tb.resolve_fixture("/Root/SM_Floor", reg))
        self.assertIsNone(tb.resolve_fixture(None, reg))
        self.assertEqual(tb.selection_payload("/Root/SM_Shelf_1A", reg), {"path": "/Root/SM_Shelf_1A", "type": "shelf"})
        self.assertEqual(tb.selection_payload(None, reg), {"path": None, "type": None})


class FocusPoseTest(unittest.TestCase):
    BMIN, BMAX = (400.0, 600.0, 0.0), (1000.0, 700.0, 200.0)   # shelf: 6 m long (x), 1 m deep, 2 m high

    def corners_in_view(self, pose, aspect):
        inv = pose.matrix.GetInverse()
        tan_h = pose.h_aperture / (2 * pose.focal_length)
        tan_v = tan_h / aspect
        for x in (self.BMIN[0], self.BMAX[0]):
            for y in (self.BMIN[1], self.BMAX[1]):
                for z in (self.BMIN[2], self.BMAX[2]):
                    c = inv.Transform(Gf.Vec3d(x, y, z))
                    depth = -c[2]
                    self.assertGreater(depth, 0)
                    self.assertLessEqual(abs(c[0]) / depth, tan_h * 1.0001)
                    self.assertLessEqual(abs(c[1]) / depth, tan_v * 1.0001)

    def test_frames_box_from_above_long_side(self):
        pose = camera_rig.focus_pose(self.BMIN, self.BMAX, eye=(700, -3000, 1500), aspect=16 / 9)
        self.corners_in_view(pose, 16 / 9)
        center = Gf.Vec3d(700, 650, 100)
        self.assertLess((pose.coi - center).GetLength(), 1e-6)
        to_center = (center - pose.position).GetNormalized()
        self.assertLess((pose.forward - to_center).GetLength(), 1e-6)       # looks at the centre
        self.assertGreater(pose.position[2], center[2])                     # from above
        self.assertLess(pose.position[1], center[1])                        # long side, camera's side (-y)
        self.assertAlmostEqual(pose.position[0], center[0], places=3)
        down = math.degrees(math.asin(-pose.forward[2]))
        self.assertAlmostEqual(down, camera_rig.FOCUS_ELEVATION_DEG, places=3)

    def test_visible_part_of_view(self):
        """Store Insights covers the right 35 %: the box is centred and fits in the left 65 %."""
        pose = camera_rig.focus_pose(self.BMIN, self.BMAX, eye=(700, -3000, 1500), aspect=16 / 9, visible_x=(0.0, 0.65))
        inv = pose.matrix.GetInverse()
        tan_h = pose.h_aperture / (2 * pose.focal_length)
        xs = []
        for x in (self.BMIN[0], self.BMAX[0]):
            for y in (self.BMIN[1], self.BMAX[1]):
                for z in (self.BMIN[2], self.BMAX[2]):
                    c = inv.Transform(Gf.Vec3d(x, y, z))
                    xs.append((c[0] / -c[2] / tan_h + 1) / 2)     # 0 = left edge, 1 = right edge
        self.assertGreaterEqual(min(xs), 0.0)
        self.assertLessEqual(max(xs), 0.65)
        cc = inv.Transform(pose.coi)
        self.assertAlmostEqual((cc[0] / -cc[2] / tan_h + 1) / 2, 0.325, places=3)

    def test_other_side_and_min_distance(self):
        pose = camera_rig.focus_pose(self.BMIN, self.BMAX, eye=(700, 5000, 1500), min_distance=5000)
        self.assertGreater(pose.position[1], 650)
        self.assertAlmostEqual((pose.position - Gf.Vec3d(700, 650, 100)).GetLength(), 5000, places=3)


class GlideToTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rig = camera_rig.CameraRig(os.path.join(self.tmp.name, "cameras.json"))
        eye = Gf.Matrix4d(1.0).SetLookAt(Gf.Vec3d(2757, -1262, 1909), Gf.Vec3d(0, 0, 0), Gf.Vec3d(0, 0, 1)).GetInverse()
        self.cam1 = camera_rig.Pose(eye)
        self.cam2 = camera_rig.Pose(camera_rig.CAMERA2_MATRIX, 22.0)
        self.rig.set_defaults(self.cam1, self.cam2)
        self.target = camera_rig.focus_pose((400, 600, 0), (1000, 700, 200), eye=(0, -3000, 1500))

    def tearDown(self):
        self.tmp.cleanup()

    def test_glide_ends_in_free_view(self):
        self.assertTrue(self.rig.request("Camera 1", self.cam1, 0.0))
        self.rig.update(10.0)
        self.assertEqual(self.rig.current, "Camera 1")
        self.assertTrue(self.rig.glide_to(self.target, self.cam1, 20.0))
        self.assertTrue(self.rig.busy)
        pose, done = self.rig.update(20.0 + camera_rig.TRANSITION_S + 0.01)
        self.assertTrue(done)
        self.assertTrue(pose.same_as(self.target))
        self.assertIsNone(self.rig.current)

    def test_next_camera_starts_from_focus_view(self):
        self.rig.glide_to(self.target, self.cam1, 0.0)
        self.rig.update(10.0)
        self.assertTrue(self.rig.request("Camera 2", self.target, 11.0))
        pose, _ = self.rig.update(11.0)
        self.assertTrue(pose.same_as(self.target))           # no jump back to Camera 1

    def test_redirect_mid_glide(self):
        self.rig.request("Camera 2", self.cam1, 0.0)
        mid = camera_rig.interpolate(self.cam1, self.cam2, 0.5)
        self.assertTrue(self.rig.glide_to(self.target, None, camera_rig.TRANSITION_S * 0.5))
        pose, _ = self.rig.update(camera_rig.TRANSITION_S * 0.5)
        self.assertTrue(pose.same_as(mid))                   # continues from where the camera is


if __name__ == "__main__":
    unittest.main()
