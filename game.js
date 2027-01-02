// Keeps a copy of the arena from the server's messages, and turns keys and swipes into turns.

import './scores.js';
import { Ahead } from './ahead.js';
import { choice, home, off, playAlone, solo } from './mode.js';
import { play, wake } from './sound.js';
import { SKINS, drawSnake, makeCloth, makeFruit } from './draw.js';

const $ = (id) => document.getElementById(id);
const canvas = $('arena');
const g = canvas.getContext('2d');
const map = $('map').getContext('2d');
const touch = matchMedia('(pointer: coarse)').matches;
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const saved = JSON.parse(localStorage.getItem('snake') ?? '{}');

let socket;
let size = 0; // the arena is size × size squares, walls included
let snakes = new Map(); // id → { name, skin, direction, cells, tail }
let fruit = new Set();
let waiting = []; // steps that have arrived but aren't on screen yet
let shown = 0; // the number of the step on screen
let ahead = null; // my own snake, a moment ahead of the others
let me = null; // my snake's id
let playing = false;
let longest = 0;
let puffs = [];
let heard = new Set(); // fruit I've bitten on screen, before the server's answer
let eating = new Set(); // fruit whose snake is still sliding toward it
let camera = null;
let failures = 0;
let caught = 0; // snakes that crashed into me this run
let startedAt = 0;

// Talking to the server

const LOST = 'Lost the connection';

async function connect() {
  if (solo) socket = new (await import('./solo.js')).SoloSocket();
  else socket = new WebSocket(`${home.replace('http', 'ws')}/ws`);
  const canSwitch = choice && !solo && !size; // not once the live game has been on screen
  const slow = canSwitch && setTimeout(instead, 5000);
  socket.addEventListener('message', ({ data }) => {
    clearTimeout(slow);
    receive(JSON.parse(data));
  });
  socket.addEventListener('close', ({ code }) => {
    clearTimeout(slow);
    if (canSwitch && !size && code !== 4429) return void instead();
    if (playing) crashed(LOST, 'Trying to get back in…');
    $('play').disabled = true;
    if (solo) return void ($('problem').textContent = "The game couldn't start. Check your connection, then reload the page.");
    failures += 1;
    if (code === 4429) $('problem').textContent = 'The game is full right now. Trying again soon…';
    else $('problem').textContent = failures > 3 ? "Can't reach the game. Still trying…" : '';
    setTimeout(connect, Math.min(1000 * failures, 8000));
  });
}

function instead() {
  keepName();
  playAlone();
}

// Playing alone, the arena waits while the page is hidden, and a moment longer to look around.
let resume;
if (solo) {
  document.addEventListener('visibilitychange', () => {
    clearTimeout(resume);
    if (ahead) ahead.held = true;
    if (document.hidden) return void socket?.pause(true);
    if (playing) news('Get ready…');
    resume = setTimeout(() => {
      if (ahead) ahead.held = false;
      socket?.pause(false);
    }, playing ? 1200 : 0);
  });
}

const send = (message) => socket?.readyState === WebSocket.OPEN && socket.send(JSON.stringify(message));

let asked = 0;
function ask() { // how long is the way to the server and back?
  asked = performance.now();
  send({ type: 'ping' });
}
setInterval(() => document.hidden || ask(), 2000);

function receive(message) {
  if (message.type === 'arena') {
    failures = 0;
    ({ size } = message);
    shown = message.n;
    ahead = new Ahead(size, message.step);
    ask();
    snakes = new Map();
    fruit = new Set(message.fruit);
    waiting = [];
    message.snakes.forEach(addSnake);
    $('play').disabled = false;
    $('keys').textContent = howToTurn;
    $('play').textContent = $('crash').hidden ? 'Play' : 'Play again';
    if ($('crash-title').textContent === LOST) $('crash-text').textContent = "You're back. Press Play again to join.";
    $('problem').textContent = '';
  } else if (message.type === 'pong') {
    ahead.answered(performance.now() - asked);
  } else if (message.type === 'you') {
    me = message.id;
  } else if (message.type === 'account') {
    localStorage.setItem('snake-token', message.token);
  } else if (message.type === 'rating') {
    const { before, after } = message;
    $('points').textContent = `Rating ${after} (${after < before ? '−' : '+'}${Math.abs(after - before)})`;
  } else if (message.type === 'full') {
    crashed('The arena is full', 'Try again in a few seconds.');
  } else if (message.type === 'stopped') {
    socket.close();
  } else {
    if (message.type === 'step') ahead.arrived(message.n, performance.now());
    correct(message);
    waiting.push(message);
    // After a pause, such as a hidden tab, jump straight to now.
    while (waiting.length > 4) apply(waiting.shift());
  }
}

