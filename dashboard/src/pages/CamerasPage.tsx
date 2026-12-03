import { useEffect, useState } from 'react';
import type { CctvCamera, CctvStatus, TwinCommand, TwinState } from '../twin/types';
import { CCTV_CAMERAS, CCTV_PLAN_BOUNDS_M, CCTV_PLAN_FIXTURES, CCTV_RANGE_M } from '../data/cctvCameras';
import { Icon } from '../components/Icon';

interface Props {
  state: TwinState | null;
  demo: boolean;
  send: (cmd: TwinCommand) => void;
  conesPinned: boolean;
  onPinCones: (on: boolean) => void;
}

const STATUS_TEXT: Record<CctvStatus, string> = {
  online: 'online', degraded: 'degraded', offline: 'offline', simulated: 'online (simulated)', demo: 'demo',
};
const STATUS_TONE: Record<CctvStatus, string> = {
  online: 'tag-ok', degraded: 'tag-warn', offline: 'tag-crit', simulated: 'tag-ok', demo: '',
};

/** Overview > Cameras (#/overview/cameras): the virtual CCTV cameras of the twin. Pick one to make the stream show
 *  its view (only that one renders), see their coverage on the floor plan. View cones are shown in the twin while this
 *  page is open (App sends cctv_cones). Everything is SIMULATED - no real camera exists yet. */
