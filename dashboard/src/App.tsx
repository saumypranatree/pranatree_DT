import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { chooseClient, useTwin } from './hooks/useTwin';
import { useStaticData } from './hooks/useStaticData';
import { useHashRoute, useHashSub, type Route } from './hooks/useHashRoute';
import { computeAlerts, type TwinAlert } from './lib/alerts';
import { unlockAudioOnGesture } from './lib/sound';
import { useEnvHistory } from './hooks/useEnvHistory';
import { usePowerHistory } from './hooks/usePowerHistory';
import { AlertToasts } from './components/AlertToasts';
import { EnvironmentPage } from './pages/EnvironmentPage';
import { Header } from './components/Header';
import { Sidebar, type NavBadge } from './components/Sidebar';
import { TwinPanel } from './components/TwinPanel';
import { OverviewPage } from './pages/OverviewPage';
import { CamerasPage } from './pages/CamerasPage';
import { ShelvesPage } from './pages/ShelvesPage';
import { FridgesPage } from './pages/FridgesPage';
import { CheckoutsPage } from './pages/CheckoutsPage';
import { ZonesPage } from './pages/ZonesPage';
import { IconsPage } from './pages/IconsPage';
import { SensorsPage } from './pages/SensorsPage';
import { HowItWorksPage } from './pages/HowItWorksPage';

// chosen once per page load: the client (and the <video> it streams into) must never be re-created
const CLIENT = chooseClient();
unlockAudioOnGesture();
const MUTE_KEY = 'dt.alertSoundMuted';

function readMuted(): boolean {
  try { return window.localStorage.getItem(MUTE_KEY) === '1'; } catch { return false; }
}

const CAMERAS_HINT = 'Pick a camera in the list or on the plan: the stream then shows its view. Cam 1 / 2 / 3 bring the normal camera back.';

const HINT: Record<Route, string> = {
  overview: 'Click an object in the twin, or open a page on the left for details.',
  shelves: 'Click a shelf to fly the camera there - its info panel stays pinned in the twin.',
  fridges: 'Click a door segment or a cabinet title to fly the camera there.',
  environment: 'Start a demo incident with "Incident" in the twin toolbar; click a temperature point to fly there.',
  checkouts: 'Click a counter to fly the camera there.',
  zones: 'Aisle ranks #1 / #2 / #3 are shown in the twin while this page is open.',
  sensors: '',
  how: '',
  icons: '',
};

