import { test } from 'node:test';
import assert from 'node:assert/strict';
import { angleDeg, measure, LM } from '../js/pose/angles.js';

test('angleDeg', () => {
  assert.equal(Math.round(angleDeg({ x: 0, y: 1 }, { x: 0, y: 0 }, { x: 1, y: 0 })), 90);
  assert.equal(Math.round(angleDeg({ x: -1, y: 0 }, { x: 0, y: 0 }, { x: 1, y: 0 })), 180);
  assert.equal(Math.round(angleDeg({ x: 1, y: 1 }, { x: 0, y: 0 }, { x: 1, y: 0 })), 45);
});

/** Seitliche Liegestütz-Haltung (Bildkoordinaten 0..1, y nach unten), Körper rechts von der Hand. */
function plank({ elbowBent = false, side = 'left', vis = {} } = {}) {
  const lm = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.1 }));
  const S = side === 'left' ? LM.left : LM.right;
  const put = (i, x, y, v = 0.9) => { lm[i] = { x, y, visibility: v }; };
  put(S.shoulder, 0.3, elbowBent ? 0.62 : 0.5, vis.shoulder);
  put(S.elbow, elbowBent ? 0.38 : 0.3, elbowBent ? 0.66 : 0.6, vis.elbow);
  put(S.wrist, 0.3, 0.72, vis.wrist);
  put(S.hip, 0.6, elbowBent ? 0.64 : 0.56, vis.hip);
  put(S.knee, 0.75, elbowBent ? 0.66 : 0.6, vis.knee);
  put(S.ankle, 0.9, 0.68, vis.ankle);
  return lm;
}

test('measure: gerade Arme oben, gebeugt unten, flacher Rumpf', () => {
  const up = measure(plank());
  assert.equal(up.ok, true);
  assert.ok(up.elbow > 160, `oben ${up.elbow}`);
  assert.ok(up.bodyLine > 160, `Körperlinie ${up.bodyLine}`);
  assert.ok(up.torsoTilt < 20, `Neigung ${up.torsoTilt}`);
  const down = measure(plank({ elbowBent: true }));
  assert.ok(down.elbow < 100, `unten ${down.elbow}`);
});

test('measure: liegender Körper mit mittlerer Sichtbarkeit (0.4) zählt noch', () => {
  const v = { shoulder: 0.4, elbow: 0.4, wrist: 0.4, hip: 0.4, knee: 0.4, ankle: 0.1 };
  assert.equal(measure(plank({ vis: v })).ok, true);
  assert.equal(measure(plank({ vis: { ...v, hip: 0.2 } })).ok, false);
});

test('measure: wählt die besser sichtbare Körperseite', () => {
  const m = measure(plank({ side: 'right' }));
  assert.equal(m.ok, true);
  assert.equal(m.side, 'right');
});

test('measure: Knöchel unsichtbar → Knie wird genutzt', () => {
  const m = measure(plank({ vis: { ankle: 0.1 } }));
  assert.equal(m.ok, true);
  assert.ok(m.bodyLine > 150);
});

test('measure: Hüfte oder Arm unsichtbar → ok:false', () => {
  assert.deepEqual(
    [measure(plank({ vis: { hip: 0.1 } })).ok, measure(plank({ vis: { hip: 0.1 } })).reason],
    [false, 'body'],
  );
  const noArm = measure(plank({ vis: { elbow: 0.1, wrist: 0.1 } }));
  assert.equal(noArm.ok, false);
  assert.equal(noArm.reason, 'arms');
  assert.equal(measure(null).ok, false);
});

test('measure: Seitenverhältnis wird berücksichtigt', () => {
  // Ellbogen bei (0,0), Schulter oben (0,-0.25), Hand rechts-oben (0.25,-0.25 … in x normiert):
  // im 1:1-Bild 45°, im 2:1-Bild (x doppelt so breit) ~63°.
  const lm = plank();
  const S = LM.left;
  lm[S.elbow] = { x: 0.3, y: 0.5, visibility: 0.9 };
  lm[S.shoulder] = { x: 0.3, y: 0.25, visibility: 0.9 };
  lm[S.wrist] = { x: 0.55, y: 0.25, visibility: 0.9 };
  assert.equal(Math.round(measure(lm, 1).elbow), 45);
  assert.equal(Math.round(measure(lm, 2).elbow), 63);
});

/** Frontansicht: Handy vor dem Kopf. drop = Abstand Schulter→Hand in Schulterbreiten. */
function frontal({ drop = 1.4, hipY = null, kneeY = null } = {}) {
  const lm = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.1 }));
  const put = (i, x, y) => { lm[i] = { x, y, visibility: 0.9 }; };
  const w = 0.3, sy = 0.7 - drop * w;
  put(LM.left.shoulder, 0.35, sy); put(LM.right.shoulder, 0.65, sy);
  put(LM.left.elbow, 0.3, sy + drop * w * 0.5); put(LM.right.elbow, 0.7, sy + drop * w * 0.5);
  put(LM.left.wrist, 0.33, 0.7); put(LM.right.wrist, 0.67, 0.7);
  if (hipY !== null) { put(LM.left.hip, 0.4, hipY); put(LM.right.hip, 0.6, hipY); }
  if (kneeY !== null) { put(LM.left.knee, 0.4, kneeY); put(LM.right.knee, 0.6, kneeY); }
  return lm;
}

test('measure: Frontansicht erkannt, drop in Schulterbreiten', () => {
  const m = measure(frontal({ drop: 1.4 }));
  assert.equal(m.ok, true);
  assert.equal(m.side, 'front');
  assert.ok(Math.abs(m.drop - 1.4) < 0.01);
  assert.equal(m.torsoTilt, 0);
  assert.ok(Math.abs(measure(frontal({ drop: 0.4 })).drop - 0.4) < 0.01);
});

test('measure: Frontansicht, stehend (Knie gut sichtbar weit unter den Händen) → torsoTilt 90', () => {
  const lm = frontal({ drop: 1.4, hipY: 0.95, kneeY: 0.98 });
  assert.equal(measure(lm).torsoTilt, 90);
});

test('measure: Frontansicht, geratene Hüfte unter den Schultern bricht den Liegestütz nicht ab', () => {
  const lm = frontal({ drop: 1.4, hipY: 0.95 });
  assert.equal(measure(lm).torsoTilt, 0);
});

test('measure: seitliche Haltung bleibt Seitenmessung, auch wenn der zweite Arm sichtbar ist', () => {
  const lm = plank();
  [LM.right.shoulder, LM.right.elbow, LM.right.wrist].forEach((i, k) => {
    lm[i] = { ...lm[[LM.left.shoulder, LM.left.elbow, LM.left.wrist][k]], visibility: 0.9 };
    lm[i].x += 0.02;
  });
  assert.notEqual(measure(lm).side, 'front');
});
