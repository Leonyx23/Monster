import * as THREE from 'three';
import { GLTFLoader } from '../../vendor/three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from '../../vendor/three/addons/environments/RoomEnvironment.js';
import { monsterFor, isBoss } from '../game/balance.js';
import { formatNumber, formatDamage } from '../game/format.js';

const MODEL_URL = (id) => new URL(`../../models/${id}.glb`, import.meta.url).href;
const TARGET_HEIGHT = 2.0;
const BOSS_SCALE = 1.3;
const CAM_Y = 1.5;
const LOOK_Y = 1.05;
const DEATH_MS = 650;
const WHITE = new THREE.Color(0xffffff);
const reducedMotion = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };

/** Gibt GPU-Ressourcen eines Monsters frei (Daten bleiben im Cache und werden bei Bedarf neu hochgeladen). */
function disposeObject(root) {
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.geometry?.dispose();
    for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
      if (!m) continue;
      for (const v of Object.values(m)) if (v && v.isTexture) v.dispose();
      m.dispose();
    }
  });
}

/**
 * 3D-Monster über dem Kamerabild.
 * @param {HTMLCanvasElement} canvas
 * @param {HTMLElement} dmgLayer  Ebene für schwebende Schadenszahlen
 */
export function createMonsterScene(canvas, dmgLayer) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  // Kantenglättung lohnt sich auf 2x-Displays kaum und kostet auf Handys viel
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: dpr < 2, alpha: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(dpr);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  // Gleiche Tonwert-Kurve wie die Blender-Renders (AgX), sonst wirken die Monster grell.
  renderer.toneMapping = THREE.AgXToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 50);
  let camZ = 7.2;
  camera.position.set(0, CAM_Y, camZ);
  camera.lookAt(0, LOOK_Y, 0);

  // Weiche Raum-Spiegelungen für glänzendere Monster (einmal berechnet, danach Hilfsobjekte freigeben)
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  scene.environment = pmrem.fromScene(room, 0.04).texture;
  pmrem.dispose();
  room.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose(); } });
  scene.environmentIntensity = 0.6;
  scene.add(new THREE.HemisphereLight(0xf2e6d8, 0x2a2118, 1.0));
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(3, 6, 6);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xffb37a, 1.2);
  rim.position.set(-4, 3, -5);
  scene.add(rim);

  // Boden-Schatten als weicher Kreis (billiger als echte Schatten; shadowMap bleibt aus)
  const shadow = new THREE.Mesh(
    new THREE.CircleGeometry(1.2, 32),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.35, depthWrite: false }),
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.01;
  scene.add(shadow);

  const holder = new THREE.Group();
  scene.add(holder);

  const loader = new GLTFLoader();
  const cache = new Map();
  let current = null;       // { root, mats: [{m, emissive, intensity}], boss }
  let at = 0;               // Animationszeit in ms (steht während Hit-Stop still)
  let hitAt = -1e9, hitStrength = 0;
  let spawnAt = 0, spawnMs = 450;
  let bossShakeAt = -1;
  let freezeLeft = 0;       // Hit-Stop in echten ms
  let trauma = 0, shakePhase = 0;
  let dying = null;         // { start, resolve }
  let running = true, active = true, raf = 0, lastNow = 0;

  const motion = () => (reducedMotion.matches ? 0.25 : 1);
  const addTrauma = (v) => { trauma = Math.min(1, trauma + v * motion()); };

  function loadModel(id) {
    if (!cache.has(id)) {
      cache.set(id, loader.loadAsync(MODEL_URL(id)).then((g) => g.scene).catch((e) => {
        console.warn('Modell fehlt, nutze Ersatz-Monster', id, e);
        return null;
      }));
    }
    return cache.get(id);
  }

  function fallbackMonster() {
    const g = new THREE.Group();
    const body = new THREE.Mesh(new THREE.SphereGeometry(0.9, 24, 16), new THREE.MeshStandardMaterial({ color: 0x7f9a5c, roughness: 0.5 }));
    body.position.y = 0.9;
    g.add(body);
    for (const sx of [-1, 1]) {
      const eye = new THREE.Mesh(new THREE.SphereGeometry(0.18, 16, 12), new THREE.MeshStandardMaterial({ color: 0xffffff }));
      eye.position.set(sx * 0.32, 1.15, 0.75);
      const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 8), new THREE.MeshStandardMaterial({ color: 0x111111 }));
      pupil.position.set(sx * 0.32, 1.13, 0.92);
      g.add(eye, pupil);
    }
    return g;
  }

  /** Klont Modell und Materialien, damit Aufblitzen nur dieses Monster trifft. */
  function instantiate(src, boss) {
    const root = src ? src.clone(true) : fallbackMonster();
    const mats = [];
    root.traverse((o) => {
      if (!o.isMesh) return;
      o.material = o.material.clone();
      const m = o.material;
      if (boss && m.emissive && m.emissiveIntensity < 1) {
        m.emissive = m.emissive.clone().lerp(new THREE.Color(0xff2040), 0.35);
        m.emissiveIntensity = Math.max(m.emissiveIntensity, 0.25);
      }
      mats.push({ m, emissive: m.emissive ? m.emissive.clone() : null, intensity: m.emissiveIntensity ?? 0 });
    });
    // auf Zielhöhe bringen, Füße auf y = 0, mittig
    const box = new THREE.Box3().setFromObject(root);
    const size = box.getSize(new THREE.Vector3());
    const s = (TARGET_HEIGHT / Math.max(size.y, 0.01)) * (boss ? BOSS_SCALE : 1);
    const fit = Math.min(s, (3.0 * (boss ? BOSS_SCALE : 1)) / Math.max(size.x, 0.01));
    root.scale.setScalar(fit);
    const c = box.getCenter(new THREE.Vector3());
    root.position.set(-c.x * fit, -box.min.y * fit, -c.z * fit);
    const wrap = new THREE.Group();
    wrap.add(root);
    return { root: wrap, mats, boss };
  }

  function resize() {
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // schmale Bildschirme: etwas weiter weg, damit breite Monster passen
    camZ = w / h < 0.9 ? 8.6 : 7.2;
    camera.position.z = camZ;
    camera.updateProjectionMatrix();
    if (active) renderer.render(scene, camera);
  }
  window.addEventListener('resize', resize);
  resize();

  function removeCurrent() {
    if (!current) return;
    holder.remove(current.root);
    disposeObject(current.root);
    current = null;
  }

  function step(dt) {
    // Hit-Stop: Animation steht kurz still, Wackeln und Zeit laufen echt weiter
    if (freezeLeft > 0) freezeLeft -= dt; else at += dt;
    const t = at;

    // Kamera-Wackeln (Trauma^2), in echter Zeit abklingend
    if (trauma > 0) {
      trauma = Math.max(0, trauma - (dt / 1000) * 1.8);
      shakePhase += dt * 0.03;
      const s = trauma * trauma;
      camera.position.set(Math.sin(shakePhase * 1.7) * 0.28 * s, CAM_Y + Math.sin(shakePhase * 2.3) * 0.2 * s, camZ);
      camera.lookAt(0, LOOK_Y, 0);
      camera.rotation.z += Math.sin(shakePhase * 1.1) * 0.06 * s;
      if (trauma === 0) { camera.position.set(0, CAM_Y, camZ); camera.lookAt(0, LOOK_Y, 0); }
    }

    if (current) {
      const r = current.root;
      const m = motion() < 1 ? 0.5 : 1;
      // Erscheinen: Sprung mit Überschwinger (Boss: langsamer, stampft auf)
      const sp = Math.min(1, (t - spawnAt) / spawnMs);
      const pop = sp < 1 ? 1 - Math.pow(1 - sp, 3) * Math.cos(sp * Math.PI * 1.5) : 1;
      if (bossShakeAt >= 0 && t >= bossShakeAt) { bossShakeAt = -1; addTrauma(0.9); }
      // Leerlauf: Wippen
      const idle = Math.sin(t / 380);
      // Treffer: Rückstoß + Quetschen
      const h = Math.max(0, 1 - (t - hitAt) / 280);
      const kick = h * h * hitStrength * m;
      r.position.set(Math.sin(t / 25) * 0.05 * kick, 0, -0.45 * kick);
      r.scale.set(pop * (1 + 0.04 * idle + 0.14 * kick), pop * (1 - 0.03 * idle - 0.18 * kick), pop * (1 + 0.04 * idle + 0.05 * kick));
      r.rotation.set(-0.15 * kick, Math.sin(t / 900) * 0.12, 0);
      // Aufblitzen (weiß, kurz)
      const flash = Math.max(0, 1 - (t - hitAt) / 130) * (reducedMotion.matches ? 0.5 : 1);
      if (flash > 0 || current.flashed) {
        current.flashed = flash > 0;
        for (const { m: mat, emissive, intensity } of current.mats) {
          if (!mat.emissive) continue;
          mat.emissive.copy(emissive).lerp(WHITE, flash);
          mat.emissiveIntensity = intensity + flash * 1.4;
        }
      }
      if (dying) {
        // Sinken, Schrumpfen, Ausblenden
        const d = Math.min(1, (t - dying.start) / DEATH_MS);
        const e = d * d;
        r.rotation.x = -e * 1.2;
        r.scale.multiplyScalar(1 - e * 0.9);
        r.position.y = -e * 0.5;
        const o = Math.max(0, 1 - Math.max(0, d - 0.3) / 0.7);
        for (const { m: mat } of current.mats) { mat.transparent = true; mat.opacity = o; }
        if (d >= 1) { const res = dying.resolve; dying = null; removeCurrent(); res(); }
      }
    }
    shadow.scale.setScalar(current ? Math.max(0.01, current.root.scale.x) : 0.01);
  }

  function loop(now) {
    raf = 0;
    if (!running || !active || document.hidden) return;
    raf = requestAnimationFrame(loop);
    const dt = Math.min(100, now - lastNow);
    lastNow = now;
    step(dt);
    renderer.render(scene, camera);
  }
  /** Startet die Schleife, falls sie pausiert war (Tab sichtbar, Kampf-Bildschirm aktiv). */
  function wake() {
    if (raf || !running || !active || document.hidden) return;
    lastNow = performance.now();
    raf = requestAnimationFrame(loop);
  }
  document.addEventListener('visibilitychange', wake);
  wake();

  function floatText(text, cls) {
    const el = document.createElement('div');
    el.className = `float-num ${cls}`;
    el.textContent = text;
    el.style.left = `${42 + Math.random() * 16}%`;
    dmgLayer.appendChild(el);
    setTimeout(() => el.remove(), 1000);
  }

  return {
    async show(stage) {
      const { id } = monsterFor(stage);
      const src = await loadModel(id);
      removeCurrent();
      const boss = isBoss(stage);
      current = instantiate(src, boss);
      holder.add(current.root);
      spawnAt = at;
      spawnMs = boss ? 850 : 450;
      bossShakeAt = boss ? at + spawnMs * 0.4 : -1;
      hitAt = -1e9;
      wake();
    },
    /** killed: letzter Schlag, wird schwerer */
    hit(damage, perfect, killed = false) {
      hitAt = at;
      hitStrength = perfect ? 1.5 : 1;
      freezeLeft = killed ? 90 : perfect ? 80 : 60;
      if (reducedMotion.matches) freezeLeft *= 0.5;
      addTrauma(killed ? 0.85 : perfect ? 0.6 : 0.28);
      floatText(`${perfect ? 'Volltreffer ' : ''}-${formatDamage(damage)}`, perfect ? 'perfect' : '');
      wake();
    },
    gold(amount) { floatText(`+${formatNumber(amount)} Gold`, 'gold'); },
    kill() {
      if (!current) return Promise.resolve();
      wake();
      return new Promise((resolve) => { dying = { start: at, resolve }; });
    },
    /** Rendern nur, solange der Kampf-Bildschirm sichtbar ist. */
    setActive(on) {
      active = on;
      if (on) { resize(); wake(); return; }
      // Übergänge sofort beenden, damit beim Zurückkommen das richtige Monster steht
      if (dying) { const res = dying.resolve; dying = null; removeCurrent(); res(); }
      spawnAt = -1e9; bossShakeAt = -1; trauma = 0; freezeLeft = 0;
    },
    preload() { ['schleim', 'pilzgolem', 'steintroll', 'glutkaefer', 'moorkroete', 'eisgeist', 'schattendrache', 'schmiedegolem'].forEach(loadModel); },
    resize,
    dispose() { running = false; removeCurrent(); renderer.dispose(); },
  };
}
