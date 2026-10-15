"""Sensor data ingestion - STUB (not wired into the extension yet). Pure Python: no omni / pxr / network imports.

Today every live number in the twin is SIMULATED (store_sim.py shoppers / queues, store_env.py air + fixture
temperatures, dt_info_panels.py stock / power drift). This module defines how real sensors and camera (computer
vision) results will come in later, without changing the dashboard contract:

    sensor / camera -> gateway -> MQTT broker or AWS IoT Core -> DataSource.handle_message(topic, payload)
                    -> Reading(s) with the SAME field names the twin already uses (FixtureLive keys, environment keys)
                    -> merge_readings() -> snapshot the extension can lay over its simulated values

Sources:
    SimulatedSource  current behaviour: produces no readings, the extension's own models stay in charge.
    MqttSource       stub: topic / payload parsing works (unit tested); start() raises NotImplementedError - there is
                     no MQTT client and no network connection in this version.
    AwsIotSource     stub: same topics and payloads over AWS IoT Core (MQTT over TLS with an X.509 device
                     certificate); start() raises NotImplementedError.

Topic:   pranatree/<store_id>/<sensor_type>/<device_id>
Payload: one JSON object per message (schema per sensor type in SENSOR_TYPES and docs/SENSOR_INGESTION.md).
"""

import json
import math
import re
from collections import deque
from datetime import datetime, timezone

SCHEMA_VERSION = 1
TOPIC_PREFIX = "pranatree"
MAX_PAYLOAD_BYTES = 65536
MAX_QUEUE = 10000               # readings kept between two poll() calls (oldest dropped first)

ZONES = ("aisle", "fridge", "produce", "bakery", "vending", "checkout")   # = twin_bridge.ZONE_ORDER
CIRCUITS = ("store_lights", "outdoor_lights")                          # TwinState fields with their own power line

# target kinds of a reading
FIXTURE, ENVIRONMENT, CHECKOUT, ZONE, CIRCUIT = "fixture", "environment", "checkout", "zone", "circuit"

# Sensor types: target kind + accepted payload fields. Numbers: (min, max) plausible range - outside -> rejected.
# "maps" = payload field -> contract field (dashboard/src/twin/types.ts).
SENSOR_TYPES = {
    # Fridges & cold chain
    "fridge_temp": {"target": FIXTURE, "numbers": {"temperature_c": (-40.0, 60.0)},
                    "maps": {"temperature_c": "temperature_c"}, "require": ("temperature_c",)},
    "door_contact": {"target": FIXTURE, "bools": ("open",), "require": ("open",)},
    # Shelves: stock in percent, or weight on the shelf against the weight when full
    "shelf_stock": {"target": FIXTURE,
                    "numbers": {"stock_percent": (0.0, 100.0), "weight_kg": (0.0, 100000.0),
                                "full_weight_kg": (0.0, 100000.0), "num_products": (0, 1000000)},
                    "maps": {"stock_percent": "stock_percent", "num_products": "num_products"}},
    # Store environment: one air sensor for the sales floor
    "air_quality": {"target": ENVIRONMENT,
                    "numbers": {"temperature_c": (-20.0, 60.0), "humidity_pct": (0.0, 100.0),
                                "co2_ppm": (0.0, 20000.0)},
                    "maps": {"temperature_c": "air_temp_c", "humidity_pct": "humidity_pct", "co2_ppm": "co2_ppm"}},
    # Power: a fixture (fridge, bakery counter ...) or a lighting circuit. power_w from a real power meter, or
    # current_a (current-only clamp such as Milesight CT101) + voltage_v + power_factor -> power_w ESTIMATE.
    "power_meter": {"target": FIXTURE,
                    "numbers": {"power_w": (0.0, 1000000.0), "current_a": (0.0, 10000.0), "voltage_v": (1.0, 1000.0),
                                "power_factor": (0.0, 1.0)},
                    "maps": {"power_w": "power_w"}},
    # Customer counting: people inside the store now, or the in / out counters of an entrance counter
    "people_counter": {"target": ENVIRONMENT,
                       "numbers": {"occupancy": (0, 100000), "entered": (0, 100000000), "exited": (0, 100000000)},
                       "maps": {"occupancy": "people"}},
    # Computer vision results (cameras + on-site analysis); same payload rules
    "queue_camera": {"target": CHECKOUT, "numbers": {"queue": (0, 1000), "avg_wait_s": (0.0, 86400.0)},
                     "maps": {"queue": "queue", "avg_wait_s": "avg_wait_s"}, "require": ("queue",)},
    "shelf_camera": {"target": FIXTURE, "numbers": {"stock_percent": (0.0, 100.0)},
                     "maps": {"stock_percent": "stock_percent"}, "require": ("stock_percent",)},
    "zone_counter": {"target": ZONE, "numbers": {"visits": (0, 10000000), "period_s": (1.0, 86400.0)},
                     "require": ("visits", "period_s")},
}
INT_FIELDS = ("num_products", "occupancy", "entered", "exited", "queue", "visits")

