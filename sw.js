// Offline-Speicher: nach dem ersten Laden läuft das Spiel ohne Internet.
// Bei jeder neuen Version VERSION erhöhen, damit Handys die neuen Dateien holen.
const VERSION = 'v11';
const CACHE = `pumpsmash-${VERSION}`;

const FILES = [
  './',
  './index.html',
  './manifest.webmanifest',
  './css/style.css',
  './js/main.js',
  './js/ui.js',
  './js/game/balance.js',
  './js/game/format.js',
  './js/game/state.js',
  './js/pose/angles.js',
  './js/pose/repCounter.js',
  './js/pose/camera.js',
  './js/pose/detector.js',
  './js/pose/overlay.js',
  './js/scene/monsterScene.js',
  './js/fx/audio.js',
  './js/fx/wakelock.js',
  './js/fx/taunts.js',
  './js/fx/tauntLines.js',
  './vendor/three/three.module.js',
  './vendor/three/three.core.js',
  './vendor/three/addons/loaders/GLTFLoader.js',
  './vendor/three/addons/environments/RoomEnvironment.js',
  './vendor/three/addons/utils/BufferGeometryUtils.js',
  './vendor/three/addons/utils/SkeletonUtils.js',
  './vendor/mediapipe/vision_bundle.mjs',
  './vendor/mediapipe/wasm/vision_wasm_internal.js',
  './vendor/mediapipe/wasm/vision_wasm_internal.wasm',
  './vendor/mediapipe/pose_landmarker_lite.task',
  './models/arena.glb',
  './models/schleim.glb',
  './models/pilzgolem.glb',
  './models/steintroll.glb',
  './models/glutkaefer.glb',
  './models/moorkroete.glb',
  './models/eisgeist.glb',
  './models/schattendrache.glb',
  './models/schmiedegolem.glb',
  './models/skelett.glb',
  './models/knochenhund.glb',
  './models/mumie.glb',
  './models/gruftspinne.glb',
  './models/irrlicht.glb',
  './models/ghul.glb',
  './models/lich.glb',
  './models/knochendrache.glb',
  './models/lavawurm.glb',
  './models/feuerimp.glb',
  './models/magmakrabbe.glb',
  './models/aschegeist.glb',
  './models/salamander.glb',
  './models/hoellenhund.glb',
  './models/feuertitan.glb',
  './models/daemonenfuerst.glb',
  './icons/icon-180.png',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/monster-reihe.png',
  './icons/waffen/knueppel.png',
  './icons/waffen/schwert.png',
  './icons/waffen/hammer.png',
  './icons/waffen/axt.png',
  './icons/waffen/speer.png',
  './icons/waffen/klinge.png',
];

self.addEventListener('install', (e) => {
  // cache: 'reload' umgeht den HTTP-Cache (GitHub Pages: 10 min), sonst landen alte Dateien im neuen Speicher.
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('pumpsmash-') && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET') return;
  e.respondWith(
    caches.match(e.request, { ignoreSearch: true }).then((hit) => hit || fetch(e.request)),
  );
});
