# Sensor ingestion (planned - STUB, not wired yet)

Today every live value in the twin and the dashboard is **SIMULATED** (`store_sim.py`, `store_env.py`,
`dt_info_panels.py`). This document fixes how real sensors and camera (computer-vision) results will reach the twin,
so devices can be chosen and configured before the code is switched on.

Code: `exts/hover.extension.python/hover_extension_python_python/data_sources.py` (pure Python, no network,
no extra packages; tests in `tests/test_data_sources.py`). Proposed devices per area: `dashboard/src/data/sensors.ts`
(shown on the dashboard page "IoT Sensors").

```
sensor / camera -> store gateway -> MQTT broker  or  AWS IoT Core -> DataSource.handle_message(topic, payload)
                -> Reading (contract field names) -> merge_readings() -> laid over the simulated values -> dtState
```

The dashboard contract (`docs/DASHBOARD_CONTRACT.md`, `dashboard/src/twin/types.ts`) does not change: a reading
uses the same field names the twin already sends.

## Sources
| Class | Status | What it does |
|---|---|---|
| `SimulatedSource` | current behaviour | no readings - the extension's own models produce every value |
| `MqttSource(store_id, host, port=1883, username, password, tls)` | stub | `subscriptions()`, `handle_message()`, `poll()` work; `start()` raises `NotImplementedError` (no MQTT client yet) |
| `AwsIotSource(store_id, endpoint, client_id, cert_file, key_file, ca_file, port=8883)` | stub | same topics / payloads over AWS IoT Core (MQTT over TLS, X.509 device certificate); `start()` raises `NotImplementedError` |

Options for both broker sources: `device_map` (`{device_id: prim path or zone}` for devices that cannot name their
target), `known_fixtures` (set of prim paths from `data/dt_data.json`; other targets are rejected).
Bad messages are never applied: they are counted (`rejected`) and the reason is kept in `last_error`.

## Topic
```
pranatree/<store_id>/<sensor_type>/<device_id>        subscribe: pranatree/<store_id>/+/+
```
Each part: letters, digits, `_`, `-` (1-64 characters). Messages for another `store_id` are rejected.

## Payload
One JSON object per message, UTF-8, at most 64 KB. Common optional fields:

| Field | Meaning |
|---|---|
| `ts` | time of the measurement: epoch seconds, epoch milliseconds (> 1e12) or ISO 8601 text (no zone = UTC). Missing = time received |
| `schema` | payload schema version, `1` (other values are rejected) |

Targets: `fixture` / `checkout` = USD prim path as in `data/dt_data.json` (e.g. `/Root/SM_Refrigerator_01`); if the
payload has none, `device_map[device_id]` is used. Numbers outside the plausible range are rejected (not clamped).

| `sensor_type` | Target | Payload fields | Twin field it fills |
|---|---|---|---|
| `fridge_temp` | `fixture` | `temperature_c` (-40..60), required | `fixtures[path].temperature_c` |
| `door_contact` | `fixture` | `open` (true / false), required | `fixtures[path].door_status` = `OPEN` / `CLOSED` |
| `shelf_stock` | `fixture` | `stock_percent` (0..100) **or** `weight_kg` + `full_weight_kg` (> 0); optional `num_products` | `fixtures[path].stock_percent` (weight: `weight / full x 100`, capped at 100), `num_products` |
| `air_quality` | store | any of `temperature_c` (-20..60), `humidity_pct` (0..100), `co2_ppm` (0..20000) | `environment.air_temp_c`, `humidity_pct`, `co2_ppm` |
| `power_meter` | `fixture` **or** `circuit` (`store_lights` / `outdoor_lights`) | `power_w` (>= 0), **or** `current_a` + `voltage_v` + `power_factor` (0..1) for current-only clamps | `fixtures[path].power_w`, or `store_lights.power_w` / `outdoor_lights.power_w`. From current: `power_w = voltage_v x current_a x power_factor`, `Reading.estimated = True` (must be shown as an estimate) |
| `people_counter` | store | `occupancy` (people inside now, integer), **or** `entered` + `exited` counters | `environment.people` (= `entered - exited`, never below 0) |
| `queue_camera` (CV) | `checkout` | `queue` (integer), required; optional `avg_wait_s` | `checkouts[path].queue`, `avg_wait_s` |
| `shelf_camera` (CV) | `fixture` | `stock_percent` (0..100), required | `fixtures[path].stock_percent` |
| `zone_counter` (CV) | `zone` (`aisle`, `fridge`, `produce`, `bakery`, `vending`, `checkout`) | `visits` + `period_s` (1..86400), required | `zones[zone].visits_per_hour` = `visits x 3600 / period_s` |

