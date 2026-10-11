import { useEffect, useRef, useState } from 'react';
import { STORE_LIGHTS, type TwinCommand, type TwinOutdoorLights, type TwinStoreLights } from '../twin/types';
import { storeLightsAt } from '../lib/derived';
import { fmt } from '../lib/names';
import { Icon } from './Icon';
import { useKeepInView } from '../hooks/useKeepInView';

interface Props {
  lights: TwinStoreLights | undefined;
  outdoor: TwinOutdoorLights | undefined;
  send: (cmd: TwinCommand) => void;
  disabled: boolean;
}

const SEND_MS = 120;    // slider drags: at most one command per 120 ms (the lamps follow live in the twin)
const PRESETS = [0, 30, 50, 75, 100];

/** Toolbar button + popover: one dimmer for the store lamps (indoor lamps + light grid) and the on / off switch of the
 * outdoor lights. The watts and lumen shown follow the slider right away (same model as the twin) and are replaced by
 * the twin's numbers. */
export function StoreLightsControl({ lights, outdoor, send, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const [local, setLocal] = useState<number | null>(null);
  const [localOutdoor, setLocalOutdoor] = useState<boolean | null>(null);
  const pending = useRef<number | null>(null);
  const timer = useRef<number | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const popRef = useRef<HTMLDivElement>(null);
  useKeepInView(popRef, open);

  // drop the optimistic value once the twin reports, unless a drag is still being sent
  useEffect(() => { if (timer.current == null) setLocal(null); }, [lights?.level_pct]);
  useEffect(() => { setLocalOutdoor(null); }, [outdoor?.on]);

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
    if (pending.current != null) send({ cmd: 'store_lights', level_pct: pending.current });
    pending.current = null;
  };
  const setLevel = (v: number, now = false) => {
    setLocal(v);
    pending.current = v;
    if (now) {
      if (timer.current != null) window.clearTimeout(timer.current);
      flush();
    } else if (timer.current == null) {
      timer.current = window.setTimeout(flush, SEND_MS);
    }
  };

  if (!lights && !disabled) return null;   // twin extension without the dimmer (before 1.16): no button
  const shown = lights ? (local != null ? storeLightsAt(lights, local) : lights) : null;
  const level = Math.round(shown?.level_pct ?? 100);
  // below 0.5 % the lamps still draw standby power (another client may send fractions): never call that "Off"
  const levelText = (sep: string) => (level ? `${level}${sep}%` : (shown?.level_pct ?? 0) > 0 ? `<1${sep}%` : 'Off');
  const outdoorOn = localOutdoor ?? outdoor?.on ?? false;
  const toggleOutdoor = () => {
    setLocalOutdoor(!outdoorOn);
    send({ cmd: 'outdoor_lights', on: !outdoorOn });
  };

  return (
    <div className="tb-group tb-glow" ref={ref}>
      <button
        type="button"
        className={`tb-btn tb-icon-btn ${open ? 'active' : ''}`}
        onClick={() => setOpen((o) => !o)}
        disabled={disabled}
        aria-expanded={open}
        title="Store lights dimmer"
      >
        <Icon name="lamp" size={15} />
        <span className="tb-glow-val">{levelText('')}</span>
      </button>
      {open && shown && (
        <div ref={popRef} className="tb-popover lights-pop" role="dialog" aria-label="Store lights">
          <label className="tb-pop-label" htmlFor="store-lights-level">
            Store lights <b>{levelText(' ')}</b>
          </label>
          <input
            id="store-lights-level"
            type="range" min={0} max={100} step={1} value={level}
            onChange={(e) => setLevel(Number(e.target.value))}
            aria-valuetext={`${level} percent`}
            autoFocus
          />
          <div className="lights-presets" role="group" aria-label="Dimmer presets">
            {PRESETS.map((p) => (
              <button key={p} type="button" className={`lights-preset ${level === p ? 'on' : ''}`} onClick={() => setLevel(p, true)}>
                {p ? `${p}%` : 'Off'}
              </button>
            ))}
          </div>
          <dl className="lights-stats">
            <div><dt>Power</dt><dd>{fmt.watts(shown.power_w)}</dd></div>
            <div><dt>Light</dt><dd>{fmt.int(shown.lumen)} lm</dd></div>
            <div><dt>Lamps on</dt><dd>{shown.lamps_on}/{shown.lamps}</dd></div>
          </dl>
          {outdoor && (
            <div className="lights-outdoor">
              <button type="button" role="switch" aria-checked={outdoorOn} className={`tb-toggle ${outdoorOn ? 'on' : ''}`}
                onClick={toggleOutdoor} title="Lamps outside the building (parking lot) - on / off">
                <span className="tb-dot" />Outdoor lights
              </button>
              <span className="lights-outdoor-val">
                {outdoor.lamps} lamps · {fmt.watts(outdoorOn ? outdoor.lamps * shown.rated_w_per_lamp : 0)}
              </span>
            </div>
          )}
          <div className="lights-note">
            {fmt.int(shown.rated_w_per_lamp)} W / lamp placeholder · dimmed LEDs draw at least {Math.round(STORE_LIGHTS.standbyFraction * 100)} %
          </div>
        </div>
      )}
    </div>
  );
}
