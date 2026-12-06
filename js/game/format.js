const UNITS = [
  [1e12, 'Bio'],
  [1e9, 'Mrd'],
  [1e6, 'M'],
  [1e3, 'K'],
];

/** Kurze deutsche Schreibweise für Spielzahlen: 1300 → "1,3 K", 2.99e6 → "2,99 M". */
export function formatNumber(n) {
  if (!Number.isFinite(n)) return n > 0 ? '∞' : '0';
  if (n < 0) return '-' + formatNumber(-n);
  if (n < 1000) return String(Math.floor(n));
  if (n >= 1e15) {
    const [m, e] = n.toExponential(2).split('e');
    return `${trim(m)}e${Number(e)}`;
  }
  for (const [value, name] of UNITS) {
    if (n >= value) return `${trim(threeDigits(n / value))} ${name}`;
  }
  return String(Math.floor(n));
}

/** Wie formatNumber, aber unter 1000 mit bis zu 3 gültigen Ziffern (1,15 statt 1). */
export function formatDamage(n) {
  if (Number.isFinite(n) && n >= 0 && n < 1000) return trim(threeDigits(n));
  return formatNumber(n);
}

/** Höchstens 3 gültige Ziffern, abgerundet (nie mehr anzeigen als vorhanden). */
function threeDigits(x) {
  const decimals = x >= 100 ? 0 : x >= 10 ? 1 : 2;
  const f = 10 ** decimals;
  return (Math.floor(x * f + 1e-9) / f).toFixed(decimals);
}

function trim(s) {
  return s.includes('.') ? s.replace(/0+$/, '').replace(/\.$/, '').replace('.', ',') : s;
}
