import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cameraErrorMessage } from '../js/pose/camera.js';

test('Kamera verweigert → Hinweis auf iPhone-Einstellungen', () => {
  assert.match(cameraErrorMessage({ name: 'NotAllowedError' }), /Einstellungen.*Safari.*Kamera/s);
});

test('keine Kamera', () => {
  assert.match(cameraErrorMessage({ name: 'NotFoundError' }), /keine Kamera/i);
  assert.match(cameraErrorMessage({ name: 'OverconstrainedError' }), /keine Kamera|nicht gefunden/i);
});

test('Kamera belegt', () => {
  assert.match(cameraErrorMessage({ name: 'NotReadableError' }), /anderen App/i);
});

test('kein https', () => {
  assert.match(cameraErrorMessage({ name: 'InsecureContext' }), /https/);
});

test('unbekannter Fehler liefert trotzdem eine Meldung', () => {
  assert.ok(cameraErrorMessage({ name: 'Irgendwas' }).length > 10);
  assert.ok(cameraErrorMessage(undefined).length > 10);
});
