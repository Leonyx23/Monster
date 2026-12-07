// Zählt Liegestütze aus einer Folge von Messungen (siehe angles.js → measure).
// oben (Ellbogen ≥ 150°) → unten (≤ 95°) → oben = 1 Wiederholung,
// nur bei gerader Körperlinie (≥ 150°), flachem Rumpf (≤ 45°) und Dauer ≥ 0,5 s.

export const UP_ANGLE = 150;
export const DOWN_ANGLE = 95;
export const PERFECT_ANGLE = 80;
export const MIN_BODY_LINE = 150;
export const PERFECT_BODY_LINE = 165;
export const MAX_TORSO_TILT = 45;
export const MIN_REP_MS = 500;
export const MAX_DROPOUT_MS = 1000;
const HINT_DROPOUT_MS = 500;
const SMOOTH = 3;

// Frontansicht: Anteil des Schulter-Hand-Abstands der oberen Position, 0.85 → 150°, 0.45 → 95° (linear).
export const MIN_TOP_DROP = 0.9;
const TOP_DECAY = 0.998;
export const frontElbow = (q) => DOWN_ANGLE + ((q - 0.45) * (UP_ANGLE - DOWN_ANGLE)) / 0.4;

export const HINTS = {
  deeper: 'Tiefer',
  hips: 'Hüfte gerade',
  body: 'Körper und Hände ins Bild',
};

export function createRepCounter() {
  let buf = [];           // letzte gültige Messungen zum Glätten
  let inRep = false;      // Ellbogen hat 150° nach unten verlassen
  let reachedBottom = false;
  let repStart = 0;
  let minElbow = 180;
  let worstBody = 180;
  let lostSince = null;
  let hint = null;
  let hintUntil = 0;
  let depth = 0;
  let topDrop = MIN_TOP_DROP;

  const setHint = (h, t, ms = 1500) => { hint = h; hintUntil = t + ms; };
  const cancelRep = () => { inRep = false; reachedBottom = false; minElbow = 180; worstBody = 180; };

  const api = {
    get depth() { return depth; },
    get phase() { return inRep ? 'down' : 'up'; },
    get hint() { return hint; },

    reset() { buf = []; cancelRep(); lostSince = null; depth = 0; hint = null; topDrop = MIN_TOP_DROP; },

    /** @returns {{perfect:boolean, durationMs:number}|null} */
    update(frame, t) {
      if (hint && t > hintUntil && hint !== HINTS.body) hint = null;

      if (!frame || !frame.ok) {
        if (lostSince === null) lostSince = t;
        const lost = t - lostSince;
        if (lost > HINT_DROPOUT_MS) setHint(HINTS.body, t, 400);
        if (lost > MAX_DROPOUT_MS) { cancelRep(); buf = []; depth = 0; }
        return null;
      }
      lostSince = null;
      if (hint === HINTS.body) hint = null;

      if (frame.side === 'front') {
        // Obere Position = größter Abstand Schulter→Hand; vergisst langsam, nur solange keine Wiederholung läuft.
        topDrop = inRep ? Math.max(topDrop, frame.drop) : Math.max(frame.drop, topDrop * TOP_DECAY, MIN_TOP_DROP);
        frame = { ...frame, elbow: frontElbow(frame.drop / topDrop) };
      }

      buf.push(frame);
      if (buf.length > SMOOTH) buf.shift();
      const avg = (k) => buf.reduce((s, f) => s + f[k], 0) / buf.length;
      const elbow = avg('elbow'), bodyLine = avg('bodyLine'), tilt = avg('torsoTilt');

      depth = Math.max(0, Math.min(1, (UP_ANGLE - elbow) / (UP_ANGLE - 90)));

      if (tilt > MAX_TORSO_TILT) { cancelRep(); return null; } // steht/kniet nicht in Liegestütz-Position

      if (!inRep) {
        if (elbow < UP_ANGLE) {
          inRep = true; reachedBottom = false; repStart = t; minElbow = elbow; worstBody = bodyLine;
        } else if (bodyLine < MIN_BODY_LINE) {
          setHint(HINTS.hips, t);
        }
        return null;
      }

      minElbow = Math.min(minElbow, elbow);
      worstBody = Math.min(worstBody, bodyLine);
      if (elbow <= DOWN_ANGLE) reachedBottom = true;
      if (bodyLine < MIN_BODY_LINE) setHint(HINTS.hips, t);

      if (elbow < UP_ANGLE) return null;

      // zurück oben: auswerten
      const duration = t - repStart;
      const ok = reachedBottom && worstBody >= MIN_BODY_LINE && duration >= MIN_REP_MS;
      const result = ok
        ? { perfect: minElbow <= PERFECT_ANGLE && worstBody >= PERFECT_BODY_LINE, durationMs: duration }
        : null;
      if (!reachedBottom && minElbow < 135) setHint(HINTS.deeper, t);
      cancelRep();
      return result;
    },
  };
  return api;
}
