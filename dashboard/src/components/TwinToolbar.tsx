import { useEffect, useRef, useState } from 'react';
import type { CameraName, TwinCommand, TwinSelection, TwinState } from '../twin/types';
import { Icon } from './Icon';
import { LightControls } from './LightControls';
import { IncidentMenu } from './IncidentMenu';
import { CameraMenu } from './CameraMenu';
import { StoreLightsControl } from './StoreLightsControl';
import { DayControl } from './DayControl';

interface Props {
  state: TwinState | null;
  selection: TwinSelection | null;
  send: (cmd: TwinCommand) => void;
  /** Show the "Empty space detection" button (Shelves page only). */
  emptySpace?: boolean;
}

const CAMERAS: readonly CameraName[] = ['Camera 1', 'Camera 2', 'Camera 3'];
const CAMERA_TITLE: Record<CameraName, string> = {
  'Camera 1': 'Glide to Camera 1 (store view)',
  'Camera 2': 'Glide to Camera 2 (top-down, roof off)',
  'Camera 3': 'Glide to Camera 3 (parking lot + store)',
};

type LayerName = 'heatmap' | 'trail' | 'customers' | 'aisles' | 'roof';
const LAYERS: { key: LayerName; label: string; title: string }[] = [
  { key: 'heatmap', label: 'Static heatmap', title: 'Static heatmap: footfall accumulated on the floor over the last ~90 s (slow to change)' },
  { key: 'trail', label: 'Live heatmap', title: 'Live heatmap: a live glow under each shopper + a fading trail of where they just walked (only available while Shoppers are shown)' },
  { key: 'customers', label: 'Shoppers', title: 'Simulated customers' },
  { key: 'aisles', label: 'Aisles', title: 'Top aisles by footfall + sales (#1 / #2 / #3 badges)' },
  { key: 'roof', label: 'Roof', title: 'Glass ceiling of the store (off = look inside; Cam 2 switches it off)' },
];

/** Compact bar over the live twin: cameras (+ save-view menu), layer toggles, glow, sun, store lights, incidents
 * (popovers). Clicks are sent as twin commands. */
