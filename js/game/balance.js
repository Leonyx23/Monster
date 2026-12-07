// Alle Spielzahlen an einer Stelle. Tempo-Ziel (siehe tests/balance.test.mjs):
// ~50 Liegestütze/Tag → Eisenschwert am ersten Tag, Sternenklinge nach ~3 Wochen.

export const HP_GROWTH = 1.18;
// Gold wächst gleich schnell wie die HP; mit ×1,15 würde der Aufwand pro Monster alle ~10 Stufen doppelt so groß.
export const GOLD_GROWTH = 1.18;
export const BOSS_FACTOR = 5;
export const UPGRADE_DAMAGE = 1.15; // +15 % pro Stufe (Zinseszins)
// Gleich dem Schadensplus: so halten Upgrades mit den Monstern Schritt und das Spiel stockt auch nach der letzten Waffe nicht.
export const UPGRADE_COST_GROWTH = 1.15;
export const PERFECT_FACTOR = 1.5;

const BASE_HP = 5;
const BASE_GOLD = 10;

export const WEAPONS = [
  { id: 'knueppel', name: 'Holzknüppel', icon: '🪵', baseDamage: 1, price: 0, upgradeBase: 5 },
  { id: 'schwert', name: 'Eisenschwert', icon: '🗡️', baseDamage: 5, price: 50, upgradeBase: 12 },
  { id: 'hammer', name: 'Kriegshammer', icon: '🔨', baseDamage: 30, price: 600, upgradeBase: 90 },
  { id: 'axt', name: 'Flammenaxt', icon: '🪓', baseDamage: 200, price: 9_000, upgradeBase: 1_200 },
  { id: 'speer', name: 'Donnerspeer', icon: '⚡', baseDamage: 1_400, price: 200_000, upgradeBase: 25_000 },
  { id: 'klinge', name: 'Sternenklinge', icon: '✨', baseDamage: 10_000, price: 40_000_000, upgradeBase: 150_000 },
];

export function weapon(id) {
  const w = WEAPONS.find((x) => x.id === id);
  if (!w) throw new Error(`Unbekannte Waffe: ${id}`);
  return w;
}

export function weaponDamage(id, level) {
  return weapon(id).baseDamage * UPGRADE_DAMAGE ** level;
}

/** Kosten für Stufe level → level + 1. */
export function upgradeCost(id, level) {
  return Math.ceil(weapon(id).upgradeBase * UPGRADE_COST_GROWTH ** level);
}

export function isBoss(stage) {
  return stage % 10 === 0;
}

export function monsterHp(stage) {
  return BASE_HP * HP_GROWTH ** (stage - 1) * (isBoss(stage) ? BOSS_FACTOR : 1);
}

const m = (id, name) => ({ id, name });
export const STAGES_PER_EBENE = 20;
/** Je Ebene 6 normale Monster im Wechsel, Boss auf Stufe 10 und 20 der Ebene. Nach der letzten Ebene geht es von vorn los. */
export const EBENEN = [
  {
    id: 'keller', name: 'Gewölbekeller',
    normal: [m('schleim', 'Schleimklumpen'), m('pilzgolem', 'Pilzgolem'), m('steintroll', 'Steintroll'),
      m('glutkaefer', 'Glutkäfer'), m('moorkroete', 'Moorkröte'), m('eisgeist', 'Eisgeist')],
    bosses: [m('schattendrache', 'Schattendrache'), m('schmiedegolem', 'Schmiedegolem')],
  },
  {
    id: 'gruft', name: 'Versunkene Gruft',
    normal: [m('skelett', 'Skelettkrieger'), m('knochenhund', 'Knochenhund'), m('mumie', 'Mumie'),
      m('gruftspinne', 'Gruftspinne'), m('irrlicht', 'Irrlicht'), m('ghul', 'Ghul')],
    bosses: [m('lich', 'Lich'), m('knochendrache', 'Knochendrache')],
  },
  {
    id: 'hoelle', name: 'Höllenschlund',
    normal: [m('lavawurm', 'Lavawurm'), m('feuerimp', 'Feuerimp'), m('magmakrabbe', 'Magmakrabbe'),
      m('aschegeist', 'Aschegeist'), m('salamander', 'Salamander'), m('hoellenhund', 'Höllenhund')],
    bosses: [m('feuertitan', 'Feuertitan'), m('daemonenfuerst', 'Dämonenfürst')],
  },
];
export const MONSTER_IDS = EBENEN.flatMap((e) => [...e.normal, ...e.bosses].map((x) => x.id));

export function ebeneFor(stage) {
  return EBENEN[Math.floor((stage - 1) / STAGES_PER_EBENE) % EBENEN.length];
}

export function monsterFor(stage) {
  const e = ebeneFor(stage);
  const local = ((stage - 1) % STAGES_PER_EBENE) + 1;
  if (!isBoss(stage)) return e.normal[(local - 1) % e.normal.length];
  return local === STAGES_PER_EBENE ? e.bosses[1] : e.bosses[0];
}

export function goldReward(stage) {
  return BASE_GOLD * GOLD_GROWTH ** (stage - 1) * (isBoss(stage) ? BOSS_FACTOR : 1);
}
