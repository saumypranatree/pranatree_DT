import { useEffect, useRef, useState } from 'react';
import { alertIcon, NOTIFY_KINDS, severityTone, type TwinAlert } from '../lib/alerts';
import { playAlert } from '../lib/sound';
import { Icon } from './Icon';

interface Props {
  alerts: TwinAlert[];
  ready: boolean;
  muted: boolean;
  onShow: (a: TwinAlert) => void;
}

interface Toast { key: string; alert: TwinAlert; until: number; }

const SHOW_MS = { critical: 15000, warning: 9000 };
const FORGET_MS = 20000;   // an alert that clears and comes back within 20 s is not announced again (values near a limit)
const MAX_TOASTS = 4;
const SOUND_GAP_MS = 5000;  // a failing cabinet raises up to 6 alerts within seconds: one chime, not six

/**
 * Pop-up + sound when a temperature / door / store air alert starts (or a warning becomes critical).
 * Stock and queue alerts are not announced (they come and go all the time); they stay in the alert lists.
 */
export function AlertToasts({ alerts, ready, muted, onShow }: Props) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const seen = useRef(new Map<string, number>());   // `${id}:${severity}` -> last time it was active
  const lastSound = useRef(0);

  useEffect(() => {
    if (!ready) return;
    const now = Date.now();
    const fresh: Toast[] = [];
    for (const a of alerts) {
      if (!NOTIFY_KINDS.includes(a.kind)) continue;
      const key = `${a.id}:${a.severity}`;
      if (!seen.current.has(key)) fresh.push({ key, alert: a, until: now + SHOW_MS[a.severity] });
      seen.current.set(key, now);
    }
    for (const [k, ts] of seen.current) if (now - ts > FORGET_MS) seen.current.delete(k);
    const active = new Set(alerts.map((a) => a.id));
    setToasts((old) => {
      // keep toasts of alerts still active (with their latest numbers) until they time out
      const kept = old
        .filter((t) => t.until > now && active.has(t.alert.id) && !fresh.some((f) => f.alert.id === t.alert.id))
        .map((t) => ({ ...t, alert: alerts.find((a) => a.id === t.alert.id) ?? t.alert }));
      return [...fresh, ...kept].slice(0, MAX_TOASTS);
    });
    if (fresh.length && !muted && now - lastSound.current > SOUND_GAP_MS) {
      lastSound.current = now;
      playAlert(fresh.some((t) => t.alert.severity === 'critical') ? 'critical' : 'warning');
    }
  }, [alerts, ready, muted]);

  useEffect(() => {
    if (!toasts.length) return;
    const next = Math.min(...toasts.map((t) => t.until)) - Date.now();
    const id = window.setTimeout(() => setToasts((ts) => ts.filter((t) => t.until > Date.now())), Math.max(250, next));
    return () => window.clearTimeout(id);
  }, [toasts]);

  if (!toasts.length) return null;
  const close = (key: string) => setToasts((ts) => ts.filter((t) => t.key !== key));

  return (
    <div className="toasts" role="region" aria-label="New alerts" aria-live="assertive">
      {toasts.map(({ key, alert: a }) => (
        <div key={key} className={`toast toast-${a.severity}`} role="alert">
          <Icon name={alertIcon(a)} size={24} tone={severityTone(a.severity)} className="toast-icon" />
          <div className="toast-body">
            <div className="toast-sev">{a.severity === 'critical' ? 'Critical' : 'Warning'}</div>
            <div className="toast-title">{a.title}</div>
            <div className="toast-detail">{a.detail}</div>
          </div>
          <div className="toast-actions">
            <button type="button" className="toast-show" onClick={() => { onShow(a); close(key); }}>
              <Icon name="target" size={14} /> Show
            </button>
            <button type="button" className="icon-btn" onClick={() => close(key)} aria-label="Dismiss" title="Dismiss">
              <Icon name="close" size={15} />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
