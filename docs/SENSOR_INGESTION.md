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
| `power_meter` | `fixture` **or** `circuit` (`store_lights` / `outdoor_lights`) | `power_w` (>= 0), required | `fixtures[path].power_w`, or `store_lights.power_w` / `outdoor_lights.power_w` |
| `people_counter` | store | `occupancy` (people inside now, integer), required | `environment.people` |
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
pranatree/store-1/people_counter/entrance   {"occupancy": 31}
pranatree/store-1/queue_camera/cam-co1      {"checkout": "/Root/SM_CheckoutCounter_01", "queue": 3, "avg_wait_s": 80}
pranatree/store-1/zone_counter/cam-bakery   {"zone": "bakery", "visits": 14, "period_s": 600}
```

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