export function TwinToolbar({ state, selection, send, emptySpace }: Props) {
  const layers = state?.layers;
  const cam = state?.camera;
  // optimistic local values until the twin reports back
  const [local, setLocal] = useState<Partial<Record<LayerName, boolean>>>({});
  const [glow, setGlow] = useState<number | null>(null);
  const [glowOpen, setGlowOpen] = useState(false);
  const [gapLocal, setGapLocal] = useState<boolean | null>(null);   // optimistic until the twin reports back
  const glowTimer = useRef<number | null>(null);
  const glowRef = useRef<HTMLDivElement>(null);

  useEffect(() => { setLocal({}); }, [layers?.heatmap, layers?.trail, layers?.customers, layers?.aisles, layers?.roof]);
  useEffect(() => { if (glowTimer.current == null) setGlow(null); }, [layers?.glow]);
  useEffect(() => { setGapLocal(null); }, [state?.gaps?.on]);
  useEffect(() => {   // the twin did not confirm within 3 s: show what it reports, not the click
    if (gapLocal === null) return;
    const t = window.setTimeout(() => setGapLocal(null), 3000);
    return () => window.clearTimeout(t);
  }, [gapLocal]);
  useEffect(() => {
    if (!glowOpen) return;
    const onDown = (e: PointerEvent) => {
      if (glowRef.current && !glowRef.current.contains(e.target as Node)) setGlowOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setGlowOpen(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [glowOpen]);

  const toggle = (key: LayerName) => {
    const on = !(local[key] ?? layers?.[key] ?? false);
    setLocal((l) => ({ ...l, [key]: on }));
    send({ cmd: 'layer', layer: key, on });
  };

  const onGlow = (v: number) => {
    setGlow(v);
    if (glowTimer.current != null) window.clearTimeout(glowTimer.current);
    glowTimer.current = window.setTimeout(() => {
      glowTimer.current = null;
      send({ cmd: 'glow', value: v });
    }, 150);
  };

  const glowValue = glow ?? layers?.glow ?? 0;
  const gapsOn = gapLocal ?? state?.gaps?.on ?? false;
  const gapTotal = state?.gaps?.total;
  const gapView = state?.gaps?.view;
  const gapPending = gapsOn && !!gapView?.pending;     // waiting for the camera to stand still
  const disabled = !state;

  return (
    <div className="twin-toolbar" role="toolbar" aria-label="Twin view controls">
      <div className="tb-group">
        <Icon name="camera" size={16} className="tb-icon" />
        {CAMERAS.map((name, i) => (
          <button
            key={name}
            type="button"
            className={`tb-btn ${cam?.current === name ? 'active' : ''}`}
            onClick={() => {
              // top-down view: the glass ceiling would hide the store, so the roof goes off
              if (name === 'Camera 2' && layers?.roof) {
                setLocal((l) => ({ ...l, roof: false }));
                send({ cmd: 'layer', layer: 'roof', on: false });
              }
              send({ cmd: 'camera', name });
            }}
            disabled={disabled}
            title={CAMERA_TITLE[name]}
          >
            Cam {i + 1}
          </button>
        ))}
        <button type="button" className="tb-btn tb-icon-btn" onClick={() => send({ cmd: 'reset_cameras' })} disabled={disabled} title="Reset cameras">
          <Icon name="reset" size={15} />
        </button>
        <CameraMenu cameras={CAMERAS} moving={!!cam?.moving} send={send} disabled={disabled} />
        {cam?.moving && <span className="tb-note">moving</span>}
      </div>
      <span className="tb-sep" />
      <div className="tb-group">
        {LAYERS.filter(({ key }) => (key !== 'roof' || layers?.roof !== undefined || !state)
          && (key !== 'trail' || (local.customers ?? layers?.customers ?? true))).map(({ key, label, title }) => {   // live heatmap only while shoppers are shown
          const on = local[key] ?? layers?.[key] ?? false;
          return (
            <button
              key={key}
              type="button"
              role="switch"
              aria-checked={on}
              className={`tb-toggle ${on ? 'on' : ''}`}
              onClick={() => toggle(key)}
              disabled={disabled}
              title={title}
            >
              <span className="tb-dot" />
              {label}
            </button>
          );
        })}
      </div>
      {emptySpace && (state?.gaps || !state) && (
        <>
          <span className="tb-sep" />
          <div className="tb-group">
            <button
              type="button"
              role="switch"
              aria-checked={gapsOn}
              className={`tb-toggle ${gapsOn ? 'on' : ''}`}
              onClick={() => { const on = !gapsOn; setGapLocal(on); send({ cmd: 'gap_detection', on }); }}
              disabled={disabled}
              title="Empty space detection: inspects the shelf this camera looks at and draws a 2D box over every empty space on its front. It switches off when the camera moves - press it again for the new view"
            >
              <span className="tb-dot" />
              Empty space detection
            </button>
            {gapPending
              ? <span className="tb-note">inspecting ...</span>
              : gapsOn && gapTotal && <span className="tb-note">{gapTotal.gaps} spaces · ~{gapTotal.missing} items</span>}
          </div>
        </>
      )}
      <span className="tb-sep" />
      <div className="tb-group tb-glow" ref={glowRef}>
        <button
          type="button"
          className={`tb-btn tb-icon-btn ${glowOpen ? 'active' : ''}`}
          onClick={() => setGlowOpen((o) => !o)}
          disabled={disabled}
          aria-expanded={glowOpen}
          title="Glow of the heat colours"
        >
          <Icon name="glow" size={15} />
          <span className="tb-glow-val">{Math.round(glowValue)}</span>
        </button>
        {glowOpen && (
          <div className="tb-popover" role="dialog" aria-label="Glow">
            <label className="tb-pop-label">
              Glow <b>{Math.round(glowValue)}</b>
            </label>
            <input
              type="range"
              min={0}
              max={1000}
              step={10}
              value={glowValue}
              onChange={(e) => onGlow(Number(e.target.value))}
              autoFocus
            />
          </div>
        )}
      </div>
      {state?.day && (
        <>
          <span className="tb-sep" />
          <DayControl day={state.day} send={send} disabled={disabled} />
        </>
      )}
      <span className="tb-sep" />
      <LightControls lighting={state?.lighting} send={send} disabled={disabled} />
      {(state?.store_lights || !state) && (
        <>
          <span className="tb-sep" />
          <StoreLightsControl lights={state?.store_lights} outdoor={state?.outdoor_lights} send={send} disabled={disabled} />
        </>
      )}
      <span className="tb-sep" />
      <IncidentMenu state={state} selection={selection} send={send} />
    </div>
  );
}
