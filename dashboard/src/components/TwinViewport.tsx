import { memo, useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import type { DetectionsMsg, TwinGapBox, TwinStatus } from '../twin/types';

interface Props {
  videoRef: RefObject<HTMLVideoElement>;
  status: TwinStatus;
  detail: string | null;
  demo: boolean;
  /** 2D boxes of the empty spaces of the inspected camera view (empty space detection), drawn over the video. */
  boxes?: TwinGapBox[];
  /** Called when the user drags, scrolls or uses keys over the video (the camera is about to move). */
  onCameraInput?: () => void;
  /** Person boxes of the CCTV camera view (people detection): ~10 x per second, null = clear at once. */
  subscribeDetections?: (cb: (msg: DetectionsMsg | null) => void) => () => void;
  /** People detection switched on in the twin. */
  peopleOn?: boolean;
}

/**
 * The live twin. The <video> element is rendered once and never re-created (the stream client owns it);
 * overlays (demo placeholder, connecting, error) are siblings on top of it.
 */
export const TwinViewport = memo(function TwinViewport({ videoRef, status, detail, demo, boxes, onCameraInput, subscribeDetections, peopleOn }: Props) {
  const failed = status === 'busy' || status === 'offline' || status === 'error';
  const frameRef = useRef<HTMLDivElement>(null);
  // The video is navigated with the mouse / keyboard inside the stream: any of it can move the camera, so the boxes go at once
  // (capture phase: the stream library may stop the events from bubbling).
  useEffect(() => {
    const f = frameRef.current;
    if (!f || !onCameraInput) return;
    const move = (e: PointerEvent) => { if (e.buttons) onCameraInput(); };
    const any = () => onCameraInput();
    f.addEventListener('pointermove', move, true);
    f.addEventListener('wheel', any, { capture: true, passive: true });
    f.addEventListener('keydown', any, true);
    return () => {
      f.removeEventListener('pointermove', move, true);
      f.removeEventListener('wheel', any, true);
      f.removeEventListener('keydown', any, true);
    };
  }, [onCameraInput]);
  return (
    <div className="twin-frame" ref={frameRef}>
      <video
        ref={videoRef}
        id="twin-video"
        className="twin-video"
        autoPlay
        playsInline
        muted
        tabIndex={0}
      />
      {demo && !failed && (
        <div className="twin-overlay twin-demo">
          <div className="twin-demo-badge">DEMO</div>
          <div className="twin-demo-title">No live twin connected</div>
          <div className="twin-demo-text">
            Panels show simulated store data. Open the dashboard without <code>?demo</code> to stream the
            Isaac Sim twin here.
          </div>
        </div>
      )}
      {!demo && status === 'connecting' && (
        <div className="twin-overlay twin-connecting">
          <div className="spinner" />
          <div>Connecting to the digital twin ...</div>
        </div>
      )}
      {failed && (
        <div className="twin-overlay twin-error" role="alert">
          <div className="twin-error-title">Twin stream not available</div>
          <div className="twin-error-text">{detail || status}</div>
        </div>
      )}
      {boxes && boxes.length > 0 && <GapOverlay boxes={boxes} videoRef={videoRef} frameRef={frameRef} />}
      {peopleOn && subscribeDetections && <PeopleOverlay subscribe={subscribeDetections} videoRef={videoRef} frameRef={frameRef} />}
      <div className="twin-corner">
        <span className="twin-corner-mark" /> 3D twin
      </div>
    </div>
  );
});

interface Rect { left: number; top: number; width: number; height: number; }

/** Position of the video PICTURE inside the frame (the <video> element may be letterboxed, or larger than the frame in the
 *  cropped "full screen" mode), so the normalised boxes land on the right pixels. */
function useVideoRect(videoRef: RefObject<HTMLVideoElement>, frameRef: RefObject<HTMLDivElement>): Rect | null {
  const [rect, setRect] = useState<Rect | null>(null);
  const measure = useCallback(() => {
    const v = videoRef.current, f = frameRef.current;
    if (!v || !f) return;
    const vr = v.getBoundingClientRect(), fr = f.getBoundingClientRect();
    let left = vr.left - fr.left, top = vr.top - fr.top, width = vr.width, height = vr.height;
    if (getComputedStyle(v).objectFit === 'contain' && v.videoWidth && v.videoHeight) {
      const s = Math.min(width / v.videoWidth, height / v.videoHeight);
      const w = v.videoWidth * s, h = v.videoHeight * s;
      left += (width - w) / 2; top += (height - h) / 2; width = w; height = h;
    }
    setRect((r) => (r && Math.abs(r.left - left) < 0.5 && Math.abs(r.top - top) < 0.5 && Math.abs(r.width - width) < 0.5
      && Math.abs(r.height - height) < 0.5 ? r : { left, top, width, height }));
  }, [videoRef, frameRef]);
  useEffect(() => {
    measure();
    const v = videoRef.current, f = frameRef.current;
    const ro = new ResizeObserver(measure);
    if (v) ro.observe(v);
    if (f) ro.observe(f);
    v?.addEventListener('loadedmetadata', measure);
    v?.addEventListener('resize', measure);
    window.addEventListener('resize', measure);
    return () => {
      ro.disconnect();
      v?.removeEventListener('loadedmetadata', measure);
      v?.removeEventListener('resize', measure);
      window.removeEventListener('resize', measure);
    };
  }, [measure, videoRef, frameRef]);
  return rect;
}

/** 2D bounding boxes over the video, like the output of a detector: amber = empty space, red = whole row empty. */
function GapOverlay({ boxes, videoRef, frameRef }: { boxes: TwinGapBox[]; videoRef: RefObject<HTMLVideoElement>; frameRef: RefObject<HTMLDivElement> }) {
  const rect = useVideoRect(videoRef, frameRef);
  if (!rect) return null;
  return (
    <div className="gap-overlay" style={{ left: rect.left, top: rect.top, width: rect.width, height: rect.height }} aria-hidden="true">
      {boxes.map((b) => {
        const wide = b.w * rect.width >= 96;
        const label = b.kind === 'row_empty' ? 'Row empty' : wide ? `Empty space · ~${b.items} × ${b.product || 'items'}` : `~${b.items}`;
        return (
          <div
            key={`${b.shelf}:${b.id}`}
            className={`gap-box ${b.kind === 'row_empty' ? 'gap-box-crit' : ''}`}
            style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }}
          >
            <span className="gap-box-tag">{label}</span>
          </div>
        );
      })}
    </div>
  );
}

