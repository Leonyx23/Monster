// Ganze Kette measure → Zähler mit Bildpunkten, wie MediaPipe sie bei der Frontansicht liefert.
import test from 'node:test';
import assert from 'node:assert/strict';
import { measure, LM } from '../js/pose/angles.js';
import { createRepCounter } from '../js/pose/repCounter.js';

// Handy hochkant (480×640): Schulterbreite 0,3 der Bildbreite = 0,225 der Bildhöhe.
const ASPECT = 3 / 4;
const W = 0.3 * ASPECT; // Schulterbreite in Bildhöhen
const WRIST_Y = 0.75;

/**
 * Liegestütz von vorn. Hüften und Beine sind hinter dem Oberkörper verdeckt;
 * MediaPipe rät sie trotzdem (wie bei einem stehenden Menschen) unter die Schultern.
 */
function pushupFrame(drop, { hide = [] } = {}) {
  const lm = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.1 }));
  const put = (i, x, y, visibility = 0.9) => { lm[i] = { x, y, visibility }; };
  const sy = WRIST_Y - drop * W;
  put(LM.left.shoulder, 0.35, sy); put(LM.right.shoulder, 0.65, sy);
  put(LM.left.elbow, 0.28, (sy + WRIST_Y) / 2); put(LM.right.elbow, 0.72, (sy + WRIST_Y) / 2);
  put(LM.left.wrist, 0.33, WRIST_Y); put(LM.right.wrist, 0.67, WRIST_Y);
  // geratene Hüften: 1,3 Schulterbreiten unter den Schultern, mittlere Sicherheit
  put(LM.left.hip, 0.4, sy + 1.3 * W, 0.6); put(LM.right.hip, 0.6, sy + 1.3 * W, 0.6);
  put(LM.left.knee, 0.4, sy + 2.5 * W, 0.2); put(LM.right.knee, 0.6, sy + 2.5 * W, 0.2);
  for (const i of hide) lm[i] = { ...lm[i], visibility: 0.1 };
  return lm;
}

/** Stehender Mensch von vorn, Beine gut sichtbar. drop = Hände unter den Schultern. */
function standingFrame(drop) {
  const lm = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, visibility: 0.1 }));
  const put = (i, x, y, visibility = 0.9) => { lm[i] = { x, y, visibility }; };
  const sy = 0.2, w = 0.2 * ASPECT;
  put(LM.left.shoulder, 0.4, sy); put(LM.right.shoulder, 0.6, sy);
  put(LM.left.elbow, 0.37, sy + Math.min(drop, 0.8) * w); put(LM.right.elbow, 0.63, sy + Math.min(drop, 0.8) * w);
  put(LM.left.wrist, 0.38, sy + drop * w); put(LM.right.wrist, 0.62, sy + drop * w);
  put(LM.left.hip, 0.43, sy + 1.4 * w); put(LM.right.hip, 0.57, sy + 1.4 * w);
  put(LM.left.knee, 0.43, sy + 2.6 * w); put(LM.right.knee, 0.57, sy + 2.6 * w);
  put(LM.left.ankle, 0.43, sy + 3.8 * w, 0.7); put(LM.right.ankle, 0.57, sy + 3.8 * w, 0.7);
  return lm;
}

/** 30 Bilder/s, drop-Verlauf als [drop, ms]-Abschnitte (linear dazwischen). */
function play(frames, counter = createRepCounter()) {
  let t = 0;
  const events = [];
  for (const lm of frames) {
    const ev = counter.update(measure(lm, ASPECT), t);
    if (ev) events.push(ev);
    t += 33;
  }
  return events;
}

function pushups(n, make = pushupFrame, { top = 1.4, bottom = 0.35, hideAtBottom = [] } = {}) {
  const frames = [];
  for (let k = 0; k < 15; k++) frames.push(make(top));
  for (let r = 0; r < n; r++) {
    for (let k = 0; k <= 20; k++) {
      const d = top + (bottom - top) * Math.sin((Math.PI * k) / 20);
      frames.push(make(d, { hide: d < 0.7 ? hideAtBottom : [] }));
    }
    for (let k = 0; k < 10; k++) frames.push(make(top));
  }
  return frames;
}

test('Frontansicht echt: geratene Hüften unter den Schultern verhindern das Zählen nicht', () => {
  assert.equal(play(pushups(3)).length, 3);
});

test('Frontansicht echt: unten verdeckter Ellbogen bricht den Liegestütz nicht ab', () => {
  const events = play(pushups(3, pushupFrame, { hideAtBottom: [LM.left.elbow] }));
  assert.equal(events.length, 3);
});

test('Frontansicht echt: unten eine verdeckte Hand zählt trotzdem', () => {
  const events = play(pushups(3, pushupFrame, { hideAtBottom: [LM.right.wrist] }));
  assert.equal(events.length, 3);
});

test('Stehend von vorn: Hände zu den Schultern heben zählt nicht', () => {
  const events = play(pushups(3, standingFrame, { top: 1.5, bottom: 0.1 }));
  assert.equal(events.length, 0);
});
