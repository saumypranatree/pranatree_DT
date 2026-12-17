"""Twin bridge: connects the running digital twin to the web dashboard (docs/DASHBOARD_CONTRACT.md).

Transport: custom messages of Kit's WebRTC livestream (the same connection that carries the video).
The livestream plugin (omni.kit.streamsdk.plugins, carb.livestream-rtc) listens on Kit's message bus:
    * push "omni.kit.livestream.send_message" with payload {"message": "<text>"} -> the text goes to the browser
      as it is (at most 65535 bytes; fails while no browser is connected). @nvidia/ov-web-rtc 6.x only accepts
      {"messageType": "json", "messageRecipient": "kit", "data": "<envelope as JSON text>"} and hands the
      envelope to onCustomEvent (a bare envelope is silently dropped), so that wrapper is sent.
    * a message from the browser (AppStreamer.sendMessage({event_type, payload})) arrives as the message bus
      event "omni.kit.livestream.receive_message" with payload {"message": '{"event_type", "id", "payload"}'}.
    * "omni.kit.streamsdk.client_connected" / "client_disconnected" when a browser joins / leaves; messages are
      only sent while one is connected.
(omni.kit.livestream.messaging - NVIDIA's helper for this - is not part of Isaac Sim 5.0 and not needed.)

Envelope both ways: {"event_type": <str>, "payload": <object>}
    Kit -> web  "dtState"      TwinState, about once per second (and right after a browser connects)
    Kit -> web  "dtSelection"  TwinSelection, when the selected fixture changes
    Kit -> web  "dtDetections" {seq, camera, t, people:[{id, x, y, w, h, occ, d}]}: the people one CCTV camera detects (boxes = fractions
                               of the frame), ~10 x per second while the viewport looks through a CCTV camera; camera null = no CCTV view
    web -> Kit  "dtCommand"    TwinCommand: focus / select / camera / save_camera / reset_cameras / layer / glow / light /
                               store_lights / outdoor_lights / incident / cctv_view / cctv_cones / cctv_bodies / gap_detection / people_detection
TwinState.environment (simulated air temperature / humidity / CO2 + running incidents, dt_environment.py) carries
the last 30 minutes ("history") only in the first state after a viewer connects; the dashboard keeps the rest.
TwinState.store_lights (indoor dimmer, lamps, power, lumen - dt_store_lights.py) carries its 30-minute power history the
same way; TwinState.outdoor_lights (on/off, lamps, power, lumen) has none.
TwinState.cctv (dt_cctv.py): the 12 virtual CCTV cameras as USD cameras - active camera, cone / body switches, the camera
list with pose + status; commands cctv_view (camera id / name / null = back), cctv_cones, cctv_bodies.

Everything runs on Kit's main thread (update + message bus callbacks); USD changes only in the session layer
(camera glide via dt_heatmap, selection). The top part of this file is pure Python (unit tested in
tests/test_twin_bridge.py); omni / carb are imported only inside TwinBridge.
"""

import json
import math
import os
import time
import uuid

try:
    from . import cctv_scene, dt_clock
except ImportError:  # loaded as a top-level module (tests / Script Editor)
    import cctv_scene
    import dt_clock

# ------------------------------------------------------------------ protocol constants
EV_STATE = "dtState"
EV_SELECTION = "dtSelection"
EV_DETECTIONS = "dtDetections"     # person boxes of the CCTV camera view, ~10 x per second (dt_people.py)
EV_COMMAND = "dtCommand"
SEND_EVENT = "omni.kit.livestream.send_message"          # message bus -> browser
RECEIVE_EVENT = "omni.kit.livestream.receive_message"    # browser -> message bus
CLIENT_CONNECTED = "omni.kit.streamsdk.client_connected"
CLIENT_DISCONNECTED = "omni.kit.streamsdk.client_disconnected"
STATE_PERIOD_S = 1.0
MAX_MESSAGE_CHARS = 60000      # plugin limit is 65535 bytes per custom message
PART_CHARS = 16000             # larger payloads go in parts (format understood by @nvidia/ov-web-rtc 6.x)

ZONE_ORDER = ["aisle", "fridge", "produce", "bakery", "vending", "checkout"]   # same as dt_heatmap.ZONE_ORDER
ZONE_TITLES_FALLBACK = {"aisle": "Shelf aisles", "fridge": "Fridges", "produce": "Produce", "bakery": "Bakery",
                        "vending": "Vending", "checkout": "Checkouts"}
