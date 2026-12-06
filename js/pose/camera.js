/** Startet die Kamera im <video>. Wirft Fehler mit .name (siehe cameraErrorMessage). */
export async function startCamera(video, facing = 'user') {
  if (typeof window !== 'undefined' && !window.isSecureContext) {
    throw Object.assign(new Error('insecure'), { name: 'InsecureContext' });
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    throw Object.assign(new Error('unsupported'), { name: 'NotSupportedError' });
  }
  stopCamera(video);
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: false,
    video: { facingMode: facing, width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 } },
  });
  video.srcObject = stream;
  video.setAttribute('playsinline', '');
  video.muted = true;
  await video.play();
  if (!video.videoWidth) {
    await new Promise((r) => video.addEventListener('loadedmetadata', r, { once: true }));
  }
}

export function stopCamera(video) {
  const s = video.srcObject;
  if (s && typeof s.getTracks === 'function') s.getTracks().forEach((t) => t.stop());
  video.srcObject = null;
}

export function cameraErrorMessage(err) {
  switch (err?.name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Kamera nicht erlaubt. Am iPhone: Einstellungen › Safari › Kamera › „Erlauben“ wählen, dann die Seite neu laden.';
    case 'NotFoundError':
    case 'OverconstrainedError':
      return 'Es wurde keine Kamera gefunden. Probier in den Einstellungen die andere Kamera.';
    case 'NotReadableError':
    case 'AbortError':
      return 'Die Kamera wird gerade von einer anderen App benutzt. Schließ sie und tippe nochmal auf Start.';
    case 'InsecureContext':
      return 'Die Kamera geht nur über https. Öffne das Spiel über deine GitHub-Pages-Adresse (https://…).';
    case 'NotSupportedError':
      return 'Dieser Browser kann die Kamera nicht nutzen. Öffne das Spiel am iPhone in Safari.';
    default:
      return 'Die Kamera konnte nicht gestartet werden. Lade die Seite neu und versuch es nochmal.';
  }
}