/** Put my own snake right as soon as the server's answer is here. */
function correct({ n, moved, died, born }) {
  if (me === null) return;
  const mine = moved.find(([id]) => id === me);
  if (mine && ahead.snake) ahead.moved(mine[1], mine[2], n);
  const begun = born?.find(([id]) => id === me);
  if (begun) ahead.born([...begun.slice(0, 4), [...begun[4]]], n ?? shown);
  if (died?.some(([id]) => id === me)) ahead.snake.dead = true;
}

function addSnake([id, name, skin, direction, cells]) {
  snakes.set(id, { name, skin, direction, cells, tail: cells.at(-1), still: true });
}

function apply(message) {
  const steps = [-size, size, -1, 1];
  if (message.type === 'step') {
    shown = message.n;
    for (const snake of snakes.values()) snake.still = true;
    eating = new Set();
  }
  for (const [id, direction, ate] of message.moved) {
    const snake = snakes.get(id);
    snake.direction = direction;
    snake.still = false;
    snake.cells.unshift(snake.cells[0] + steps[direction]);
    snake.tail = snake.cells.at(-1);
    if (ate) {
      fruit.delete(snake.cells[0]);
      if (!heard.delete(snake.cells[0]) && id === me) play('eat');
      eating.add(snake.cells[0]);
    } else snake.cells.pop();
  }
  for (const [id, by] of message.died ?? []) {
    const snake = snakes.get(id);
    if (!snake) continue;
    puff(snake);
    if (id === me) {
      play('crash');
      crashed(...reason(snake, by));
    }
    else if (by !== null && by === me) {
      caught += 1;
      play('caught');
      news(`${snake.name} crashed into you!`);
    }
    snakes.delete(id);
  }
  for (const id of message.gone ?? []) snakes.delete(id);
  for (const cell of message.eaten ?? []) {
    fruit.delete(cell);
    heard.delete(cell);
  }
  message.born?.forEach(addSnake);
  for (const cell of message.fruit ?? []) fruit.add(cell);
  if (snakes.has(me) && !playing) started();
}

// Playing

function started() {
  playing = true;
  longest = caught = 0;
  startedAt = performance.now();
  heard.clear();
  play('start');
  $('points').textContent = '';
  document.body.className = 'playing';
  $('play').blur();
}

function reason(snake, by) {
  longest = Math.max(longest, snake.cells.length);
  const best = Math.max(saved.best ?? 0, longest);
  const record = longest > (saved.best ?? 0) && saved.best;
  if (record) play('best');
  saved.best = best;
  save();
  const other = by !== null && snakes.get(by);
  const title = other ? `You ran into ${other.name}` : hitWall(snake) ? 'You hit the edge' : 'You ran into yourself';
  const length = record ? `${longest} long, your new best!` : `You were ${longest} long. Your best is ${best}.`;
  const crashes = caught === 1 ? ' One snake crashed into you.' : ` ${caught} snakes crashed into you.`;
  return [title, caught ? length + crashes : length];
}

function hitWall({ cells: [head], direction }) {
  const next = head + [-size, size, -1, 1][direction];
  const [row, col] = [Math.floor(next / size), next % size];
  return row === 0 || col === 0 || row === size - 1 || col === size - 1;
}

function crashed(title, text) {
  playing = false;
  me = null;
  $('crash-title').textContent = title;
  $('crash-text').textContent = text;
  $('crash').hidden = false;
  $('play').textContent = 'Play again';
  setTimeout(() => {
    if (playing) return;
    document.body.className = 'home crashed';
    if (!touch) $('play').focus();
  }, 700); // long enough to see what happened
}

