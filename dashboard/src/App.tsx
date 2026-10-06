import { useCallback, useEffect, useMemo, useRef, type ReactNode } from 'react';
import { chooseClient, useTwin } from './hooks/useTwin';
import { useStaticData } from './hooks/useStaticData';
import { useHashRoute, type Route } from './hooks/useHashRoute';
import { computeAlerts } from './lib/alerts';
import { Header } from './components/Header';
import { Sidebar, type NavBadge } from './components/Sidebar';
import { TwinPanel } from './components/TwinPanel';
import { OverviewPage } from './pages/OverviewPage';
import { ShelvesPage } from './pages/ShelvesPage';
import { FridgesPage } from './pages/FridgesPage';
import { CheckoutsPage } from './pages/CheckoutsPage';
import { ZonesPage } from './pages/ZonesPage';

// chosen once per page load: the client (and the <video> it streams into) must never be re-created
const CLIENT = chooseClient();

const HINT: Record<Route, string> = {
  overview: 'Click an object in the twin, or open a page on the left for details.',
  shelves: 'Click a row to fly the camera to that shelf.',
  fridges: 'Click a door segment or a cabinet title to fly the camera there.',
  checkouts: 'Click a counter to fly the camera there.',
  zones: 'Aisle ranks #1 / #2 / #3 are shown in the twin while this page is open.',
};

export default function App() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const { state, selection, status, statusDetail, send } = useTwin(CLIENT, videoRef);
  const data = useStaticData();
  const [route, navigate] = useHashRoute();
  const alerts = useMemo(() => computeAlerts(state), [state]);
  const focus = useCallback((path: string) => send({ cmd: 'focus', path }), [send]);
  const selectedPath = selection?.path ?? null;
  const ready = state != null;

  // Zones page: aisle badges on while it is open (sent once on entering, so a manual toggle there is respected),
  // off again on leaving.
  const aislesOn = useRef(false);
  useEffect(() => {
    if (route === 'zones' && ready && !aislesOn.current) {
      send({ cmd: 'layer', layer: 'aisles', on: true });
      aislesOn.current = true;
    } else if (route !== 'zones' && aislesOn.current) {
      send({ cmd: 'layer', layer: 'aisles', on: false });
      aislesOn.current = false;
    }
  }, [route, ready, send]);

  const badges = useMemo(() => {
    const b: Partial<Record<Route, NavBadge>> = {};
    const count = (pred: (k: string) => boolean) => alerts.filter((a) => pred(a.kind));
    const stock = count((k) => k === 'stock');
    const fridge = count((k) => k === 'temp' || k === 'door');
    const queue = count((k) => k === 'queue');
    const tone = (l: typeof alerts) => (l.some((a) => a.severity === 'critical') ? 'crit' : 'warn') as NavBadge['tone'];
    if (stock.length) b.shelves = { count: stock.length, tone: tone(stock), title: `${stock.length} low stock` };
    if (fridge.length) b.fridges = { count: fridge.length, tone: tone(fridge), title: `${fridge.length} fridge alerts` };
    if (queue.length) b.checkouts = { count: queue.length, tone: tone(queue), title: `${queue.length} long queues` };
    if (alerts.length) b.overview = { count: alerts.length, tone: tone(alerts), title: `${alerts.length} active alerts` };
    return b;
  }, [alerts]);

  let content: ReactNode;
  switch (route) {
    case 'shelves': content = <ShelvesPage state={state} data={data} selectedPath={selectedPath} onFocus={focus} />; break;
    case 'fridges': content = <FridgesPage state={state} data={data} selectedPath={selectedPath} onFocus={focus} />; break;
    case 'checkouts': content = <CheckoutsPage state={state} selectedPath={selectedPath} onFocus={focus} />; break;
    case 'zones': content = <ZonesPage state={state} onFocus={focus} />; break;
    default: content = <OverviewPage state={state} alerts={alerts} onFocus={focus} navigate={navigate} />;
  }

  return (
    <div className="app">
      <Header status={status} detail={statusDetail} demo={CLIENT.demo} simTimeS={state?.sim_time_s ?? null} />
      <Sidebar route={route} badges={badges} />
      {/* The twin panel keeps its place in the tree on every page (only the layout class changes), so React never
          re-creates the <video> and the single-viewer stream is not reconnected when switching pages. */}
      <main className={`workspace page-${route}`}>
        <div className="page-content" key={route}>{content}</div>
        <TwinPanel
          videoRef={videoRef}
          status={status}
          detail={statusDetail}
          demo={CLIENT.demo}
          state={state}
          selection={selection}
          data={data}
          send={send}
          hint={HINT[route]}
        />
      </main>
    </div>
  );
}
