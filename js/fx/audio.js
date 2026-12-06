// Kurze Spielklänge, live erzeugt (keine Audiodateien). Muss nach einem Tipp freigeschaltet werden (iPhone).
let ctx = null;
let enabled = true;

export function unlockAudio() {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return;
  if (!ctx) ctx = new AC();
  if (ctx.state === 'suspended') ctx.resume();
  // stummer Mini-Ton weckt iOS-Audio auf
  const o = ctx.createOscillator(), g = ctx.createGain();
  g.gain.value = 0;
  o.connect(g).connect(ctx.destination);
  o.start(); o.stop(ctx.currentTime + 0.01);
}

export function setSoundEnabled(on) { enabled = on; }

function tone(freq, dur, { type = 'square', vol = 0.15, slide = 0, delay = 0 } = {}) {
  const t = ctx.currentTime + delay;
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type;
  o.frequency.setValueAtTime(freq, t);
  if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(30, freq + slide), t + dur);
  g.gain.setValueAtTime(vol, t);
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g).connect(ctx.destination);
  o.start(t); o.stop(t + dur + 0.02);
}

function noise(dur, vol = 0.2) {
  const t = ctx.currentTime;
  const buf = ctx.createBuffer(1, Math.floor(ctx.sampleRate * dur), ctx.sampleRate);
  const d = buf.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
  const src = ctx.createBufferSource(), g = ctx.createGain(), f = ctx.createBiquadFilter();
  f.type = 'lowpass'; f.frequency.value = 1800;
  g.gain.value = vol;
  src.buffer = buf;
  src.connect(f).connect(g).connect(ctx.destination);
  src.start(t);
}

const ready = () => enabled && ctx && ctx.state === 'running';

export const sfx = {
  hit() { if (!ready()) return; noise(0.12, 0.25); tone(140, 0.15, { type: 'sine', vol: 0.35, slide: -80 }); },
  perfect() { if (!ready()) return; noise(0.15, 0.3); tone(180, 0.18, { type: 'sine', vol: 0.4, slide: -100 }); tone(880, 0.12, { vol: 0.08, delay: 0.03 }); },
  kill() { if (!ready()) return; [523, 659, 784, 1046].forEach((f, i) => tone(f, 0.14, { vol: 0.1, delay: i * 0.07 })); },
  buy() { if (!ready()) return; tone(988, 0.08, { vol: 0.1 }); tone(1319, 0.18, { vol: 0.1, delay: 0.08 }); },
  error() { if (!ready()) return; tone(200, 0.15, { type: 'sawtooth', vol: 0.06 }); },
};
