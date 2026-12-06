import {
  WEAPONS, weapon, weaponDamage, upgradeCost, isBoss, monsterHp, goldReward, PERFECT_FACTOR,
} from './balance.js';

export const SAVE_KEY = 'pumpsmash.save.v1';

const dateKey = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

export function createState(now = new Date()) {
  return {
    version: 1,
    stage: 1,
    monsterHp: monsterHp(1),
    gold: 0,
    weapons: { knueppel: 0 },
    equipped: 'knueppel',
    stats: { total: 0, today: 0, todayDate: dateKey(now), bestSet: 0, currentSet: 0, perfect: 0 },
    settings: { sound: true, taunts: true, camera: 'user' },
  };
}

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

/** Liest den Spielstand; alles Kaputte oder Fehlende wird durch Startwerte ersetzt. Wirft nie. */
export function loadState(storage, now = new Date()) {
  const fresh = createState(now);
  let raw;
  try {
    raw = JSON.parse(storage.getItem(SAVE_KEY));
  } catch {
    return fresh;
  }
  if (!raw || typeof raw !== 'object' || raw.version !== 1) return fresh;

  const s = fresh;
  if (isNum(raw.stage) && raw.stage >= 1) s.stage = Math.floor(raw.stage);
  s.monsterHp = isNum(raw.monsterHp) && raw.monsterHp > 0 ? Math.min(raw.monsterHp, monsterHp(s.stage)) : monsterHp(s.stage);
  if (isNum(raw.gold) && raw.gold >= 0) s.gold = raw.gold;
  if (raw.weapons && typeof raw.weapons === 'object') {
    for (const w of WEAPONS) {
      const lvl = raw.weapons[w.id];
      if (isNum(lvl) && lvl >= 0) s.weapons[w.id] = Math.floor(lvl);
    }
  }
  if (typeof raw.equipped === 'string' && s.weapons[raw.equipped] !== undefined) s.equipped = raw.equipped;
  if (raw.stats && typeof raw.stats === 'object') {
    for (const k of ['total', 'today', 'bestSet', 'currentSet', 'perfect']) {
      if (isNum(raw.stats[k]) && raw.stats[k] >= 0) s.stats[k] = raw.stats[k];
    }
    if (typeof raw.stats.todayDate === 'string') s.stats.todayDate = raw.stats.todayDate;
  }
  if (raw.settings && typeof raw.settings === 'object') {
    if (typeof raw.settings.sound === 'boolean') s.settings.sound = raw.settings.sound;
    if (typeof raw.settings.taunts === 'boolean') s.settings.taunts = raw.settings.taunts;
    if (raw.settings.camera === 'user' || raw.settings.camera === 'environment') s.settings.camera = raw.settings.camera;
  }
  return s;
}

export function saveState(storage, s) {
  try {
    storage.setItem(SAVE_KEY, JSON.stringify(s));
  } catch {
    // Speicher voll oder gesperrt: Spiel läuft weiter, nur ohne Speichern.
  }
}

/** Ein gezählter Liegestütz. Verändert s. */
export function applyRep(s, { perfect, now = new Date() }) {
  const today = dateKey(now);
  if (s.stats.todayDate !== today) {
    s.stats.todayDate = today;
    s.stats.today = 0;
  }
  s.stats.total++;
  s.stats.today++;
  s.stats.currentSet++;
  if (perfect) s.stats.perfect++;

  const damage = weaponDamage(s.equipped, s.weapons[s.equipped]) * (perfect ? PERFECT_FACTOR : 1);
  const boss = isBoss(s.stage);
  s.monsterHp -= damage;
  if (s.monsterHp > 0) return { damage, killed: false, gold: 0, boss };

  const gold = goldReward(s.stage);
  s.gold += gold;
  s.stage++;
  s.monsterHp = monsterHp(s.stage);
  return { damage, killed: true, gold, boss };
}

export function endSet(s) {
  s.stats.bestSet = Math.max(s.stats.bestSet, s.stats.currentSet);
  s.stats.currentSet = 0;
}

export function buyWeapon(s, id) {
  const w = weapon(id);
  if (s.weapons[id] !== undefined || s.gold < w.price) return false;
  s.gold -= w.price;
  s.weapons[id] = 0;
  s.equipped = id;
  return true;
}

export function upgradeWeapon(s, id) {
  const lvl = s.weapons[id];
  if (lvl === undefined) return false;
  const cost = upgradeCost(id, lvl);
  if (s.gold < cost) return false;
  s.gold -= cost;
  s.weapons[id] = lvl + 1;
  return true;
}

export function equip(s, id) {
  if (s.weapons[id] === undefined) return false;
  s.equipped = id;
  return true;
}
