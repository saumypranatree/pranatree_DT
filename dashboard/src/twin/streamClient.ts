/**
 * Stream client: live video of the Isaac Sim twin (WebRTC, @nvidia/ov-web-rtc 6.x) + the dashboard messages
 * over the same connection (custom messages of Kit's livestream, see docs/DASHBOARD_CONTRACT.md):
 *   Kit -> web  dtState (TwinState, ~1/s), dtSelection (TwinSelection), dtDetections (person boxes of the CCTV view, ~10/s)
 *   web -> Kit  dtCommand (TwinCommand)
 * Kit side: exts/hover.extension.python/hover_extension_python_python/twin_bridge.py.
 *
 * Usage:
 *   const twin = createStreamClient();            // server: ?server=<ip> URL parameter, else the page's host
 *   twin.onStatus((s, detail) => ...);            // 'connecting' -> 'connected' | 'busy' | 'offline' | 'error'
 *   twin.onState((state) => ...);
 *   await twin.connect(videoElement);             // never rejects - problems are reported through onStatus
 *   twin.send({ cmd: 'focus', path: '/Root/SM_Shelf_1A' });
 *   twin.disconnect();
 *
 * Note for React: ov-web-rtc moves the <video> into a <div> it creates inside the video's parent. This client
 * keeps that div at the video's place among its siblings and disconnect() puts the video back, so siblings
 * rendered by React (overlays) keep working; the element React mounts / unmounts should be the video's parent.
 */
import {
  AppStreamer,
  EventStatus,
  LogLevel,
  StreamType,
  type ApplicationMessage,
  type DirectConfig,
  type StreamEvent,
  type StreamMessage,
  type StreamProps,
} from '@nvidia/ov-web-rtc';
import type { TwinClient, Unsubscribe } from './TwinClient';
import type { DetectionsMsg, TwinCommand, TwinSelection, TwinState, TwinStatus } from './types';

export interface StreamClientOptions {
  /** Signaling server host; default: ?server=<ip> URL parameter, else window.location.hostname. */
  server?: string;
  /** Signaling port of Kit's livestream. Default: ?signalPort=, else VITE_TWIN_SIGNALING_PORT, else the page's port
   * (443) on an https page (cloud: Caddy proxies /signal to Kit), else 49100 (local). */
  signalingPort?: number;
  /** Signaling URL path. Default: ?signalPath=, else VITE_TWIN_SIGNALING_PATH, else '/signal' on https, else none. */
  signalingPath?: string;
  /** Stream size / rate requested from Kit. Default 1280 x 720 @ 30 (what the laptop GPU renders smoothly);
   * ?res=1080 or VITE_TWIN_STREAM_HEIGHT=1080 (cloud build) asks for 1920 x 1080. */
  width?: number;
  height?: number;
  fps?: number;
  /** Retries of the WebRTC library before giving up (default 1). Each attempt on a stream that another viewer
   * holds waits ~30 s inside the library, so "busy" is reported after ~(1 + maxReconnects) x 30 s; a twin that
   * is not running is reported after ~2 s per attempt. */
  maxReconnects?: number;
  /** ov-web-rtc log level (default WARN). */
  logLevel?: LogLevel;
}

const EV_STATE = 'dtState';
const EV_DETECTIONS = 'dtDetections';
const EV_SELECTION = 'dtSelection';
const EV_COMMAND = 'dtCommand';
const VIDEO_ID = 'twin-stream-video';
const NO_STATE_WARN_MS = 8000;

type Listener<T extends unknown[]> = (...args: T) => void;

class Emitter<T extends unknown[]> {
  private listeners = new Set<Listener<T>>();
  on(cb: Listener<T>): Unsubscribe {
    this.listeners.add(cb);
    return () => {
      this.listeners.delete(cb);
    };
  }
  emit(...args: T): void {
    for (const cb of [...this.listeners]) {
      try {
        cb(...args);
      } catch (err) {
        console.error('[twin] listener failed:', err);
      }
    }
  }
}

function pageParam(name: string): string | null {
  return typeof window === 'undefined' ? null : new URLSearchParams(window.location.search).get(name);
}

