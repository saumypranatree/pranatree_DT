# Supermarket Digital Twin - dashboard

React + TypeScript + Vite web dashboard for the Pranatree supermarket digital twin: the live Isaac Sim stream in
the centre, store data panels around it, alerts, and two-way interaction with the twin (focus / select objects,
cameras, overlay layers). Contract with the Isaac Sim side: `../docs/DASHBOARD_CONTRACT.md`.

## Run

```bash
cd dashboard
npm install          # .npmrc points @nvidia/* to NVIDIA's registry (@nvidia/ov-web-rtc)
npm run dev          # http://localhost:5174
```

- **Demo** (no Isaac Sim needed): http://localhost:5174/?demo - simulated store data from `../data/dt_data.json`,
  the twin area shows a "DEMO - no live twin" placeholder.
- **Live twin**: http://localhost:5174/ - uses `createStreamClient()` from `src/twin/streamClient.ts` (WebRTC stream
  + `dtState` / `dtSelection` / `dtCommand` messages). If the stream cannot start, or the client reports
  `busy` / `offline` / `error`, the twin area shows "Twin stream not available: <detail>"; panels keep showing
  whatever the client delivers.
- `npm run build` -> `dist/` (type-checks first); `npm run preview` serves `dist/` on port 5174.

The data file is never copied into `dashboard/`: a small Vite plugin in `vite.config.ts` serves
`../data/dt_data.json` at `/data/dt_data.json` (dev + preview, read on every request) and emits it into
`dist/data/dt_data.json` on build.

## Structure

```
src/
  main.tsx, App.tsx          app shell + layout (header, KPI row, twin centre, panels left / right)
  theme.css                  ALL colours, fonts, sizes as CSS variables (Pranatree brand) - swap here
  app.css                    layout + component styles (uses only theme variables)
  twin/
    types.ts, TwinClient.ts  shared contract (do not change without the Isaac Sim side)
    streamClient.ts          live client (owned by the integration work)
    demoClient.ts            demo client: seeded simulation from dt_data.json, 1 state / s, answers commands
  hooks/
    useTwin.ts               client choice (?demo), connect once, state throttled to <= 1 update / s
    useStaticData.ts         loads /data/dt_data.json (items, nominal values for the detail card)
  lib/
    alerts.ts                alerts from TwinState with ALERTS (low stock, temperature, door, queue)
    derived.ts, names.ts     power totals, average stock, pretty prim names, number formatting
  components/
    Header, KpiRow, TwinViewport (the <video>), TwinControls, AlertsStrip, SelectedCard,
    StorePanel (store + checkouts), StockPanel (shelves + best sellers), FridgePanel (fridges + energy),
    ZonesPanel (zones + aisles), Panel, BarRow
```

## Behaviour notes

- The `<video id="twin-video">` is rendered once and never re-created; the client gets it in `connect(video)`.
- Panels re-render at most once per second, however often state arrives.
- Clicking a fixture anywhere (bar row, fridge, wall-fridge tile, checkout, alert, aisle) sends
  `{ cmd: 'focus', path }` (aisles: their first fixture). `onSelection` fills the "Selected object" card.
- No React `StrictMode`: its double-mounted effects would open the single-viewer stream twice in development.
- Layout: desktop / TV (1920x1080) and laptop (1366x768) fit one screen with scrolling side columns; below
  1100 px wide everything stacks with the twin first.
