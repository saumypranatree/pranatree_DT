import type { TwinStatus } from '../twin/types';
import { Icon } from './Icon';
import { routeHref } from '../hooks/useHashRoute';

interface Props {
  status: TwinStatus;
  detail: string | null;
  demo: boolean;
  simTimeS: number | null;
  muted: boolean;
  onToggleMute: () => void;
  /** the "How it works" page is open */
  howActive: boolean;
}

const STATUS_TEXT: Record<TwinStatus, string> = {
  connecting: 'Connecting',
  connected: 'Live',
  busy: 'Busy',
  offline: 'Offline',
  error: 'Error',
};

export function Header({ status, detail, demo, simTimeS, muted, onToggleMute, howActive }: Props) {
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
        <a href={routeHref('how')} className={`how-btn ${howActive ? 'active' : ''}`} aria-current={howActive ? 'page' : undefined}
          title="How the digital twin works - a short explanation">
          <Icon name="info" size={18} />
          <span className="how-btn-label">How it works</span>
        </a>
        {simTimeS != null && (
          <div className="sim-clock" title="Time the simulated store has been open">
            <span className="sim-clock-label">Store open</span>
            <span className="sim-clock-value">{formatClock(simTimeS)}</span>
          </div>
        )}
        <button
          type="button"
          className={`icon-btn sound-btn ${muted ? 'muted' : ''}`}
          onClick={onToggleMute}
          aria-pressed={!muted}
          title={muted ? 'Alert sound off - click to turn on' : 'Alert sound on - click to mute'}
        >
          <Icon name={muted ? 'bellOff' : 'bell'} size={18} />
        </button>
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