const PEOPLE_DELAY_MS = 450;     // how long the video lags behind the detections (tune: boxes ahead of people = raise, behind = lower)
const PEOPLE_STALE_MS = 700;    // no message for this long (camera moved, twin busy / gone): the boxes are not shown any more

/** Person boxes of the CCTV camera the stream shows (people detection), like a detector's output: the COMPLETE current list arrives
 *  ~10 x per second, so a person that is not in it is not drawn; the boxes glide to their new place between two messages. */
function PeopleOverlay({ subscribe, videoRef, frameRef }: {
  subscribe: (cb: (msg: DetectionsMsg | null) => void) => () => void;
  videoRef: RefObject<HTMLVideoElement>;
  frameRef: RefObject<HTMLDivElement>;
}) {
  const [msg, setMsg] = useState<DetectionsMsg | null>(null);
  const rect = useVideoRect(videoRef, frameRef);
  // The video frame reaches the browser later than the data message (render at ~9 FPS + encode + stream), so a box drawn at once leads
  // the walking person: every message is shown PEOPLE_DELAY_MS after it arrives; null (camera moved) clears at once.
  useEffect(() => {
    const timers = new Set<number>();
    const unsub = subscribe((m) => {
      if (m === null) {
        timers.forEach((id) => window.clearTimeout(id));
        timers.clear();
        setMsg(null);
        return;
      }
      const id = window.setTimeout(() => { timers.delete(id); setMsg(m); }, PEOPLE_DELAY_MS);
      timers.add(id);
    });
    return () => { unsub(); timers.forEach((id) => window.clearTimeout(id)); };
  }, [subscribe]);
  useEffect(() => {
    if (!msg) return;
    const t = window.setTimeout(() => setMsg(null), PEOPLE_STALE_MS);
    return () => window.clearTimeout(t);
  }, [msg]);
  if (!msg || !msg.camera || !rect) return null;
  return (
    <div className="people-overlay" style={{ left: rect.left, top: rect.top, width: rect.width, height: rect.height }} aria-hidden="true">
      <span className="people-cam">{msg.camera} · {msg.people.length} {msg.people.length === 1 ? 'person' : 'people'} detected</span>
      {msg.people.map((p) => (
        <div
          key={p.id}
          className={`person-box ${p.occ ? 'person-box-occ' : ''}`}
          style={{ left: `${p.x * 100}%`, top: `${p.y * 100}%`, width: `${p.w * 100}%`, height: `${p.h * 100}%` }}
        >
          {p.w * rect.width >= 34 && <span className="person-box-tag">#{p.id}{p.occ ? ' · partly hidden' : ''}</span>}
        </div>
      ))}
    </div>
  );
}
