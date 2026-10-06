import { useEffect, useRef, useState } from 'react';
import { LIGHT_LIMITS, type TwinCommand, type TwinLighting } from '../twin/types';
import { Icon } from './Icon';

interface Props {
  lighting: TwinLighting | undefined;
  send: (cmd: TwinCommand) => void;
  disabled: boolean;
}

type Num = 'intensity' | 'elevation_deg' | 'azimuth_deg';
const SEND_MS = 120; // slider drags: at most one command per 120 ms (the sun updates live in the twin)

const COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
const compass = (deg: number) => COMPASS[Math.round(((deg % 360) + 360) % 360 / 45) % 8];

/** Toolbar button + popover: sun on/off, shadows on/off, sun intensity, height and compass direction. */
export function LightControls({ lighting, send, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const [local, setLocal] = useState<Partial<TwinLighting>>({});
  const pending = useRef<Partial<Record<Num, number>>>({});
  const timer = useRef<number | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  // drop optimistic values once the twin reports, unless a drag is still being sent
  useEffect(() => { if (timer.current == null) setLocal({}); }, [lighting]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  const flush = () => {
    timer.current = null;
    const vals = pending.current;
    pending.current = {};
    if (Object.keys(vals).length) send({ cmd: 'light', ...vals });
  };
  const setNum = (key: Num, v: number) => {
    setLocal((l) => ({ ...l, [key]: v }));
    pending.current[key] = v;
    if (timer.current == null) timer.current = window.setTimeout(flush, SEND_MS);
  };
  const setBool = (key: 'sun' | 'shadows', v: boolean) => {
    setLocal((l) => ({ ...l, [key]: v }));
    send({ cmd: 'light', [key]: v });
  };

  if (!lighting && !disabled) {
    // twin extension without lighting support (older version): no light button
    return null;
  }
  const v: TwinLighting = { sun: true, intensity: 0, elevation_deg: 40, azimuth_deg: 240, shadows: true, ...lighting, ...local };
  const L = LIGHT_LIMITS;

  return (
    <div className="tb-group tb-glow" ref={ref}>
      <button
        type="button"
        className={`tb-btn tb-icon-btn ${open ? 'active' : ''}`}
        onClick={() => setOpen((o) => !o)}
        disabled={disabled}
        aria-expanded={open}
        title="Sunlight and shadows"
      >
        <Icon name="sun" size={15} />
        <span className="tb-glow-val">{v.sun ? 'Sun' : 'Off'}</span>
      </button>
      {open && (
        <div className="tb-popover light-pop" role="dialog" aria-label="Lighting">
          <div className="light-switches">
            <button type="button" role="switch" aria-checked={v.sun} className={`tb-toggle ${v.sun ? 'on' : ''}`}
              onClick={() => setBool('sun', !v.sun)} title="Afternoon sun (distant light)">
              <span className="tb-dot" />Sun
            </button>
            <button type="button" role="switch" aria-checked={v.shadows} className={`tb-toggle ${v.shadows ? 'on' : ''}`}
              onClick={() => setBool('shadows', !v.shadows)} title="Shadows of all lights (renderer setting)">
              <span className="tb-dot" />Shadows
            </button>
          </div>
          <label className="tb-pop-label">Intensity <b>{Math.round(v.intensity)}</b></label>
          <input type="range" min={L.intensity[0]} max={L.intensity[1]} step={100} value={v.intensity}
            disabled={!v.sun} onChange={(e) => setNum('intensity', Number(e.target.value))} />
          <label className="tb-pop-label">Sun height <b>{Math.round(v.elevation_deg)}°</b>
            <span className="light-hint">{v.elevation_deg < 25 ? 'long shadows' : v.elevation_deg > 70 ? 'short shadows' : ''}</span>
          </label>
          <input type="range" min={L.elevation_deg[0]} max={L.elevation_deg[1]} step={1} value={v.elevation_deg}
            disabled={!v.sun} onChange={(e) => setNum('elevation_deg', Number(e.target.value))} />
          <label className="tb-pop-label">Direction <b>{Math.round(v.azimuth_deg)}° {compass(v.azimuth_deg)}</b></label>
          <input type="range" min={0} max={359} step={1} value={Math.round(v.azimuth_deg) % 360}
            disabled={!v.sun} onChange={(e) => setNum('azimuth_deg', Number(e.target.value))} />
          <div className="light-compass" aria-hidden="true"><span>N</span><span>E</span><span>S</span><span>W</span><span>N</span></div>
        </div>
      )}
    </div>
  );
}
