// MediaPipe-Pose-Indizes (33 Punkte)
export const LM = {
  left: { shoulder: 11, elbow: 13, wrist: 15, hip: 23, knee: 25, ankle: 27 },
  right: { shoulder: 12, elbow: 14, wrist: 16, hip: 24, knee: 26, ankle: 28 },
};

// Liegende Körper bekommen von MediaPipe oft niedrigere Sichtbarkeitswerte, 0.5 war zu streng.
const MIN_VIS = 0.35;

/** Winkel bei b in Grad (0..180). */
export function angleDeg(a, b, c) {
  const v1x = a.x - b.x, v1y = a.y - b.y;
  const v2x = c.x - b.x, v2y = c.y - b.y;
  const n = Math.hypot(v1x, v1y) * Math.hypot(v2x, v2y);
  if (n === 0) return 180;
  const cos = Math.max(-1, Math.min(1, (v1x * v2x + v1y * v2y) / n));
  return (Math.acos(cos) * 180) / Math.PI;
}

const vis = (p) => (p && typeof p.visibility === 'number' ? p.visibility : 0);

/**
 * Misst die Liegestütz-Größen aus einem Pose-Ergebnis.
 * @param landmarks 33 Punkte {x,y,visibility}, x/y normiert 0..1
 * @param aspect Bildbreite / Bildhöhe (damit Winkel im Pixelraum stimmen)
 * @returns {{ok:boolean, reason?:'body'|'arms', side?:'left'|'right', elbow?:number, bodyLine?:number, torsoTilt?:number}}
 */
export function measure(landmarks, aspect = 1) {
  if (!Array.isArray(landmarks) || landmarks.length < 29) return { ok: false, reason: 'body' };
  const armVis = (S) => vis(landmarks[S.shoulder]) + vis(landmarks[S.elbow]) + vis(landmarks[S.wrist]);
  const side = armVis(LM.right) > armVis(LM.left) ? 'right' : 'left';
  const S = LM[side];
  const p = (i) => ({ x: landmarks[i].x * aspect, y: landmarks[i].y });

  if ([S.shoulder, S.elbow, S.wrist].some((i) => vis(landmarks[i]) < MIN_VIS)) return { ok: false, reason: 'arms', side };
  if (vis(landmarks[S.hip]) < MIN_VIS) return { ok: false, reason: 'body', side };
  const foot = vis(landmarks[S.ankle]) >= MIN_VIS ? S.ankle : vis(landmarks[S.knee]) >= MIN_VIS ? S.knee : null;
  if (foot === null) return { ok: false, reason: 'body', side };

  const shoulder = p(S.shoulder), hip = p(S.hip);
  const elbow = angleDeg(shoulder, p(S.elbow), p(S.wrist));
  const bodyLine = angleDeg(shoulder, hip, p(foot));
  const torsoTilt = (Math.atan2(Math.abs(hip.y - shoulder.y), Math.abs(hip.x - shoulder.x)) * 180) / Math.PI;
  return { ok: true, side, elbow, bodyLine, torsoTilt };
}
