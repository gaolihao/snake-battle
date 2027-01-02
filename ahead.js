// Shows my own snake where it will be when my keys reach the server, so turns don't wait for the
// answer. The server still decides everything: each of its steps corrects this guess.

const MARGIN = 25; // milliseconds to spare, so a turn arrives just before the step it's meant for

export class Ahead {
  /** `size` is the arena's width in squares, and `step` the time of one step in milliseconds. */
  constructor(size, step) {
    Object.assign(this, { size, step, steps: [-size, size, -1, 1] });
    this.trips = []; // how long the last messages took there and back
    this.arrivals = []; // when step 0 would have come, judging by each of the last steps
    this.others = this.mine = null; // when step 0 began on screen, for other snakes and for mine
    this.extra = 0; // added when turns came too late
    this.held = false;
    this.snake = null;
    this.plan = []; // my turns that the server hasn't shown yet: { at, direction }
  }

  get lead() {
    return Math.min((this.trips.length ? Math.min(...this.trips) : 80) + MARGIN + this.extra, this.step * 2.5);
  }

  answered(milliseconds) {
    this.trips = [...this.trips.slice(-4), milliseconds];
  }

  // Time

  arrived(n, now) {
    const zero = now - n * this.step;
    // After a pause, start counting again.
    if (zero - Math.min(...this.arrivals) > 250) [this.arrivals, this.others, this.mine] = [[], null, null];
    this.arrivals = [...this.arrivals.slice(-23), zero];
  }

  tick(now) {
    if (!this.arrivals.length) return;
    const passed = now - (this.now ?? now);
    this.now = now;
    const sorted = [...this.arrivals].sort((a, b) => a - b);
    const uneven = Math.min(sorted[Math.floor(sorted.length * 0.9)] - sorted[0], this.step);
    const toward = (from, to) => {
      if (from === null || Math.abs(to - from) > 200) return to;
      return from + Math.max(-passed * 0.1, Math.min(passed * 0.1, to - from)); // too slow to notice
    };
    this.others = toward(this.others, sorted[0] + uneven);
    this.mine = toward(this.mine, sorted[0] - this.lead);
  }

  /** How far step `n` of the other snakes is, from 0 when it begins to 1. Below 0 it's too early. */
  progress(n) {
    return Math.min(1, (this.now - this.others) / this.step - n);
  }

  // My snake

  born([, , , direction, cells], n) {
    this.snake = { n, direction, cells, tail: cells.at(-1), dead: false };
    this.plan = [];
    this.last = null;
  }

  moved(direction, ate, n) {
    const { snake } = this;
    snake.n = n;
    snake.direction = direction;
    snake.cells.unshift(snake.cells[0] + this.steps[direction]);
    snake.tail = snake.cells.at(-1);
    if (!ate) snake.cells.pop();
    const [turn] = this.plan;
    if (!turn || turn.at > n) return;
    if (turn.direction === direction || (turn.tries = (turn.tries ?? 0) + 1) > 3) return void this.plan.shift();
    // It came too late, so expect it in the next step, and leave more time from now on.
    this.extra = Math.min(this.extra + 15, 120);
    this.plan.forEach((other, i) => (other.at = Math.max(other.at, n + 1 + i)));
  }

  /** Plan a turn. Returns the step it's meant for, or null when it isn't possible. */
  turn(direction) {
    if (!this.last || this.snake.dead) return null;
    const { n } = this.last;
    const final = this.plan.at(-1);
    const facing = final?.direction ?? this.last.direction;
    if (direction === facing || direction === (facing ^ 1)) return null;
    if (this.plan.filter(({ at }) => at > n).length >= 2) return null;
    const at = Math.max(n, final?.at ?? 0) + 1;
    this.plan.push({ at, direction });
    return at;
  }

  /** My snake as it should be drawn now. `fruit` is where the fruit is. */
  view(fruit) {
    const { snake, last } = this;
    if (snake.dead && last) return last;
    const time = (this.now - this.mine) / this.step;
    const most = snake.n + (this.held ? 0 : Math.ceil(this.lead / this.step) + 1);
    const n = Math.max(snake.n, Math.min(Math.floor(time), most));
    const t = Math.max(0, Math.min(1, time - n));
    const cells = [...snake.cells];
    let { direction, tail } = snake;
    let still = false;
    for (let step = snake.n + 1; step <= n; step++) {
      direction = this.plan.find(({ at }) => at === step)?.direction ?? direction;
      const head = cells[0] + this.steps[direction];
      const [row, col] = [Math.floor(head / this.size), head % this.size];
      still = row === 0 || col === 0 || row === this.size - 1 || col === this.size - 1;
      if (still) break; // wait at the edge for the server to call it
      cells.unshift(head);
      tail = cells.at(-1);
      if (!fruit.has(head)) cells.pop();
    }
    return (this.last = { n, t, cells, tail, direction, still });
  }
}