function turn(direction) {
  const at = playing ? ahead.turn(direction) : null;
  if (at !== null) send({ type: 'turn', direction, at });
}
const KEYS = { ArrowUp: 0, KeyW: 0, ArrowDown: 1, KeyS: 1, ArrowLeft: 2, KeyA: 2, ArrowRight: 3, KeyD: 3 };
addEventListener('keydown', (event) => {
  if (!playing || event.repeat || !(event.code in KEYS)) return;
  event.preventDefault();
  turn(KEYS[event.code]);
});

let finger = null;
canvas.addEventListener('pointerdown', (event) => (finger = [event.clientX, event.clientY]));
canvas.addEventListener('pointermove', (event) => {
  if (!finger) return;
  const [x, y] = [event.clientX - finger[0], event.clientY - finger[1]];
  if (Math.max(Math.abs(x), Math.abs(y)) < 22) return;
  turn(Math.abs(x) > Math.abs(y) ? (x < 0 ? 2 : 3) : y < 0 ? 0 : 1);
  finger = [event.clientX, event.clientY]; // keep going, so one finger can draw a path
});
for (const type of ['pointerup', 'pointercancel']) canvas.addEventListener(type, () => (finger = null));

$('form').addEventListener('submit', (event) => {
  event.preventDefault();
  wake();
  if (!$('name').value.trim()) return;
  keepName();
  const token = localStorage.getItem('snake-token');
  send({ type: 'play', name: saved.name, skin: saved.skin, token });
});

function keepName() {
  saved.name = $('name').value.trim();
  saved.skin = Number(new FormData($('form')).get('skin'));
  save();
}
const save = () => localStorage.setItem('snake', JSON.stringify(saved));

let newsTimer;
function news(text) {
  $('news').textContent = text;
  $('news').classList.add('on');
  clearTimeout(newsTimer);
  newsTimer = setTimeout(() => $('news').classList.remove('on'), 1600);
}

function puff(snake) {
  if (calm) return;
  const now = performance.now();
  snake.cells.forEach((cell, i) => i % 2 || puffs.push({ cell, from: now + i * 8, color: SKINS[snake.skin][0] }));
}

// Drawing

let cell = 0;
let cloth;
let pictures;
function resize() {
  camera = null; // its place was measured in the old size
  const dpr = Math.min(devicePixelRatio, 2);
  canvas.width = innerWidth * dpr;
  canvas.height = innerHeight * dpr;
  const across = innerWidth < innerHeight ? 17 : 32;
  cell = Math.max(12, Math.round(canvas.width / across));
  cloth = g.createPattern(makeCloth(cell), 'repeat');
  pictures = makeFruit(cell);
}
addEventListener('resize', resize);

const mix = (a, b, t) => a + (b - a) * t;
const place = (index) => [((index % size) + 0.5) * cell, (Math.floor(index / size) + 0.5) * cell];

/** Where to draw a snake: its head and tail slide while the rest stays put. */
function outline({ cells, tail, still }, t) {
  const points = cells.map(place);
  if (still) return points;
  const [head, neck] = points;
  const start = [mix(neck[0], head[0], t), mix(neck[1], head[1], t)];
  points[0] = start;
  if (tail !== cells.at(-1)) {
    const [last, old] = [points.at(-1), place(tail)];
    points.push([mix(old[0], last[0], t), mix(old[1], last[1], t)]);
  }
  return points;
}

