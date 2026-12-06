import { FilesetResolver, PoseLandmarker } from '../../vendor/mediapipe/vision_bundle.mjs';

const BASE = new URL('../../vendor/mediapipe/', import.meta.url).href;

/**
 * Lädt MediaPipe Pose Landmarker (lite) aus dem eigenen Ordner.
 * GPU wenn möglich, sonst CPU.
 * @returns {Promise<{detect(video: HTMLVideoElement, tMs: number): Array|null, delegate: string, close(): void}>}
 */
export async function createDetector() {
  const fileset = await FilesetResolver.forVisionTasks(BASE + 'wasm');
  const make = (delegate) =>
    PoseLandmarker.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: BASE + 'pose_landmarker_lite.task', delegate },
      runningMode: 'VIDEO',
      numPoses: 1,
      minPoseDetectionConfidence: 0.5,
      minPosePresenceConfidence: 0.5,
      minTrackingConfidence: 0.5,
    });

  let landmarker, delegate = 'GPU';
  try {
    landmarker = await make('GPU');
  } catch (e) {
    console.warn('GPU nicht verfügbar, nutze CPU', e);
    delegate = 'CPU';
    landmarker = await make('CPU');
  }

  let lastT = -1;
  return {
    delegate,
    detect(video, tMs) {
      if (!video.videoWidth || video.readyState < 2) return null;
      const t = Math.max(Math.round(tMs), lastT + 1); // Zeitstempel müssen streng steigen
      lastT = t;
      const r = landmarker.detectForVideo(video, t);
      return r?.landmarks?.[0] ?? null;
    },
    close() { landmarker.close(); },
  };
}