const isHttps = () => typeof window !== 'undefined' && window.location.protocol === 'https:';

function defaultSignalingPort(): number {
  const p = Number(pageParam('signalPort')) || Number(import.meta.env.VITE_TWIN_SIGNALING_PORT);
  if (p) return p;
  return isHttps() ? Number(window.location.port) || 443 : 49100;
}

function defaultSignalingPath(): string {
  return pageParam('signalPath') ?? import.meta.env.VITE_TWIN_SIGNALING_PATH ?? (isHttps() ? '/signal' : '');
}

/** 1080 -> 1920 x 1080, anything else -> 1280 x 720. */
function defaultSize(): { width: number; height: number } {
  const h = Number(pageParam('res')) || Number(import.meta.env.VITE_TWIN_STREAM_HEIGHT) || 720;
  return h >= 1080 ? { width: 1920, height: 1080 } : { width: 1280, height: 720 };
}

function defaultServer(): string {
  if (typeof window === 'undefined') return 'localhost';
  return new URLSearchParams(window.location.search).get('server') ?? window.location.hostname;
}

function text(info: unknown): string {
  if (info instanceof Error) return info.message;
  if (typeof info === 'string') return info;
  if (info && typeof info === 'object' && 'info' in info) return text((info as StreamEvent).info);
  try {
    return JSON.stringify(info);
  } catch {
    return String(info);
  }
}

/** Failed start -> dashboard status + a plain message. */
export function classifyStartError(info: unknown, server: string): { status: TwinStatus; detail: string } {
  const t = text(info);
  const low = t.toLowerCase();
  // Isaac Sim 5.0 serves one viewer: a second one gets no WebRTC offer ("No offer is received from remote.")
  if (/(no offer|busy|in use|already|another (client|session|user)|max(imum)? (number of )?(clients|sessions|connections)|session limit|rejected)/.test(low)) {
    return {
      status: 'busy',
      detail: 'The digital twin is already being watched in another browser window. Close it there and reload this page.',
    };
  }
  if (/(timeout|timed out|unreachable|refused|websocket|signal|network|failed to connect|no response|0xc0f2220|server)/.test(low)) {
    return {
      status: 'offline',
      detail: `The digital twin is not reachable at ${server}. Is the Isaac Sim twin running? (${t})`,
    };
  }
  return { status: 'error', detail: `The twin stream could not start: ${t}` };
}

class StreamClient implements TwinClient {
  private opts: Required<Omit<StreamClientOptions, 'server'>> & { server: string };
  private streamer: AppStreamer | null = null;
  private connecting: Promise<void> | null = null;
  private connected = false;
  private status: TwinStatus | null = null;
  private stateEv = new Emitter<[TwinState]>();
  private selectionEv = new Emitter<[TwinSelection]>();
  private statusEv = new Emitter<[TwinStatus, string | undefined]>();
  private detectionsEv = new Emitter<[DetectionsMsg]>();
  private lastState: TwinState | null = null;
  private lastSelection: TwinSelection | null = null;
  private lastDetail: string | undefined;
  private video: HTMLVideoElement | null = null;
  private videoHome: { parent: Node; next: Node | null; id: string } | null = null;
  private noStateTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(options: StreamClientOptions) {
    this.opts = {
      server: options.server ?? defaultServer(),
      signalingPort: options.signalingPort ?? defaultSignalingPort(),
      signalingPath: options.signalingPath ?? defaultSignalingPath(),
      width: options.width ?? defaultSize().width,
      height: options.height ?? defaultSize().height,
      fps: options.fps ?? 30,
      maxReconnects: options.maxReconnects ?? 1,
      logLevel: options.logLevel ?? LogLevel.WARN,
    };
  }

  // ---------------------------------------------------------------- subscriptions
  onState(cb: (state: TwinState) => void): Unsubscribe {
    if (this.lastState) cb(this.lastState);
    return this.stateEv.on(cb);
  }

