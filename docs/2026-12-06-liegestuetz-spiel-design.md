# Liegestütz-Spiel – Design

Arbeitstitel: **Pump & Smash**. Stand: 6.12.2026

## Absicht

Ein Handy-Spiel, das zu Liegestützen motiviert: Die Handykamera erkennt jeden
sauberen Liegestütz, und jeder Liegestütz ist ein Schlag gegen ein Monster.
Mit der Beute kauft man bessere Waffen und verbessert sie, macht dadurch mehr
Schaden und kommt zu stärkeren Monstern. Vorbild ist das Spielprinzip aus dem
TikTok „Incremental Push Up“ (@incremental_adam). Es ist ein eigenes Spiel mit
eigenen Monstern, Waffen, Namen und eigenem Aussehen, keine Kopie.

## Ziele

- Liegestütze werden über die Kamera zuverlässig gezählt, nur saubere Wiederholungen.
- Jeder gezählte Liegestütz = ein sichtbarer Treffer (Schadenszahl, Monster zuckt, Ton, Vibration).
- Fortschritt mit Zahlen, die spürbar wachsen (Inkremental-Spiel): Gold, Waffen, Upgrades, Stufen.
- 3D-Monster aus Blender.
- Läuft auf dem Handy aus dem Browser, über GitHub Pages, als „App“ auf dem Home-Bildschirm.

## Nicht-Ziele

- Keine Anmeldung, kein Server, kein Mehrspieler, keine Ranglisten.
- Keine native App im App Store.
- Kein Offline-Betrieb beim ersten Start (die Bibliotheken kommen aus dem Netz).
- Keine anderen Übungen (nur Liegestütze) in dieser ersten Version.

## Anti-Ziele (wäre ein Fehlschlag, auch wenn es technisch läuft)

- Fortschritt ohne Liegestütze: kein Schaden im Leerlauf, kein Tippen statt Trainieren
  (der Test-Knopf für Entwicklung ist versteckt und nur über `?test` erreichbar).
- Halbe oder schlampige Wiederholungen zählen.
- Die Zählung hakt so oft, dass man frustriert aufhört.

## Rahmenbedingungen

- Handy steht seitlich zum Körper auf dem Boden (angelehnt, Hochformat), ca. 1,5–2 m entfernt,
  ganzer Körper im Bild. Seitenansicht ist für die Erkennung am zuverlässigsten.
- Kamera geht im Browser nur über https → GitHub Pages erfüllt das.
- Speicherstand liegt im Handy-Browser (`localStorage`), wie beim Muskelatlas.
- Der Nutzer lädt den fertigen Ordner selbst zu GitHub Pages hoch (wie „Web-App zum Hochladen“).

## Ansätze (besprochen)

1. **Web-App für GitHub Pages** – gewählt. Kamera über https, kein Installieren,
   gleicher Ablauf wie beim Muskelatlas.
2. Privater Claude-Link – verworfen: für diese Seiten gibt es keine offizielle Kamera-Freigabe.
3. Native Android/iOS-App – verworfen: viel mehr Aufwand, Store/Sideload, für das Ziel unnötig.

## Wie es gebaut wird (vom Nutzer entschieden)

- Handy auf dem Boden, Web-App, Hosting auf GitHub Pages.

## Meine Entscheidungen (korrigierbar)

### Technik
- Reines HTML/CSS/JavaScript, ein Ordner mit `index.html`, ES-Module, kein Build-Schritt.
- Körpererkennung: **MediaPipe Tasks Vision, Pose Landmarker (lite)**, per CDN (jsDelivr) geladen,
  läuft im Browser auf dem Handy-GPU/CPU, nichts verlässt das Handy.
- 3D: **three.js** (CDN) mit `GLTFLoader`, Monster als `.glb`-Dateien im Ordner `models/`.
- Web-App-Manifest + Icon, damit „Zum Home-Bildschirm“ wie eine App startet.

### Liegestütz-Erkennung
- Pro Bild: Winkel Schulter–Ellbogen–Handgelenk auf der Körperseite, die die Kamera besser sieht
  (höhere `visibility`).