function frame(now) {
  requestAnimationFrame(frame);
  if (!size) { // nothing has arrived yet, so show an empty cloth
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = cloth;
    return void g.fillRect(0, 0, canvas.width, canvas.height);
  }
  // Each step is shown as soon as steps can be counted on to have arrived, so the pace stays even.
  ahead.tick(performance.now());
  const before = shown;
  while (waiting.length && (waiting[0].type !== 'step' || ahead.progress(waiting[0].n) >= 0)) apply(waiting.shift());
  if (shown !== before) drawScores();
  const t = Math.max(0, ahead.progress(shown));

  const paths = new Map();
  for (const [id, snake] of snakes) paths.set(id, outline(snake, t));
  const mine = ahead.snake && snakes.has(me) ? ahead.view(fruit) : null;
  if (mine) paths.set(me, outline(mine, mine.t));
  follow(paths, now);

  const { width, height } = canvas;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.fillStyle = '#1d3557';
  g.fillRect(0, 0, width, height);
  g.translate(Math.round(width / 2 - camera.x), Math.round(height / 2 - camera.y));

  const inside = (size - 2) * cell;
  g.fillStyle = '#fff'; // the hem of the cloth
  g.beginPath();
  g.roundRect(cell * 0.6, cell * 0.6, inside + cell * 0.8, inside + cell * 0.8, cell * 0.4);
  g.fill();
  g.fillStyle = cloth;
  g.fillRect(cell, cell, inside, inside);

  const seen = ([x, y], margin = cell) =>
    Math.abs(x - camera.x) < width / 2 + margin && Math.abs(y - camera.y) < height / 2 + margin;
  for (const index of t < 0.55 ? [...fruit, ...eating] : fruit) {
    const [x, y] = place(index);
    const bitten = tasted(mine, index);
    if (bitten && fruit.has(index) && !heard.has(index) && !ahead.snake.dead) {
      heard.add(index);
      play('eat');
    }
    if (!seen([x, y]) || bitten) continue;
    const bob = calm ? 0 : Math.sin(now / 350 + index) * cell * 0.05;
    g.drawImage(pictures[(Math.imul(index, 2654435761) >>> 16) % pictures.length], x - cell / 2, y - cell / 2 + bob);
  }
  puffs = puffs.filter((p) => now - p.from < 420);
  for (const [id, points] of paths) {
    const { skin, direction } = snakes.get(id);
    if (id !== me && points.some((point) => seen(point))) drawSnake(g, points, skin, direction, cell, { time: now + id * 700 });
  }
  if (paths.has(me)) {
    const { skin, direction } = { ...snakes.get(me), ...(mine && { direction: mine.direction }) };
    drawSnake(g, paths.get(me), skin, direction, cell, { me: true, time: now });
  }
  for (const { cell: index, from, color } of puffs) {
    const age = (now - from) / 420;
    if (age < 0) continue;
    const [x, y] = place(index);
    g.globalAlpha = 1 - age;
    g.fillStyle = color;
    g.beginPath();
    g.arc(x, y, cell * (0.4 + age * 0.7), 0, 7);
    g.fill();
  }
  g.globalAlpha = 1;
  g.textAlign = 'center';
  g.lineJoin = 'round';
  g.font = `700 ${Math.round(cell * 0.5)}px Figtree, sans-serif`;
  g.lineWidth = cell * 0.16;
  g.strokeStyle = '#fff';
  g.fillStyle = '#1d3557';
  for (const [id, [[x, y]]] of paths) {
    if (!seen([x, y]) || (id === me && now - startedAt > 3000)) continue;
    const name = id === me ? 'You' : snakes.get(id).name;
    g.strokeText(name, x, y - cell * 0.85);
    g.fillText(name, x, y - cell * 0.85);
  }
}

/** My snake already ate this, even if the other snakes' time isn't there yet. */
function tasted(mine, index) {
  const at = mine ? mine.cells.slice(0, 5).indexOf(index) : -1;
  return at > 0 || (at === 0 && mine.t >= 0.55);
}

/** Keep my snake in the middle, or the longest one while nobody is playing. */
let watched = null;
let lastFrame = 0;
function follow(paths, now) {
  const frames = Math.min((now - lastFrame) / 16.7, 6); // so slower screens keep up too
  lastFrame = now;
  if (!snakes.has(watched) || playing) {
    watched = playing ? me : [...snakes].sort((a, b) => b[1].cells.length - a[1].cells.length)[0]?.[0];
  }
  const head = paths.get(watched)?.[0];
  if (!head) return void (camera ??= { x: (size * cell) / 2, y: (size * cell) / 2 });
  // The start panel covers one side, so show the action beside it.
  const panel = document.body.className !== 'playing';
  const wide = canvas.width > canvas.height;
  const aim = {
    x: head[0] - (panel && wide ? canvas.width * 0.17 : 0),
    y: head[1] + (panel && !wide ? canvas.height * 0.27 : 0),
  };
  // Near the edge, stop before showing much more than the hem.
  for (const [axis, view] of [['x', canvas.width], ['y', canvas.height]]) {
    const edge = view / 2 - cell * 1.5;
    if (edge * 2 < size * cell) aim[axis] = Math.min(Math.max(aim[axis], edge), size * cell - edge);
    else aim[axis] = (size * cell) / 2;
  }
  if (!camera || Math.hypot(aim.x - camera.x, aim.y - camera.y) > canvas.width) camera = aim;
  const speed = 1 - (playing ? 0.84 : 0.95) ** frames;
  camera = { x: mix(camera.x, aim.x, speed), y: mix(camera.y, aim.y, speed) };
}

