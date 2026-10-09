import type { RefObject } from 'react';
import type { DtData, TwinCommand, TwinSelection, TwinState, TwinStatus } from '../twin/types';
import { TwinViewport } from './TwinViewport';
import { TwinToolbar } from './TwinToolbar';
import { SelectedCard } from './SelectedCard';

interface Props {
  videoRef: RefObject<HTMLVideoElement>;
  status: TwinStatus;
  detail: string | null;
  demo: boolean;
  state: TwinState | null;
  selection: TwinSelection | null;
  data: DtData | null;
  send: (cmd: TwinCommand) => void;
  hint?: string;
}

/**
 * The ONE live twin of the app (video + toolbar + selected card). App renders it at a fixed place in the tree on
 * every page; pages only move / resize it with CSS, so the <video> and the stream are never re-created.
 */
export function TwinPanel({ videoRef, status, detail, demo, state, selection, data, send, hint }: Props) {
  return (
    <section className="twin-panel" aria-label="Live digital twin">
      <div className="twin-stage">
        <div className="twin-box">
          <TwinViewport videoRef={videoRef} status={status} detail={detail} demo={demo} />
          <TwinToolbar state={state} selection={selection} send={send} />
          {/* overlay on the video (overview) or a slim card under it (split pages), placed by CSS */}
          <div className="twin-side">
            <SelectedCard selection={selection} state={state} data={data} send={send} />
            {!selection?.path && hint && <p className="twin-hint">{hint}</p>}
          </div>
        </div>
      </div>
    </section>
  );
}