TOP_PRODUCTS = 8
LAYERS = {"heatmap": "heat", "customers": "customers", "aisles": "aisles", "trail": "live"}    # contract name -> dt_heatmap key
CAMERA_NAMES = ("Camera 1", "Camera 2", "Camera 3")   # = camera_rig.CAMERA_NAMES
FIXTURE_TYPES = ("shelf", "wall_fridge", "fridge", "meat_fridge", "vending", "light", "checkout", "bakery", "produce")
GLOW_RANGE = (0.0, 1000.0)     # dt_heatmap.GLOW_MAX
LIGHT_RANGES = {"intensity": (0.0, 20000.0), "elevation_deg": (5.0, 90.0), "azimuth_deg": (0.0, 360.0)}  # = types.ts
SHADOWS_SETTING = "/rtx/shadows/enabled"
BUILDING_PRIM = "/Root/SM_SMBuilding"   # its ceiling glass = the store "roof" (layer 'roof')
INCIDENT_KINDS = ("fridge_failure", "door_open", "ventilation_failure", "ac_failure", "reset")   # = store_env.INCIDENTS

# FixtureLive keys -> decimals (None = keep as is)
LIVE_KEYS = {"stock_percent": 1, "num_products": None, "max_product_pickup": None, "freshness_percent": 1,
             "door_status": None, "temperature_c": 2, "power_w": 1, "status": None, "transactions_today": None,
             "avg_basket_inr": 0}


