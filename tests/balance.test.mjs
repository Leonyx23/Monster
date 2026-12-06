import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  WEAPONS, weaponDamage, upgradeCost, isBoss, monsterHp, goldReward, monsterFor,
} from '../js/game/balance.js';

test('Monster je Stufe', () => {
  assert.deepEqual(
    [1, 2, 3, 4, 5, 6].map((s) => monsterFor(s).id),
    ['schleim', 'pilzgolem', 'steintroll', 'glutkaefer', 'moorkroete', 'eisgeist'],
  );
  assert.equal(monsterFor(7).id, 'schleim');
  assert.equal(monsterFor(11).id, 'moorkroete'); // (11 - 1) % 6 = 4
  assert.equal(monsterFor(10).id, 'schattendrache');
  assert.equal(monsterFor(20).id, 'schmiedegolem');
  assert.equal(monsterFor(30).id, 'schattendrache');
  assert.equal(monsterFor(40).id, 'schmiedegolem');
});

test('Monster-IDs sind genau die 8 bekannten', () => {
  const known = ['schleim', 'pilzgolem', 'steintroll', 'glutkaefer', 'moorkroete', 'eisgeist', 'schattendrache', 'schmiedegolem'];
  for (let s = 1; s <= 100; s++) assert.ok(known.includes(monsterFor(s).id), `Stufe ${s}: ${monsterFor(s).id}`);
});

const close = (a, b) => Math.abs(a - b) < 1e-9;

test('Waffenliste', () => {
  assert.deepEqual(WEAPONS.map((w) => w.id), ['knueppel', 'schwert', 'hammer', 'axt', 'speer', 'klinge']);
  assert.equal(WEAPONS[0].price, 0);
  for (let i = 1; i < WEAPONS.length; i++) {
    assert.ok(WEAPONS[i].baseDamage > WEAPONS[i - 1].baseDamage);
    assert.ok(WEAPONS[i].price > WEAPONS[i - 1].price);
  }
});

test('Wachstum pro Stufe und Boss', () => {
  assert.ok(close(monsterHp(2) / monsterHp(1), 1.18));
  assert.ok(close(goldReward(2) / goldReward(1), 1.18));
  assert.ok(isBoss(10) && isBoss(20) && !isBoss(9) && !isBoss(1));
  assert.ok(close(monsterHp(10) / monsterHp(9), 1.18 * 5));
  assert.ok(close(goldReward(10) / goldReward(9), 1.18 * 5));
});

test('erstes Monster fällt mit ~5 Liegestützen', () => {
  const reps = Math.ceil(monsterHp(1) / weaponDamage('knueppel', 0));
  assert.ok(reps >= 4 && reps <= 6, `Liegestütze: ${reps}`);
});

test('Upgrade +15 % pro Stufe (Zinseszins), Kosten ×1,15', () => {
  assert.ok(close(weaponDamage('schwert', 2) / weaponDamage('schwert', 0), 1.15 * 1.15));
  const r = upgradeCost('klinge', 3) / upgradeCost('klinge', 2);
  assert.ok(Math.abs(r - 1.15) < 1e-5, `Verhältnis ${r}`);
});

/** Gieriger Spieler: kauft die nächste Waffe sobald bezahlbar, sonst günstigstes Upgrade der ausgerüsteten Waffe. */
function simulate(maxReps = 5000) {
  let stage = 1, hp = monsterHp(1), gold = 0, reps = 0, repsThisMonster = 0, worst = 0, worstBoss = 0;
  let owned = 0; const levels = [0, 0, 0, 0, 0, 0];
  const milestones = {};
  while (reps < maxReps && milestones.klinge === undefined) {
    // einkaufen
    for (;;) {
      const next = WEAPONS[owned + 1];
      if (next && gold >= next.price) {
        gold -= next.price; owned++; milestones[next.id] = reps; continue;
      }
      const cost = upgradeCost(WEAPONS[owned].id, levels[owned]);
      // nur upgraden, wenn das nicht den nächsten Waffenkauf stark verzögert: spare, wenn nächste Waffe < 3× Upgradekosten entfernt
      if (gold >= cost && !(next && next.price - gold < cost * 3)) { gold -= cost; levels[owned]++; continue; }
      break;
    }
    if (milestones.klinge !== undefined) break;
    reps++; repsThisMonster++;
    hp -= weaponDamage(WEAPONS[owned].id, levels[owned]);
    if (hp <= 0) {
      gold += goldReward(stage);
      if (isBoss(stage)) worstBoss = Math.max(worstBoss, repsThisMonster);
      else worst = Math.max(worst, repsThisMonster);
      stage++; hp = monsterHp(stage); repsThisMonster = 0;
    }
  }
  return { milestones, worst, worstBoss, stage, reps };
}

test('Tempo: ~50 Liegestütze/Tag', () => {
  const r = simulate();
  assert.ok(r.milestones.schwert >= 25 && r.milestones.schwert <= 80, `Eisenschwert nach ${r.milestones.schwert}`);
  assert.ok(r.milestones.klinge >= 700 && r.milestones.klinge <= 1400, `Sternenklinge nach ${r.milestones.klinge}`);
  assert.ok(r.worst <= 40, `ein Monster brauchte ${r.worst} Liegestütze`);
  assert.ok(r.worstBoss <= 80, `ein Boss brauchte ${r.worstBoss} Liegestütze`);
});

test('kein Stocken nach der letzten Waffe: Upgrades halten mit den Monstern Schritt', () => {
  const start = simulate();
  let stage = start.stage, hp = monsterHp(stage), gold = 0, lvl = 0, cur = 0;
  const perMonster = [];
  for (let i = 0; i < 3000; i++) {
    while (gold >= upgradeCost('klinge', lvl)) { gold -= upgradeCost('klinge', lvl); lvl++; }
    cur++; hp -= weaponDamage('klinge', lvl);
    if (hp <= 0) { if (!isBoss(stage)) perMonster.push(cur); gold += goldReward(stage); stage++; hp = monsterHp(stage); cur = 0; }
  }
  const late = perMonster.slice(-10);
  assert.ok(late.length === 10 && Math.max(...late) <= 40, `spät: ${perMonster.join(',')}`);
});
