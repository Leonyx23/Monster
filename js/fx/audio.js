// Kurze Spielklänge, live erzeugt (keine Audiodateien). Muss nach einem Tipp freigeschaltet werden (iPhone).
let ctx = null;
let out = null;        // Master: Pegel + Limiter, damit sich überlagernde Klänge nicht übersteuern
let noiseBuf = null;
let enabled = true;

export function unlockAudio() {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return;
  if (!ctx) {
    ctx = new AC();
    const limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -10; limiter.knee.value = 12; limiter.ratio.value = 8;
    limiter.attack.value = 0.003; limiter.release.value = 0.15;
    out = ctx.createGain();
    out.gain.value = 0.8;
    out.connect(limiter).connect(ctx.destination);
    // 1 s weißes Rauschen, wird für alle Klänge wiederverwendet
    noiseBuf = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
    const d = noiseBuf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    // iOS pausiert den Kontext z. B. nach einem Anruf oder Tab-Wechsel
    document.addEventListener('visibilitychange', () => { if (!document.hidden) resume(); });
  }
  resume();
  // stummer Mini-Ton weckt iOS-Audio auf
  const o = ctx.createOscillator(), g = ctx.createGain();
  g.gain.value = 0;
  o.connect(g).connect(ctx.destination);
  o.start(); o.stop(ctx.currentTime + 0.01);
}

function resume() {
  if (ctx && ctx.state !== 'running' && ctx.state !== 'closed') ctx.resume().catch(() => {});
}

export function setSoundEnabled(on) { enabled = on; }

const rnd = (spread) => 1 + (Math.random() * 2 - 1) * spread;

/** Ton mit weichem Einsatz. `to` = Zielfrequenz am Ende. */
function tone(freq, dur, { type = 'sine', vol = 0.2, to = 0, delay = 0 } = {}) {
  const t = ctx.currentTime + delay;
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type;
  o.frequency.setValueAtTime(freq, t);
  if (to) o.frequency.exponentialRampToValueAtTime(Math.max(20, to), t + dur);
  g.gain.setValueAtTime(0.0001, t);
  g.gain.linearRampToValueAtTime(vol, t + 0.004);
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g).connect(out);
  o.start(t); o.stop(t + dur + 0.02);
}

/** Gefiltertes Rauschen. `to` = Filterfrequenz am Ende (Sweep). */
function noise(dur, { vol = 0.2, type = 'lowpass', freq = 1800, to = 0, delay = 0 } = {}) {
  const t = ctx.currentTime + delay;
  const src = ctx.createBufferSource(), g = ctx.createGain(), f = ctx.createBiquadFilter();
  src.buffer = noiseBuf;
  f.type = type;
  f.frequency.setValueAtTime(freq, t);
  if (to) f.frequency.exponentialRampToValueAtTime(Math.max(40, to), t + dur);
  g.gain.setValueAtTime(vol, t);
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  src.connect(f).connect(g).connect(out);
  src.start(t, Math.random() * 0.4, dur + 0.02);
}

const ready = () => enabled && ctx && ctx.state === 'running';

export const sfx = {
  // Treffer: dumpfer Schlag mit leicht zufälliger Tonhöhe plus kurzes Knacken
  hit() {
    if (!ready()) return;
    const p = rnd(0.08);
    tone(170 * p, 0.14, { vol: 0.5, to: 55 * p });
    noise(0.07, { vol: 0.28, type: 'bandpass', freq: 1500 * p, to: 500 });
  },
  // Volltreffer: tieferer, längerer Schlag, Metallklang obendrauf
  perfect() {
    if (!ready()) return;
    const p = rnd(0.05);
    tone(120 * p, 0.3, { vol: 0.65, to: 38 * p });
    noise(0.16, { vol: 0.35, freq: 2400, to: 400 });
    tone(1320 * p, 0.4, { type: 'triangle', vol: 0.07, delay: 0.02 });
    tone(1990 * p, 0.3, { type: 'triangle', vol: 0.05, delay: 0.02 });
  },
  // Besiegt: Wumm, Grollen, danach ein kurzer aufsteigender Dreiklang
  kill() {
    if (!ready()) return;
    tone(95, 0.5, { vol: 0.6, to: 30, delay: 0.04 });
    noise(0.5, { vol: 0.3, freq: 900, to: 120, delay: 0.04 });
    [392, 494, 587].forEach((f, i) => tone(f, 0.22, { type: 'triangle', vol: 0.09, delay: 0.3 + i * 0.09 }));
  },
  // Boss erscheint: tiefes Dröhnen, zwei schwere Schläge
  boss() {
    if (!ready()) return;
    tone(58, 1.1, { type: 'sawtooth', vol: 0.16, to: 40 });
    tone(43, 1.1, { vol: 0.5, to: 32 });
    noise(0.9, { vol: 0.28, freq: 500, to: 90 });
    tone(80, 0.35, { vol: 0.6, to: 30, delay: 0.32 });
    noise(0.25, { vol: 0.3, freq: 1200, to: 200, delay: 0.32 });
  },
  // Kaufen: Münzklang
  buy() {
    if (!ready()) return;
    tone(1568, 0.07, { type: 'triangle', vol: 0.12 });
    tone(2349, 0.32, { type: 'triangle', vol: 0.11, delay: 0.07 });
  },
  // Verbessern: Hammerschlag auf den Amboss, danach ein heller Klang
  upgrade() {
    if (!ready()) return;
    tone(220, 0.12, { vol: 0.5, to: 90 });
    noise(0.06, { vol: 0.3, type: 'bandpass', freq: 3000 });
    tone(1175, 0.5, { type: 'triangle', vol: 0.08, delay: 0.02 });
    tone(1760, 0.4, { type: 'triangle', vol: 0.06, delay: 0.09 });
  },
  error() { if (!ready()) return; tone(200, 0.15, { type: 'sawtooth', vol: 0.06 }); },
};
