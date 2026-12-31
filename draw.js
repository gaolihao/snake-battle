// Draws the cloth, the fruit and the snakes. It knows nothing about the server.

export const SKINS = [
  ['#e8432e', '#ffb199'], ['#f28a1e', '#ffdc9e'], ['#f2c21a', '#a8651a'], ['#43a047', '#c9ec9a'],
  ['#12908e', '#a5ebe2'], ['#2f62d9', '#a9c8ff'], ['#7e45c4', '#ddbcff'], ['#e2558f', '#ffd0e2'],
];
const INK = '#1d3557';
const LOOK = [-Math.PI / 2, Math.PI / 2, Math.PI, 0];

/** The checked cloth, as one repeating tile of 2 by 2 squares. */
export function makeCloth(cell) {
  const tile = new OffscreenCanvas(cell * 2, cell * 2);
  const g = tile.getContext('2d');
  g.fillStyle = '#f3f9fd';
  g.fillRect(0, 0, cell * 2, cell * 2);
  g.fillStyle = 'rgb(111 172 214 / 20%)'; // two see-through stripes make the darker squares
  g.fillRect(0, 0, cell, cell * 2);
  g.fillRect(0, 0, cell * 2, cell);
  return tile;
}

/** One small picture for each kind of fruit. */
export function makeFruit(cell) {
  return [strawberry, orange, blueberry, lemon, cherry].map((paint) => {
    const picture = new OffscreenCanvas(cell, cell);
    const g = picture.getContext('2d');
    g.scale(cell / 20, cell / 20);
    g.lineWidth = 1.5;
    g.strokeStyle = INK;
    g.lineJoin = g.lineCap = 'round';
    paint(g);
    return picture;
  });
}

function shape(g, color, draw) {
  g.beginPath();
  draw();
  g.fillStyle = color;
  g.fill();
  g.stroke();
}
const leaf = (g, x, y, turn) => shape(g, '#4caf50', () => g.ellipse(x, y, 3.4, 1.7, turn, 0, 7));
const shine = (g, x, y) => {
  g.fillStyle = 'rgb(255 255 255 / 65%)';
  g.beginPath();
  g.ellipse(x, y, 1.6, 1, -0.7, 0, 7);
  g.fill();
};

function strawberry(g) {
  shape(g, '#ef3b46', () => {
    g.moveTo(10, 18);
    g.bezierCurveTo(5, 15.5, 1.5, 9, 4.5, 6);
    g.quadraticCurveTo(10, 3.5, 15.5, 6);
    g.bezierCurveTo(18.5, 9, 15, 15.5, 10, 18);
  });
  g.fillStyle = '#ffe08a';
  for (const [x, y] of [[7, 9], [12.5, 8.5], [10, 12], [6.8, 12.6], [13, 12.4]]) g.fillRect(x - 0.5, y, 1, 1.5);
  leaf(g, 7.6, 4.8, 0.3);
  leaf(g, 12.4, 4.8, -0.3);
}
function orange(g) {
  shape(g, '#ff9826', () => g.arc(10, 11, 7, 0, 7));
  shine(g, 7, 8.4);
  leaf(g, 12.2, 3.8, -0.4);
}
function blueberry(g) {
  shape(g, '#5468c8', () => g.arc(10, 10.5, 6.6, 0, 7));
  shape(g, '#8393e0', () => g.arc(10, 7.8, 2.1, 0, 7));
}
function lemon(g) {
  g.translate(10, 10.5);
  g.rotate(-0.5);
  shape(g, '#ffdf3d', () => {
    g.moveTo(-9, 0);
    g.bezierCurveTo(-5, -8, 5, -8, 9, 0);
    g.bezierCurveTo(5, 8, -5, 8, -9, 0);
  });
  shine(g, -2.5, -3);
}
function cherry(g) {
  g.beginPath();
  g.moveTo(6, 13);
  g.quadraticCurveTo(7, 6, 13, 2.5);
  g.quadraticCurveTo(13, 8, 14, 12);
  g.stroke();
  shape(g, '#c9184a', () => g.arc(6, 14, 4, 0, 7));
  shape(g, '#c9184a', () => g.arc(14, 13, 4, 0, 7));
  shine(g, 4.9, 12.6);
  shine(g, 12.9, 11.6);
}

/** `points` run from the head to the tail, in pixels. */
export function drawSnake(g, points, skin, direction, cell, { me = false, time = 0 } = {}) {
  const [body, spots] = SKINS[skin];
  const line = new Path2D();
  points.forEach(([x, y], i) => (i ? line.lineTo(x, y) : line.moveTo(x, y)));
  g.lineCap = g.lineJoin = 'round';
  if (me) {
    g.strokeStyle = '#fff';
    g.lineWidth = cell * 1.22;
    g.stroke(line);
  }
  g.strokeStyle = INK;
  g.lineWidth = cell * 0.96;
  g.stroke(line);
  g.strokeStyle = body;
  g.lineWidth = cell * 0.78;
  g.stroke(line);
  g.strokeStyle = spots;
  g.lineWidth = cell * 0.3;
  g.setLineDash([0.01, cell]); // round caps on tiny dashes make spots
  g.lineDashOffset = 0;
  g.stroke(line);
  g.setLineDash([]);

  const [x, y] = points[0];
  g.save();
  g.translate(x, y);
  g.rotate(LOOK[direction]);
  if (time % 2400 < 260) {
    g.strokeStyle = '#d2183f';
    g.lineWidth = cell * 0.1;
    g.beginPath();
    g.moveTo(cell * 0.4, 0);
    g.lineTo(cell * 0.75, 0);
    g.lineTo(cell * 0.9, -cell * 0.12);
    g.moveTo(cell * 0.75, 0);
    g.lineTo(cell * 0.9, cell * 0.12);
    g.stroke();
  }
  g.lineWidth = cell * 0.09;
  g.strokeStyle = INK;
  g.fillStyle = body;
  g.beginPath();
  g.ellipse(cell * 0.06, 0, cell * 0.58, cell * 0.52, 0, 0, 7);
  g.fill();
  g.stroke();
  for (const side of [-1, 1]) {
    g.fillStyle = '#fff';
    g.beginPath();
    g.arc(cell * 0.16, side * cell * 0.27, cell * 0.2, 0, 7);
    g.fill();
    g.lineWidth = cell * 0.05;
    g.stroke();
    g.fillStyle = INK;
    g.beginPath();
    g.arc(cell * 0.23, side * cell * 0.27, cell * 0.1, 0, 7);
    g.fill();
  }
  g.restore();
}
