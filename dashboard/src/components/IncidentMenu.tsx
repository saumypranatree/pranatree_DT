import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { TwinCommand, TwinSelection, TwinState } from '../twin/types';
import { INCIDENT_ICON, INCIDENTS } from '../lib/environment';
import { prettyName } from '../lib/names';
import { Icon } from './Icon';

interface Props {
  state: TwinState | null;
  selection: TwinSelection | null;
  send: (cmd: TwinCommand) => void;
}

const FRIDGE_TYPES = ['wall_fridge', 'fridge', 'meat_fridge', 'vending'];

/** Toolbar button + popover: start a simulated incident (demo) or reset. Fridge incidents use the selected fridge /
 * door, otherwise the twin picks one at random. */
export function IncidentMenu({ state, selection, send }: Props) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const popRef = useRef<HTMLDivElement>(null);
  const env = state?.environment;

  // the popover opens upwards: never taller than the room above the toolbar (it grows with running incidents and
  // was clipped at the top of the window); the rest scrolls inside it. Runs after every render while open.
  useLayoutEffect(() => {
    if (!open || !ref.current || !popRef.current) return;
    popRef.current.style.maxHeight = `${Math.max(220, ref.current.getBoundingClientRect().top - 18)}px`;
  });

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  if (state && !env) return null;   // twin extension without the environment model (older version)
  const running = env?.incidents ?? [];
  const fridge = selection?.path && selection.type && FRIDGE_TYPES.includes(selection.type) ? selection.path : null;

  return (
    <div className="tb-group tb-glow" ref={ref}>
      <button
        type="button"
        className={`tb-btn tb-icon-btn ${open ? 'active' : ''} ${running.length ? 'tb-incident-on' : ''}`}
        onClick={() => setOpen((o) => !o)}
        disabled={!state}
        aria-expanded={open}
        title="Simulate an incident (demo)"
      >
        <Icon name="incident" size={15} />
        <span className="tb-glow-val">{running.length ? `${running.length} running` : 'Incident'}</span>
      </button>
      {open && (
        <div ref={popRef} className="tb-popover incident-pop" role="dialog" aria-label="Simulate incident">
          <div className="incident-head"><Icon name="incident" size={16} />Simulate incident <span className="incident-tag">demo</span></div>
          <div className="incident-note">
            {fridge ? <>Fridge incidents use <b>{prettyName(fridge)}</b> (selected)</> : 'Fridge incidents pick a random fridge - select one in the twin to choose'}
          </div>
          <div className="incident-list">
            {INCIDENTS.map((it) => {
              const on = running.some((r) => r.kind === it.kind && (!it.fridge || !fridge || r.target === fridge));
              return (
                <button
                  key={it.kind}
                  type="button"
                  className={`incident-btn ${on ? 'on' : ''}`}
                  onClick={() => send({ cmd: 'incident', kind: it.kind, target: it.fridge ? fridge : null })}
                  title={it.hint}
                  aria-pressed={on}
                >
                  <Icon name={INCIDENT_ICON[it.kind]} size={20} tone={on ? 'crit' : 'neutral'} className="incident-icon" />
                  <span className="incident-text">
                    <span className="incident-label">{it.label}</span>
                    <span className="incident-hint">{it.hint}</span>
                  </span>
                </button>
              );
            })}
          </div>
          {running.length > 0 && (
            <ul className="incident-running">
              {running.map((r) => (
                <li key={`${r.kind}:${r.target ?? ''}`}>
                  <Icon name={INCIDENT_ICON[r.kind]} size={14} tone="crit" className="incident-run-icon" />
                  <span>{r.label}{r.target ? ` - ${prettyName(r.target)}` : ''}
                  <span className="muted-inline"> · {Math.round(r.since_s)} s</span></span>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="incident-reset" onClick={() => send({ cmd: 'incident', kind: 'reset' })} disabled={!running.length}>
            <Icon name="reset" size={14} tone="ok" /> Reset - back to normal in ~30 s
          </button>
        </div>
      )}
    </div>
  );
}