function drawScores() {
  if (!playing) return;
  const mine = snakes.get(me);
  if (mine) longest = Math.max(longest, mine.cells.length);
  $('length').textContent = mine?.cells.length ?? longest;
  const order = [...snakes].sort((a, b) => b[1].cells.length - a[1].cells.length);
  const rank = order.findIndex(([id]) => id === me);
  const shown = order.slice(0, 5);
  if (rank >= 5) shown[4] = order[rank];
  $('top').replaceChildren(
    ...shown.map(([id, snake]) => {
      const row = document.createElement('li');
      const dot = document.createElement('i');
      dot.style.background = SKINS[snake.skin][0];
      const name = document.createElement('span');
      name.textContent = `${order.findIndex(([other]) => other === id) + 1}. ${snake.name}`;
      row.append(dot, name, snake.cells.length);
      if (id === me) row.className = 'me';
      return row;
    }),
  );
  // Never hide my own head behind the list or the map.
  if (mine && camera) {
    const dpr = canvas.width / innerWidth;
    const [x, y] = place(mine.cells[0]);
    const [left, top] = [(x - camera.x + canvas.width / 2) / dpr, (y - camera.y + canvas.height / 2) / dpr];
    const near = (3 * cell) / dpr;
    for (const box of [$('top'), $('map')]) {
      const at = box.getBoundingClientRect();
      const under = left > at.left - near && left < at.right + near && top > at.top - near && top < at.bottom + near;
      box.classList.toggle('faint', under);
    }
  }
  const scale = 112 / size;
  map.clearRect(0, 0, 112, 112);
  for (const [id, snake] of order) {
    map.fillStyle = id === me ? '#1d3557' : SKINS[snake.skin][0];
    const width = id === me ? 4 : 2.4;
    for (const index of snake.cells) map.fillRect((index % size) * scale, Math.floor(index / size) * scale, width, width);
  }
}

// Setting up

SKINS.forEach((_, i) => {
  const label = document.createElement('label');
  const input = Object.assign(document.createElement('input'), { type: 'radio', name: 'skin', value: i });
  input.checked = i === (saved.skin ?? 0);
  input.ariaLabel = ['Red', 'Orange', 'Yellow', 'Green', 'Teal', 'Blue', 'Purple', 'Pink'][i];
  const picture = Object.assign(document.createElement('canvas'), { width: 124, height: 60 });
  drawSnake(picture.getContext('2d'), [[92, 30], [64, 30], [36, 30], [22, 30]], i, 3, 34, { time: 999 });
  label.append(input, picture);
  $('skins').append(label);
});
$('name').value = saved.name ?? '';
const howToTurn = touch ? 'Swipe anywhere to turn.' : 'Turn with the arrow keys or W, A, S and D.';
$('keys').textContent = howToTurn;
$('play').disabled = true; // until the arena arrives
$('modes').hidden = !choice;
$(solo ? 'alone' : 'together').setAttribute('aria-current', 'page');
$('modes').addEventListener('click', keepName);
if (solo) $('lead').textContent = 'Eat fruit, get longer, and make the computer snakes crash into you. Half of them taught themselves to play.';
if (off) $('lead').textContent = "The live game isn't answering right now, so here you play against computer snakes.";
if (solo) {
  $('play').textContent = 'Loading…';
  setTimeout(() => {
    if (!size) $('keys').textContent = 'The first visit takes longer, because it downloads Python to run the game. Next time it starts sooner.';
  }, 4000);
}
resize();
connect();
requestAnimationFrame(frame);