_TOPIC_PART = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class PayloadError(ValueError):
    """A message that does not follow the schema (bad topic, bad JSON, missing / out-of-range field)."""


class Reading:
    """One measurement in contract terms. target_kind: fixture | environment | checkout | zone | circuit;
    target: prim path / zone name / circuit name (None for the store-wide environment); values: contract fields;
    estimated: True when a value is derived from assumptions (power from a current-only clamp)."""
    __slots__ = ("sensor_type", "device_id", "target_kind", "target", "values", "ts", "estimated")

    def __init__(self, sensor_type, device_id, target_kind, target, values, ts, estimated=False):
        self.sensor_type = sensor_type
        self.device_id = device_id
        self.target_kind = target_kind
        self.target = target
        self.values = values
        self.ts = ts
        self.estimated = estimated

    def as_dict(self):
        return {k: getattr(self, k) for k in self.__slots__}

    def __repr__(self):
        return f"Reading({self.as_dict()!r})"


# ------------------------------------------------------------------ parsing (pure, unit tested)
def is_prim_path(p):
    """Same rule as twin_bridge._is_prim_path: absolute, no '..', letters / digits / _ / - only."""
    return (isinstance(p, str) and p.startswith("/") and len(p) < 512 and ".." not in p
            and all(ch.isalnum() or ch in "/_-" for ch in p))


def parse_topic(topic, prefix=TOPIC_PREFIX):
    """'pranatree/<store_id>/<sensor_type>/<device_id>' -> (store_id, sensor_type, device_id)."""
    if not isinstance(topic, str):
        raise PayloadError("topic is not a string")
    parts = topic.split("/")
    if len(parts) != 4 or parts[0] != prefix:
        raise PayloadError(f"topic {topic!r} is not {prefix}/<store_id>/<sensor_type>/<device_id>")
    store_id, sensor_type, device_id = parts[1:]
    if not all(_TOPIC_PART.match(p) for p in (store_id, sensor_type, device_id)):
        raise PayloadError(f"topic {topic!r}: parts may only use letters, digits, '_' and '-'")
    if sensor_type not in SENSOR_TYPES:
        raise PayloadError(f"topic {topic!r}: unknown sensor type {sensor_type!r}")
    return store_id, sensor_type, device_id


def make_topic(store_id, sensor_type, device_id, prefix=TOPIC_PREFIX):
    return f"{prefix}/{store_id}/{sensor_type}/{device_id}"


def parse_timestamp(value, default):
    """Epoch seconds (a number > 1e12 is taken as milliseconds) or ISO 8601 text -> epoch seconds."""
    if value is None:
        return float(default)
    if isinstance(value, bool):
        raise PayloadError(f"bad ts {value!r}")
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v) or v < 0:
            raise PayloadError(f"bad ts {value!r}")
        return v / 1000.0 if v > 1e12 else v
    if isinstance(value, str):
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            raise PayloadError(f"bad ts {value!r} (use epoch seconds or ISO 8601)") from None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)   # no zone given: UTC
        return dt.timestamp()
    raise PayloadError(f"bad ts {value!r}")


