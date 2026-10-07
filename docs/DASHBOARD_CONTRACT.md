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

Commands: `focus` (glide camera to the object, select it), `select`, `camera` (Camera 1 / Camera 2), `reset_cameras`,
`layer` (heatmap / customers / aisles / roof on/off; roof = the store's glass ceiling), `glow`, `light` (sun on/off, intensity, elevation, azimuth, renderer shadows on/off - partial updates;
state field `lighting`).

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
- Alerts are computed in the dashboard with `ALERTS` in `types.ts` (low stock < 30 %, fridge temperature outside the
  type's range, door OPEN, checkout queue >= 4).

## Rules
- One browser can watch the stream at a time; a second viewer gets a plain error message.
- The Store Insights window stays inside the stream as well.
- Nothing is written to the user's USD; everything in the twin stays in the session layer.
- Brand: Pranatree yellow `#FFC001`, black `#000000`, green accent `#48A823`; logo `dashboard/public/pranatree-logo.png`;
  tagline "Tomorrow's Solutions, Today with AI!".
