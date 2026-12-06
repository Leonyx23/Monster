import { test } from 'node:test';
import assert from 'node:assert/strict';
import { statSync, existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');

const VENDOR = [
  'vendor/three/three.module.js',
  'vendor/three/three.core.js',
  'vendor/three/addons/loaders/GLTFLoader.js',
  'vendor/three/addons/utils/BufferGeometryUtils.js',
  'vendor/three/addons/utils/SkeletonUtils.js',
  'vendor/mediapipe/vision_bundle.mjs',
  'vendor/mediapipe/wasm/vision_wasm_internal.js',
  'vendor/mediapipe/wasm/vision_wasm_internal.wasm',
  'vendor/mediapipe/pose_landmarker_lite.task',
];

test('alle Vendor-Dateien sind vorhanden und nicht leer', () => {
  for (const f of VENDOR) {
    const p = join(root, f);
    assert.ok(existsSync(p), `fehlt: ${f}`);
    assert.ok(statSync(p).size > 0, `leer: ${f}`);
  }
});

const MODELS = ['schleim', 'pilzgolem', 'steintroll', 'glutkaefer', 'moorkroete', 'eisgeist', 'schattendrache', 'schmiedegolem'];

test('Monster-Modelle existieren und sind kleiner als 1 MB', { skip: !existsSync(join(root, 'models/schleim.glb')) && 'Modelle noch nicht gebaut' }, () => {
  for (const m of MODELS) {
    const p = join(root, `models/${m}.glb`);
    assert.ok(existsSync(p), `fehlt: ${m}.glb`);
    assert.ok(statSync(p).size < 1024 * 1024, `${m}.glb ist größer als 1 MB`);
  }
});

test('jede Datei in der Offline-Liste von sw.js existiert', { skip: !existsSync(join(root, 'sw.js')) && 'sw.js noch nicht gebaut' }, () => {
  const src = readFileSync(join(root, 'sw.js'), 'utf8');
  const list = src.match(/const FILES = \[([\s\S]*?)\];/);
  assert.ok(list, 'FILES-Liste in sw.js nicht gefunden');
  const files = [...list[1].matchAll(/'([^']+)'/g)].map((m) => m[1]);
  assert.ok(files.length > 10);
  for (const f of files) {
    const rel = f === './' ? 'index.html' : f.replace(/^\.\//, '');
    assert.ok(existsSync(join(root, rel)), `sw.js listet fehlende Datei: ${f}`);
  }
});
