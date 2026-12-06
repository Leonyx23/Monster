import * as THREE from 'three';
import { GLTFLoader } from '../../vendor/three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from '../../vendor/three/addons/environments/RoomEnvironment.js';
import { monsterFor, isBoss } from '../game/balance.js';
import { formatNumber, formatDamage } from '../game/format.js';

const MODEL_URL = (id) => new URL(`../../models/${id}.glb`, import.meta.url).href;
const TARGET_HEIGHT = 2.0;
const BOSS_SCALE = 1.3;

/**
 * 3D-Monster über dem Kamerabild.
 * @param {HTMLCanvasElement} canvas
 * @param {HTMLElement} dmgLayer  Ebene für schwebende Schadenszahlen
 */
export function createMonsterScene(canvas, dmgLayer) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 50);
  camera.position.set(0, 1.5, 7.2);
  camera.lookAt(0, 1.05, 0);

  // Weiche Raum-Spiegelungen für glänzendere Monster (einmal berechnet, kein Download)
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.6;
  scene.add(new THREE.HemisphereLight(0xf2e6d8, 0x2a2118, 1.0));
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(3, 6, 6);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xffb37a, 1.2);
  rim.position.set(-4, 3, -5);
  scene.add(rim);

  // Boden-Schatten als weicher Kreis (billiger als echte Schatten)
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
  let current = null;       // { root, mats: [{m, emissive, intensity}] }
  let hitAt = -1e9, hitStrength = 0;
  let spawnAt = 0;
  let dying = null;         // { start, resolve }
  let running = true;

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
    return { root: wrap, mats };
  }

  function resize() {
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // schmale Bildschirme: etwas weiter weg, damit breite Monster passen
    camera.position.z = w / h < 0.9 ? 8.6 : 7.2;
    camera.updateProjectionMatrix();
  }
  window.addEventListener('resize', resize);
  resize();

  const clock = new THREE.Clock();
  function frame() {
    if (!running) return;
    requestAnimationFrame(frame);
    if (document.hidden) return;
    const t = clock.getElapsedTime() * 1000;
    if (current) {
      const r = current.root;
      // Erscheinen: kleiner Sprung mit Überschwinger
      const sp = Math.min(1, (t - spawnAt) / 450);
      const pop = sp < 1 ? 1 - Math.pow(1 - sp, 3) * Math.cos(sp * Math.PI * 1.5) : 1;
      // Leerlauf: Wippen
      const idle = Math.sin(t / 380);
      // Treffer: Rückstoß + Quetschen
      const h = Math.max(0, 1 - (t - hitAt) / 260);
      const kick = h * h * hitStrength;
      r.position.set(Math.sin(t / 25) * 0.05 * kick, 0, -0.45 * kick);
      r.scale.set(pop * (1 + 0.04 * idle + 0.12 * kick), pop * (1 - 0.03 * idle - 0.14 * kick), pop * (1 + 0.04 * idle));
      r.rotation.set(-0.15 * kick, Math.sin(t / 900) * 0.12, 0);
      // Aufblitzen
      const flash = Math.max(0, 1 - (t - hitAt) / 140);
      for (const { m, emissive, intensity } of current.mats) {
        if (!m.emissive) continue;
        m.emissive.copy(emissive).lerp(new THREE.Color(0xffffff), flash);
        m.emissiveIntensity = intensity + flash * 1.2;
      }
      if (dying) {
        const d = Math.min(1, (t - dying.start) / 550);
        r.rotation.x = -d * 1.3;
        r.scale.multiplyScalar(1 - d * 0.85);
        r.position.y = -d * 0.4;
        for (const { m } of current.mats) { m.transparent = true; m.opacity = 1 - d; }
        if (d >= 1) { const res = dying.resolve; dying = null; holder.remove(r); current = null; res(); }
      }
      shadow.scale.setScalar(current ? (current.root.scale.x || 0.01) : 0.01);
    }
    renderer.render(scene, camera);
  }
  frame();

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
      if (current) holder.remove(current.root);
      current = instantiate(src, isBoss(stage));
      holder.add(current.root);
      spawnAt = clock.getElapsedTime() * 1000;
    },
    hit(damage, perfect) {
      hitAt = clock.getElapsedTime() * 1000;
      hitStrength = perfect ? 1.4 : 1;
      floatText(`${perfect ? 'Volltreffer ' : ''}-${formatDamage(damage)}`, perfect ? 'perfect' : '');
    },
    gold(amount) { floatText(`+${formatNumber(amount)} Gold`, 'gold'); },
    kill() {
      if (!current) return Promise.resolve();
      return new Promise((resolve) => { dying = { start: clock.getElapsedTime() * 1000, resolve }; });
    },
    preload() { ['schleim', 'pilzgolem', 'steintroll', 'glutkaefer', 'moorkroete', 'eisgeist', 'schattendrache', 'schmiedegolem'].forEach(loadModel); },
    resize,
    dispose() { running = false; renderer.dispose(); },
  };
}
