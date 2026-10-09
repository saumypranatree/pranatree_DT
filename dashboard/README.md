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

## Pages

A slim menu on the left (icon rail on laptops, bottom bar on phones) switches pages via the URL hash, so pages can be
linked and the browser Back button works: `#/overview`, `#/shelves`, `#/fridges`, `#/checkouts`, `#/zones`.

- **Overview** - six headline cards (customers, checkouts, average stock, total power, active alerts, time in store)
  above the big live twin. Cards open their page; "Active alerts" opens a list with one-click "show in twin".
- **Shelves** - sortable / searchable table of shelves + produce stands (aisle, stock bar, products, max pickup,
  items, status; default lowest stock first) next to the twin; best sellers under the table.
- **Fridges** - 8 wall-fridge cabinet cards (avg / min / max temperature, doors open, power, status, strip of the
  5 doors), then meat fridges / fridges / vending and power per group.
- **Checkouts**, **Zones** - tills and shopper mix; zone + aisle visits. Entering Zones turns the twin's aisle
  badges on, leaving turns them off.

The live twin (one `<video>`) has a toolbar over its bottom edge (cameras, layers, glow popover) and the selected
object card (floating on the overview, under the twin elsewhere).

**Icons** - hand-drawn line icons in `src/components/Icon.tsx` (24 grid, stroke 1.8, currentColor). Status colour via
`<Icon tone="ok | warn | crit | neutral | brand">`; icons are aria-hidden and always sit next to a text label.
Catalog of every icon at 16/20/24/32 px in every tone: `#/icons` (e.g. `http://localhost:5174/?demo#/icons`,
not in the menu; `#/icons?incident` shows one group).

## Structure

```
src/
  main.tsx, App.tsx          app shell: header, sidebar, workspace = page content + the ONE TwinPanel
  theme.css                  ALL colours, fonts, sizes as CSS variables (Pranatree brand) - swap here
  app.css                    layout + component styles (uses only theme variables)
  twin/
    types.ts, TwinClient.ts  shared contract (do not change without the Isaac Sim side)
    streamClient.ts          live client (owned by the integration work)
    demoClient.ts            demo client: seeded simulation from dt_data.json, 1 state / s, answers commands
  hooks/
    useTwin.ts               client choice (?demo), connect once, state throttled to <= 1 update / s
    useStaticData.ts         loads /data/dt_data.json (items, cabinet of each wall-fridge door)
    useHashRoute.ts          page from the URL hash
  lib/
    alerts.ts                alerts from TwinState with ALERTS (low stock, temperature, door, queue)
    fixtures.ts              shelf table rows (aisle), wall-fridge cabinets with their doors
    derived.ts, names.ts     power totals, average stock, pretty prim names, number formatting
  pages/
    OverviewPage, ShelvesPage, FridgesPage, CheckoutsPage, ZonesPage
  components/
    Header, Sidebar, TwinPanel (TwinViewport = the <video>, TwinToolbar, SelectedCard), Icon, Stat, BarRow
```

## Behaviour notes

- The `<video id="twin-video">` is rendered once and never re-created: `TwinPanel` keeps the same place in the React
  tree on every page and only CSS (`.workspace.page-*`) moves / resizes it, so switching pages never reconnects the
  single-viewer stream. The client gets the video in `connect(video)`.
- Panels re-render at most once per second, however often state arrives.
- Clicking a fixture anywhere (table row, door segment, cabinet title, fridge card, checkout, alert, aisle) sends
  `{ cmd: 'focus', path }` (aisles: their first fixture). `onSelection` fills the "Selected object" card and
  highlights the row / door.
- No React `StrictMode`: its double-mounted effects would open the single-viewer stream twice in development.
- Layout: 1920x1080 and 1366x768 fit one screen (content scrolls inside its panel); below 1100 px wide the page
  stacks with the twin first; below 760 px the menu is a bottom bar.
