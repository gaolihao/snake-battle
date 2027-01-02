# Snake Battle

[![Tests](https://github.com/gaolihao/snake-battle/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/gaolihao/snake-battle/actions/workflows/test.yml)

Snake, with everyone in the same live arena. Eat fruit, get longer, and make the other snakes crash into you. Computer snakes fill the empty places, and half of them taught themselves to play.

**[Play live with other people](https://18-191-237-195.sslip.io)** on a small AWS server, or **[play against computer snakes](https://gaolihao.github.io/snake-battle/)** without one.

[![Ten seconds of play: a snake eats fruit, squeezes between other players, and one of them crashes into it](docs/play.webp)](https://gaolihao.github.io/snake-battle/)

<sub>Recorded from the real game. A script pressed the keys for Leo, Ada and Priya, and the others are computer snakes.</sub>

- **Live multiplayer** over WebSockets. The server decides everything, 8 steps a second.
- **Snakes trained with reinforcement learning**, starting from nothing and playing only against each other and simple rule-following snakes.
- **Ratings, best lengths and past runs** in PostgreSQL. Play carries on if the database stops, and the runs are saved when it's back.
- **Tested on bad connections** and with hundreds of simulated people. The numbers are in [REPORT.md](REPORT.md).

[GUIDE.md](GUIDE.md) explains how it works and why. [DEPLOY.md](DEPLOY.md) shows how to put it online.

## How it fits together

![Browsers send turns to one Python server, which sends back what changed 8 times a second and saves runs in PostgreSQL. The public page runs the same arena code inside the browser.](docs/architecture.svg)

Red arrows are turns, and blue arrows are what changed. [GUIDE.md](GUIDE.md) explains the choices behind it.

## Run it

With Docker, including the database:

```powershell
docker compose up --build
```

Or with only Python 3.13. Scores then last until you stop it:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m snake.app
```

Then open http://localhost:8200. To run the tests:

```powershell
.venv\Scripts\python -m pytest
```

Some of them play the page in Chrome, and are skipped if you don't have it.

## Rules

- Every snake moves one square, 8 times a second.
- Hitting the edge or any snake, including yourself, ends your run. You turn into fruit.
- When two snakes meet head to head, the longer one survives. If they're equally long, both crash.
- When a snake crashes into you, you take rating points from it.

| File | What it is |
|---|---|
| `snake/world.py` | The rules |
| `snake/bots.py` | Computer snakes that follow simple rules |
| `snake/learned.py`, `learned.npz` | Computer snakes that taught themselves |
| `snake/arena.py` | A live arena and what it sends to browsers |
| `snake/store.py`, `rating.py` | Saved players, runs and ratings |
| `snake/app.py` | The web server |
| `web/` | The screen |
| `snake/solo.py`, `web/solo*.js` | The public page, which runs the arena inside the browser |
| `deploy/aws/` | Put the public page on AWS for free |
| `scripts/` | Training, comparing the snakes, and load tests |

## Licence

[MIT](LICENSE)