- Zustandsautomat mit Hysterese: **oben** (Ellbogen ≥ 150°) → **unten** (≤ 95°) → **oben** = 1 Wiederholung.
- Körperlinie Schulter–Hüfte–Knöchel muss ≥ 150° sein (gerader Körper), und der Körper muss
  waagerecht-ish liegen (Schulter-Hüft-Linie nicht steiler als ~45°), sonst zählt es nicht
  und es erscheint ein Hinweis („Hüfte gerade!“).
- Mindestdauer pro Wiederholung 0,5 s gegen Fehlzählungen; Werte werden über ein paar Bilder geglättet.
- „Perfekte Form“ (tief ≤ 80° und Körperlinie ≥ 165°) = **Volltreffer** ×1,5 Schaden.
- Anzeige wie im Vorbild: Kamerabild unten mit eingezeichnetem Skelett und senkrechter
  Tiefen-Leiste (0–100 %). Hinweise, wenn der Körper nicht ganz im Bild ist.

### Spielablauf
- Monster mit Lebenspunkten; jeder Liegestütz macht Schaden = Schaden der ausgerüsteten Waffe.
- Monster besiegt → Gold, nächste Stufe. HP wachsen pro Stufe um ×1,18, Gold um ×1,15.
- Alle 10 Stufen ein **Boss** (×5 HP, ×5 Gold, größer, eigene Farbe).
- Stufe 1 ist so eingestellt, dass das erste Monster mit ~5 Liegestützen fällt.
- Statistik: Liegestütze heute, gesamt, bester Satz am Stück, Volltreffer.

### Waffen und Shop
- 6 Waffen, jede deutlich stärker als die vorige und teurer:
  Holzknüppel (Start), Eisenschwert, Kriegshammer, Flammenaxt, Donnerspeer, Sternenklinge.
- Jede Waffe hat Upgrade-Stufen: +15 % Grundschaden pro Stufe, Kosten ×1,25 pro Stufe.
- Man rüstet genau eine Waffe aus; gekaufte Waffen bleiben im Inventar.
- Große Zahlen werden abgekürzt (1,3 K, 2,9 M, …).

### Monster (Blender)
- 4 eigene Low-Poly-Monster mit klaren Silhouetten und kräftigen Farben, z. B.
  Schleimklumpen, Pilzgolem, Steintroll, Schattendrache (Boss-Optik per Größe/Farbe).
- Statische Modelle; Leerlauf-Wippen, Treffer-Zucken, Aufblitzen und Umfallen macht der Code.
- Export als `.glb`, je Modell möglichst < 1 MB.
- Wenn ein Modell fehlt oder nicht lädt, zeigt das Spiel ein Ersatz-Monster aus einfachen Formen.

### Bildschirm (Hochformat)
```
┌──────────────────────────┐
│ Stufe 12   💰 3,4 K      │
│   [ 3D-Monster ]         │
│ ████████░░  2,9 M / 3 M  │
│ 🗡 Flammenaxt  1,3 K Dmg │
├──────────────────────────┤
│ [Kamerabild + Skelett] ▮ │  ← Tiefen-Leiste
│  Liegestütze: 23         │
└──────────────────────────┘
 [Kampf] [Shop] [Statistik]
```

### Sonstiges
- Ton (WebAudio, kurze Schlag-Geräusche) und Vibration bei Treffer, abschaltbar.
- Bildschirm bleibt an (Wake Lock), solange das Spiel läuft.
- Testmodus `?test`: Knopf „Liegestütz simulieren“, damit man ohne Kamera testen kann.

## Nach Prüfung ergänzt (meine Entscheidungen)

- **Strenge:** Tiefe streng (≤ 95° Ellbogen ist Pflicht), Körperlinie großzügig (≥ 150°).
  Langsame Wiederholungen sind ausdrücklich ok (0,5 s ist nur eine Untergrenze). Kurze
  Erkennungsaussetzer (< 0,5 s) setzen eine Wiederholung nicht zurück. Ziel: ≥ 90 % der
  sauberen Wiederholungen werden gezählt, halbe nie.