def _decode(payload):
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, (bytes, bytearray)):
        if len(payload) > MAX_PAYLOAD_BYTES:
            raise PayloadError(f"payload larger than {MAX_PAYLOAD_BYTES} bytes")
        try:
            payload = payload.decode("utf-8")
        except UnicodeDecodeError:
            raise PayloadError("payload is not UTF-8") from None
    if isinstance(payload, str):
        if len(payload) > MAX_PAYLOAD_BYTES:
            raise PayloadError(f"payload larger than {MAX_PAYLOAD_BYTES} bytes")
        try:
            payload = json.loads(payload)
        except ValueError as exc:
            raise PayloadError(f"payload is not JSON: {exc}") from None
    if not isinstance(payload, dict):
        raise PayloadError("payload is not a JSON object")
    return payload


def _number(sensor_type, key, value, rng):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PayloadError(f"{sensor_type}: {key} must be a number, got {value!r}")
    v = float(value)
    if not math.isfinite(v) or not (rng[0] <= v <= rng[1]):
        raise PayloadError(f"{sensor_type}: {key}={value!r} outside {rng[0]}..{rng[1]}")
    return int(round(v)) if key in INT_FIELDS else v


def _target(sensor_type, kind, msg, device_id, device_map, known_fixtures):
    """Target of the reading: from the payload, else from device_map[device_id]."""
    mapped = (device_map or {}).get(device_id)
    if kind == ENVIRONMENT:
        return None
    if kind == ZONE:
        zone = msg.get("zone", mapped)
        if zone not in ZONES:
            raise PayloadError(f"{sensor_type}: zone must be one of {', '.join(ZONES)}, got {zone!r}")
        return zone
    key = "checkout" if kind == CHECKOUT else "fixture"
    path = msg.get(key, mapped)
    if path is None:
        raise PayloadError(f"{sensor_type}: no '{key}' in the payload and device {device_id!r} is not mapped")
    if not is_prim_path(path):
        raise PayloadError(f"{sensor_type}: bad {key} path {path!r}")
    if known_fixtures is not None and path not in known_fixtures:
        raise PayloadError(f"{sensor_type}: {path} is not a fixture of this store")
    return path


