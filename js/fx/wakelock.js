// Hält den Bildschirm an, solange trainiert wird (iOS ab 16.4 in Safari, ab 18.4 auch als Home-Bildschirm-App).
let lock = null;
let wanted = false;

export async function keepScreenOn() {
  wanted = true;
  return request();
}

async function request() {
  if (!('wakeLock' in navigator)) return false;
  try {
    lock = await navigator.wakeLock.request('screen');
    lock.addEventListener('release', () => { lock = null; });
    return true;
  } catch {
    return false;
  }
}

export function releaseScreen() {
  wanted = false;
  lock?.release();
  lock = null;
}

export const wakeLockSupported = () => 'wakeLock' in navigator;

document.addEventListener('visibilitychange', () => {
  if (wanted && document.visibilityState === 'visible' && !lock) request();
});
