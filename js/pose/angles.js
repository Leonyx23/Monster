// MediaPipe-Pose-Indizes (33 Punkte)
export const LM = {
  left: { shoulder: 11, elbow: 13, wrist: 15, hip: 23, knee: 25, ankle: 27 },
  right: { shoulder: 12, elbow: 14, wrist: 16, hip: 24, knee: 26, ankle: 28 },
};

// Liegende Körper bekommen von MediaPipe oft niedrigere Sichtbarkeitswerte, 0.5 war zu streng.
const MIN_VIS = 0.35;
// Beine für die Steh-Erkennung von vorn nur, wenn MediaPipe sie wirklich sieht (geratene Beine haben wenig Sichtbarkeit).
const LEG_VIS = 0.5;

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
 * Handy vor dem Kopf, Blick von vorn: beide Schultern breit im Bild, mindestens eine Hand sichtbar.
 * Gemessen wird, wie weit die Schultern über den Händen stehen (in Schulterbreiten): `drop`.
 * Der Zähler rechnet das relativ zur eigenen oberen Position in einen Ellbogen-Ersatzwinkel um.
 * Ellbogen sind unten oft vom Kopf verdeckt und werden nur für die Front/Seite-Unterscheidung genutzt.
 * @returns {{ok:true, side:'front', drop:number, bodyLine:number, torsoTilt:number}|{ok:false, reason:'arms', side:'front'}|null}
 *   null = keine Frontansicht
 */
function measureFront(landmarks, p) {
  const seen = (i) => vis(landmarks[i]) >= MIN_VIS;
  if (!seen(LM.left.shoulder) || !seen(LM.right.shoulder)) return null;
  const ls = p(LM.left.shoulder), rs = p(LM.right.shoulder);
  const width = Math.hypot(ls.x - rs.x, ls.y - rs.y);
  if (width === 0) return null;
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const sides = [[LM.left, ls], [LM.right, rs]];
  const upperArms = sides.filter(([S]) => seen(S.elbow)).map(([S, sh]) => dist(sh, p(S.elbow)));
  const wrists = sides.filter(([S]) => seen(S.wrist));
  // Von der Seite liegen die Schultern fast übereinander, von vorn ist die Schulterbreite größer als der halbe Oberarm.
  if (upperArms.length) {
    if (width < 0.6 * Math.max(...upperArms)) return null;
  } else if (wrists.length) {
    if (width < 0.35 * Math.max(...wrists.map(([S, sh]) => dist(sh, p(S.wrist))))) return null;
  } else {
    return null;
  }
  // Frontansicht, aber gerade keine Hand erkannt: kurze Lücke statt Seitenmessung (die wäre von vorn Unsinn).
  if (!wrists.length) return { ok: false, reason: 'arms', side: 'front' };

  const shoulderY = (ls.y + rs.y) / 2;
  const wristY = wrists.reduce((s, [S]) => s + p(S.wrist).y, 0) / wrists.length;
  const drop = Math.max(0, (wristY - shoulderY) / width);
  // Stehen: Knie oder Füße klar sichtbar weit unter den Händen. Im Liegestütz von vorn liegen die Beine hinter
  // dem Körper und erscheinen höchstens auf Hand-Höhe. Hüften zählen hier nicht: MediaPipe rät verdeckte
  // Hüften gern wie bei einem stehenden Menschen unter die Schultern.
  const legs = [LM.left.knee, LM.right.knee, LM.left.ankle, LM.right.ankle]
    .filter((i) => vis(landmarks[i]) >= LEG_VIS && p(i).y - wristY > 0.5 * width);
  return { ok: true, side: 'front', drop, bodyLine: 180, torsoTilt: legs.length ? 90 : 0 };
}