Examples:
```
pranatree/store-1/fridge_temp/probe-07      {"fixture": "/Root/SM_Refrigerator_01", "temperature_c": 3.6, "ts": "2026-10-15T09:30:00Z"}
pranatree/store-1/door_contact/door-12      {"fixture": "/Root/SM_WallRefrigerator_Door4", "open": true}
pranatree/store-1/shelf_stock/scale-1A      {"fixture": "/Root/SM_Shelf_1A", "weight_kg": 48.2, "full_weight_kg": 120}
pranatree/store-1/air_quality/aq-floor      {"temperature_c": 22.4, "humidity_pct": 46, "co2_ppm": 640}
pranatree/store-1/power_meter/pm-lights     {"circuit": "store_lights", "power_w": 980}
pranatree/store-1/power_meter/ct-cab3       {"fixture": "/Root/SM_WallRefrigerator3", "current_a": 2.4, "voltage_v": 230, "power_factor": 0.85}
pranatree/store-1/people_counter/entrance   {"entered": 412, "exited": 381}
pranatree/store-1/queue_camera/cam-co1      {"checkout": "/Root/SM_CheckoutCounter_01", "queue": 3, "avg_wait_s": 80}
pranatree/store-1/zone_counter/cam-bakery   {"zone": "bakery", "visits": 14, "period_s": 600}
```

## Recommended devices (research shortlist, `docs/research/IOT_SENSORS.md`)
Proposed, not ordered. Which payload each would be translated into:

| `sensor_type` | Recommended device | Path to the twin |
|---|---|---|
| `fridge_temp`, `door_contact` | Milesight TS302 + food-grade PT100 + door switch per cabinet; WS301 on the other doors | LoRaWAN (IN865) -> UG65 gateway |
| `air_quality` | 2 x Milesight AM307 (AM308 if PM2.5 is wanted - no twin field for PM2.5 / TVOC yet) | LoRaWAN (IN865) -> UG65 gateway |
| `power_meter` | Shelly Pro 3EM (mains / boards), Pro 4PM V2 per circuit; Milesight CT101 where rewiring is not allowed (current only -> estimate) | Shelly: MQTT over Ethernet / Wi-Fi; CT101: LoRaWAN -> UG65 |
| `people_counter` | Milesight VS125 at the entrance(s) | MQTT(s) over Ethernet PoE |
| `queue_camera`, `zone_counter` | CCTV + NVIDIA DeepStream (PeopleNet, tracker, nvdsanalytics regions per lane / aisle) | DeepStream message broker (MQTT) |
| `shelf_camera` | Pilot of a shelf-camera service (Captana or ParallelDots) | vendor cloud -> bridge (interface not researched) |

Transport (verified in the research doc, area 7):
- **AWS IoT Core for LoRaWAN is not available in ap-south-1 (Mumbai) and does not support IN865.** The LoRaWAN
  network server therefore runs on the store gateway (Milesight UG65, embedded network server + payload decoders),
  which publishes decoded JSON over MQTT/TLS to AWS IoT Core in ap-south-1.
- AWS IoT Core ap-south-1: endpoint table lists `data-ats.iot.ap-south-1.amazonaws.com`; MQTT on 8883 with an X.509
  certificate, or 443 with ALPN `x-amzn-mqtt-ca`; TLS 1.2 / 1.3. `AwsIotSource` accepts only these two ports.
- Wired devices (Shelly, VS125, DeepStream box) publish MQTT on the store LAN to an edge bridge (Mosquitto or AWS IoT
  Greengrass) that forwards to IoT Core with X.509 certificates (whether each device can hold the certificate itself
  is not verified).
- The field names of the vendors' own JSON (UG65 decoders, Shelly, VS125, DeepStream) were **not** checked: the gateway
  / bridge (or an IoT Core rule) translates them into the payloads above. The research doc also proposes a
  per-field topic layout (`store/<store_id>/fixture/<slug>/<field>`); this module uses one topic per device and
  sensor type instead - pick one before wiring.

## Merging
`merge_readings(readings, snapshot=None)` keeps the newest value per target and field (a message that arrives late
with an older `ts` does not overwrite a newer one). Snapshot groups: `fixtures`, `environment`, `checkouts`, `zones`,
`circuits`.

## Not decided yet (for wiring)
- Where the snapshot replaces the simulation: fixture values in `TwinBridge._fixtures()` (`twin_bridge.py`) / `dt_info_panels._live_values`,
  air values in `store_env.EnvModel.values()` (see its docstring), queues / zones in `build_state`.
- What the twin shows when a sensor goes silent (stale timeout) and whether `TwinEnvironment.simulated` becomes
  `false` per field or for the whole state.
- The MQTT / AWS IoT client library (a new dependency; imported only inside `start()`).
