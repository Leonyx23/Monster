import { monsterFor, monsterHp, isBoss, ebeneFor, EBENEN } from './game/balance.js';
import { createTaunts } from './fx/taunts.js';
import { loadState, saveState, createState, applyRep, endSet, buyWeapon, upgradeWeapon, equip } from './game/state.js';
import { measure } from './pose/angles.js';
import { createRepCounter } from './pose/repCounter.js';
import { startCamera, stopCamera, cameraErrorMessage } from './pose/camera.js';
import { drawOverlay } from './pose/overlay.js';
import { createMonsterScene } from './scene/monsterScene.js';
import { unlockAudio, setSoundEnabled, sfx } from './fx/audio.js';
import { keepScreenOn, wakeLockSupported } from './fx/wakelock.js';
import * as ui from './ui.js';

const $ = (id) => document.getElementById(id);
const TEST = new URLSearchParams(location.search).has('test');
const DEBUG = new URLSearchParams(location.search).has('debug');
const SET_PAUSE_MS = 5000;
const SPAWN_AFTER_KILL_MS = 1200;

const state = loadState(localStorage);
setSoundEnabled(state.settings.sound);
const save = () => saveState(localStorage, state);
const taunts = createTaunts({ isEnabled: () => state.settings.taunts });

const video = $('video');
const overlay = $('overlay');
const octx = overlay.getContext('2d');
const counter = createRepCounter();

let scene = null;
let detector = null;
let started = false;
let cameraOn = false;
let lastRepAt = 0;
let killing = Promise.resolve();
let lowShownFor = 0;

// ---------- Sprüche ----------
/** Zeigt einen Spruch, aber nur wenn das Monster beim Eintreffen noch aktuell ist. Wartet nie. */
function speak(event, monsterStage = state.stage, extra = {}) {
  const m = monsterFor(monsterStage);
  const hp = monsterStage === state.stage ? state.monsterHp / monsterHp(monsterStage) : 0;
  taunts.say(event, {
    monsterId: m.id, monsterName: m.name, stage: monsterStage, reps: state.stats.currentSet,
    hpPercent: Math.max(0, Math.round(hp * 100)), bestSet: state.stats.bestSet, ...extra,
  }).then((text) => {
    if (state.stage === monsterStage + (event === 'kill' ? 1 : 0)) ui.setBubble(text);
  });
}
const speakSpawn = (delay = 0) => {
  const stage = state.stage;
  setTimeout(() => { if (state.stage === stage) speak(isBoss(stage) ? 'boss' : 'spawn'); }, delay);
};

// ---------- Spielablauf ----------
function refresh() {
  ui.renderHud(state);
  ui.renderShop(state, shopHandlers);
  ui.renderStats(state);
}

function onRep(perfect) {
  const r = applyRep(state, { perfect, now: new Date() });
  lastRepAt = performance.now();
  save();
  (perfect ? sfx.perfect : sfx.hit)();
  ui.shake(perfect || r.killed);
  scene?.hit(r.damage, perfect, r.killed);
  if (r.killed) {
    sfx.kill();
    scene?.gold(r.gold);
    const next = state.stage;
    speak('kill', next - 1);
    killing = killing.then(() => scene?.kill()).then(() => scene?.show(next))
      .then(() => {
        const e = ebeneFor(next);
        if (e !== ebeneFor(next - 1)) { ui.showEbene(EBENEN.indexOf(e) + 1, e.name); sfx.boss(); } else if (isBoss(next)) sfx.boss();
        speakSpawn(SPAWN_AFTER_KILL_MS);
      });
  } else if (lowShownFor !== state.stage && state.monsterHp < 0.3 * monsterHp(state.stage)) {
    lowShownFor = state.stage;
    speak('low');
  }
  refresh();
}

const shopHandlers = {
  buy(id) { if (buyWeapon(state, id)) { sfx.buy(); save(); refresh(); } else sfx.error(); },
  upgrade(id) { if (upgradeWeapon(state, id)) { sfx.upgrade(); save(); refresh(); } else sfx.error(); },
  equip(id) { if (equip(state, id)) { save(); refresh(); } },
};

setInterval(() => {
  if (state.stats.currentSet > 0 && performance.now() - lastRepAt > SET_PAUSE_MS) {
    const reps = state.stats.currentSet;
    endSet(state);
    speak('setEnd', state.stage, { reps });
    save();
    refresh();
  }
}, 1000);

