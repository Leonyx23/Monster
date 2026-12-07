import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createTaunts } from '../js/fx/taunts.js';
import LINES from '../js/fx/tauntLines.js';
import { EBENEN } from '../js/game/balance.js';

const ctx = { monsterId: 'schleim', monsterName: 'Schleimklumpen', stage: 3, reps: 7, hpPercent: 25, bestSet: 12 };
const reply = (content) => async () => ({ ok: true, json: async () => ({ choices: [{ message: { content } }] }) });
const all = (id, ev) => LINES[id][ev].map((t) => t.replace('{reps}', ctx.reps).replace('{stage}', ctx.stage));

test('jedes Monster hat eigene Ersatzsprüche, Bosse auch für den Boss-Auftritt', () => {
  for (const e of EBENEN) {
    for (const { id } of [...e.normal, ...e.bosses]) {
      for (const ev of ['spawn', 'low', 'kill']) assert.ok(LINES[id]?.[ev]?.length >= 3, `${id}.${ev}`);
    }
    for (const { id } of e.bosses) assert.ok(LINES[id].boss?.length >= 3, `${id}.boss`);
  }
});

test('Erfolg: Antwort wird bereinigt', async () => {
  const t = createTaunts({ fetchImpl: reply('  *"Na, du Muskelzwerg!"* 💪\nZweite Zeile') });
  assert.equal(await t.say('spawn', ctx), 'Na, du Muskelzwerg!');
});

test('Antwort wird auf 90 Zeichen an Wortgrenze gekürzt', async () => {
  const t = createTaunts({ fetchImpl: reply('wort '.repeat(40)) });
  const line = await t.say('spawn', ctx);
  assert.ok(line.length <= 90 && line.endsWith('wort'));
});

test('zweiter Aufruf innerhalb von 30 s ruft fetch nicht auf', async () => {
  let calls = 0, time = 1000;
  const t = createTaunts({ fetchImpl: async (...a) => { calls++; return reply('Hallo')(...a); }, now: () => time });
  assert.equal(await t.say('spawn', ctx), 'Hallo');
  time += 29000;
  assert.ok(all('schleim', 'low').includes(await t.say('low', ctx)));
  assert.equal(calls, 1);
  time += 1000;
  await t.say('kill', ctx);
  assert.equal(calls, 2);
});

test('fetch ohne Antwort: Ersatzspruch nach Timeout', async () => {
  const t = createTaunts({ fetchImpl: () => new Promise(() => {}), timeoutMs: 30 });
  assert.ok(all('schleim', 'spawn').includes(await t.say('spawn', ctx)));
});

test('fetch schlägt fehl, HTTP-Fehler oder leere Antwort: Ersatzspruch', async () => {
  const bad = [
    async () => { throw new Error('offline'); },
    async () => ({ ok: false, status: 429, json: async () => ({}) }),
    async () => ({ ok: true, json: async () => { throw new Error('kein JSON'); } }),
    reply('""'),
  ];
  for (const fetchImpl of bad) {
    const t = createTaunts({ fetchImpl });
    assert.ok(all('schleim', 'kill').includes(await t.say('kill', ctx)));
  }
});

test('deaktiviert: Ersatzspruch, fetch wird nie aufgerufen', async () => {
  let calls = 0;
  const t = createTaunts({ fetchImpl: async () => { calls++; }, isEnabled: () => false });
  assert.ok(all('schleim', 'spawn').includes(await t.say('spawn', ctx)));
  assert.equal(calls, 0);
});

test('Anfrage: kein Authorization-Header, nur erlaubte Zahlen', async () => {
  let req;
  const t = createTaunts({ fetchImpl: async (url, init) => { req = { url, init }; return reply('Hi')(); } });
  await t.say('low', ctx);
  assert.equal(req.url, 'https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions');
  assert.deepEqual(req.init.headers, { 'Content-Type': 'application/json' });
  const body = JSON.parse(req.init.body);
  assert.equal(body.model, 'Meta-Llama-3_3-70B-Instruct');
  assert.equal(body.max_tokens, 40);
  const user = body.messages[1].content;
  assert.deepEqual(user.match(/\d+/g), ['3', '7', '25', '12']);
  assert.ok(!/schleim\b/.test(user) && user.includes('Schleimklumpen'));
});

test('Platzhalter werden gefüllt, nie zweimal dieselbe Zeile hintereinander', async () => {
  const t = createTaunts({ isEnabled: () => false });
  let prev = '';
  for (let i = 0; i < 40; i++) {
    const line = await t.say('setEnd', ctx);
    assert.ok(!line.includes('{'), line);
    assert.notEqual(line, prev);
    prev = line;
  }
  assert.ok((await t.say('spawn', { ...ctx, monsterId: 'unbekannt' })).length > 0);
});