export function CamerasPage({ state, demo, send, conesPinned, onPinCones }: Props) {
  const cctv = state?.cctv;
  const live = !!cctv && !demo;
  const cameras: CctvCamera[] = cctv?.cameras ?? CCTV_CAMERAS;
  const range = cctv?.range_m ?? CCTV_RANGE_M;
  const active = cctv?.active ?? null;
  const [selected, setSelected] = useState<string | null>(active);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => { setSelected(active); }, [active]);
  const canSwitch = live;
  const bodies = cctv?.bodies ?? true;
  const peopleOn = state?.people?.on ?? false;

  const view = (id: string | null) => {
    if (!canSwitch) return;
    setSelected(id);
    send({ cmd: 'cctv_view', camera: id });
  };

  const [x0, y0, x1, y1] = cctv?.bounds_m ?? CCTV_PLAN_BOUNDS_M;
  // plan: x east, y north -> SVG y runs down, so y is mirrored. Units = metres.
  const [px0, py0, px1, py1] = [Math.min(x0, CCTV_PLAN_BOUNDS_M[0]), Math.min(y0, CCTV_PLAN_BOUNDS_M[1]),
    Math.max(x1, CCTV_PLAN_BOUNDS_M[2]), Math.max(y1, CCTV_PLAN_BOUNDS_M[3])];
  const X = (x: number) => x - px0;
  const Y = (y: number) => py1 - y;
  const hi = hover ?? selected;

  return (
    <section className="panel page-panel cameras-page">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Cameras</h2>
          <div className="panel-sub">
            virtual CCTV cameras · {range} m view cones · only one camera renders at a time ·{' '}
            <span className="tone-text-warn">layout is a SIMULATED proposal</span>
          </div>
        </div>
        <div className="cam-actions">
          <button type="button" role="switch" aria-checked={conesPinned} className={`tb-toggle cam-toggle ${conesPinned ? 'on' : ''}`}
            onClick={() => onPinCones(!conesPinned)} disabled={!live}
            title="Yellow view cones in the 3D twin: off = hidden (default), on = shown for all cameras">
            <span className="tb-dot" />Keep view cones
          </button>
          <button type="button" role="switch" aria-checked={bodies} className={`tb-toggle cam-toggle ${bodies ? 'on' : ''}`}
            onClick={() => send({ cmd: 'cctv_bodies', on: !bodies })} disabled={!live}
            title="Camera bodies (housing, lens, red light, pole) in the twin">
            <span className="tb-dot" />Camera bodies
          </button>
          {state?.people && (
            <button type="button" role="switch" aria-checked={peopleOn} className={`tb-toggle cam-toggle ${peopleOn ? 'on' : ''}`}
              onClick={() => send({ cmd: 'people_detection', on: !peopleOn })} disabled={!live}
              title="People detection: a box around every person the selected camera sees (range, fixtures and other people hide them). Only in these camera views - never in Cam 1 / 2 / 3 or the shelf views">
              <span className="tb-dot" />People detection
            </button>
          )}
          <button type="button" className="cta-btn" onClick={() => view(null)} disabled={!canSwitch || active == null}
            title="Back to the camera the stream showed before (or use Cam 1 / Cam 2 / Cam 3 in the twin toolbar)">
            <Icon name="reset" size={16} />Back to Cam 1 / 2 / 3 view
          </button>
        </div>
      </header>

      <div className="page-scroll">
        {demo && (
          <div className="sensor-notice" role="note">
            <Icon name="info" size={18} tone="brand" />
            <div><b>Preview (?demo) - no Isaac Sim.</b> The plan and list show the planned cameras; there is no video to
              switch, so the camera selector is disabled. Start the twin (scripts/run_stream.sh) to look through a camera.</div>
          </div>
        )}
        {!demo && !cctv && (
          <div className="sensor-notice" role="note">
            <Icon name="info" size={18} tone="brand" />
            <div><b>{state ? 'This twin does not report CCTV cameras' : 'Waiting for the twin'}</b> (needs extension 1.19 or
              newer with cctv_cameras on). The plan shows the planned layout; switching is disabled.</div>
          </div>
        )}
        {live && active && (
          <div className="sensor-notice" role="note">
            <Icon name="camera" size={18} tone="brand" />
            <div>The stream shows <b>{cameras.find((c) => c.id === active)?.name ?? active}</b>. Use <b>Back</b> or Cam 1 / 2 / 3 to return.</div>
          </div>
        )}

        <div className="cam-layout">
          <figure className="cam-plan">
            <svg viewBox={`0 0 ${px1 - px0} ${py1 - py0}`} role="img"
              aria-label="Floor plan with the CCTV cameras and their view cones" preserveAspectRatio="xMidYMid meet">
              <rect className="plan-bounds" x={X(x0)} y={Y(y1)} width={x1 - x0} height={y1 - y0} />
              {CCTV_PLAN_FIXTURES.map(([kind, a, b, c, d], i) => (
                <rect key={i} className={`plan-fix plan-${kind}`} x={X(a)} y={Y(d)} width={c - a} height={d - b} />
              ))}
              {cameras.map((c) => (
                <polygon key={`cone-${c.id}`} className={`plan-cone ${hi === c.id ? 'hi' : ''} ${active === c.id ? 'active' : ''}`}
                  points={c.cone.map(([x, y]) => `${X(x)},${Y(y)}`).join(' ')} />
              ))}
              {cameras.map((c) => {
                const a = (c.yaw_deg * Math.PI) / 180;
                const cx = X(c.x_m), cy = Y(c.y_m);
                return (
                  <g key={c.id} className={`plan-cam ${hi === c.id ? 'hi' : ''} ${active === c.id ? 'active' : ''} ${canSwitch ? 'clickable' : ''}`}
                    role={canSwitch ? 'button' : undefined} tabIndex={canSwitch ? 0 : undefined}
                    aria-label={`${c.name}${active === c.id ? ' (showing)' : ''}`}
                    onClick={() => view(c.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); view(c.id); } }}
                    onMouseEnter={() => setHover(c.id)} onMouseLeave={() => setHover(null)}>
                    <title>{c.name}</title>
                    <circle className="plan-hit" cx={cx} cy={cy} r={1.9} />
                    <line className="plan-dir" x1={cx} y1={cy} x2={cx + 2.6 * Math.cos(a)} y2={cy - 2.6 * Math.sin(a)} />
                    <circle className="plan-dot" cx={cx} cy={cy} r={0.8} />
                    <text className="plan-label" x={cx} y={cy - 1.3} textAnchor="middle">{c.id}</text>
                  </g>
                );
              })}
            </svg>
            <figcaption className="cam-caption">
              Floor plan, north up (metres). Shaded = what each camera sees on the floor (up to {range} m); outlines of shelves,
              fridges and counters from the store model. {canSwitch ? 'Click a camera to look through it.' : ''}
            </figcaption>
          </figure>

          <div className="cam-list-wrap">
            <h3 className="subhead">Cameras <span className="subhead-note">{canSwitch ? 'click to look through one' : 'selector needs Isaac Sim'}</span></h3>
            <ul className="cam-list">
              {cameras.map((c) => (
                <li key={c.id}>
                  <button type="button" className={`cam-row ${selected === c.id ? 'sel' : ''} ${active === c.id ? 'active' : ''}`}
                    onClick={() => view(c.id)} disabled={!canSwitch}
                    onMouseEnter={() => setHover(c.id)} onMouseLeave={() => setHover(null)}
                    aria-pressed={active === c.id}
                    title={canSwitch ? `Show ${c.name} in the stream` : 'Switching the stream needs Isaac Sim'}>
                    <span className="cam-name">{c.name}</span>
                    <span className="cam-meta">{c.height_m} m · yaw {Math.round(c.yaw_deg)}° · down {Math.round(c.pitch_deg)}°</span>
                    <span className={`status-tag ${STATUS_TONE[c.status]}`}>{STATUS_TEXT[c.status]}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
