import type { RefObject } from 'react';
import type { DetectionsMsg, DtData, TwinCommand, TwinSelection, TwinState, TwinStatus } from '../twin/types';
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
  /** Show the "Empty space detection" button (Shelves page only). */
  emptySpace?: boolean;
  /** Hide the detection boxes at once (the camera is being moved). */
  boxesHidden?: boolean;
  /** The user moved the view in the video (drag / wheel / keys). */
  onCameraInput?: () => void;
  /** Person boxes of the CCTV camera views (people detection). */
  subscribeDetections?: (cb: (msg: DetectionsMsg | null) => void) => () => void;
  tall?: boolean;
  /** undefined = no toggle on this page (the overview already fills the space). */
  onToggleTall?: () => void;
}

/**
 * The ONE live twin of the app (video + toolbar + selected card). App renders it at a fixed place in the tree on
 * every page; pages only move / resize it with CSS, so the <video> and the stream are never re-created.
 */
export function TwinPanel({ videoRef, status, detail, demo, state, selection, data, send, hint, emptySpace, boxesHidden, onCameraInput, subscribeDetections, tall, onToggleTall }: Props) {
  return (
    <section className="twin-panel" aria-label="Live digital twin">
      <div className="twin-stage">
        <div className="twin-box">
          <TwinViewport
            videoRef={videoRef}
            status={status}
            detail={detail}
            demo={demo}
            boxes={emptySpace && !boxesHidden && state?.gaps?.view?.visible ? state.gaps.view.boxes : undefined}
            onCameraInput={onCameraInput}
            subscribeDetections={subscribeDetections}
            peopleOn={!!state?.people?.on}
          />
          {onToggleTall && (
            <button
              type="button"
              className="twin-size-btn"
              onClick={onToggleTall}
              aria-pressed={!!tall}
              title={tall ? 'Back to the normal screen (whole 16:9 picture)' : 'Full screen: the twin fills the whole right side (the sides of the picture are cropped)'}
            >
              {tall ? '⤡ Normal screen' : '⤢ Full screen'}
            </button>
          )}
          <TwinToolbar state={state} selection={selection} send={send} emptySpace={!!emptySpace} />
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
