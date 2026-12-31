// Runs snake/solo.py with Pyodide, which is Python built for browsers.

const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';
const FILES = ['__init__.py', 'arena.py', 'bots.py', 'learned.npz', 'learned.py', 'nometrics.py', 'rating.py', 'solo.py', 'world.py'];

let solo;
let paused = false;
const early = [];

async function start({ rating }) {
  const { loadPyodide } = await import(`${PYODIDE}pyodide.mjs`);
  const python = await loadPyodide({ indexURL: PYODIDE });
  const files = FILES.map(async (name) => {
    const answer = await fetch(new URL(`python/snake/${name}`, import.meta.url));
    if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
    return [name, new Uint8Array(await answer.arrayBuffer())];
  });
  const [ready] = await Promise.all([Promise.all(files), python.loadPackage('numpy')]);
  python.FS.mkdirTree('/game/snake');
  for (const [name, bytes] of ready) python.FS.writeFile(`/game/snake/${name}`, bytes);
  python.runPython('import sys; sys.path.insert(0, "/game")');
  solo = python.pyimport('snake.solo').Solo((text) => postMessage(text), rating);
  early.forEach((text) => solo.receive(text));
  solo.pause(paused);
  await solo.run();
}

onmessage = ({ data }) => {
  if (typeof data === 'boolean') {
    paused = data;
    solo?.pause(paused);
  } else if (typeof data === 'object') {
    start(data).catch((error) => {
      console.error(error);
      postMessage(null);
    });
  } else if (solo) solo.receive(data);
  else early.push(data);
};
