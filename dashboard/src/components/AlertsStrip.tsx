import type { TwinAlert, AlertKind } from '../lib/alerts';

interface Props {
  alerts: TwinAlert[];
  ready: boolean;
  onFocus: (path: string) => void;
}

const ICON: Record<AlertKind, string> = { stock: '▼', temp: '🌡︎', door: '◫', queue: '⋯' };
const KIND: Record<AlertKind, string> = { stock: 'Stock', temp: 'Temperature', door: 'Door', queue: 'Queue' };

/** Live alerts computed from TwinState; click one to fly the twin camera to the object. */
export function AlertsStrip({ alerts, ready, onFocus }: Props) {
  return (
    <section className="alerts">
      <div className="alerts-head">
        <h2 className="panel-title">Alerts</h2>
        <span className={`alerts-count ${alerts.length ? 'has' : 'none'}`}>
          {ready ? (alerts.length ? `${alerts.length} active` : 'All clear') : '-'}
        </span>
      </div>
      <div className="alerts-list">
        {ready && alerts.length === 0 && (
          <div className="alert-ok">✓ All fixtures in range, no long queues.</div>
        )}
        {alerts.map((a) => (
          <button key={a.id} type="button" className={`alert alert-${a.severity}`} onClick={() => onFocus(a.path)} title="Show in twin">
            <span className="alert-icon" aria-hidden>{ICON[a.kind]}</span>
            <span className="alert-body">
              <span className="alert-title">{a.title}</span>
              <span className="alert-detail">
                <span className="alert-sev">{a.severity === 'critical' ? 'Critical' : 'Warning'} · {KIND[a.kind]}</span>
                {' '}{a.detail}
              </span>
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
