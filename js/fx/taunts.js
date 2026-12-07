import LINES from './tauntLines.js';

const ENDPOINT = 'https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions';
const MIN_GAP_MS = 30000;

const PERSONALITY = {
  schleim: 'frech und glibberig',
  pilzgolem: 'verschlafen und weise',
  steintroll: 'stolz und etwas dumm',
  glutkaefer: 'hektisch und heißblütig',
  moorkroete: 'mürrisch, quakt gern',
  eisgeist: 'kühl und geheimnisvoll',
  schattendrache: 'dramatisch und eitel (Boss)',
  schmiedegolem: 'laut, stolz auf seine Hammerschläge (Boss)',
  skelett: 'klappernd und pflichtbewusst',
  knochenhund: 'verspielt, will Knochen',
  mumie: 'uralt und beleidigt',
  gruftspinne: 'schleichend und kichernd',
  irrlicht: 'flüsternd und neckisch',
  ghul: 'immer hungrig und schmatzend',
  lich: 'arrogant und gelehrt (Boss)',
  knochendrache: 'uralt, grollend und düster (Boss)',
  lavawurm: 'träge und blubbernd',
  feuerimp: 'frech und kichernd',
  magmakrabbe: 'zickig, klappert mit Scheren',
  aschegeist: 'melancholisch und rauchig',
  salamander: 'eitel und flink',
  hoellenhund: 'bellend und übermütig',
  feuertitan: 'donnernd und gewaltig (Boss)',
  daemonenfuerst: 'großspurig und theatralisch (Boss)',
};

const EVENT_TEXT = {
  spawn: 'Du erscheinst gerade vor dem Spieler.',
  boss: 'Du erscheinst als Boss vor dem Spieler.',
  low: 'Du hast nur noch wenig Lebenspunkte.',
  kill: 'Der Spieler hat dich gerade besiegt.',
  setEnd: 'Der Spieler hat gerade einen Satz Liegestütze beendet.',
};

function prompts(event, c) {
  const who = event === 'setEnd'
    ? 'Du bist ein ruppiger, aber herzlicher Schmiedemeister und Trainer'
    : `Du bist das Monster ${c.monsterName}, ${PERSONALITY[c.monsterId] ?? 'freundlich-fies'}`;
  const system = `${who} in einem familienfreundlichen Liegestütz-Spiel. `
    + 'Antworte mit genau einem kurzen deutschen Satz, höchstens 12 Wörter, ohne Emoji, ohne Anführungszeichen.';
  const user = `${EVENT_TEXT[event] ?? ''} Monster: ${c.monsterName}. Stufe ${c.stage}, `
    + `Liegestütze im Satz ${c.reps}, Lebenspunkte ${c.hpPercent} Prozent, bester Satz ${c.bestSet}.`;
  return [{ role: 'system', content: system }, { role: 'user', content: user }];
}

function sanitize(text) {
  let s = String(text ?? '').trim().split('\n')[0];
  s = s.replace(/\p{Extended_Pictographic}|️/gu, '').replace(/\s+/g, ' ').trim();
  s = s.replace(/^["'„“”«»*\s]+|["'“”«»*\s]+$/g, '');
  if (s.length > 90) {
    s = s.slice(0, 90);
    const i = s.lastIndexOf(' ');
    if (i > 0) s = s.slice(0, i);
  }
  return s;
}

export function createTaunts({ fetchImpl = globalThis.fetch, now = () => Date.now(), isEnabled = () => true, timeoutMs = 3000 } = {}) {
  let lastNet = -Infinity;
  let lastLine = '';

  const fill = (t, c) => t.replace('{reps}', c.reps).replace('{stage}', c.stage);

  function fallback(event, c) {
    const group = event === 'setEnd' ? LINES.coach : (LINES[c.monsterId] ?? LINES.boss);
    const pool = group[event] ?? LINES.boss[event] ?? LINES.boss.spawn;
    const options = pool.map((t) => fill(t, c));
    const fresh = options.filter((t) => t !== lastLine);
    const line = (fresh.length ? fresh : options)[Math.floor(Math.random() * (fresh.length || options.length))];
    return line;
  }

  async function ask(event, c) {
    const ctrl = new AbortController();
    let timer;
    const timeout = new Promise((_, rej) => { timer = setTimeout(() => { ctrl.abort(); rej(new Error('timeout')); }, timeoutMs); });
    try {
      const res = await Promise.race([
        fetchImpl(ENDPOINT, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ model: 'Meta-Llama-3_3-70B-Instruct', max_tokens: 40, temperature: 1, messages: prompts(event, c) }),
          signal: ctrl.signal,
        }),
        timeout,
      ]);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await Promise.race([res.json(), timeout]);
      return sanitize(data?.choices?.[0]?.message?.content);
    } finally {
      clearTimeout(timer);
    }
  }

  return {
    async say(event, ctx = {}) {
      const c = { reps: 0, stage: 1, hpPercent: 100, bestSet: 0, ...ctx };
      let line = '';
      try {
        if (isEnabled() && typeof fetchImpl === 'function' && now() - lastNet >= MIN_GAP_MS) {
          lastNet = now();
          line = await ask(event, c);
        }
      } catch {
        line = '';
      }
      line ||= fallback(event, c);
      lastLine = line;
      return line;
    },
  };
}