# ------------------------------------------------------------------ pure helpers (unit tested)
def _num(v, nd=1):
    """Finite float rounded to `nd` decimals (None for NaN / inf / not a number)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, nd)


def paths_by_name(objects):
    """dt_data.json objects -> {prim name: prim path} (store_sim works with prim names)."""
    return {p.rsplit("/", 1)[-1]: p for p in objects}


def fixture_live(kind, values):
    """Live values (as dt_info_panels._live_values returns them) -> FixtureLive dict of the contract."""
    out = {"type": kind}
    for key, nd in LIVE_KEYS.items():
        if key not in values or values[key] is None:
            continue
        v = values[key]
        if nd is None:
            out[key] = v if isinstance(v, str) else int(round(float(v)))
        else:
            n = _num(v, nd)
            if n is not None:
                out[key] = int(n) if nd == 0 else n
    return out


def static_live(entry):
    """Fallback when the info panels are not running: the data file values themselves."""
    v = {k: entry[k] for k in LIVE_KEYS if k in entry}
    for k in ("door_status", "status"):
        if k in v:
            v[k] = str(v[k]).upper()
    return v


def build_state(sim, checkouts, objects, show, mode, glow, camera_current, camera_moving, perf, fixtures,
                zone_titles=None, lighting=None, roof=None, environment=None, store_lights=None,
                outdoor_lights=None, cctv=None, day=None, gaps=None, people=None):
    """TwinState dict (dashboard/src/twin/types.ts) from the running simulation.

    sim: store_sim.ShopSim or None (store not loaded yet -> zeros); checkouts: StoreLayout.checkouts;
    objects: dt_data.json "objects" (prim path -> entry); show: dt_heatmap._show; perf: dict with render_fps,
    longest_stall_ms, profile; fixtures: {path: FixtureLive}; environment: store_env.EnvModel.state() or None;
    store_lights: store_lights.StoreLights.state() or None; outdoor_lights: store_lights.OutdoorLights.state() or
    None; cctv: dt_cctv.DTCctv.state() or None."""
    titles = zone_titles or ZONE_TITLES_FALLBACK
    by_name = paths_by_name(objects)
    state = {
        "sim_time_s": 0.0,
        "store": {"customers": 0, "carts": 0, "baskets": 0, "avg_time_in_store_min": 0.0, "visits_total": 0,
                  "avg_stop_s": 0.0},
        "zones": [], "checkouts": [], "aisles": [], "products": [],
        "fixtures": fixtures,
        "camera": {"current": camera_current, "moving": bool(camera_moving)},
        "layers": {"heatmap": bool(show.get("heat", True)), "customers": bool(show.get("customers", True)),
                   "aisles": bool(show.get("aisles", True)), "trail": bool(show.get("live", False)),
                   "in_scene": mode == "usd", "glow": _num(glow, 1) or 0.0},
        "perf": {"render_fps": _num(perf.get("render_fps"), 1), "longest_stall_ms": _num(perf.get("longest_stall_ms"), 0),
                 "profile": str(perf.get("profile") or "default")},
    }
    if roof is not None:
        state["layers"]["roof"] = bool(roof)
    if environment is not None:
        state["environment"] = environment
    if store_lights is not None:
        state["store_lights"] = store_lights
    if cctv is not None:
        state["cctv"] = cctv
    if day is not None:
        state["day"] = day      # simulated store day: hour, label, playing, people (store_day.py)
    if outdoor_lights is not None:
        state["outdoor_lights"] = outdoor_lights
    if people is not None:
        state["people"] = people   # people detection in the CCTV views: {on, camera, count} (dt_people.py)
    if gaps is not None:
        state["gaps"] = gaps    # empty-shelf gap detection (shelf_gaps.py, dt_shelf_gaps.py)
    if lighting is not None:
        state["lighting"] = {"sun": bool(lighting.get("sun")), "intensity": _num(lighting.get("intensity"), 0) or 0.0,
                             "elevation_deg": _num(lighting.get("elevation_deg"), 1) or 0.0,
                             "azimuth_deg": _num(lighting.get("azimuth_deg"), 1) or 0.0,
                             "shadows": bool(lighting.get("shadows"))}
    if sim is None:
        return state
    kinds = sim.kinds()
    state["sim_time_s"] = _num(sim.sim_time, 1)
    state["store"] = {
        "customers": len(sim.customers), "carts": int(kinds.get("cart", 0)), "baskets": int(kinds.get("basket", 0)),
        "avg_time_in_store_min": _num(sim.avg_trip_s() / 60.0, 1),
        "visits_total": int(sum(sim.zone_visits.values())),
        "avg_stop_s": _num(sim.dwell_sum / max(sim.dwell_count, 1), 1),
    }
    hours = max(sim.sim_time / 3600.0, 1e-6)
    state["zones"] = [{"zone": z, "title": titles.get(z, z), "visits_per_hour": _num(sim.zone_visits.get(z, 0) / hours, 1)}
                      for z in ZONE_ORDER if z in sim.zones or z == "checkout"]
    state["checkouts"] = [{
        "path": by_name.get(c.name, c.name), "label": c.label, "open": bool(c.usable),
        "queue": len(c.queue) if c.usable else 0, "avg_wait_s": _num(c.avg_wait(), 1), "served": int(c.served),
    } for c in sorted(checkouts, key=lambda c: c.label)]

    def top_item(a):
        return max(a.items, key=lambda i: sim.sales.get(i, 0)) if a.items else "-"

    # ranked by score = footfall + sales (store_sim.rank_aisles, AISLE_RANK_WEIGHTS), best first
    state["aisles"] = [{"name": r.dest.name, "fixtures": [by_name.get(n, n) for n in r.dest.fixtures],
                        "visits_per_hour": _num(sim.visits_per_hour(r.dest), 1), "top_item": top_item(r.dest),
                        "sales_units": int(r.sales_units), "score": _num(r.score, 3)}
                       for r in sim.aisle_scores()]
    state["products"] = [{"name": n, "units": int(v)} for n, v in sim.sales.most_common(TOP_PRODUCTS)]
    return state


def resolve_fixture(path, registry):
    """Selected prim path -> registered fixture path at or above it (picking hits a sub-mesh), else None."""
    if not path or not isinstance(path, str):
        return None
    p = path.rstrip("/")
    while p:
        if p in registry:
            return p
        p = p.rsplit("/", 1)[0]
    return None


def selection_payload(path, registry):
    """TwinSelection for a resolved fixture path (or None)."""
    if path is None:
        return {"path": None, "type": None}
    kind = (registry.get(path) or {}).get("type")
    return {"path": path, "type": kind if kind in FIXTURE_TYPES else None}


def _is_prim_path(p):
    return (isinstance(p, str) and p.startswith("/") and len(p) < 512 and ".." not in p
            and all(ch.isalnum() or ch in "/_-" for ch in p))


def validate_command(cmd):
    """dtCommand payload -> normalised command dict. Raises ValueError with a reason if it is not valid."""
    if not isinstance(cmd, dict):
        raise ValueError("command is not an object")
    name = cmd.get("cmd")
    if name == "focus":
        if not _is_prim_path(cmd.get("path")):
            raise ValueError(f"focus: bad path {cmd.get('path')!r}")
        return {"cmd": "focus", "path": cmd["path"]}
    if name == "select":
        path = cmd.get("path")
        if path is not None and not _is_prim_path(path):
            raise ValueError(f"select: bad path {path!r}")
        return {"cmd": "select", "path": path}
    if name == "camera":
        if cmd.get("name") not in CAMERA_NAMES:
            raise ValueError(f"camera: unknown camera {cmd.get('name')!r}")
        return {"cmd": "camera", "name": cmd["name"]}
    if name == "profile":
        if cmd.get("name") not in ("fast", "showcase"):
            raise ValueError(f"profile: unknown render profile {cmd.get('name')!r}")
        return {"cmd": "profile", "name": cmd["name"]}
    if name == "save_camera":
        if cmd.get("name") not in CAMERA_NAMES:
            raise ValueError(f"save_camera: unknown camera {cmd.get('name')!r}")
        return {"cmd": "save_camera", "name": cmd["name"]}
    if name == "store_lights":
        v = cmd.get("level_pct")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"store_lights: bad level_pct {v!r}")
        return {"cmd": "store_lights", "level_pct": max(0.0, min(100.0, float(v)))}
    if name == "outdoor_lights":
        if not isinstance(cmd.get("on"), bool):
            raise ValueError(f"outdoor_lights: on must be true / false, got {cmd.get('on')!r}")
        return {"cmd": "outdoor_lights", "on": cmd["on"]}
    if name == "reset_cameras":
        return {"cmd": "reset_cameras"}
    if name == "cctv_view":
        cam = cmd.get("camera")
        if cam is None:
            return {"cmd": "cctv_view", "camera": None}
        rec = cctv_scene.find_camera(cam) if isinstance(cam, str) else None
        if rec is None:
            raise ValueError(f"cctv_view: unknown camera {cam!r}")
        return {"cmd": "cctv_view", "camera": rec["id"]}
    if name == "people_detection":
        if not isinstance(cmd.get("on"), bool):
            raise ValueError(f"people_detection: on must be true / false, got {cmd.get('on')!r}")
        return {"cmd": "people_detection", "on": cmd["on"]}
    if name == "gap_detection":
        if not isinstance(cmd.get("on"), bool):
            raise ValueError(f"gap_detection: on must be true / false, got {cmd.get('on')!r}")
        return {"cmd": "gap_detection", "on": cmd["on"]}
    if name in ("cctv_cones", "cctv_bodies"):
        if not isinstance(cmd.get("on"), bool):
            raise ValueError(f"{name}: on must be true / false, got {cmd.get('on')!r}")
        return {"cmd": name, "on": cmd["on"]}
    if name == "layer":
        if (cmd.get("layer") not in LAYERS and cmd.get("layer") != "roof") or not isinstance(cmd.get("on"), bool):
            raise ValueError(f"layer: bad layer / on {cmd.get('layer')!r} {cmd.get('on')!r}")
        return {"cmd": "layer", "layer": cmd["layer"], "on": cmd["on"]}
    if name == "day_time":
        v = cmd.get("hour")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not 0.0 <= float(v) <= 24.0:
            raise ValueError(f"day_time: hour must be a number between 0 and 24, got {v!r}")
        return {"cmd": "day_time", "hour": float(v)}
    if name == "day_play":
        if not isinstance(cmd.get("on"), bool):
            raise ValueError(f"day_play: on must be true / false, got {cmd.get('on')!r}")
        return {"cmd": "day_play", "on": cmd["on"]}
    if name == "glow":
        v = cmd.get("value")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"glow: bad value {v!r}")
        return {"cmd": "glow", "value": max(GLOW_RANGE[0], min(GLOW_RANGE[1], float(v)))}
    if name == "light":
        out = {"cmd": "light"}
        for key in ("sun", "shadows"):
            if key in cmd:
                if not isinstance(cmd[key], bool):
                    raise ValueError(f"light: {key} must be true / false, got {cmd[key]!r}")
                out[key] = cmd[key]
        for key, (lo, hi) in LIGHT_RANGES.items():
            if key in cmd:
                v = cmd[key]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    raise ValueError(f"light: bad {key} {v!r}")
                out[key] = float(v) % 360.0 if key == "azimuth_deg" else max(lo, min(hi, float(v)))
        if len(out) == 1:
            raise ValueError("light: nothing to change")
        return out
    if name == "incident":
        kind, target = cmd.get("kind"), cmd.get("target")
        if kind not in INCIDENT_KINDS:
            raise ValueError(f"incident: unknown kind {kind!r}")
        if target is not None and not _is_prim_path(target):
            raise ValueError(f"incident: bad target {target!r}")
        return {"cmd": "incident", "kind": kind, "target": target}
    raise ValueError(f"unknown command {name!r}")


def parse_incoming(payload):
    """Message bus payload of RECEIVE_EVENT -> (event_type, payload dict) or (None, None).
    Accepts {"event_type", "payload"} (payload may be JSON text) or the same wrapped as JSON text in
    "message" / "data"."""
    if not isinstance(payload, dict):
        return None, None
    msg = payload
    if "event_type" not in msg:
        for key in ("message", "data"):
            raw = payload.get(key)
            if isinstance(raw, str):
                try:
                    msg = json.loads(raw)
                except ValueError:
                    return None, None
                break
            if isinstance(raw, dict):
                msg = raw
                break
    if not isinstance(msg, dict) or not isinstance(msg.get("event_type"), str):
        return None, None
    body = msg.get("payload")
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            return None, None
    return msg["event_type"], body if isinstance(body, dict) else {}


def wrap(envelope_text):
    """Envelope JSON text -> the custom message text @nvidia/ov-web-rtc 6.x routes to onCustomEvent."""
    return json.dumps({"messageType": "json", "messageRecipient": "kit", "data": envelope_text}, separators=(",", ":"))


def unwrap(message_text):
    """Inverse of wrap() (tests / debugging): message text -> envelope dict."""
    return json.loads(json.loads(message_text)["data"])


def encode(event_type, payload):
    """Envelope -> list of wrapped message texts to send (one, or several parts for large payloads). Parts use
    the multi-part format of @nvidia/ov-web-rtc 6.x: {event_type, id, part, numParts, payload: <text chunk>}."""
    msg = wrap(json.dumps({"event_type": event_type, "payload": payload}, separators=(",", ":")))
    if len(msg.encode("utf-8")) <= MAX_MESSAGE_CHARS:
        return [msg]
    body = json.dumps(payload, separators=(",", ":"))
    mid = str(uuid.uuid4())
    chunks = [body[k:k + PART_CHARS] for k in range(0, len(body), PART_CHARS)]
    return [wrap(json.dumps({"event_type": event_type, "id": mid, "part": k + 1, "numParts": len(chunks), "payload": c},
                            separators=(",", ":"))) for k, c in enumerate(chunks)]


class _PanelRef:
    """What dt_info_panels._live_values reads from a panel."""
    __slots__ = ("path", "entry")

    def __init__(self, path, entry):
        self.path, self.entry = path, entry


# ------------------------------------------------------------------ Kit side
class TwinBridge:
    def __init__(self, data_file):
        self._data_file = data_file
        self._saved_shadows = None   # renderer shadow switch before the dashboard changed it
        self._objects = {}
        self._data_mtime = None
        self._last_data_check = 0.0
        self._subs = []
        self._update_sub = None
        self._stage_sub = None
        self._last_state = 0.0
        self._selection = "unset"     # last sent resolved selection path
        self._send_now = False
        self._send_sel = False
        self._send_history = True     # next state carries the environment history (new viewer)
        self._gaps_sig = None         # last logged (on, spaces, visible, boxes) of the empty space detection
        self._parts_logged = False
        self._clients = 0
        self._sent = 0
        self._received = 0
        self._running = False

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        import carb.events
        import omni.kit.app
        import omni.usd

        bus = omni.kit.app.get_app().get_message_bus_event_stream()
        self._bus = bus
        self._send_type = carb.events.type_from_string(SEND_EVENT)
        for name, fn in ((RECEIVE_EVENT, self._on_receive), (CLIENT_CONNECTED, self._on_client),
                         (CLIENT_DISCONNECTED, self._on_client)):
            self._subs.append(bus.create_subscription_to_pop_by_type(
                carb.events.type_from_string(name), fn, name=f"twin_bridge.{name}"))
        self._connected_type = carb.events.type_from_string(CLIENT_CONNECTED)
        self._stage_sub = omni.usd.get_context().get_stage_event_stream().create_subscription_to_pop(
            self._on_stage_event, name="twin_bridge.stage")
        self._update_sub = _subscribe_update(self._on_update)
        self._load_data(force=True)
        self._running = True
        _log(f"started - livestream custom messages ({EV_STATE} every {STATE_PERIOD_S:.0f} s, {EV_SELECTION}, "
             f"{EV_COMMAND})")

    def stop(self):
        self._running = False
        if self._saved_shadows is not None:   # put the renderer's shadow switch back as the app had it
            try:
                import carb.settings

                carb.settings.get_settings().set(SHADOWS_SETTING, self._saved_shadows)
            except Exception:
                pass
            self._saved_shadows = None
        _release(self._update_sub)
        self._update_sub = None
        self._subs = []
        self._stage_sub = None
        _log(f"stopped ({self._sent} messages sent, {self._received} received)")

    # ---------------------------------------------------------------- data file (same as the panels)
    def _load_data(self, force=False):
        now = dt_clock.now()
        if not force and now - self._last_data_check < 2.0:
            return
        self._last_data_check = now
        try:
            mtime = os.path.getmtime(self._data_file)
            if mtime == self._data_mtime:
                return
            with open(self._data_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            objects = data.get("objects", {}) if isinstance(data, dict) else {}
            self._objects = {p: e for p, e in objects.items()
                             if isinstance(e, dict) and e.get("type") in FIXTURE_TYPES}
            self._data_mtime = mtime
        except Exception as exc:
            if self._data_mtime != "error":
                _log(f"could not read {self._data_file}: {exc}")
            self._data_mtime = "error"

    # ---------------------------------------------------------------- sending
    def _send(self, event_type, payload):
        texts = encode(event_type, payload)
        if len(texts) > 1 and event_type == EV_STATE and not self._parts_logged:
            self._parts_logged = True     # once: a state above the single-message limit goes out in parts
            _log(f"{EV_STATE} is sent in {len(texts)} parts ({sum(len(t) for t in texts)} chars)")
        for text in texts:
            self._bus.push(self._send_type, payload={"message": text})
            self._sent += 1

    def _on_update(self, *_):
        if not self._running or self._clients <= 0:    # nobody watching: nothing to send (sends would fail)
            return
        now = dt_clock.now()
        from . import dt_people, dt_shelf_gaps

        ppl = dt_people.get()
        if ppl is not None:
            try:
                msg = ppl.pop_message()      # the people boxes of the CCTV view: their own, fast message
                if msg is not None:
                    self._send(EV_DETECTIONS, msg)
            except Exception as exc:
                _log(f"ERROR detections update failed: {exc}")

        gaps = dt_shelf_gaps.get()
        if gaps is not None and gaps.pop_dirty():   # 2D boxes appeared / disappeared (camera moved): tell the dashboard now
            self._send_now = True
        if not self._send_now and now - self._last_state < STATE_PERIOD_S:
            return
        from . import perf_monitor

        t0 = time.perf_counter()
        try:
            self._last_state = now
            self._send_now = False
            if self._send_sel:
                self._send_sel = False
                self._send_selection(force=True)
            self._load_data()
            history = self._send_history
            self._send(EV_STATE, self._state(with_history=history))
            if history:
                self._send_history = False
        except Exception as exc:
            _log(f"ERROR state update failed: {exc}")
        perf_monitor.record("bridge", time.perf_counter() - t0)

    def _state(self, with_history=False):
        from . import dt_environment, dt_heatmap, dt_info_panels, perf_monitor, store_sim

        hm = _instance(dt_heatmap)
        sim = hm.sim if hm is not None else None
        last = getattr(perf_monitor, "_last", {}) or {}
        perf = {"render_fps": last.get("render_fps"), "longest_stall_ms": last.get("max_gap_ms"),
                "profile": last.get("profile") or getattr(perf_monitor, "_profile", "default")}
        return build_state(
            sim, hm.lay.checkouts if sim is not None and hm.lay is not None else [], self._objects,
            hm._show if hm is not None else {}, hm._mode if hm is not None else "usd",
            hm._glow if hm is not None else 0.0,
            hm._rig.current if hm is not None else None, hm._rig.busy if hm is not None else False,
            perf, self._fixtures(_instance(dt_info_panels)), zone_titles=store_sim.ZONE_TITLES,
            lighting=self._lighting(), roof=self._roof(), environment=self._environment(dt_environment, with_history),
            store_lights=self._store_lights(with_history), outdoor_lights=self._outdoor_lights(), cctv=self._cctv(),
            day=hm.day_state() if hm is not None else None, gaps=self._gaps(), people=self._people())

    @staticmethod
    def _people():
        from . import dt_people

        ppl = dt_people.get()
        try:
            return ppl.state() if ppl is not None else None
        except Exception as exc:
            _log(f"ERROR people detection state failed: {exc}")
            return None

    def _gaps(self):
        from . import dt_shelf_gaps

        gaps = dt_shelf_gaps.get()
        try:
            if gaps is None:
                return None
            cur = self._selection if isinstance(self._selection, str) and self._selection.startswith("/") else None
            sel = resolve_fixture(cur, self._objects)    # 'unset' / None = nothing selected
            out = gaps.state(sel)
            view = out.get("view") or {}
            sig = (out.get("on"), (out.get("total") or {}).get("gaps"), view.get("visible"), len(view.get("boxes") or []))
            if sig != self._gaps_sig:      # log every change of what the dashboard is told (diagnostics)
                self._gaps_sig = sig
                _log(f"gaps -> dashboard: on={sig[0]} spaces={sig[1]} view visible={sig[2]} boxes={sig[3]} "
                     f"selected={sel} ({len(json.dumps(out))} chars)")
            return out
        except Exception as exc:
            _log(f"ERROR gap detection state failed: {exc}")
            return None

    @staticmethod
    def _cctv():
        from . import dt_cctv

        cctv = dt_cctv.get()
        try:
            return cctv.state() if cctv is not None else None
        except Exception as exc:
            _log(f"ERROR cctv state failed: {exc}")
            return None

    @staticmethod
    def _outdoor_lights():
        from . import dt_store_lights

        lights = dt_store_lights.get()
        try:
            return lights.outdoor_state() if lights is not None else None
        except Exception as exc:
            _log(f"ERROR outdoor lights state failed: {exc}")
            return None

    @staticmethod
    def _store_lights(with_history):
        from . import dt_store_lights

        lights = dt_store_lights.get()
        try:
            return lights.state(with_history=with_history) if lights is not None else None
        except Exception as exc:
            _log(f"ERROR store lights state failed: {exc}")
            return None

    @staticmethod
    def _environment(dt_environment, with_history):
        env = dt_environment.get()
        try:
            return env.state(with_history=with_history) if env is not None else None
        except Exception as exc:
            _log(f"ERROR environment state failed: {exc}")
            return None

    def _fixtures(self, panels):
        """Live values of every fixture in dt_data.json - the same drifting numbers as the info panels show."""
        out = {}
        if panels is not None:
            t = dt_clock.now() - panels._t0
            registry = panels._registry
            for path, entry in self._objects.items():
                try:
                    values = panels._live_values(_PanelRef(path, registry.get(path, entry)), t)
                except Exception:
                    values = static_live(entry)
                out[path] = fixture_live(entry["type"], values)
        else:
            from . import dt_environment, dt_store_lights

            env = dt_environment.get()
            lights = dt_store_lights.get()
            for path, entry in self._objects.items():
                values = static_live(entry)
                if env is not None:
                    env.apply_live(path, entry, values)
                if lights is not None:          # light grid power follows the dimmer
                    lights.apply_live(path, entry, values)
                out[path] = fixture_live(entry["type"], values)
        return out

    # ---------------------------------------------------------------- selection
    def _registry(self):
        from . import dt_info_panels

        panels = _instance(dt_info_panels)
        reg = dict(self._objects)
        if panels is not None:
            reg.update(panels._registry)     # also USD lights picked up by the panels
        return reg

    def _on_stage_event(self, event):
        import omni.usd

        if event.type == int(omni.usd.StageEventType.SELECTION_CHANGED):
            self._send_selection()
        elif event.type == int(omni.usd.StageEventType.CLOSED):
            self._selection = "unset"

    def _send_selection(self, force=False):
        import omni.usd

        try:
            raw = omni.usd.get_context().get_selection().get_selected_prim_paths()
            reg = self._registry()
            path = None
            for p in raw:
                path = resolve_fixture(p, reg)
                if path:
                    break
            if force or path != self._selection:
                changed = path != self._selection
                self._selection = path
                payload = selection_payload(path, reg)
                if self._clients > 0:
                    self._send(EV_SELECTION, payload)
                if changed:
                    _log(f"{EV_SELECTION} {payload}")
        except Exception as exc:
            _log(f"ERROR selection update failed: {exc}")

    # ---------------------------------------------------------------- receiving
    def _on_client(self, event):
        if event.type == self._connected_type:
            self._clients += 1
            self._send_now = self._send_sel = True   # fresh state + selection for the new viewer
            self._send_history = True
            _log("stream client connected")
        else:
            self._clients = max(0, self._clients - 1)
            _log("stream client disconnected")

    def _on_receive(self, event):
        try:
            payload = event.payload.get_dict() if hasattr(event.payload, "get_dict") else dict(event.payload)
        except Exception:
            payload = None
        event_type, body = parse_incoming(payload)
        self._clients = max(self._clients, 1)   # a message proves a viewer (e.g. connected before a reload)
        if event_type != EV_COMMAND:
            if event_type is None:
                _log(f"ignored unreadable message: {str(payload)[:200]}")
            return    # other app messages (not ours)
        self._received += 1
        try:
            cmd = validate_command(body)
        except ValueError as exc:
            _log(f"ignored {EV_COMMAND}: {exc}")
            return
        _log(f"{EV_COMMAND} {cmd}")
        try:
            self._execute(cmd)
        except Exception as exc:
            _log(f"ERROR {EV_COMMAND} {cmd} failed: {exc}")

    def _execute(self, cmd):
        from . import dt_heatmap

        hm = _instance(dt_heatmap)
        name = cmd["cmd"]
        if name in ("camera", "reset_cameras", "focus"):
            self._leave_cctv()      # looking through a CCTV camera: back to the previous camera first
        if name == "select":
            self._select(cmd["path"])
            self._send_now = self._send_sel = True   # always answer with a dtSelection (also when unchanged)
            return
        if name == "focus":
            self._focus(hm, cmd["path"])
            return
        if name == "light":
            self._light(cmd)
            self._send_now = True
            return
        if name == "store_lights":
            from . import dt_store_lights

            dt_store_lights.set_level(cmd["level_pct"])
            self._send_now = True
            return
        if name == "outdoor_lights":
            from . import dt_store_lights

            dt_store_lights.set_outdoor(cmd["on"])
            self._send_now = True
            return
        if name == "people_detection":
            from . import dt_people

            dt_people.set_on(cmd["on"])
            self._send_now = True
            return
        if name == "gap_detection":
            from . import dt_shelf_gaps

            dt_shelf_gaps.set_on(cmd["on"])
            self._send_now = True
            return
        if name in ("cctv_view", "cctv_cones", "cctv_bodies"):
            from . import dt_cctv

            cctv = dt_cctv.get()
            if cctv is None:
                _log(f"ignored {name}: the CCTV cameras are not running (setting cctv_cameras)")
                return
            if name == "cctv_view":
                cctv.set_view(cmd["camera"])
            elif name == "cctv_cones":
                cctv.set_cones(cmd["on"])
            else:
                cctv.set_bodies(cmd["on"])
            self._send_now = True
            return
        if name == "profile":      # render profile at runtime (film capture: showcase lighting)
            from . import perf_monitor

            perf_monitor.apply_profile(cmd["name"])
            self._send_now = True
            return
        if name == "incident":
            from . import dt_environment

            dt_environment.trigger(cmd["kind"], cmd["target"])
            self._send_now = True
            return
        if name == "layer" and cmd["layer"] == "roof":
            import omni.usd

            from . import scene_look

            stage = omni.usd.get_context().get_stage()
            if stage is not None and not scene_look.set_ceiling_visible(stage, BUILDING_PRIM, cmd["on"]):
                _log("roof: no ceiling glass found in the stage")
            self._send_now = True
            return
        if hm is None:
            _log(f"ignored {name}: the heatmap / Store Insights is not running")
            return
        if name == "camera":
            hm._on_camera(cmd["name"])
        elif name == "save_camera":
            hm.save_camera(cmd["name"])
        elif name == "reset_cameras":
            hm._reset_cameras()
        elif name == "layer":
            hm.set_layer(LAYERS[cmd["layer"]], cmd["on"])
        elif name == "glow":
            hm.set_glow(cmd["value"])
        elif name == "day_time":
            hm.set_day_hour(cmd["hour"])
        elif name == "day_play":
            hm.set_day_playing(cmd["on"])
        self._send_now = True          # dashboard sees the result right away

    @staticmethod
    def _leave_cctv():
        from . import dt_cctv

        cctv = dt_cctv.get()
        if cctv is not None and cctv.active() is not None:
            cctv.restore()

    def _light(self, cmd):
        """Sun (scene_look, session layer) + the renderer's shadow switch. The shadow setting the app had is
        restored by stop()."""
        import carb.settings
        import omni.usd

        from . import scene_look

        if "shadows" in cmd:
            settings = carb.settings.get_settings()
            if self._saved_shadows is None:
                self._saved_shadows = settings.get(SHADOWS_SETTING)
            settings.set(SHADOWS_SETTING, bool(cmd["shadows"]))
        sun_keys = {k: cmd[k] for k in ("sun", "intensity", "elevation_deg", "azimuth_deg") if k in cmd}
        if sun_keys:
            stage = omni.usd.get_context().get_stage()
            if stage is None:
                _log("ignored light: no stage open")
                return
            scene_look.update_sun(stage, **sun_keys)

    def _roof(self):
        import omni.usd

        from . import scene_look

        try:
            return scene_look.ceiling_visible(omni.usd.get_context().get_stage(), BUILDING_PRIM)
        except Exception:
            return None

    def _lighting(self):
        import carb.settings
        import omni.usd

        from . import scene_look

        try:
            state = scene_look.sun_state(omni.usd.get_context().get_stage())
            state["shadows"] = bool(carb.settings.get_settings().get(SHADOWS_SETTING))
            return state
        except Exception:
            return None

    def _select(self, path):
        import omni.usd

        ctx = omni.usd.get_context()
        if path is None:
            ctx.get_selection().clear_selected_prim_paths()
            return True
        stage = ctx.get_stage()
        prim = stage.GetPrimAtPath(path) if stage is not None else None
        if not prim or not prim.IsValid():
            _log(f"ignored select: {path} is not in the stage")
            return False
        ctx.get_selection().set_selected_prim_paths([path], True)
        return True

    def _focus(self, hm, path):
        """Glide the viewport camera to an angled view framing the object, then select it."""
        import omni.usd
        from pxr import Usd, UsdGeom

        from . import camera_rig

        stage = omni.usd.get_context().get_stage()
        prim = stage.GetPrimAtPath(path) if stage is not None else None
        if not prim or not prim.IsValid():
            _log(f"ignored focus: {path} is not in the stage")
            return
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        rng = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if rng.IsEmpty():
            _log(f"ignored focus: {path} has no bounding box")
            return
        if hm is None:
            _log("focus: heatmap / camera rig not running - only selecting")
        else:
            vp = hm._viewport_api()
            aspect = 16.0 / 9.0
            eye = None
            try:
                w, h = vp.resolution
                aspect = w / h if w and h else aspect
                view = hm._read_pose(stage, vp.camera_path)
                eye = view.position if view is not None else None
            except Exception:
                pass
            units_per_m = 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)
            pose = camera_rig.focus_pose(rng.GetMin(), rng.GetMax(), eye, aspect, UsdGeom.GetStageUpAxis(stage),
                                         min_distance=2.5 * units_per_m, visible_x=_visible_x(hm))
            if not hm.glide_to_pose(pose):
                _log(f"focus: camera glide to {path} not started")
        self._select(path)
        self._send_now = True


# ------------------------------------------------------------------ helpers (Kit)
def _log(msg):
    import carb

    if msg.startswith("ERROR "):
        carb.log_error(f"[twin_bridge] {msg[6:]}")
    else:
        carb.log_warn(f"[twin_bridge] {msg}")


def _visible_x(hm):
    """Part of the viewport width not covered by Store Insights floating over the stream (stream layout)."""
    try:
        import omni.ui as ui

        from . import dt_heatmap

        w = hm._window
        width = float(ui.Workspace.get_main_window_width())
        if not dt_heatmap._stream_layout or w is None or not w.visible or w.docked or width <= 0:
            return (0.0, 1.0)
        left = float(w.position_x) / width
        return (0.0, left) if left > 0.5 else (0.0, 1.0)
    except Exception:
        return (0.0, 1.0)


def _instance(module):
    import builtins

    inst = getattr(builtins, module._GLOBAL_HANDLE, None)
    return inst if inst is not None and getattr(inst, "_running", False) else None


def _subscribe_update(fn):
    import omni.kit.app

    try:
        import carb.eventdispatcher

        return carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="twin_bridge.update", event_name=omni.kit.app.GLOBAL_EVENT_UPDATE, on_event=fn)
    except Exception:
        return omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(fn, name="twin_bridge.update")


def _release(sub):
    for name in ("unsubscribe", "reset"):
        m = getattr(sub, name, None)
        if callable(m):
            try:
                m()
            except Exception:
                pass
            return


_bridge = None


def start(data_file):
    global _bridge
    stop()
    _bridge = TwinBridge(data_file)
    _bridge.start()
    return _bridge


def stop():
    global _bridge
    if _bridge is not None:
        try:
            _bridge.stop()
        finally:
            _bridge = None
