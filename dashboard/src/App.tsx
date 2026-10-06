import { useCallback, useMemo, useRef } from 'react';
import { chooseClient, useTwin } from './hooks/useTwin';
import { useStaticData } from './hooks/useStaticData';
import { computeAlerts } from './lib/alerts';
import { Header } from './components/Header';
import { KpiRow } from './components/KpiRow';
import { TwinViewport } from './components/TwinViewport';
import { TwinControls } from './components/TwinControls';
import { AlertsStrip } from './components/AlertsStrip';
import { SelectedCard } from './components/SelectedCard';
import { StorePanel } from './components/StorePanel';
import { StockPanel } from './components/StockPanel';
import { FridgePanel } from './components/FridgePanel';
import { ZonesPanel } from './components/ZonesPanel';

// chosen once per page load: the client (and the <video> it streams into) must never be re-created
const CLIENT = chooseClient();

export default function App() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const { state, selection, status, statusDetail, send } = useTwin(CLIENT, videoRef);
  const data = useStaticData();
  const alerts = useMemo(() => computeAlerts(state), [state]);
  const focus = useCallback((path: string) => send({ cmd: 'focus', path }), [send]);

  return (
    <div className="app">
      <Header status={status} detail={statusDetail} demo={CLIENT.demo} simTimeS={state?.sim_time_s ?? null} />
      <KpiRow state={state} alerts={alerts} />
      <main className="main">
        <div className="col col-center">
          <TwinViewport videoRef={videoRef} status={status} detail={statusDetail} demo={CLIENT.demo} />
          <TwinControls state={state} send={send} />
          <AlertsStrip alerts={alerts} ready={state != null} onFocus={focus} />
        </div>
        <aside className="col col-left">
          <StorePanel state={state} onFocus={focus} />
          <StockPanel state={state} data={data} onFocus={focus} />
        </aside>
        <aside className="col col-right">
          <SelectedCard selection={selection} state={state} data={data} send={send} />
          <FridgePanel state={state} onFocus={focus} />
          <ZonesPanel state={state} onFocus={focus} />
        </aside>
      </main>
    </div>
  );
}
