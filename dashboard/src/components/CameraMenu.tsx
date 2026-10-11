import { useEffect, useRef, useState } from 'react';
import type { CameraName, TwinCommand } from '../twin/types';
import { Icon } from './Icon';
import { useKeepInView } from '../hooks/useKeepInView';

interface Props {
  cameras: readonly CameraName[];
  moving: boolean;
  send: (cmd: TwinCommand) => void;
  disabled: boolean;
}

const short = (name: CameraName) => name.replace('Camera ', 'Cam ');

/** Toolbar button + popover: "Save current view as Cam 1 / 2 / 3". Each asks for confirmation first, because the
 * camera's previous view is replaced (the twin writes it to data/cameras.json; "Reset cameras" restores defaults). */
export function CameraMenu({ cameras, moving, send, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState<CameraName | null>(null);
  const [saved, setSaved] = useState<CameraName | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const popRef = useRef<HTMLDivElement>(null);
  useKeepInView(popRef, open);
  const confirmRef = useRef<CameraName | null>(null);
  confirmRef.current = confirm;

  useEffect(() => {
    if (!open) { setConfirm(null); return; }
    const onDown = (e: PointerEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (confirmRef.current) setConfirm(null);   // Esc: back from the question first, then close
      else setOpen(false);
    };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  useEffect(() => {
    if (!saved) return;
    const t = window.setTimeout(() => setSaved(null), 2500);
    return () => window.clearTimeout(t);
  }, [saved]);

  const doSave = (name: CameraName) => {
    send({ cmd: 'save_camera', name });
    setConfirm(null);
    setOpen(false);
    setSaved(name);
  };

  return (
    <div className="tb-group tb-glow" ref={ref}>
      <button
        type="button"
        className={`tb-btn tb-icon-btn ${open ? 'active' : ''}`}
        onClick={() => setOpen((o) => !o)}
        disabled={disabled}
        aria-expanded={open}
        aria-haspopup="dialog"
        title="Save the current view as a camera"
      >
        <Icon name="cameraSave" size={15} />
      </button>
      {saved && !open && <span className="tb-note" role="status">Saved as {short(saved)}</span>}
      {open && (
        <div ref={popRef} className="tb-popover cam-pop" role="dialog" aria-label="Camera views">
          {confirm ? (
            <div className="cam-confirm">
              <p className="cam-confirm-q">Replace {short(confirm)} view with the current view?</p>
              <p className="cam-confirm-note">{short(confirm)} will open this view from now on. Reset cameras brings back the default.</p>
              <div className="cam-confirm-actions">
                <button type="button" className="cam-btn" onClick={() => setConfirm(null)}>Cancel</button>
                <button type="button" className="cam-btn cam-btn-primary" onClick={() => doSave(confirm)}
                  disabled={moving} title={moving ? 'Wait until the camera stops moving' : undefined} autoFocus>
                  Replace
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="cam-head">Camera views</div>
              <div className="cam-list">
                {cameras.map((name) => (
                  <button
                    key={name}
                    type="button"
                    className="cam-item"
                    onClick={() => setConfirm(name)}
                    disabled={moving}
                    title={moving ? 'Wait until the camera stops moving' : `Save the view on screen as ${name}`}
                  >
                    <Icon name="cameraSave" size={16} tone="neutral" />
                    Save current view as {short(name)}
                  </button>
                ))}
              </div>
              {moving && <div className="cam-hint">Camera moving - wait until it stops</div>}
            </>
          )}
        </div>
      )}
    </div>
  );
}