export default function App() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const { state, selection, status, statusDetail, send, boxesHidden, onCameraInput, subscribeDetections } = useTwin(CLIENT, videoRef);
  const data = useStaticData();
  const [route, navigate] = useHashRoute();
  const sub = useHashSub();
  // Overview > Cameras (#/overview/cameras): split layout like the other pages (page-cameras), view cones in the twin
  const camerasPage = route === 'overview' && sub === 'cameras';
  const [conesPinned, setConesPinned] = useState(false);
  const alerts = useMemo(() => computeAlerts(state), [state]);
  const envHistory = useEnvHistory(state);
  const powerHistory = usePowerHistory(state);
  const focus = useCallback((path: string) => send({ cmd: 'focus', path }), [send]);
  useEffect(() => { (window as unknown as { __dtSend?: typeof send }).__dtSend = send; }, [send]);   // film recorder hook
  // alert "Show": fly to the fixture, or open the Environment page for a store-wide reading
  const showAlert = useCallback((a: TwinAlert) => (a.path ? focus(a.path) : navigate('environment')), [focus, navigate]);
  const [muted, setMuted] = useState(readMuted);
  // "Tall twin": on the split pages the twin fills the whole right side (no black area below it). The video keeps its
  // 16:9 shape (the stream client maps the mouse assuming the whole picture is shown), the sides are cropped.
  const [tallTwin, setTallTwin] = useState(() => {
    try { return window.localStorage.getItem('dt.tallTwin') === '1'; } catch { return false; }
  });
  const toggleTall = useCallback(() => {
    setTallTwin((v) => {
      try { window.localStorage.setItem('dt.tallTwin', v ? '0' : '1'); } catch { /* private mode: not remembered */ }
      return !v;
    });
  }, []);
  const toggleMute = useCallback(() => setMuted((m) => {
    try { window.localStorage.setItem(MUTE_KEY, m ? '0' : '1'); } catch { /* private window: not remembered */ }
    return !m;
  }), []);
  const selectedPath = selection?.path ?? null;
  const ready = state != null;

  // Aisle badges (#1/#2/#3) only on the Zones page. Sent whenever "on the Zones page" changes - including once
  // when the twin connects (the twin may start with them on) - so a manual toggle on a page is kept until leaving.
  const aislesSent = useRef<boolean | null>(null);
  useEffect(() => {
    const want = route === 'zones';
    if (ready && aislesSent.current !== want) {
      send({ cmd: 'layer', layer: 'aisles', on: want });
      aislesSent.current = want;
    }
  }, [route, ready, send]);

  // Empty space detection belongs to the Shelves page: leaving it switches the detection off
  const gapsOn = !!state?.gaps?.on;
  useEffect(() => {
    if (route !== 'shelves' && gapsOn && ready) send({ cmd: 'gap_detection', on: false });
  }, [route, gapsOn, ready, send]);

  // View cones in the twin ONLY when the user switches "View cones" on (they clutter the scene). The twin's real state
  // (state.cctv.cones) is the reference: whenever it differs from the switch it is corrected, so a twin that still shows
  // cones (older session, reconnect) is switched off too. A twin without the cctv block is never sent the command.
  const hasCctv = state?.cctv !== undefined;
  const twinCones = state?.cctv?.cones;
  useEffect(() => {
    if (!hasCctv || twinCones === undefined || twinCones === conesPinned) return;
    send({ cmd: 'cctv_cones', on: conesPinned });
  }, [conesPinned, hasCctv, twinCones, send]);

  const badges = useMemo(() => {
    const b: Partial<Record<Route, NavBadge>> = {};
    const count = (pred: (k: string) => boolean) => alerts.filter((a) => pred(a.kind));
    const stock = count((k) => k === 'stock');
    const isFridge = (p: string) => !!p && !!state?.fixtures[p] && state.fixtures[p].type !== 'bakery';
    const fridge = alerts.filter((a) => (a.kind === 'temp' || a.kind === 'door') && isFridge(a.path));
    const env = alerts.filter((a) => a.kind === 'env' || (a.kind === 'temp' && !isFridge(a.path)));
    const queue = count((k) => k === 'queue');
    const tone = (l: typeof alerts) => (l.some((a) => a.severity === 'critical') ? 'crit' : 'warn') as NavBadge['tone'];
    if (stock.length) b.shelves = { count: stock.length, tone: tone(stock), title: `${stock.length} low stock` };
    if (fridge.length) b.fridges = { count: fridge.length, tone: tone(fridge), title: `${fridge.length} fridge alerts` };
    if (env.length) b.environment = { count: env.length, tone: tone(env), title: `${env.length} store air / bakery alerts` };
    if (queue.length) b.checkouts = { count: queue.length, tone: tone(queue), title: `${queue.length} long queues` };
    if (alerts.length) b.overview = { count: alerts.length, tone: tone(alerts), title: `${alerts.length} active alerts` };
    return b;
  }, [alerts, state]);

  let content: ReactNode;
  switch (route) {
    case 'shelves': content = <ShelvesPage state={state} data={data} selectedPath={selectedPath} onFocus={focus} />; break;
    case 'fridges': content = <FridgesPage state={state} data={data} selectedPath={selectedPath} onFocus={focus} powerHistory={powerHistory} send={send} />; break;
    case 'environment': content = <EnvironmentPage state={state} data={data} history={envHistory} selectedPath={selectedPath} onFocus={focus} />; break;
    case 'checkouts': content = <CheckoutsPage state={state} selectedPath={selectedPath} onFocus={focus} />; break;
    case 'zones': content = <ZonesPage state={state} onFocus={focus} />; break;
    case 'sensors': content = <SensorsPage />; break;
    case 'how': content = <HowItWorksPage />; break;
    case 'icons': content = <IconsPage />; break;
    case 'overview':
      content = camerasPage
        ? <CamerasPage state={state} demo={CLIENT.demo} send={send} conesPinned={conesPinned} onPinCones={setConesPinned} />
        : <OverviewPage state={state} alerts={alerts} onShowAlert={showAlert} navigate={navigate} />;
      break;
    default: content = <OverviewPage state={state} alerts={alerts} onShowAlert={showAlert} navigate={navigate} />;
  }

  return (
    <div className="app">
      <Header status={status} detail={statusDetail} demo={CLIENT.demo} simTimeS={state?.sim_time_s ?? null}
        muted={muted} onToggleMute={toggleMute} howActive={route === 'how'} />
      <AlertToasts alerts={alerts} ready={ready} muted={muted} onShow={showAlert} />
      <Sidebar route={route} sub={sub} badges={badges} />
      {/* The twin panel keeps its place in the tree on every page (only the layout class changes), so React never
          re-creates the <video> and the single-viewer stream is not reconnected when switching pages. */}
      <main className={`workspace page-${camerasPage ? 'cameras' : route}${tallTwin ? ' twin-tall' : ''}`}>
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
          hint={camerasPage ? CAMERAS_HINT : HINT[route]}
          emptySpace={route === 'shelves'}
          boxesHidden={boxesHidden}
          onCameraInput={onCameraInput}
          subscribeDetections={subscribeDetections}
          tall={tallTwin}
          onToggleTall={route === 'overview' && !camerasPage ? undefined : toggleTall}
        />
      </main>
    </div>
  );
}