  onSelection(cb: (selection: TwinSelection) => void): Unsubscribe {
    if (this.lastSelection) cb(this.lastSelection);
    return this.selectionEv.on(cb);
  }

  onDetections(cb: (msg: DetectionsMsg) => void): Unsubscribe {
    return this.detectionsEv.on(cb);       // not replayed: a stale box list must never be shown to a new subscriber
  }

  onStatus(cb: (status: TwinStatus, detail?: string) => void): Unsubscribe {
    if (this.status) cb(this.status, this.lastDetail);
    return this.statusEv.on(cb);
  }

  private setStatus(status: TwinStatus, detail?: string): void {
    if (status === this.status && detail === this.lastDetail) return;
    this.status = status;
    this.lastDetail = detail;
    this.statusEv.emit(status, detail);
  }

  // ---------------------------------------------------------------- connection
  connect(video: HTMLVideoElement | null): Promise<void> {
    if (this.connecting) return this.connecting; // e.g. React StrictMode double effect
    this.connecting = this.start(video).finally(() => {
      this.connecting = null;
    });
    return this.connecting;
  }

  private async start(video: HTMLVideoElement | null): Promise<void> {
    if (this.connected && this.streamer) return;
    if (!video) {
      this.setStatus('error', 'No video element to show the twin in.');
      return;
    }
    this.attachVideo(video);
    this.setStatus('connecting', `Connecting to the digital twin at ${this.opts.server} ...`);
    const streamer = new AppStreamer();
    this.streamer = streamer;
    let failed = false;
    const fail = (info: unknown) => {
      if (failed || this.streamer !== streamer) return;
      failed = true;
      const { status, detail } = classifyStartError(info, this.opts.server);
      console.warn('[twin] stream start failed:', text(info));
      this.connected = false;
      this.setStatus(status, detail);
    };

    const config: DirectConfig = {
      videoElementId: video.id,
      signalingServer: this.opts.server,
      signalingPort: this.opts.signalingPort,
      // cloud (https page): wss through the page's origin; ov-web-rtc only uses wss on port 443 or with forceWSS
      signalingPath: this.opts.signalingPath || undefined,
      forceWSS: isHttps(),
      width: this.opts.width,
      height: this.opts.height,
      fps: this.opts.fps,
      maxReconnects: this.opts.maxReconnects,
      onStart: (ev: StreamEvent) => {
        if (this.streamer !== streamer) return;
        this.keepVideoInPlace();
        if (ev.status === EventStatus.SUCCESS) {
          this.connected = true;
          this.setStatus('connected');
          this.armNoStateWarning();
        } else if (ev.status === EventStatus.ERROR || ev.status === EventStatus.CANCELED) {
          fail(ev.info);
        } else if (ev.status === EventStatus.WARNING && !this.connected && !failed) {
          // a retry (twin not up yet, or busy with another viewer: that takes ~30 s per attempt)
          this.setStatus('connecting', `Still trying to reach the digital twin at ${this.opts.server} (${text(ev.info)})`);
        }
      },
      onStop: (ev: StreamEvent) => this.onEnded(streamer, ev),
      onTerminate: (ev: StreamEvent) => this.onEnded(streamer, ev),
      onCustomEvent: (msg: ApplicationMessage | StreamMessage) => this.onMessage(msg),
    };
    const props: StreamProps = { streamSource: StreamType.DIRECT, logLevel: this.opts.logLevel, streamConfig: config };
    try {
      const result = await streamer.connect(props);
      this.keepVideoInPlace();
      if (result.status === EventStatus.ERROR || result.status === EventStatus.CANCELED) fail(result.info);
    } catch (err) {
      fail(err);
    }
  }

  private onEnded(streamer: AppStreamer, ev: StreamEvent): void {
    if (this.streamer !== streamer) return;
    const wasConnected = this.connected;
    this.connected = false;
    this.clearNoStateWarning();
    if (wasConnected) {
      this.setStatus('offline', `The twin stream stopped (${text(ev.info) || 'connection closed'}). Reload the page to reconnect.`);
    }
  }

