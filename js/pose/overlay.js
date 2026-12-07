import { LM } from './angles.js';

const CHAIN = (S) => [
  [S.shoulder, S.elbow], [S.elbow, S.wrist],
  [S.shoulder, S.hip], [S.hip, S.knee], [S.knee, S.ankle],
];

/**
 * Zeichnet das Skelett der gemessenen Körperseite über das Kamerabild.
 * Der Canvas hat dieselbe Pixelgröße wie das Video; Spiegelung macht CSS (transform) für Video und Canvas gemeinsam.
 */
export function drawOverlay(ctx, landmarks, { side = 'left', ok = true } = {}) {
  const { width: w, height: h } = ctx.canvas;
  ctx.clearRect(0, 0, w, h);
  if (!landmarks) return;
  const front = side === 'front';
  const S = LM[side] ?? LM.left;
  const L = LM.left, R = LM.right;
  const lines = front
    ? [[L.shoulder, R.shoulder], [L.shoulder, L.elbow], [L.elbow, L.wrist], [R.shoulder, R.elbow], [R.elbow, R.wrist]]
    : CHAIN(S);
  const dots = front ? [L.shoulder, L.elbow, L.wrist, R.shoulder, R.elbow, R.wrist] : Object.values(S);
  const color = ok ? '#74b86a' : '#d4483a';
  ctx.lineCap = 'round';
  ctx.lineWidth = Math.max(4, w / 100);
  ctx.strokeStyle = color;
  ctx.shadowColor = 'rgba(0,0,0,.6)';
  ctx.shadowBlur = 6;
  for (const [a, b] of lines) {
    const p = landmarks[a], q = landmarks[b];
    if (!p || !q || (p.visibility ?? 1) < 0.3 || (q.visibility ?? 1) < 0.3) continue;
    ctx.beginPath();
    ctx.moveTo(p.x * w, p.y * h);
    ctx.lineTo(q.x * w, q.y * h);
    ctx.stroke();
  }
  ctx.fillStyle = '#fff';
  for (const i of dots) {
    const p = landmarks[i];
    if (!p || (p.visibility ?? 1) < 0.3) continue;
    ctx.beginPath();
    ctx.arc(p.x * w, p.y * h, Math.max(5, w / 80), 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.shadowBlur = 0;
}
