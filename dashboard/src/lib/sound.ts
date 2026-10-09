/**
 * Alert sounds made with Web Audio (no audio files). Browsers only allow sound after the user has interacted with
 * the page, so the audio context is (re)started on the first click / key press; alerts before that stay silent.
 */
let ctx: AudioContext | null = null;

function audio(): AudioContext | null {
  try {
    if (!ctx) {
      const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
    }
    return ctx;
  } catch {
    return null;
  }
}

/** Call once at start-up: unlocks audio on the first user gesture. */
export function unlockAudioOnGesture() {
  const unlock = () => {
    const a = audio();
    if (a && a.state === 'suspended') a.resume().catch(() => undefined);
    window.removeEventListener('pointerdown', unlock);
    window.removeEventListener('keydown', unlock);
  };
  window.addEventListener('pointerdown', unlock);
  window.addEventListener('keydown', unlock);
}

function tone(a: AudioContext, freq: number, start: number, dur: number, gain: number) {
  const osc = a.createOscillator();
  const g = a.createGain();
  osc.type = 'sine';
  osc.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, start);
  g.gain.exponentialRampToValueAtTime(gain, start + 0.02);
  g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(g).connect(a.destination);
  osc.start(start);
  osc.stop(start + dur + 0.05);
}

/** Critical: two-tone chime played twice; warning: one soft two-note chime. */
export function playAlert(severity: 'critical' | 'warning') {
  const a = audio();
  if (!a || a.state !== 'running') return;
  const t = a.currentTime + 0.02;
  if (severity === 'critical') {
    for (const k of [0, 0.5]) {
      tone(a, 988, t + k, 0.18, 0.22);
      tone(a, 740, t + k + 0.2, 0.22, 0.22);
    }
  } else {
    tone(a, 660, t, 0.16, 0.12);
    tone(a, 880, t + 0.18, 0.2, 0.12);
  }
}
