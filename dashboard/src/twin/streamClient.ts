/**
 * STUB - replaced by the integration work (agent 2): WebRTC stream from Isaac Sim (@nvidia/ov-web-rtc,
 * same setup as web/src/main.ts) + dtState / dtSelection / dtCommand messages. Keep this signature.
 */
import type { TwinClient } from './TwinClient';

export interface StreamClientOptions {
  /** Signaling server host; default: ?server=<ip> URL parameter, else window.location.hostname. */
  server?: string;
}

export function createStreamClient(_options: StreamClientOptions = {}): TwinClient {
  throw new Error('streamClient not implemented yet - open the dashboard with ?demo to use demo data');
}