- **Kamera:** Frontkamera (man sieht sich selbst), Vorschau gespiegelt, Umschalt-Knopf auf
  Rückkamera. Beide Körperseiten zur Kamera funktionieren.
- **Bibliotheken liegen im Ordner** (three.js, MediaPipe-WASM und `pose_landmarker_lite.task`,
  feste Versionen), keine Abhängigkeit von CDNs oder Google-Servern; ca. 10–15 MB, für GitHub
  Pages unproblematisch. Damit klappt nach dem ersten Laden auch Offline-Betrieb (Service Worker).
- **Testmodus `?test`** bleibt drin. Schummeln über die URL oder `localStorage` ist bei einem
  Einzelspieler-Spiel ohne Server akzeptiert.
- **Monster** modelliere ich selbst in Blender; Ersatz-Monster nur als Rückfallebene.
- **Sprache:** nur Deutsch.
- **Leistung:** Ziel ≥ 15 Bilder/s für die Erkennung; die 3D-Szene rendert sparsam
  (niedrige Pixeldichte, keine Schatten), damit die Erkennung Vorrang hat.

## Zielgerät (vom Nutzer entschieden)

- **iPhone, Safari** (auch als Home-Bildschirm-App). Folgen:
  - Kamera erst nach Tipp auf „Start“ anfordern (Nutzergeste), `playsinline` am Video.
  - Ton (WebAudio) erst nach dieser Geste freischalten.
  - Vibration gibt es auf dem iPhone im Browser nicht → stattdessen Bildschirm-Wackeln und Aufblitzen.
  - Bildschirm-an: Wake Lock API (iOS ≥ 16.4), sonst Rückfall auf ein stummes, verstecktes Endlos-Video.
  - MediaPipe mit GPU-Beschleunigung, bei Fehler automatisch CPU.
  - Home-Bildschirm: `apple-touch-icon`, `apple-mobile-web-app-capable`, Statusleiste dunkel.

## Tempo (mein Vorschlag, vom Nutzer nicht widersprochen)

- Ausgelegt auf ca. **50 Liegestütze am Tag**: zweite Waffe nach dem ersten Tag,
  letzte Waffe (Sternenklinge) nach etwa 3 Wochen. Waffenschaden + Upgrades müssen das
  HP-Wachstum (×1,18 pro Stufe) einholen, damit es nie stockt.

## Dem Bauenden überlassen

- Genaue Balance-Werte über die genannten hinaus (Preise, Grundschäden).
- Gestaltung im Detail (Farben, Schrift, Animationen), solange sie zum Layout oben passen.
- Ordnerstruktur innerhalb von `Liegestuetz-Spiel/`.

## Beim Bauen abgewichen (mit Grund)

- **Gold wächst ×1,18 pro Stufe** (wie die HP) statt langsamer, und **Upgrades wirken
  zinseszinsartig** (×1,15 Schaden je Stufe, Kosten ×1,15). Mit linearen Upgrades
  stockte das Spiel in der Simulation (bis zu 754 Liegestütze für ein Monster). Jetzt:
  Eisenschwert nach ~32, Sternenklinge nach ~725 Liegestützen; ein Monster braucht nie
  mehr als 40, ein Boss nie mehr als 80 (in `tests/balance.test.mjs` geprüft).
- **Boss ist immer der Schattendrache** (alle 10 Stufen), die drei anderen Monster wechseln sich ab.
- **Kein Video-Trick gegen das Ausgehen des Bildschirms.** Wenn das iPhone die
  Wake-Lock-Funktion nicht kann, erscheint stattdessen ein Hinweis (Auto-Sperre hochsetzen).
- **Importmap** statt umgeschriebener Imports, damit three.js unverändert aus `vendor/` läuft.
- **Schaden mit Nachkommastellen** (1,15 statt 1), sonst sieht ein Upgrade nutzlos aus.
- Kein git auf dem PC, daher keine Commits.
