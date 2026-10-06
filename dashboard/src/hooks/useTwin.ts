import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import type { TwinClient } from '../twin/TwinClient';
import type { TwinCommand, TwinSelection, TwinState, TwinStatus } from '../twin/types';
import { createDemoClient } from '../twin/demoClient';
import { createStreamClient } from '../twin/streamClient';

/** Panels re-render at most this often, whatever rate the client delivers state at (keeps the video smooth). */
const PANEL_UPDATE_MS = 1000;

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

export interface TwinHook {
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
  const pending = useRef<TwinState | null>(null);
  const lastFlush = useRef(0);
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
      if (timer.current != null) return;
      const wait = Math.max(0, PANEL_UPDATE_MS - (performance.now() - lastFlush.current));
      timer.current = window.setTimeout(flush, wait);
    });
    const offSel = client.onSelection((s) => setSelection(s.path ? s : null));
    const offStatus = client.onStatus((s, d) => { setStatus(s); setStatusDetail(d ?? null); });
    client.connect(videoRef.current).catch((err: unknown) => {
      setStatus('error');
      setStatusDetail(err instanceof Error ? err.message : String(err));
    });
    return () => {
      offState(); offSel(); offStatus();
      if (timer.current != null) window.clearTimeout(timer.current);
      client.disconnect();
    };
  }, [choice, videoRef]);

  const send = useCallback((cmd: TwinCommand) => {
    try {
      choice.client?.send(cmd);
    } catch (err) {
      console.warn('twin command failed', cmd, err);
    }
  }, [choice]);

  return { state, selection, status, statusDetail, send };
}
