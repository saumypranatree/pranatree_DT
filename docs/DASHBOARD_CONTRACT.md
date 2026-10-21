# Dashboard <-> digital twin contract

The web dashboard (`dashboard/`, React + TypeScript) shows the live Isaac Sim twin in the centre and data panels
around it. Types: `dashboard/src/twin/types.ts` (single source of truth). Client interface:
`dashboard/src/twin/TwinClient.ts`.

## Ownership
| Part | Owner | Files |
|---|---|---|
| Dashboard app, panels, alerts, Pranatree theme, demo data | dashboard work (agent 1) | `dashboard/**` except the two files below |
| Stream client (video + messages) | integration work (agent 2) | `dashboard/src/twin/streamClient.ts` (+ optional `dashboard/src/twin/stream/*`) |
| Kit side: state out, commands in, selection out | integration work (agent 2) | `exts/hover.extension.python/hover_extension_python_python/twin_bridge.py` (+ small hooks in existing modules) |
| Contract | both, change only together | `dashboard/src/twin/types.ts`, `dashboard/src/twin/TwinClient.ts`, this file |

## Messages
Envelope both ways: `{ "event_type": <string>, "payload": <object> }`.

| event_type | Direction | Payload | When |
|---|---|---|---|
| `dtState` | Kit -> web | `TwinState` | ~1 per second |
| `dtSelection` | Kit -> web | `TwinSelection` | selection in the twin changed |
| `dtCommand` | web -> Kit | `TwinCommand` | user action in the dashboard |

Commands: `focus` (glide camera to the object, select it), `select`, `camera` (Camera 1 / 2 / 3), `save_camera`, `store_lights`, `outdoor_lights`,
`reset_cameras`,
`layer` (heatmap / customers / aisles / roof on/off; roof = the store's glass ceiling), `glow`, `light` (sun on/off, intensity, elevation, azimuth, renderer shadows on/off - partial updates;
state field `lighting`), `incident` (simulated demo incident: `fridge_failure` / `door_open` with an optional fridge or
door `target` - null = random -, `ventilation_failure`, `ac_failure`, or `reset`).

Cameras (extension >= 1.16): `Camera 1`, `Camera 2`, `Camera 3` (parking lot + store). `save_camera` stores the view on
screen as that camera (data/cameras.json); the dashboard asks for confirmation first.

State field `store_lights` (extension >= 1.16): the INDOOR USD lamps (inside the building footprint, authored intensity
> 0) + the light grid `/Root/SM_Light02`, driven by
one dimmer (`store_lights` command, 0-100 %, remembered across restarts). Power = lamps x 60 W x (0.05 + 0.95 x level)
while level > 0, else 0 (placeholders: 60 W and 1200 lm per lamp, `STORE_LIGHTS` in types.ts). The light-grid fixture's
`power_w` in `fixtures` follows the dimmer too (for its own card). Rule against double counting:
**Total power = sum of `fixtures[*].power_w` for every fixture whose type is NOT `light` + `store_lights.power_w`
+ `outdoor_lights.power_w`**
(store_lights.power_w already includes the light grid). State field `outdoor_lights`: lamps outside the building
(parking lot posts, facade), on/off via the `outdoor_lights` command, own power line. Lamps whose authored intensity is 0
are not counted anywhere. `store_lights.history` (30 min, 5 s steps) comes only in the
first state after a viewer connects, like `environment.history`; `t_s` = time of each sample relative to that state in
seconds (<= 0, oldest first), `total_w` = non-light fixtures + all lighting (indoor + outdoor) at that time.

State field `environment` (extension >= 1.15, SIMULATED until real sensors exist - `dt_environment.py` / `store_env.py`):
store air `air_temp_c`, `humidity_pct`, `co2_ppm` (one store sensor; CO2 follows the people in the store), `people`,
running `incidents`, and `history` (last 30 min, 5 s steps) only in the first state after a viewer connects. Fixture
temperatures and door states in `fixtures` include the incident effects. Normal drift never leaves the safe ranges;
only incidents do (demo speed: alerts after ~30-90 s, Reset back to normal in ~30 s).

State field `aisles` (ranking changed in extension 1.18): shelf aisles ranked by a score, best first - these are the
twin's #1 / #2 / #3 badges and the Zones page "Top aisles (footfall + sales)". Per aisle: `visits_per_hour` (footfall,
as before), `top_item`, and since 1.18 the optional `sales_units` (units sold of the aisle's items in the simulated
period) and `score` (0..1):
**score = 0.5 x visits / max visits + 0.5 x sales_units / max sales_units** (each component normalised across the
aisles by the best aisle's value; 0 while nothing happened). Weights: setting `aisle_rank_weights` (default
`[0.5, 0.5]`, `store_sim.AISLE_RANK_WEIGHTS`) / `AISLE_RANK_WEIGHTS` in types.ts for `?demo`. A twin before 1.18 sends
no `sales_units` / `score` and ranks by visits; the dashboard then draws the bars by visits.

Transport (verified on Isaac Sim 5.0 / Kit 107.3, @nvidia/ov-web-rtc 6.7): custom messages of the Kit livestream,
same WebRTC connection as the video - no extra extension, port or server.
- web -> Kit: `AppStreamer.sendMessage({event_type, payload})` arrives on Kit's message bus as event
  `omni.kit.livestream.receive_message` with payload `{"message": "<envelope JSON>"}`.
- Kit -> web: push `omni.kit.livestream.send_message` with `{"message": text}` where text is
  `{"messageType":"json","messageRecipient":"kit","data":"<envelope JSON>"}` - ov-web-rtc 6.7 silently drops a bare
  envelope. Max ~64 KB per message. Nothing is sent while no viewer is connected.
- Kit side: `twin_bridge.py` (setting `bridge_enabled`, "auto" = on with `stream_layout`). Browser side:
  `dashboard/src/twin/streamClient.ts`.

## Data sources
- Static fixture data: `data/dt_data.json`, served by the dashboard dev server at `/data/dt_data.json`.
- Live data: `TwinState` from the extension (simulation in `store_sim.py`, live fixture values as in
  `dt_info_panels.py`).
- Alerts are computed in the dashboard with `ALERTS` in `types.ts` (low stock < 30 %, fridge / vending / bakery
  temperature outside the type's range, door OPEN, checkout queue >= 4, store air: temperature 18-26 °C warning /
  16-28 °C critical, humidity 30-60 % / 20-70 %, CO2 > 1000 / > 1500 ppm). Same numbers as `store_env.py`
  (TEMP_RANGE, ENV_LIMITS, LOW_STOCK_PERCENT) - change both together. Temperature, door and store air alerts pop up
  with a sound. Low stock also shows in the 3D twin (extension >= 1.18): a glowing red frame around every shelf /
  produce stand below `ALERTS.lowStockPercent` (session layer `/DT_Environment/LowStock`, setting `low_stock_markers`).

## Rules
- One browser can watch the stream at a time; a second viewer gets a plain error message.
- The Store Insights window stays inside the stream as well.
- Nothing is written to the user's USD; everything in the twin stays in the session layer.
- Brand: Pranatree yellow `#FFC001`, black `#000000`, green accent `#48A823`; logo `dashboard/public/pranatree-logo.png`;
  tagline "Tomorrow's Solutions, Today with AI!".
