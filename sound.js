// Every sound is made here in the browser, so there are no sound files to download.

const saved = localStorage.getItem('snake-sound');
let on = saved !== 'off';
let context;
let out;
let bites = 0; // eaten one after another
let lastBite = 0;

/** Browsers only allow sound after a click or a key, so call this from one. */
export function wake() {
  if (!on || !window.AudioContext) return;
  if (!context) {
    context = new AudioContext({ latencyHint: 'interactive' });
    out = new GainNode(context, { gain: 0.35 });
    out.connect(new DynamicsCompressorNode(context)).connect(context.destination);
  }
  if (context.state !== 'running') context.resume().catch(() => {});
}

/** One note that slides from one pitch to another, in hertz, and fades out. */
function note(from, to, length, { wait = 0, type = 'triangle', loud = 0.5 } = {}) {
  const start = context.currentTime + wait;
  const pitch = new OscillatorNode(context, { type, frequency: from });
  const volume = new GainNode(context, { gain: 0 });
  pitch.frequency.setValueAtTime(from, start);
  pitch.frequency.exponentialRampToValueAtTime(to, start + length);
  volume.gain.setValueAtTime(0, start);
  volume.gain.linearRampToValueAtTime(loud, start + 0.006);
  volume.gain.exponentialRampToValueAtTime(0.001, start + length);
  pitch.connect(volume).connect(out);
  pitch.start(start);
  pitch.stop(start + length + 0.02);
}

const SOUNDS = {
  start() {
    [392, 523, 659].forEach((pitch, i) => note(pitch, pitch, 0.16, { wait: i * 0.08 }));
  },
  /** A bite, a little higher each time when fruit is eaten quickly. */
  eat() {
    bites = context.currentTime - lastBite < 1.5 ? Math.min(bites + 1, 8) : 0;
    lastBite = context.currentTime;
    const pitch = 440 * 2 ** (bites / 12);
    note(pitch, pitch * 1.6, 0.09, { type: 'sine', loud: 0.8 });
  },
  caught() {
    [659, 784, 1047].forEach((pitch, i) => note(pitch, pitch, 0.14, { wait: i * 0.06, type: 'square', loud: 0.45 }));
  },
  crash() {
    note(330, 55, 0.45, { type: 'sawtooth', loud: 0.4 });
    note(140, 40, 0.3, { loud: 0.9 });
  },
  best() {
    [523, 659, 784, 1047].forEach((pitch, i) => note(pitch, pitch, i === 3 ? 0.5 : 0.18, { wait: 0.6 + i * 0.11 }));
  },
};

export function play(name) {
  if (!on || context?.state !== 'running') return;
  SOUNDS[name]();
  document.dispatchEvent(new CustomEvent('sound', { detail: name }));
}

// The two buttons, one on the start panel and one in the game, and the M key.

const buttons = document.querySelectorAll('[data-sound]');
function show() {
  for (const button of buttons) {
    button.setAttribute('aria-pressed', on);
    button.title = on ? 'Turn the sound off (M)' : 'Turn the sound on (M)';
  }
  document.getElementById('sound-word').textContent = on ? 'on' : 'off';
}
function change() {
  on = !on;
  localStorage.setItem('snake-sound', on ? 'on' : 'off');
  if (on) wake();
  else context?.suspend();
  show();
}
for (const button of buttons) {
  button.addEventListener('click', () => {
    change();
    if (button.closest('#hud')) button.blur(); // the keys are for the snake
  });
}
addEventListener('keydown', (event) => {
  if (event.code !== 'KeyM' || event.repeat || event.ctrlKey || event.metaKey || event.altKey || event.target.id === 'name') return;
  change();
});
show();
