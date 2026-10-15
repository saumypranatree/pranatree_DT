/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Cloud build (deploy/aws/scripts/package_release.sh): signalling through the page's https origin. */
  readonly VITE_TWIN_SIGNALING_PORT?: string;
  readonly VITE_TWIN_SIGNALING_PATH?: string;
  /** 1080 = request a 1920 x 1080 stream (default 720). */
  readonly VITE_TWIN_STREAM_HEIGHT?: string;
}