// ---------- Kamera & Erkennung ----------
async function startDetection() {
  ui.setCamStatus('Kamera startet …');
  $('cam-wrap').classList.toggle('mirror', state.settings.camera === 'user');
  try {
    await startCamera(video, state.settings.camera);
    cameraOn = true;
  } catch (e) {
    cameraOn = false;
    ui.setCamStatus(cameraErrorMessage(e));
    return;
  }
  overlay.width = video.videoWidth;
  overlay.height = video.videoHeight;
  if (!detector) {
    ui.setCamStatus('Erkennung lädt …');
    try {
      const { createDetector } = await import('./pose/detector.js');
      detector = await createDetector();
    } catch (e) {
      console.error(e);
      ui.setCamStatus('Die Körpererkennung konnte nicht geladen werden. Lade die Seite neu.');
      return;
    }
  }
  ui.setCamStatus('');
  loop();
}

function loop() {
  if (!cameraOn) return;
  const tick = () => {
    if (!cameraOn) return;
    const t = performance.now();
    const lm = detector.detect(video, t);
    const m = measure(lm, video.videoWidth / (video.videoHeight || 1));
    const ev = counter.update(m, t);
    drawOverlay(octx, lm, { side: m.side, ok: m.ok && !counter.hint });
    ui.setDepth(m.ok ? counter.depth : 0);
    ui.setHint(counter.hint);
    if (DEBUG) {
      const f = (v, d = 2) => (typeof v === 'number' ? v.toFixed(d) : '–');
      ui.setCamStatus(`${m.side ?? '–'} ${m.ok ? 'ok' : m.reason} · drop ${f(m.drop)} · neig ${f(m.torsoTilt, 0)} · tiefe ${f(counter.depth)} · ${counter.phase}`);
    }
    if (ev) onRep(ev.perfect);
    schedule();
  };
  const schedule = () =>
    'requestVideoFrameCallback' in video ? video.requestVideoFrameCallback(tick) : requestAnimationFrame(tick);
  schedule();
}

function stopDetection() {
  cameraOn = false;
  counter.reset();
  stopCamera(video);
  ui.setHint(null);
  ui.setDepth(0);
}

document.addEventListener('visibilitychange', () => {
  if (!started) return;
  if (document.hidden) {
    stopDetection();
  } else if (!cameraOn) {
    startDetection();
  }
});

// ---------- Start ----------
async function start() {
  unlockAudio();
  keepScreenOn();
  started = true;
  $('tabs').hidden = false;
  ui.showScreen('kampf');
  if (!scene) {
    scene = createMonsterScene($('monster-canvas'), $('dmg-layer'));
    await scene.show(state.stage);
    if (isBoss(state.stage)) sfx.boss();
    speakSpawn();
  }
  scene.setActive(true);
  refresh();
  startDetection();
}

$('btn-start').addEventListener('click', () => {
  start().catch((e) => {
    console.error(e);
    const el = $('start-error');
    el.hidden = false;
    el.textContent = 'Das Spiel konnte nicht starten. Lade die Seite neu.';
  });
});

document.querySelectorAll('#tabs button').forEach((b) =>
  b.addEventListener('click', () => {
    ui.showScreen(b.dataset.screen);
    scene?.setActive(b.dataset.screen === 'kampf');
    refresh();
  }),
);

$('set-sound').addEventListener('change', (e) => {
  state.settings.sound = e.target.checked;
  setSoundEnabled(state.settings.sound);
  save();
});
$('set-taunts').addEventListener('change', (e) => {
  state.settings.taunts = e.target.checked;
  save();
});
$('set-camera').addEventListener('change', async (e) => {
  state.settings.camera = e.target.checked ? 'environment' : 'user';
  save();
  if (started) { stopDetection(); await startDetection(); }
});
$('btn-reset').addEventListener('click', async () => {
  if (!confirm('Wirklich den ganzen Fortschritt löschen? Gold, Waffen und Statistik sind dann weg.')) return;
  Object.assign(state, createState());
  save();
  refresh();
  lowShownFor = 0;
  if (scene) { await scene.show(state.stage); speakSpawn(); }
});

if (TEST) {
  const b = $('btn-test');
  b.hidden = false;
  let n = 0;
  b.addEventListener('click', () => onRep(++n % 4 === 0));
}

if (!wakeLockSupported()) {
  $('wake-info').textContent = 'Tipp: Stell unter Einstellungen › Anzeige › Automatische Sperre eine längere Zeit ein, damit der Bildschirm beim Training an bleibt.';
}

if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.register('./sw.js').catch(() => {});
}

refresh();
