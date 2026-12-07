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
  const p = (i) => ({ x: landmarks[i].x * aspect, y: landmarks[i].y });
  const front = measureFront(landmarks, p);
  if (front) return front;
  const armVis = (S) => vis(landmarks[S.shoulder]) + vis(landmarks[S.elbow]) + vis(landmarks[S.wrist]);
  const side = armVis(LM.right) > armVis(LM.left) ? 'right' : 'left';
  const S = LM[side];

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

/**
 * Handy vor dem Kopf, Blick von vorn: beide Arme sichtbar und Schultern breit im Bild.
 * Gemessen wird, wie weit die Schultern über den Händen stehen (in Schulterbreiten): `drop`.
 * Der Zähler rechnet das relativ zur eigenen oberen Position in einen Ellbogen-Ersatzwinkel um.
 * @returns {{ok:true, side:'front', drop:number, bodyLine:number, torsoTilt:number}|null} null = keine Frontansicht
 */
function measureFront(landmarks, p) {
  const pts = [LM.left, LM.right].flatMap((S) => [S.shoulder, S.elbow, S.wrist]);
  if (pts.some((i) => vis(landmarks[i]) < MIN_VIS)) return null;
  const ls = p(LM.left.shoulder), rs = p(LM.right.shoulder);
  const width = Math.hypot(ls.x - rs.x, ls.y - rs.y);
  const upperArm = Math.max(
    Math.hypot(ls.x - p(LM.left.elbow).x, ls.y - p(LM.left.elbow).y),
    Math.hypot(rs.x - p(LM.right.elbow).x, rs.y - p(LM.right.elbow).y),
  );
  // Von der Seite liegen die Schultern fast übereinander, von vorn ist die Schulterbreite größer als der halbe Oberarm.
  if (width === 0 || width < 0.6 * upperArm) return null;
  const shoulderY = (ls.y + rs.y) / 2;
  const wristY = (p(LM.left.wrist).y + p(LM.right.wrist).y) / 2;
  const drop = Math.max(0, (wristY - shoulderY) / width);
  // Steht jemand, hängt die Hüfte weit unter den Schultern; im Liegestütz von vorn ist sie verdeckt oder auf Schulterhöhe.
  const hips = [LM.left.hip, LM.right.hip].filter((i) => vis(landmarks[i]) >= MIN_VIS);
  const hipBelow = hips.length ? hips.reduce((s, i) => s + p(i).y, 0) / hips.length - shoulderY : 0;
  return { ok: true, side: 'front', drop, bodyLine: 180, torsoTilt: hipBelow / width > 1 ? 90 : 0 };
}
