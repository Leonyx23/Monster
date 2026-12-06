import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formatNumber, formatDamage } from '../js/game/format.js';

test('Schaden zeigt Nachkommastellen, damit Upgrades sichtbar sind', () => {
  assert.equal(formatDamage(1), '1');
  assert.equal(formatDamage(1.15), '1,15');
  assert.equal(formatDamage(1.3225), '1,32');
  assert.equal(formatDamage(5.75), '5,75');
  assert.equal(formatDamage(34.5), '34,5');
  assert.equal(formatDamage(230.4), '230');
  assert.equal(formatDamage(1400), '1,4 K');
});

test('kleine Zahlen als Ganzzahl', () => {
  assert.equal(formatNumber(0), '0');
  assert.equal(formatNumber(7.6), '7');
  assert.equal(formatNumber(999), '999');
});

test('Abkürzungen mit Dezimalkomma', () => {
  assert.equal(formatNumber(1300), '1,3 K');
  assert.equal(formatNumber(12_500), '12,5 K');
  assert.equal(formatNumber(2_990_000), '2,99 M');
  assert.equal(formatNumber(3e9), '3 Mrd');
  assert.equal(formatNumber(4.5e12), '4,5 Bio');
});

test('sehr große Zahlen bleiben lesbar, nie NaN/Infinity', () => {
  assert.match(formatNumber(1e30), /^\d/);
  for (const n of [1e15, 1e18, 1e30, 1e300, Infinity, NaN, -5]) {
    const s = formatNumber(n);
    assert.ok(s.length > 0 && !/NaN|Infinity/.test(s), `${n} -> ${s}`);
  }
});
