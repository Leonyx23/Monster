# Pump & Smash – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Handy-Web-Spiel (iPhone/Safari, GitHub Pages), das Liegestütze per Kamera zählt; jeder Liegestütz schlägt ein 3D-Monster, Gold kauft und verbessert Waffen.

**Architecture:** Statische Seite ohne Build-Schritt, ES-Module. Reine Logik (Winkel, Wiederholungs-Zähler, Balance, Spielstand) liegt in kleinen Modulen ohne DOM und wird mit `node --test` geprüft. Kamera/MediaPipe, three.js-Szene und UI sind dünne Schichten darüber, verbunden in `js/main.js`.

**Tech Stack:** HTML/CSS/JS (ES2020-Module), three.js + GLTFLoader, @mediapipe/tasks-vision (Pose Landmarker lite), Node.js-Testrunner (`node --test`), Blender für `.glb`-Monster, git.

**Spec:** `Liegestuetz-Spiel/docs/2026-12-06-liegestuetz-spiel-design.md`

Projektwurzel für alle Pfade unten: `C:\Users\bindl\OneDrive\Dokumente\Anatomie app\Liegestuetz-Spiel\`

## Global Constraints

- Zielgerät: iPhone, Safari, auch als Home-Bildschirm-App; Hochformat.
- Kamera und Ton erst nach Tipp auf „Start“; `<video playsinline muted autoplay>`.
- Keine Vibration (iPhone kann es nicht) → Bildschirm-Wackeln + Aufblitzen.
- Alle Bibliotheken und das Modell `pose_landmarker_lite.task` liegen im Ordner `vendor/`, feste Versionen in `vendor/VERSIONS.txt`; zur Laufzeit keine CDN- oder Google-Aufrufe.
- Kein Server, kein Login. Speicherstand nur in `localStorage` unter dem Schlüssel `pumpsmash.save.v1`.
- Kein Schaden ohne Liegestütz (kein Leerlauf-Schaden). Testknopf nur bei `?test` in der URL.
- Wiederholung: oben Ellbogen ≥ 150° → unten ≤ 95° → oben; Körperlinie ≥ 150°; Rumpf nicht steiler als 45°; Mindestdauer 0,5 s; Aussetzer < 0,5 s brechen nicht ab.
- Volltreffer: tiefster Ellbogen ≤ 80° und Körperlinie ≥ 165° → Schaden ×1,5.
- Monster-HP ×1,18 pro Stufe, Gold ×1,15 pro Stufe, alle 10 Stufen Boss (×5 HP, ×5 Gold). Stufe 1 fällt mit ~5 Liegestützen.
- Waffen (in dieser Reihenfolge): Holzknüppel (Start), Eisenschwert, Kriegshammer, Flammenaxt, Donnerspeer, Sternenklinge. Upgrade +15 % Grundschaden pro Stufe, Kosten ×1,25 pro Stufe.
- Tempo: ~50 Liegestütze/Tag → Eisenschwert am ersten Tag, Sternenklinge nach ~3 Wochen (~1000 Liegestütze).
- UI-Texte nur Deutsch; große Zahlen deutsch abgekürzt („1,3 K“, „2,9 M“).
- Erkennung ≥ 15 Bilder/s angestrebt; three.js mit `setPixelRatio(min(devicePixelRatio, 1.5))`, keine Schatten.
- Eigene Monster/Waffen/Optik, nichts aus dem Vorbild-Spiel übernehmen.

## Review Focus

1. **Körper nur teilweise im Bild** (Knöchel fehlen, Handy zu nah): Körperlinie fällt auf Schulter–Hüfte–Knie zurück; fehlt die Hüfte, zählt nichts und es erscheint „Ganzer Körper ins Bild“. → Test in Task 4.
2. **Kamera verweigert oder nicht vorhanden**: verständliche deutsche Meldung mit iPhone-Hinweis (Einstellungen › Safari › Kamera), kein Absturz. → Test in Task 5.
3. **Kaputter oder alter Speicherstand** in `localStorage`: Spiel startet mit frischem Stand statt weißer Seite. → Test in Task 3.
4. **Sehr große Zahlen** (≥ 1e15, auch 1e30): Abkürzung bleibt lesbar, nie `NaN`/`Infinity`. → Test in Task 2.
5. **App kurz im Hintergrund** (iOS stoppt Kamera): beim Zurückkehren startet die Kamera neu, die laufende Wiederholung wird verworfen. → Prüfschritt in Task 10.

---

### Task 1: Gerüst, Bibliotheken, Testlauf

**Files:**
- Create: `package.json`, `.gitignore`, `vendor/VERSIONS.txt`, `vendor/three/…`, `vendor/mediapipe/…`, `tests/smoke.test.mjs`

**Interfaces:**
- Produces: `npm test` = `node --test tests/`; Importpfade `./vendor/three/three.module.min.js`, `./vendor/three/addons/loaders/GLTFLoader.js`, `./vendor/mediapipe/vision_bundle.mjs`, WASM-Ordner `./vendor/mediapipe/wasm/`, Modell `./vendor/mediapipe/pose_landmarker_lite.task`.

- [ ] **Step 1:** `git init` in der Projektwurzel; `.gitignore` mit `node_modules/`.
- [ ] **Step 2:** `npm i -D three @mediapipe/tasks-vision` (neueste Versionen), dann nach `vendor/` kopieren: `three/build/three.module.min.js`, `three/examples/jsm/loaders/GLTFLoader.js` samt dessen Importen (`utils/BufferGeometryUtils.js`), alle `@mediapipe/tasks-vision/wasm/*` und `vision_bundle.mjs`. In GLTFLoader.js die Importe `'three'` auf den relativen Pfad zu `three.module.min.js` umschreiben (kein Importmap nötig).
- [ ] **Step 3:** Modell laden: `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task` → `vendor/mediapipe/`. Versionen + Datum in `vendor/VERSIONS.txt`.
- [ ] **Step 4:** `tests/smoke.test.mjs`: prüft, dass alle oben genannten Vendor-Dateien existieren und > 0 Bytes sind.
- [ ] **Step 5:** `npm test` → PASS.
- [ ] **Step 6:** Commit „chore: Gerüst und Bibliotheken“.

### Task 2: Zahlenformat und Balance

**Files:**
- Create: `js/game/format.js`, `js/game/balance.js`, `tests/format.test.mjs`, `tests/balance.test.mjs`

**Interfaces:**
- Produces:
  - `formatNumber(n: number): string`
  - `WEAPONS: Array<{id: string, name: string, baseDamage: number, price: number}>` (ids: `knueppel, schwert, hammer, axt, speer, klinge`)
  - `weaponDamage(id: string, level: number): number` = `baseDamage * (1 + 0.15*level)`
  - `upgradeCost(id: string, level: number): number` (Kosten für level→level+1)
  - `isBoss(stage: number): boolean` (stage % 10 === 0)
  - `monsterHp(stage: number): number`, `goldReward(stage: number): number`

- [ ] **Step 1: Tests schreiben**
```js
// format.test.mjs
assert.equal(formatNumber(999), '999');
assert.equal(formatNumber(1300), '1,3 K');
assert.equal(formatNumber(2_990_000), '2,99 M');
assert.equal(formatNumber(3e9), '3 Mrd');
assert.match(formatNumber(1e30), /^\d/);          // Review Focus 4
for (const n of [1e15, 1e30, 1e300]) assert.ok(!/NaN|Infinity/.test(formatNumber(n)));
// balance.test.mjs
assert.equal(WEAPONS[0].id, 'knueppel'); assert.equal(WEAPONS[0].price, 0);
assert.equal(WEAPONS.length, 6);
assert.ok(Math.abs(monsterHp(2) / monsterHp(1) - 1.18) < 1e-9);
assert.ok(Math.abs(goldReward(2) / goldReward(1) - 1.15) < 1e-9);
assert.ok(Math.abs(monsterHp(10) / monsterHp(9) - 1.18 * 5) < 1e-9);  // Boss
assert.ok(Math.ceil(monsterHp(1) / weaponDamage('knueppel', 0)) >= 4 && <= 6);
assert.ok(Math.abs(weaponDamage('schwert', 2) / weaponDamage('schwert', 0) - 1.30) < 1e-9);
assert.ok(Math.abs(upgradeCost('schwert', 3) / upgradeCost('schwert', 2) - 1.25) < 1e-9);
// Simulation: gieriger Spieler (kauft immer die nächste Waffe, sobald bezahlbar,
// sonst günstigstes Upgrade der ausgerüsteten Waffe), keine Volltreffer:
//  - Liegestütze bis Eisenschwert: 25–80
//  - Liegestütze bis Sternenklinge: 700–1400
//  - nie mehr als 40 Liegestütze für ein einzelnes Monster (kein Stocken)
```
- [ ] **Step 2:** `npm test` → FAIL (Module fehlen).
- [ ] **Step 3:** `format.js`: Stufen K, M, Mrd, Bio, dann wissenschaftlich `1,2e18`; max. 3 gültige Ziffern, Dezimalkomma, Ganzzahl unter 1000.
- [ ] **Step 4:** `balance.js`: Startwerte HP(1)=5, Gold(1)=3; Waffenwerte und Upgrade-Grundkosten so wählen, dass die Simulation besteht (Startpunkt: Schaden 1/6/40/250/1600/10000, Preise 0/60/1500/30K/600K/12M, Upgrade-Grundkosten 10 % des Preises, Knüppel 5). Die Simulation lebt im Test.
- [ ] **Step 5:** `npm test` → PASS.
- [ ] **Step 6:** Commit „feat: Zahlenformat und Balance“.

### Task 3: Spielstand und Shop-Logik

**Files:**
- Create: `js/game/state.js`, `tests/state.test.mjs`

**Interfaces:**
- Consumes: alles aus Task 2.
- Produces:
  - `createState(): State` — `{version:1, stage:1, monsterHp, gold:0, weapons:{knueppel:0}, equipped:'knueppel', stats:{total:0, today:0, todayDate:'YYYY-MM-DD', bestSet:0, currentSet:0, perfect:0}, settings:{sound:true, camera:'user'}}`
  - `loadState(storage: Storage): State`, `saveState(storage: Storage, s: State): void` (Schlüssel `pumpsmash.save.v1`)
  - `applyRep(s: State, {perfect: boolean, now: Date}): {damage: number, killed: boolean, gold: number, boss: boolean}` (verändert `s`)
  - `endSet(s: State): void` (Satz beendet → `bestSet` aktualisieren, `currentSet=0`)
  - `buyWeapon(s, id): boolean`, `upgradeWeapon(s, id): boolean`, `equip(s, id): boolean`

- [ ] **Step 1: Tests**
```js
const s = createState(); for (let i=0;i<5;i++) applyRep(s,{perfect:false, now});
assert.equal(s.stage, 2); assert.ok(s.gold > 0);
// Volltreffer ×1,5
const a = createState(); assert.equal(applyRep(a,{perfect:true,now}).damage, 1.5 * weaponDamage('knueppel',0));
// Überschuss-Schaden tötet nur ein Monster
const b = createState(); b.weapons.klinge=0; b.equipped='klinge'; applyRep(b,{perfect:false,now}); assert.equal(b.stage, 2);
// Shop
assert.equal(buyWeapon(createState(),'schwert'), false);            // zu wenig Gold
const c = createState(); c.gold = 1e9; assert.ok(buyWeapon(c,'schwert')); assert.equal(c.weapons.schwert, 0);
assert.ok(upgradeWeapon(c,'schwert')); assert.equal(c.weapons.schwert, 1);
assert.equal(equip(c,'hammer'), false);                              // nicht besessen
// Tageszähler springt am neuen Tag auf 0
// Speichern/Laden-Rundreise mit Fake-Storage
// Review Focus 3: kaputter JSON-Text, fehlende Felder, version:0 → loadState liefert gültigen Stand (createState-Werte ergänzt), wirft nie
```
- [ ] **Step 2:** `npm test` → FAIL.
- [ ] **Step 3:** `state.js` implementieren; `loadState` fängt Parse-Fehler ab und füllt fehlende Felder aus `createState()`.
- [ ] **Step 4:** `npm test` → PASS.
- [ ] **Step 5:** Commit „feat: Spielstand und Shop“.

### Task 4: Winkel und Wiederholungs-Zähler

**Files:**
- Create: `js/pose/angles.js`, `js/pose/repCounter.js`, `tests/angles.test.mjs`, `tests/repCounter.test.mjs`

**Interfaces:**
- Produces:
  - `angleDeg(a, b, c): number` (Winkel bei b, Punkte `{x,y}`)
  - `measure(landmarks: Array<{x,y,visibility}>): Frame` — wählt die Seite mit höherer Summe `visibility` von Schulter/Ellbogen/Handgelenk (MediaPipe-Indizes links 11/13/15/23/25/27, rechts 12/14/16/24/26/28). `Frame = {ok:boolean, reason?:'body'|'arms', elbow:number, bodyLine:number, torsoTilt:number}`. Körperlinie Schulter–Hüfte–Knöchel; Knöchel-visibility < 0,5 → Schulter–Hüfte–Knie. Hüfte oder Arm < 0,5 → `ok:false`. `torsoTilt` = Winkel der Linie Schulter–Hüfte zur Waagerechten.
  - `createRepCounter(): {update(f: Frame, tMs: number): RepEvent|null, depth: number, phase: 'up'|'down', hint: string|null}`; `RepEvent = {perfect: boolean, durationMs: number}`; `depth` 0–1 (150°→0, 90°→1, begrenzt); `hint` ∈ `'Hüfte gerade!'`, `'Tiefer!'`, `'Ganzer Körper ins Bild'`, `null`.

- [ ] **Step 1: Tests** (Hilfsfunktion `run(frames, fps=30)` füttert Frames mit Zeitstempeln; jeder Wert wird mehrere Frames gehalten)
```js
assert.equal(Math.round(angleDeg({x:0,y:1},{x:0,y:0},{x:1,y:0})), 90);
// measure: Knöchel unsichtbar → nutzt Knie; Hüfte unsichtbar → ok:false, reason 'body'  (Review Focus 1)
// Zähler:
// volle Wdh. 165→85→165 über 1,2 s → 1 Event, perfect false
// halbe Wdh. 165→110→165 → 0 Events, hint 'Tiefer!'
// Körper durchhängend bodyLine 130 → 0 Events, hint 'Hüfte gerade!'
// stehend torsoTilt 80 → 0 Events
// zu schnell (ganze Wdh. 0,3 s) → 0 Events
// langsam (3 s) → 1 Event
// Aussetzer: 10 Frames ok:false (0,33 s) unten → Wdh. zählt trotzdem
// langer Aussetzer > 1 s → Wdh. verworfen (0 Events)
// Volltreffer: Tiefe 75°, bodyLine 170 → perfect true
// 10 Wdh. hintereinander → genau 10 Events
```
- [ ] **Step 2:** `npm test` → FAIL.
- [ ] **Step 3:** Implementieren: gleitender Mittelwert über 3 gültige Frames; Zustand oben/unten mit Schwellen 150°/95°; während „unten“ tiefsten Ellbogen und schlechteste Körperlinie merken; Event nur, wenn Körperlinie durchgehend ≥ 150°, Tilt ≤ 45° und Dauer ≥ 500 ms.
- [ ] **Step 4:** `npm test` → PASS.
- [ ] **Step 5:** Commit „feat: Liegestütz-Erkennung (Logik)“.

### Task 5: Kamera, MediaPipe, Skelett-Overlay

**Files:**
- Create: `js/pose/camera.js`, `js/pose/detector.js`, `js/pose/overlay.js`, `tests/camera.test.mjs`

**Interfaces:**
- Consumes: `measure`, `createRepCounter` (Task 4).
- Produces:
  - `startCamera(video: HTMLVideoElement, facing: 'user'|'environment'): Promise<void>`, `stopCamera(video): void`
  - `cameraErrorMessage(err: {name: string}): string`
  - `createDetector(): Promise<{detect(video, tMs): landmarks[]|null}>` (GPU-Delegate, bei Fehler CPU; Pfade aus Task 1)
  - `drawOverlay(ctx: CanvasRenderingContext2D, landmarks, {mirror: boolean, ok: boolean}): void` (Linien Schulter–Ellbogen–Handgelenk, Schulter–Hüfte–Knie–Knöchel; grün wenn ok, rot sonst)

- [ ] **Step 1: Test** (Review Focus 2)
```js
assert.match(cameraErrorMessage({name:'NotAllowedError'}), /Einstellungen.*Safari.*Kamera/);
assert.match(cameraErrorMessage({name:'NotFoundError'}), /keine Kamera/i);
assert.ok(cameraErrorMessage({name:'Irgendwas'}).length > 0);
// unsicherer Kontext (kein https) hat eigene Meldung: name 'InsecureContext'
```
- [ ] **Step 2:** `npm test` → FAIL; implementieren; `npm test` → PASS.
- [ ] **Step 3:** `camera.js`: `getUserMedia({video:{facingMode, width:{ideal:640}, height:{ideal:480}}, audio:false})`; vorher `isSecureContext` prüfen.
- [ ] **Step 4:** Commit „feat: Kamera und Pose-Erkennung“.

### Task 6: Monster in Blender

**Files:**
- Create: `blender/monster.blend`, `models/schleim.glb`, `models/pilzgolem.glb`, `models/steintroll.glb`, `models/schattendrache.glb`, `blender/scripts/*.py`

**Interfaces:**
- Produces: vier `.glb`, Y-oben, Füße auf y=0, ca. 2 m hoch, Blick nach +Z (zur Kamera), je < 1 MB, ein Material pro Farbzone, Objektname = Dateiname.

- [ ] **Step 1:** Skill `blender-skills:blender-skills` laden (Pinned Copy + Guard), Skill-Router `blender-director` lesen; Low-Poly-Stil-Skill und Export-Validierung (`validation-checklist.md`) befolgen. Erlaubter Ordner: Projektwurzel. Jedes Python durch den Guard.
- [ ] **Step 2:** Je Monster modellieren: Schleimklumpen (grün, Augen), Pilzgolem (roter Hut, Stamm-Körper), Steintroll (grau, Moos), Schattendrache (violett, Flügel, Boss-tauglich). Klare Silhouette, kräftige Farben, < 5 k Dreiecke.
- [ ] **Step 3:** Vorschau-Render prüfen (`look`/Screenshot), dann `.glb` exportieren.
- [ ] **Step 4:** Prüfen: Dateien existieren, je < 1 MB (`tests/smoke.test.mjs` um diese Pfade erweitern) → `npm test` PASS.
- [ ] **Step 5:** Commit „feat: Monster-Modelle“.

### Task 7: 3D-Monster-Szene

**Files:**
- Create: `js/scene/monsterScene.js`

**Interfaces:**
- Consumes: `.glb` aus Task 6, `isBoss` (Task 2).
- Produces: `createMonsterScene(canvas: HTMLCanvasElement): {show(stage: number): Promise<void>, hit(damage: number, perfect: boolean): void, kill(): Promise<void>, resize(): void}`. Monster pro Stufe: `['schleim','pilzgolem','steintroll','schattendrache'][(stage-1)%4]`; Boss = ×1,4 Größe und rötlicher Emissive-Ton. Fehlt/scheitert ein `.glb` → Ersatz-Monster aus Kugel + Augen.

- [ ] **Step 1:** Implementieren: Leerlauf-Wippen, Treffer-Zucken (Rückstoß + weißes Aufblitzen 120 ms), schwebende Schadenszahl (DOM-Element über dem Canvas, Volltreffer gelb und größer), Umfallen + Ausblenden bei `kill()`. Render-Einstellungen aus Global Constraints.
- [ ] **Step 2:** Prüfung im Browser-Fenster mit `?test` nach Task 8 (siehe Task 10).
- [ ] **Step 3:** Commit „feat: Monster-Szene“.

### Task 8: Oberfläche, Ton, Bildschirm-an, Verdrahtung

**Files:**
- Create: `index.html`, `css/style.css`, `js/ui.js`, `js/fx/audio.js`, `js/fx/wakelock.js`, `js/main.js`

**Interfaces:**
- Consumes: alles Vorherige.
- Produces: Bildschirme `start`, `kampf`, `shop`, `statistik`; `?test` zeigt Knopf „Liegestütz simulieren“ (löst `applyRep` wie ein echter Liegestütz aus, 1 von 4 als Volltreffer).

- [ ] **Step 1:** `index.html` nach Layout im Design (oben Stufe + Gold, 3D-Monster, HP-Leiste mit „2,9 M / 3 M“, Waffe + Schaden; unten Kamerabild mit Overlay-Canvas und senkrechter Tiefen-Leiste, Zähler; Tab-Leiste Kampf/Shop/Statistik). Start-Bildschirm mit Aufstell-Hinweis („Handy seitlich hinstellen, 1,5–2 m Abstand, ganzer Körper im Bild“) und Knopf „Start“.
- [ ] **Step 2:** `main.js`: nach „Start“ → Ton freischalten, Wake Lock, Kamera + Detector; Schleife per `requestVideoFrameCallback` (Fallback `requestAnimationFrame`): `detect → measure → counter.update → applyRep → scene.hit / kill → show(next) → saveState`. Ohne Bewegung > 5 s → `endSet`. `visibilitychange`: versteckt → Kamera stoppen + Wiederholung verwerfen; sichtbar → Kamera neu starten (Review Focus 5).
- [ ] **Step 3:** `wakelock.js`: `navigator.wakeLock.request('screen')`, bei Fehlen/Fehler stummes Endlos-Video als Fallback; nach `visibilitychange` erneut anfordern.
- [ ] **Step 4:** `audio.js`: WebAudio-Klänge erzeugen (Treffer, Volltreffer, Monster besiegt, Kauf), abschaltbar über `settings.sound`.
- [ ] **Step 5:** `ui.js`: Shop-Liste aller 6 Waffen (gesperrt/kaufen/verbessern/ausrüsten mit Preis via `formatNumber`, Knopf deaktiviert bei zu wenig Gold), Statistik (heute, gesamt, bester Satz, Volltreffer), Einstellungen (Ton, Kamera vorn/hinten).
- [ ] **Step 6:** iPhone-Metatags: `viewport` mit `viewport-fit=cover`, `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style=black-translucent`, Safe-Area-Abstände in CSS.
- [ ] **Step 7:** `npm test` → PASS (nichts kaputt). Commit „feat: Oberfläche und Spielschleife“.

### Task 9: Home-Bildschirm-App und Offline

**Files:**
- Create: `manifest.webmanifest`, `sw.js`, `icons/icon-180.png`, `icons/icon-192.png`, `icons/icon-512.png`
- Modify: `index.html` (Manifest-Link, `apple-touch-icon`, SW-Registrierung)

- [ ] **Step 1:** Icon (eigenes Motiv: Faust/Hantel vor Monster-Silhouette) als PNG in drei Größen erzeugen.
- [ ] **Step 2:** Manifest (`display: standalone`, `orientation: portrait`, deutscher Name „Pump & Smash“, Theme-Farbe dunkel).
- [ ] **Step 3:** `sw.js`: Cache-first für alle App-Dateien inkl. `vendor/` und `models/`; Cache-Name mit Versionsnummer, alte Caches löschen. Liste der Dateien in `sw.js` gepflegt; `tests/smoke.test.mjs` prüft, dass jede dort gelistete Datei existiert.
- [ ] **Step 4:** `npm test` → PASS. Commit „feat: Home-Bildschirm und Offline“.

### Task 10: Gesamtprüfung und Anleitung

**Files:**
- Create: `So lädst du es hoch.txt`

- [ ] **Step 1:** Lokalen Server starten (`npx http-server -p 8080` über `.claude/launch.json`), im Browser-Fenster mit iPhone-Größe (375×812) `http://localhost:8080/?test` öffnen. Prüfen: Start → Kampf; 5× „Liegestütz simulieren“ → Monster 1 fällt, Gold steigt; Shop: Eisenschwert kaufen sobald bezahlbar; Neu laden → Stand bleibt; Statistik stimmt; keine Konsolenfehler; alle 4 Monster erscheinen (Stufen 1–4), Stufe 10 ist Boss.
- [ ] **Step 2:** Kamerapfad prüfen, soweit ohne iPhone möglich: ohne `?test` Start tippen → Kamera-Fehlermeldung bzw. Kamerabild; Tab wechseln und zurück → keine Fehler (Review Focus 5).
- [ ] **Step 3:** `So lädst du es hoch.txt`: Schritt-für-Schritt GitHub Pages (Ordnerinhalt in ein neues Repository hochladen, Pages aktivieren), am iPhone öffnen, Kamera erlauben, „Zum Home-Bildschirm“, Aufstell-Tipps.
- [ ] **Step 4:** Commit „docs: Anleitung zum Hochladen“.
- [ ] **Step 5:** Ehrlich festhalten, was nur am echten iPhone prüfbar ist (Erkennungsgenauigkeit, Bildrate, Wake Lock).