  disconnect(): void {
    const streamer = this.streamer;
    this.streamer = null;
    this.connected = false;
    this.clearNoStateWarning();
    if (streamer) {
      streamer.terminate().catch(() => undefined);
    }
    this.restoreVideo();
    this.setStatus('offline', 'Disconnected.');
  }

  /** ov-web-rtc finds the video by id and moves it into a wrapper div: remember where it was. */
  private attachVideo(video: HTMLVideoElement): void {
    if (this.video !== video) {
      this.restoreVideo();
      this.video = video;
      if (video.parentNode) this.videoHome = { parent: video.parentNode, next: video.nextSibling, id: video.id };
    }
    if (!video.id) video.id = VIDEO_ID;
    video.muted = true;
    video.playsInline = true;
    video.autoplay = true;
  }

  /** ov-web-rtc appends its wrapper div at the END of the video's parent: put it where the video was, so the
   * overlays the page draws after the video (connecting / error messages) stay on top of it. */
  private keepVideoInPlace(): void {
    const video = this.video;
    const home = this.videoHome;
    const wrapper = video?.parentNode;
    if (!video || !home || !wrapper || wrapper === home.parent || wrapper.parentNode !== home.parent) return;
    const next = home.next && home.next.parentNode === home.parent ? home.next : null;
    if (next && next !== wrapper && wrapper.nextSibling !== next) {
      try {
        home.parent.insertBefore(wrapper, next);
      } catch {
        /* leave it where the library put it */
      }
    }
  }

  private restoreVideo(): void {
    const video = this.video;
    const home = this.videoHome;
    this.video = null;
    this.videoHome = null;
    if (!video || !home) return;
    const wrapper = video.parentNode;
    if (wrapper && wrapper !== home.parent) {
      try {
        home.parent.insertBefore(video, home.next && home.next.parentNode === home.parent ? home.next : null);
        if (wrapper.parentNode === home.parent && wrapper.childNodes.length === 0) home.parent.removeChild(wrapper);
      } catch {
        /* DOM already gone (page unmounted) */
      }
    }
    if (!home.id && video.id === VIDEO_ID) video.removeAttribute('id');
  }

  // ---------------------------------------------------------------- messages
  private onMessage(msg: ApplicationMessage | StreamMessage): void {
    if (!msg || typeof msg !== 'object' || !('event_type' in msg)) return; // stream-level messages
    let payload: unknown = msg.payload;
    if (typeof payload === 'string') {
      try {
        payload = JSON.parse(payload);
      } catch {
        return;
      }
    }
    if (!payload || typeof payload !== 'object') return;
    if (msg.event_type === EV_STATE) {
      this.lastState = payload as TwinState;
      this.armNoStateWarning();
      this.stateEv.emit(this.lastState);
    } else if (msg.event_type === EV_DETECTIONS) {
      this.detectionsEv.emit(payload as DetectionsMsg);
    } else if (msg.event_type === EV_SELECTION) {
      this.lastSelection = payload as TwinSelection;
      this.selectionEv.emit(this.lastSelection);
    }
  }

  send(command: TwinCommand): void {
    const streamer = this.streamer;
    if (!streamer || !this.connected) {
      console.warn('[twin] not connected - command dropped:', command);
      return;
    }
    const message: ApplicationMessage = { event_type: EV_COMMAND, payload: { ...command } };
    streamer.sendMessage(message).catch((err: unknown) => console.warn('[twin] command not sent:', text(err), command));
  }

  /** Video works but no dtState arrives: the twin bridge is probably off (bridge_enabled). Logged only. */
  private armNoStateWarning(): void {
    this.clearNoStateWarning();
    this.noStateTimer = setTimeout(() => {
      if (this.connected) console.warn('[twin] connected, but no dtState for 8 s - is the twin bridge enabled in Isaac Sim?');
    }, NO_STATE_WARN_MS);
  }

  private clearNoStateWarning(): void {
    if (this.noStateTimer) clearTimeout(this.noStateTimer);
    this.noStateTimer = null;
  }
}

export function createStreamClient(options: StreamClientOptions = {}): TwinClient {
  return new StreamClient(options);
}
