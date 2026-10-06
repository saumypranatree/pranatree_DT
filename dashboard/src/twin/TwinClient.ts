/**
 * Connection to the digital twin. Two implementations:
 *   - demoClient.ts   (dashboard team): fake TwinState from /data/dt_data.json, no Isaac Sim needed
 *   - streamClient.ts (integration team): WebRTC stream from Isaac Sim + dtState / dtSelection / dtCommand messages
 * The dashboard only talks to this interface.
 */
import type { TwinCommand, TwinSelection, TwinState, TwinStatus } from './types';

export type Unsubscribe = () => void;

export interface TwinClient {
  /** Start the connection. The stream client renders the video into `video` (demo client may ignore it). */
  connect(video: HTMLVideoElement | null): Promise<void>;
  disconnect(): void;
  onState(cb: (state: TwinState) => void): Unsubscribe;
  onSelection(cb: (selection: TwinSelection) => void): Unsubscribe;
  onStatus(cb: (status: TwinStatus, detail?: string) => void): Unsubscribe;
  send(command: TwinCommand): void;
}
