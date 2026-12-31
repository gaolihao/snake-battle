// Stands in for the server on the public page: the arena runs in a worker in this browser,
// and scores stay here.

const KEY = 'snake-solo';
const saved = () => JSON.parse(localStorage.getItem(KEY) ?? '{"rating":1000,"best":0,"runs":[]}');

/** What the server's /api/me would answer. */
export const savedScores = () => (saved().runs.length ? saved() : null);

/** Looks like a WebSocket to game.js. */
export class SoloSocket extends EventTarget {
  readyState = WebSocket.CONNECTING;

  constructor() {
    super();
    this.worker = new Worker(new URL('solo-worker.js', import.meta.url), { type: 'module' });
    this.worker.onmessage = ({ data }) => this.receive(data);
    this.worker.onerror = () => this.fail();
    this.worker.postMessage({ rating: saved().rating });
    if (document.hidden) this.pause(true);
  }

  /** Nobody else is in this arena, so it can wait while the page is hidden. */
  pause(paused) {
    this.worker.postMessage(paused);
  }

  receive(text) {
    if (text === null) return this.fail();
    this.readyState = WebSocket.OPEN;
    const message = JSON.parse(text);
    if (message.type === 'rating') {
      const { runs, best } = saved();
      const { run, after } = message;
      const scores = { rating: after, best: Math.max(best, run.length), runs: [run, ...runs].slice(0, 20) };
      localStorage.setItem(KEY, JSON.stringify(scores));
    }
    this.dispatchEvent(new MessageEvent('message', { data: text }));
  }

  fail() {
    this.readyState = WebSocket.CLOSED;
    this.worker.terminate();
    this.dispatchEvent(new CloseEvent('close'));
  }

  send(text) {
    this.worker.postMessage(text);
  }

  close() {
    this.fail();
  }
}
