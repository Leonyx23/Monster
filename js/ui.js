import { WEAPONS, weaponDamage, upgradeCost, monsterHp, monsterFor, isBoss } from './game/balance.js';
import { formatNumber as fmt, formatDamage as fmtDmg } from './game/format.js';

const $ = (id) => document.getElementById(id);
const art = (id) => `<img src="icons/waffen/${id}.png" alt="">`;
const COIN = '<svg class="ic"><use href="#i-coin"/></svg>';

export function showScreen(name) {
  document.querySelectorAll('.screen').forEach((s) => s.classList.toggle('active', s.id === `screen-${name}`));
  document.querySelectorAll('#tabs button').forEach((b) => b.classList.toggle('active', b.dataset.screen === name));
}

/** Startet eine CSS-Animation per Klasse neu. */
function restartClass(el, cls) {
  el.classList.remove(cls);
  void el.offsetWidth;
  el.classList.add(cls);
}

let lastPct = 100;
let lastReps = 0;

export function renderHud(s) {
  const max = monsterHp(s.stage);
  $('stage').textContent = s.stage;
  $('boss-badge').hidden = !isBoss(s.stage);
  $('screen-kampf').classList.toggle('boss', isBoss(s.stage));
  $('gold').textContent = fmt(s.gold);
  $('shop-gold').textContent = fmt(s.gold);
  const pct = Math.max(0, Math.min(100, (s.monsterHp / max) * 100));
  $('hp-fill').style.width = `${pct}%`;
  // Schaden-Schleppe: hinkt hinterher (per CSS-Verzögerung), springt bei neuem Monster sofort mit
  const trail = $('hp-trail');
  if (pct > lastPct) {
    trail.style.transition = 'none';
    trail.style.width = `${pct}%`;
    void trail.offsetWidth;
    trail.style.transition = '';
  } else {
    trail.style.width = `${pct}%`;
  }
  lastPct = pct;
  if (s.stats.currentSet > lastReps) restartClass($('reps'), 'pop');
  lastReps = s.stats.currentSet;
  $('hp-text').textContent = `${fmt(Math.max(0, Math.ceil(s.monsterHp)))} / ${fmt(Math.ceil(max))}`;
  $('monster-name').textContent = monsterFor(s.stage).name;
  const w = WEAPONS.find((x) => x.id === s.equipped);
  $('weapon-name').innerHTML = `${art(w.id)}${w.name}${s.weapons[s.equipped] ? ` +${s.weapons[s.equipped]}` : ''}`;
  $('weapon-dmg').textContent = `${fmtDmg(weaponDamage(s.equipped, s.weapons[s.equipped]))} Schaden`;
  $('reps').textContent = s.stats.currentSet;
  $('today').textContent = s.stats.today;
}

/** handlers: { buy(id), upgrade(id), equip(id) } */
export function renderShop(s, handlers) {
  const list = $('shop-list');
  list.textContent = '';
  const ownedCount = WEAPONS.filter((w) => s.weapons[w.id] !== undefined).length;
  WEAPONS.forEach((w, i) => {
    const owned = s.weapons[w.id] !== undefined;
    const lvl = s.weapons[w.id] ?? 0;
    const card = document.createElement('div');
    card.className = `weapon-card${s.equipped === w.id ? ' equipped' : ''}${!owned && i > ownedCount ? ' locked' : ''}`;
    const dmgNow = weaponDamage(w.id, lvl);
    card.innerHTML = `
      <div class="art">${art(w.id)}</div>
      <h3>${w.name}${owned && lvl ? ` +${lvl}` : ''}</h3>
      <div class="meta">${fmtDmg(dmgNow)} Schaden${owned ? ` · nächste Stufe ${fmtDmg(weaponDamage(w.id, lvl + 1))}` : ''}</div>
      <div class="actions"></div>`;
    const actions = card.querySelector('.actions');
    const btn = (html, cls, enabled, fn) => {
      const b = document.createElement('button');
      b.className = cls;
      b.innerHTML = html;
      b.disabled = !enabled;
      b.addEventListener('click', fn);
      actions.appendChild(b);
    };
    const cost = (n) => `<span class="cost">${COIN}${fmt(n)}</span>`;
    if (!owned) {
      btn(`Kaufen ${cost(w.price)}`, 'buy', s.gold >= w.price, () => handlers.buy(w.id));
    } else {
      btn(`Verbessern ${cost(upgradeCost(w.id, lvl))}`, 'up', s.gold >= upgradeCost(w.id, lvl), () => handlers.upgrade(w.id));
      const on = s.equipped === w.id;
      btn(on ? 'Ausgerüstet' : 'Ausrüsten', on ? 'current' : '', !on, () => handlers.equip(w.id));
    }
    list.appendChild(card);
  });
}

export function renderStats(s) {
  const items = [
    [s.stats.today, 'Liegestütze heute'],
    [s.stats.total, 'Liegestütze gesamt'],
    [Math.max(s.stats.bestSet, s.stats.currentSet), 'Bester Satz am Stück'],
    [s.stats.perfect, 'Volltreffer'],
    [s.stage - 1, 'Monster besiegt'],
    [Object.keys(s.weapons).length, `von ${WEAPONS.length} Waffen`],
  ];
  $('stats').innerHTML = items.map(([v, l]) => `<div class="stat"><b>${fmt(v)}</b><span>${l}</span></div>`).join('');
  $('set-sound').checked = s.settings.sound;
  $('set-taunts').checked = s.settings.taunts;
  $('set-camera').checked = s.settings.camera === 'environment';
}

export function setDepth(depth) {
  const fill = $('depth-fill');
  fill.style.height = `${Math.round(depth * 100)}%`;
  fill.classList.toggle('deep', depth >= 0.91);
}

export function setHint(text) {
  const el = $('hint');
  el.hidden = !text;
  if (text) el.textContent = text;
}

export function setCamStatus(text) { $('cam-status').textContent = text || ''; }

let bubbleTimer = 0;
export function setBubble(text) {
  const el = $('bubble');
  clearTimeout(bubbleTimer);
  el.textContent = text;
  el.hidden = false;
  requestAnimationFrame(() => el.classList.add('show'));
  bubbleTimer = setTimeout(() => {
    el.classList.remove('show');
    bubbleTimer = setTimeout(() => { el.hidden = true; }, 250);
  }, 3500);
}

/** strong: Volltreffer oder Kill. Normale Treffer wackeln nur in der 3D-Szene. */
/** Kurzes Banner beim Betreten einer neuen Ebene. */
export function showEbene(number, name) {
  $('ebene-banner')?.remove();
  const el = document.createElement('div');
  el.id = 'ebene-banner';
  el.setAttribute('role', 'status');
  const small = document.createElement('small');
  small.textContent = `Ebene ${number}`;
  const b = document.createElement('b');
  b.textContent = name;
  el.append(small, b);
  $('monster-wrap').appendChild(el);
  el.addEventListener('animationend', () => el.remove());
}

export function shake(strong = false) {
  if (!strong) return;
  const el = $('app');
  el.classList.remove('shake', 'flash');
  void el.offsetWidth; // Animation neu starten
  el.classList.add('shake', 'flash');
}