def parse_message(topic, payload, received_ts, device_map=None, known_fixtures=None, store_id=None):
    """One MQTT / AWS IoT message -> Reading. Raises PayloadError if it does not follow the schema.

    device_map: optional {device_id: prim path / zone} for devices whose payload carries no target;
    known_fixtures: optional set of prim paths (dt_data.json objects) - other targets are rejected;
    store_id: only accept messages of this store (None = any)."""
    t_store, sensor_type, device_id = parse_topic(topic)
    if store_id is not None and t_store != store_id:
        raise PayloadError(f"message for store {t_store!r}, this twin is {store_id!r}")
    msg = _decode(payload)
    if "schema" in msg and msg["schema"] != SCHEMA_VERSION:
        raise PayloadError(f"schema {msg['schema']!r} not supported (this twin reads {SCHEMA_VERSION})")
    spec = SENSOR_TYPES[sensor_type]
    kind = spec["target"]

    # power meters can also report a lighting circuit instead of a fixture
    if sensor_type == "power_meter" and "circuit" in msg:
        if msg["circuit"] not in CIRCUITS:
            raise PayloadError(f"power_meter: circuit must be one of {', '.join(CIRCUITS)}, got {msg['circuit']!r}")
        kind, target = CIRCUIT, msg["circuit"]
    else:
        target = _target(sensor_type, kind, msg, device_id, device_map, known_fixtures)

    for key in spec.get("require", ()):
        if msg.get(key) is None:
            raise PayloadError(f"{sensor_type}: missing field {key!r}")
    nums = {}
    for key, rng in spec.get("numbers", {}).items():
        if msg.get(key) is not None:
            nums[key] = _number(sensor_type, key, msg[key], rng)

    values = {}
    for key, field in spec.get("maps", {}).items():
        if key in nums:
            values[field] = nums[key]
    for key in spec.get("bools", ()):
        if not isinstance(msg.get(key), bool):
            raise PayloadError(f"{sensor_type}: {key} must be true / false, got {msg.get(key)!r}")

    estimated = False
    if sensor_type == "door_contact":
        values["door_status"] = "OPEN" if msg["open"] else "CLOSED"
    elif sensor_type == "shelf_stock" and "stock_percent" not in values:
        if "weight_kg" not in nums or not nums.get("full_weight_kg"):
            raise PayloadError("shelf_stock: send stock_percent, or weight_kg with full_weight_kg > 0")
        values["stock_percent"] = round(max(0.0, min(100.0, nums["weight_kg"] / nums["full_weight_kg"] * 100.0)), 1)
    elif sensor_type == "power_meter" and "power_w" not in values:
        if "current_a" not in nums:
            raise PayloadError("power_meter: send power_w, or current_a with voltage_v and power_factor")
        if "voltage_v" not in nums or "power_factor" not in nums:
            raise PayloadError("power_meter: current_a needs voltage_v and power_factor (power is then an estimate)")
        values["power_w"] = round(nums["voltage_v"] * nums["current_a"] * nums["power_factor"], 1)
        estimated = True
    elif sensor_type == "people_counter" and "people" not in values:
        if "entered" not in nums or "exited" not in nums:
            raise PayloadError("people_counter: send occupancy, or entered and exited")
        values["people"] = max(0, nums["entered"] - nums["exited"])
    elif sensor_type == "zone_counter":
        values["visits_per_hour"] = round(nums["visits"] * 3600.0 / nums["period_s"], 1)
    if not values:
        raise PayloadError(f"{sensor_type}: no reading in the payload (fields: {', '.join(spec.get('numbers', {}))})")

    return Reading(sensor_type, device_id, kind, target, values, parse_timestamp(msg.get("ts"), received_ts), estimated)


def merge_readings(readings, snapshot=None):
    """Lay readings (any order) over a snapshot - the newest reading per target and field wins.

    Snapshot = {"fixtures": {path: {field: value}}, "environment": {field: value}, "checkouts": {path: {...}},
                "zones": {zone: {...}}, "circuits": {name: {...}}, "ts": {(kind, target, field): ts}}
    The field names are those of dashboard/src/twin/types.ts (FixtureLive, TwinEnvironment, CheckoutStat, ZoneStat,
    TwinStoreLights / TwinOutdoorLights)."""
    snap = snapshot if snapshot is not None else {
        "fixtures": {}, "environment": {}, "checkouts": {}, "zones": {}, "circuits": {}, "ts": {}}
    groups = {FIXTURE: "fixtures", CHECKOUT: "checkouts", ZONE: "zones", CIRCUIT: "circuits"}
    for r in readings:
        if r.target_kind == ENVIRONMENT:
            dest = snap["environment"]
        else:
            dest = snap[groups[r.target_kind]].setdefault(r.target, {})
        for field, value in r.values.items():
            key = (r.target_kind, r.target, field)
            if key in snap["ts"] and snap["ts"][key] > r.ts:
                continue   # an older message arriving late
            snap["ts"][key] = r.ts
            dest[field] = value
    return snap


# ------------------------------------------------------------------ sources
class DataSource:
    """Where live values come from. poll() returns the readings that arrived since the last call."""
    name = "base"
    simulated = False

    def start(self):
        pass

    def stop(self):
        pass

    def poll(self):
        return []

    def describe(self):
        return {"name": self.name, "simulated": self.simulated}


class SimulatedSource(DataSource):
    """Current behaviour: no readings - store_sim / store_env / dt_info_panels simulate every value."""
    name = "simulated"
    simulated = True


