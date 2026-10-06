import { memo, type RefObject } from 'react';
import type { TwinStatus } from '../twin/types';

interface Props {
  videoRef: RefObject<HTMLVideoElement>;
  status: TwinStatus;
  detail: string | null;
  demo: boolean;
}

/**
 * The live twin. The <video> element is rendered once and never re-created (the stream client owns it);
 * overlays (demo placeholder, connecting, error) are siblings on top of it.
 */
export const TwinViewport = memo(function TwinViewport({ videoRef, status, detail, demo }: Props) {
  const failed = status === 'busy' || status === 'offline' || status === 'error';
  return (
    <div className="twin-frame">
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
      <div className="twin-corner">
        <span className="twin-corner-mark" /> 3D twin
      </div>
    </div>
  );
});
