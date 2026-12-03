import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import type { TwinClient } from '../twin/TwinClient';
import type { DetectionsMsg, TwinCommand, TwinSelection, TwinState, TwinStatus } from '../twin/types';
import { createDemoClient } from '../twin/demoClient';
import { createStreamClient } from '../twin/streamClient';

/** Panels re-render at most this often, whatever rate the client delivers state at (keeps the video smooth). */
const PANEL_UPDATE_MS = 1000;

/** Commands that move the twin's camera: the empty space boxes belong to the old view and must go at once. */
const CAMERA_COMMANDS = new Set<TwinCommand['cmd']>(['focus', 'camera', 'reset_cameras', 'cctv_view']);

/** What the detection layer shows: a change of it is applied immediately, not with the 1 s panel throttle. */
const gapSig = (s: TwinState) => `${s.gaps?.on}|${s.gaps?.view?.pending}|${s.gaps?.view?.visible}|${s.gaps?.view?.boxes?.length}`;

export interface ClientChoice {
  client: TwinClient | null;
  demo: boolean;
  error: string | null;  // createStreamClient() threw
}

/** `?demo` -> demo client, otherwise the Isaac Sim stream client. Called once per page load. */
export function chooseClient(): ClientChoice {
  const demo = new URLSearchParams(window.location.search).has('demo');
  if (demo) return { client: createDemoClient(), demo, error: null };
  try {
    return { client: createStreamClient(), demo, error: null };
  } catch (err) {
    return { client: null, demo, error: err instanceof Error ? err.message : String(err) };
  }
}

/** After a command that changes the camera, person boxes of the OLD view may still be in flight: accept only boxes of the new view. */
type PeopleGate = { wait: 'cam'; cam: string } | { wait: 'none' } | null;
const GATE_TIMEOUT_MS = 3000;     // the twin may have ignored the command: do not wait for ever
type PeopleListener = (msg: DetectionsMsg | null) => void;     // null = clear the boxes now

export interface TwinHook {
  /** Person boxes of the CCTV camera view: ~10 x per second, outside React state (only the overlay re-renders). null = clear. */
  subscribeDetections: (cb: PeopleListener) => () => void;
  /** The detection boxes are hidden at once (the dashboard moved the camera / the user is dragging the view) - before the twin
   *  has even answered; cleared by the next "Empty space detection" press or when the twin reports it off. */
  boxesHidden: boolean;
  /** Call when the user moves the view directly in the video (drag, wheel, keys). */
  onCameraInput: () => void;
  state: TwinState | null;
  selection: TwinSelection | null;
  status: TwinStatus;
  statusDetail: string | null;
  send: (cmd: TwinCommand) => void;
}

/** Connects `choice.client` to the <video> in `videoRef` once, and exposes throttled state + selection + status. */
export function useTwin(choice: ClientChoice, videoRef: RefObject<HTMLVideoElement>): TwinHook {
  const [state, setState] = useState<TwinState | null>(null);
  const [selection, setSelection] = useState<TwinSelection | null>(null);
  const [status, setStatus] = useState<TwinStatus>(choice.error ? 'error' : 'connecting');
  const [statusDetail, setStatusDetail] = useState<string | null>(choice.error);
  const [boxesHidden, setBoxesHidden] = useState(false);
  const pending = useRef<TwinState | null>(null);
  const lastFlush = useRef(0);
  const lastGapSig = useRef('');
  const peopleGate = useRef<PeopleGate>(null);
  const gateTimer = useRef<number | null>(null);
  const peopleListeners = useRef(new Set<PeopleListener>());
  const lastSeq = useRef(-1);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    const client = choice.client;
    if (!client) return;
    const flush = () => {
      timer.current = null;
      lastFlush.current = performance.now();
      if (pending.current) setState(pending.current);
      pending.current = null;
    };
    const offState = client.onState((s) => {
      pending.current = s;
      const sig = gapSig(s);
      if (sig !== lastGapSig.current) {        // empty space detection switched / boxes appeared or went: no waiting
        lastGapSig.current = sig;
        if (timer.current != null) window.clearTimeout(timer.current);
        flush();
        return;
      }
      if (timer.current != null) return;
      const wait = Math.max(0, PANEL_UPDATE_MS - (performance.now() - lastFlush.current));
      timer.current = window.setTimeout(flush, wait);
    });
    const offSel = client.onSelection((s) => setSelection(s.path ? s : null));
    const offDet = client.onDetections((m) => {
      if (m.seq < lastSeq.current - 50) lastSeq.current = -1;     // the twin restarted: numbering starts again
      if (m.seq <= lastSeq.current) return;                        // late / duplicate
      lastSeq.current = m.seq;
      const g = peopleGate.current;
      if (g) {
        if (g.wait === 'cam' ? m.camera !== g.cam : m.camera !== null) return;     // still the old view
        peopleGate.current = null;
      }
      peopleListeners.current.forEach((l) => l(m));
    });
    const offStatus = client.onStatus((s, d) => { setStatus(s); setStatusDetail(d ?? null); });
    client.connect(videoRef.current).catch((err: unknown) => {
      setStatus('error');
      setStatusDetail(err instanceof Error ? err.message : String(err));
    });
    return () => {
      offState(); offSel(); offStatus(); offDet();
      if (timer.current != null) window.clearTimeout(timer.current);
      client.disconnect();
    };
  }, [choice, videoRef]);

  // the twin reports the detection off: the next inspection starts with visible boxes again
  const gapsOn = !!state?.gaps?.on;
  useEffect(() => { if (!gapsOn) setBoxesHidden(false); }, [gapsOn]);

  const clearPeople = useCallback(() => peopleListeners.current.forEach((l) => l(null)), []);
  const onCameraInput = useCallback(() => { setBoxesHidden(true); clearPeople(); }, [clearPeople]);
  const subscribeDetections = useCallback((cb: PeopleListener) => {
    peopleListeners.current.add(cb);
    return () => { peopleListeners.current.delete(cb); };
  }, []);

  const send = useCallback((cmd: TwinCommand) => {
    if (CAMERA_COMMANDS.has(cmd.cmd)) {
      setBoxesHidden(true);
      clearPeople();                       // person boxes belong to the view that is being left: gone this instant
      peopleGate.current = cmd.cmd === 'cctv_view' && cmd.camera ? { wait: 'cam', cam: cmd.camera } : { wait: 'none' };
      if (gateTimer.current != null) window.clearTimeout(gateTimer.current);
      gateTimer.current = window.setTimeout(() => { peopleGate.current = null; gateTimer.current = null; }, GATE_TIMEOUT_MS);
    }
    else if (cmd.cmd === 'gap_detection' && cmd.on) setBoxesHidden(false);
    try {
      choice.client?.send(cmd);
    } catch (err) {
      console.warn('twin command failed', cmd, err);
    }
  }, [choice, clearPeople]);

  return { subscribeDetections, boxesHidden, onCameraInput, state, selection, status, statusDetail, send };
}
