import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createState, loadState, saveState, applyRep, endSet, buyWeapon, upgradeWeapon, equip, SAVE_KEY,
} from '../js/game/state.js';
import { weaponDamage, upgradeCost, monsterHp } from '../js/game/balance.js';

const now = new Date('2026-12-06T10:00:00');
const fakeStorage = (init = {}) => {
  const m = new Map(Object.entries(init));
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), _m: m };
};

test('Startzustand', () => {
  const s = createState(now);
  assert.equal(s.stage, 1);
  assert.equal(s.monsterHp, monsterHp(1));
  assert.equal(s.gold, 0);
  assert.deepEqual(s.weapons, { knueppel: 0 });
  assert.equal(s.equipped, 'knueppel');
  assert.equal(s.stats.todayDate, '2026-12-06');
});

test('5 Liegestütze besiegen das erste Monster', () => {
  const s = createState(now);
  let last;
  for (let i = 0; i < 5; i++) last = applyRep(s, { perfect: false, now });
  assert.equal(last.killed, true);
  assert.equal(s.stage, 2);
  assert.ok(s.gold > 0);
  assert.equal(s.monsterHp, monsterHp(2));
  assert.equal(s.stats.total, 5);
  assert.equal(s.stats.today, 5);
  assert.equal(s.stats.currentSet, 5);
});

test('Volltreffer macht ×1,5 Schaden und wird gezählt', () => {
  const s = createState(now);
  const r = applyRep(s, { perfect: true, now });
  assert.equal(r.damage, 1.5 * weaponDamage('knueppel', 0));
  assert.equal(s.stats.perfect, 1);
});

test('Überschuss-Schaden tötet nur ein Monster', () => {
  const s = createState(now);
  s.weapons.klinge = 0; s.equipped = 'klinge';
  const r = applyRep(s, { perfect: false, now });
  assert.equal(r.killed, true);
  assert.equal(s.stage, 2);
});

test('Boss wird gemeldet', () => {
  const s = createState(now);
  s.stage = 10; s.monsterHp = 0.5;
  assert.equal(applyRep(s, { perfect: false, now }).boss, true);
});

test('Satz beenden setzt Bestwert', () => {
  const s = createState(now);
  for (let i = 0; i < 7; i++) applyRep(s, { perfect: false, now });
  endSet(s);
  assert.equal(s.stats.bestSet, 7);
  assert.equal(s.stats.currentSet, 0);
  for (let i = 0; i < 3; i++) applyRep(s, { perfect: false, now });
  endSet(s);
  assert.equal(s.stats.bestSet, 7);
});

test('Tageszähler beginnt am neuen Tag bei 0', () => {
  const s = createState(now);
  applyRep(s, { perfect: false, now });
  applyRep(s, { perfect: false, now: new Date('2026-12-07T08:00:00') });
  assert.equal(s.stats.today, 1);
  assert.equal(s.stats.todayDate, '2026-12-07');
  assert.equal(s.stats.total, 2);
});

test('Shop: kaufen, verbessern, ausrüsten', () => {
  const poor = createState(now);
  assert.equal(buyWeapon(poor, 'schwert'), false);
  const s = createState(now);
  s.gold = 1e9;
  assert.equal(buyWeapon(s, 'schwert'), true);
  assert.equal(s.weapons.schwert, 0);
  assert.equal(s.equipped, 'schwert', 'neue Waffe wird ausgerüstet');
  assert.equal(buyWeapon(s, 'schwert'), false, 'nicht doppelt kaufen');
  const before = s.gold;
  assert.equal(upgradeWeapon(s, 'schwert'), true);
  assert.equal(s.weapons.schwert, 1);
  assert.equal(before - s.gold, upgradeCost('schwert', 0));
  assert.equal(upgradeWeapon(s, 'hammer'), false, 'nicht besessen');
  assert.equal(equip(s, 'hammer'), false);
  assert.equal(equip(s, 'knueppel'), true);
  assert.equal(s.equipped, 'knueppel');
});

test('Speichern und Laden', () => {
  const st = fakeStorage();
  const s = createState(now);
  for (let i = 0; i < 6; i++) applyRep(s, { perfect: false, now });
  saveState(st, s);
  assert.deepEqual(loadState(st, now), s);
});

test('kaputter oder alter Speicherstand führt zu gültigem Stand', () => {
  for (const raw of ['{kaputt', 'null', '42', '{"version":0}', '{"version":1,"stage":"x","weapons":null}']) {
    const s = loadState(fakeStorage({ [SAVE_KEY]: raw }), now);
    assert.equal(typeof s.stage, 'number', raw);
    assert.ok(s.stage >= 1, raw);
    assert.ok(Number.isFinite(s.monsterHp) && s.monsterHp > 0, raw);
    assert.ok(s.weapons && s.weapons[s.equipped] !== undefined, raw);
  }
  const partial = loadState(fakeStorage({ [SAVE_KEY]: JSON.stringify({ version: 1, stage: 5, gold: 99 }) }), now);
  assert.equal(partial.stage, 5);
  assert.equal(partial.gold, 99);
  assert.equal(partial.equipped, 'knueppel');
  assert.equal(partial.monsterHp, monsterHp(5));
  assert.equal(loadState(fakeStorage(), now).stage, 1, 'leerer Speicher');
});

test('alter Spielstand ohne taunts lädt mit taunts = true', () => {
  const old = JSON.stringify({ version: 1, stage: 2, settings: { sound: false, camera: 'user' } });
  const s = loadState(fakeStorage({ [SAVE_KEY]: old }), now);
  assert.equal(s.settings.taunts, true);
  assert.equal(s.settings.sound, false);
});

test('Speicher wirft Fehler (z. B. privater Modus) → kein Absturz', () => {
  const broken = { getItem() { throw new Error('nope'); }, setItem() { throw new Error('nope'); } };
  assert.equal(loadState(broken, now).stage, 1);
  assert.doesNotThrow(() => saveState(broken, createState(now)));
});
