import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRepCounter, HINTS } from '../js/pose/repCounter.js';

const FPS = 30;
const DT = 1000 / FPS;

const F = (elbow, { bodyLine = 172, torsoTilt = 10 } = {}) => ({ ok: true, elbow, bodyLine, torsoTilt });
const LOST = { ok: false, reason: 'body' };

/**
 * Spielt eine Folge ab. steps: Array von [frame, dauerInMs].
 * Liefert Events und alle Hinweise, die unterwegs angezeigt wurden.
 */
function run(steps, counter = createRepCounter()) {
  let t = 0;
  const events = [];
  const hints = new Set();
  for (const [frame, ms] of steps) {
    const n = Math.max(1, Math.round(ms / DT));
    for (let i = 0; i < n; i++) {
      const e = counter.update(frame, t);
      if (e) events.push(e);
      if (counter.hint) hints.add(counter.hint);
      t += DT;
    }
  }
  return { events, hints, counter };
}

/** eine Wiederholung: oben → runter auf `bottom` → oben, Gesamtdauer `ms` */
const rep = (bottom = 85, ms = 1200, opts = {}) => [
  [F(165, opts), ms * 0.2],
  [F(130, opts), ms * 0.15],
  [F(bottom, opts), ms * 0.3],
  [F(130, opts), ms * 0.15],
  [F(165, opts), ms * 0.2],
];
const START = [[F(168), 500]];

test('saubere Wiederholung zählt einmal', () => {
  const { events } = run([...START, ...rep()]);
  assert.equal(events.length, 1);
  assert.equal(events[0].perfect, false);
  assert.ok(events[0].durationMs >= 500);
});

test('halbe Wiederholung zählt nicht und sagt "Tiefer!"', () => {
  const { events, hints } = run([...START, ...rep(110)]);
  assert.equal(events.length, 0);
  assert.ok(hints.has(HINTS.deeper));
});

test('durchhängende Hüfte zählt nicht und sagt "Hüfte gerade!"', () => {
  const { events, hints } = run([...START, ...rep(85, 1200, { bodyLine: 130 })]);
  assert.equal(events.length, 0);
  assert.ok(hints.has(HINTS.hips));
});

test('im Stehen (Rumpf senkrecht) zählt nichts', () => {
  const { events } = run([[F(168, { torsoTilt: 80 }), 500], ...rep(85, 1200, { torsoTilt: 80 })]);
  assert.equal(events.length, 0);
});

test('zu schnell (0,3 s) zählt nicht', () => {
  const { events } = run([...START, ...rep(85, 300)]);
  assert.equal(events.length, 0);
});

test('langsam (3 s) zählt', () => {
  const { events } = run([...START, ...rep(85, 3000)]);
  assert.equal(events.length, 1);
});

test('kurzer Aussetzer (0,33 s) unten bricht nicht ab', () => {
  const { events } = run([
    ...START,
    [F(165), 240], [F(130), 180], [F(85), 300],
    [LOST, 330],
    [F(85), 120], [F(130), 180], [F(165), 300],
  ]);
  assert.equal(events.length, 1);
});

test('langer Aussetzer (> 1 s) verwirft die Wiederholung', () => {
  const { events, hints } = run([
    ...START,
    [F(165), 240], [F(130), 180], [F(85), 300],
    [LOST, 1300],
    [F(130), 180], [F(165), 300],
  ]);
  assert.equal(events.length, 0);
  assert.ok(hints.has(HINTS.body));
});

test('Volltreffer: tief und gerade', () => {
  const { events } = run([...START, ...rep(75, 1200, { bodyLine: 170 })]);
  assert.equal(events.length, 1);
  assert.equal(events[0].perfect, true);
});

test('tief, aber Körperlinie nur 155° → zählt, kein Volltreffer', () => {
  const { events } = run([...START, ...rep(75, 1200, { bodyLine: 155 })]);
  assert.equal(events.length, 1);
  assert.equal(events[0].perfect, false);
});

test('10 Wiederholungen hintereinander → genau 10', () => {
  const steps = [...START];
  for (let i = 0; i < 10; i++) steps.push(...rep());
  assert.equal(run(steps).events.length, 10);
});

test('Tiefe 0..1 und Phase', () => {
  const c = createRepCounter();
  run([...START], c);
  assert.equal(c.depth, 0);
  assert.equal(c.phase, 'up');
  run([[F(120), 300]], c);
  assert.ok(c.depth > 0.4 && c.depth < 0.6, `Tiefe ${c.depth}`);
  assert.equal(c.phase, 'down');
  run([[F(60), 300]], c);
  assert.equal(c.depth, 1);
});

test('reset verwirft laufende Wiederholung', () => {
  const c = createRepCounter();
  run([...START, [F(165), 240], [F(130), 180], [F(85), 300]], c);
  c.reset();
  const { events } = run([[F(130), 180], [F(165), 300]], c);
  assert.equal(events.length, 0);
});
