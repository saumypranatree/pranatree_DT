import type { TwinStatus } from '../twin/types';

interface Props {
  status: TwinStatus;
  detail: string | null;
  demo: boolean;
  simTimeS: number | null;
}

const STATUS_TEXT: Record<TwinStatus, string> = {
  connecting: 'Connecting',
  connected: 'Live',
  busy: 'Busy',
  offline: 'Offline',
  error: 'Error',
};

export function Header({ status, detail, demo, simTimeS }: Props) {
  const tone = status === 'connected' ? (demo ? 'demo' : 'live') : status === 'connecting' ? 'pending' : 'down';
  const text = status === 'connected' && demo ? 'Demo data' : STATUS_TEXT[status];
  return (
    <header className="app-header">
      <div className="brand">
        <a href="https://pranatree.ai" target="_blank" rel="noreferrer" className="brand-logo" aria-label="Pranatree" title="Pranatree" />
        <div className="brand-text">
          <h1 className="app-title">Supermarket Digital Twin</h1>
          <div className="app-tagline">Tomorrow's Solutions, Today with AI!</div>
        </div>
      </div>
      <div className="header-right">
        {simTimeS != null && (
          <div className="sim-clock" title="Time the simulated store has been open">
            <span className="sim-clock-label">Store open</span>
            <span className="sim-clock-value">{formatClock(simTimeS)}</span>
          </div>
        )}
        <div className={`status-pill status-${tone}`} title={detail ?? undefined} role="status">
          <span className="status-dot" />
          {text}
        </div>
      </div>
    </header>
  );
}

function formatClock(s: number) {
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `${h}h ${String(m).padStart(2, '0')}m`;
}
