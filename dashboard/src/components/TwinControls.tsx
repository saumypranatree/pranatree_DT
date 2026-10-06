import { useEffect, useRef, useState } from 'react';
import type { TwinCommand, TwinState } from '../twin/types';

interface Props {
  state: TwinState | null;
  send: (cmd: TwinCommand) => void;
}

type LayerName = 'heatmap' | 'customers' | 'aisles';
const LAYERS: { key: LayerName; label: string }[] = [
  { key: 'heatmap', label: 'Heatmap' },
  { key: 'customers', label: 'Customers' },
  { key: 'aisles', label: 'Aisles' },
];

/** Camera buttons, layer toggles and glow slider. Shows TwinState.layers; clicks are sent as commands. */
export function TwinControls({ state, send }: Props) {
  const layers = state?.layers;
  const cam = state?.camera;
  // optimistic local values until the twin reports back
  const [local, setLocal] = useState<Partial<Record<LayerName, boolean>>>({});
  const [glow, setGlow] = useState<number | null>(null);
  const glowTimer = useRef<number | null>(null);

  useEffect(() => { setLocal({}); }, [layers?.heatmap, layers?.customers, layers?.aisles]);
  useEffect(() => { if (glowTimer.current == null) setGlow(null); }, [layers?.glow]);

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
  const disabled = !state;

  return (
    <div className="twin-controls">
      <div className="ctrl-group">
        <span className="ctrl-label">Camera</span>
        {(['Camera 1', 'Camera 2'] as const).map((name) => (
          <button
            key={name}
            type="button"
            className={`btn ${cam?.current === name ? 'active' : ''}`}
            onClick={() => send({ cmd: 'camera', name })}
            disabled={disabled}
          >
            {name}
          </button>
        ))}
        <button type="button" className="btn btn-ghost" onClick={() => send({ cmd: 'reset_cameras' })} disabled={disabled}>
          Reset
        </button>
        {cam?.moving && <span className="ctrl-note">moving ...</span>}
      </div>
      <div className="ctrl-group">
        <span className="ctrl-label">Layers</span>
        {LAYERS.map(({ key, label }) => {
          const on = local[key] ?? layers?.[key] ?? false;
          return (
            <button
              key={key}
              type="button"
              role="switch"
              aria-checked={on}
              className={`toggle ${on ? 'on' : ''}`}
              onClick={() => toggle(key)}
              disabled={disabled}
            >
              <span className="toggle-knob" />
              {label}
            </button>
          );
        })}
      </div>
      <label className="ctrl-group ctrl-glow">
        <span className="ctrl-label">Glow</span>
        <input
          type="range"
          min={0}
          max={1000}
          step={10}
          value={glowValue}
          onChange={(e) => onGlow(Number(e.target.value))}
          disabled={disabled}
        />
        <span className="ctrl-value">{Math.round(glowValue)}</span>
      </label>
    </div>
  );
}
