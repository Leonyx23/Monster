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

const NORMAL_MONSTERS = [
  { id: 'schleim', name: 'Schleimklumpen' },
  { id: 'pilzgolem', name: 'Pilzgolem' },
  { id: 'steintroll', name: 'Steintroll' },
  { id: 'glutkaefer', name: 'Glutkäfer' },
  { id: 'moorkroete', name: 'Moorkröte' },
  { id: 'eisgeist', name: 'Eisgeist' },
];
const BOSS_MONSTERS = [
  { id: 'schattendrache', name: 'Schattendrache' },
  { id: 'schmiedegolem', name: 'Schmiedegolem' },
];

/** Welches Monster auf welcher Stufe kommt: normale wechseln sich ab, Bosse wechseln zwischen Drache (10, 30, …) und Schmiedegolem (20, 40, …). */
export function monsterFor(stage) {
  if (!isBoss(stage)) return NORMAL_MONSTERS[(stage - 1) % NORMAL_MONSTERS.length];
  return stage % 20 === 0 ? BOSS_MONSTERS[1] : BOSS_MONSTERS[0];
}

export function goldReward(stage) {
  return BASE_GOLD * GOLD_GROWTH ** (stage - 1) * (isBoss(stage) ? BOSS_FACTOR : 1);
}