class _MessageSource(DataSource):
    """Shared part of the broker sources: parse incoming messages into a queue, poll() drains it.
    handle_message() is what an MQTT client's on_message callback will call (on any thread: deque append / popleft
    are thread-safe in CPython)."""

    def __init__(self, store_id, device_map=None, known_fixtures=None, clock=None):
        if not isinstance(store_id, str) or not _TOPIC_PART.match(store_id):
            raise ValueError(f"bad store_id {store_id!r} (letters, digits, '_' and '-')")
        self.store_id = store_id
        self.device_map = dict(device_map or {})
        self.known_fixtures = set(known_fixtures) if known_fixtures is not None else None
        self._clock = clock
        self._queue = deque(maxlen=MAX_QUEUE)
        self.received = 0
        self.rejected = 0
        self.last_error = None

    def subscriptions(self):
        """Topic filters to subscribe to (MQTT wildcard '+' = one level)."""
        return [f"{TOPIC_PREFIX}/{self.store_id}/+/+"]

    def handle_message(self, topic, payload, received_ts=None):
        """Parse one message; True if it became a reading. Bad messages are counted and kept in last_error."""
        if received_ts is None:
            received_ts = self._clock() if self._clock else datetime.now(timezone.utc).timestamp()
        try:
            reading = parse_message(topic, payload, received_ts, self.device_map, self.known_fixtures, self.store_id)
        except PayloadError as exc:
            self.rejected += 1
            self.last_error = str(exc)
            return False
        self.received += 1
        self._queue.append(reading)
        return True

    def poll(self):
        out = []
        while self._queue:
            out.append(self._queue.popleft())
        return out

    def describe(self):
        d = super().describe()
        d.update({"store_id": self.store_id, "subscriptions": self.subscriptions(), "received": self.received,
                  "rejected": self.rejected, "last_error": self.last_error})
        return d


class MqttSource(_MessageSource):
    """STUB. A plain MQTT broker (e.g. on the store's gateway). Default port 1883, 8883 with TLS."""
    name = "mqtt"

    def __init__(self, store_id, host, port=1883, username=None, password=None, tls=False, **kw):
        super().__init__(store_id, **kw)
        self.host, self.port, self.username, self.tls = host, int(port), username, bool(tls)
        self._password = password

    def start(self):
        raise NotImplementedError("MqttSource is a stub: no MQTT client is included yet - feed messages through "
                                  "handle_message(topic, payload)")

    def describe(self):
        d = super().describe()
        d.update({"host": self.host, "port": self.port, "tls": self.tls})
        return d


class AwsIotSource(_MessageSource):
    """STUB. AWS IoT Core: MQTT over TLS (1.2 / 1.3) on port 8883 with an X.509 device certificate, or port 443 with
    ALPN "x-amzn-mqtt-ca". endpoint = the account's device data endpoint in ap-south-1 (Mumbai); the AWS endpoint
    table lists data-ats.iot.ap-south-1.amazonaws.com (docs/research/IOT_SENSORS.md, area 7).
    AWS IoT Core for LoRaWAN is not available in ap-south-1 and does not support IN865: LoRaWAN sensors reach this
    source through the store gateway's own network server (e.g. Milesight UG65) publishing MQTT/TLS to IoT Core."""
    name = "aws_iot"

    def __init__(self, store_id, endpoint, client_id, cert_file, key_file, ca_file, port=8883, **kw):
        super().__init__(store_id, **kw)
        if int(port) not in (8883, 443):
            raise ValueError("AWS IoT Core MQTT uses port 8883, or 443 with ALPN x-amzn-mqtt-ca")
        self.endpoint, self.client_id, self.port = endpoint, client_id, int(port)
        self.alpn = "x-amzn-mqtt-ca" if self.port == 443 else None
        self.cert_file, self.key_file, self.ca_file = cert_file, key_file, ca_file

    def start(self):
        raise NotImplementedError("AwsIotSource is a stub: no AWS IoT client is included yet - feed messages through "
                                  "handle_message(topic, payload)")

    def describe(self):
        d = super().describe()
        d.update({"endpoint": self.endpoint, "client_id": self.client_id, "port": self.port})
        return d
