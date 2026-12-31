# Snake Battle

Snake, with everyone in the same arena. Eat fruit, get longer, and make the other snakes crash into you. Computer snakes fill the empty places.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m snake.app
```

Then open http://localhost:8200. To run the tests:

```powershell
.venv\Scripts\python -m pytest
```

## Rules

- Every snake moves one square, 8 times a second.
- Hitting the edge or any snake, including yourself, ends your run. You turn into fruit.
- When two snakes meet head to head, the longer one survives. If they're equally long, both crash.

| File | What it is |
|---|---|
| `snake/world.py` | The rules |
| `snake/bots.py` | Computer snakes |
| `snake/arena.py` | A live arena and what it sends to browsers |
| `snake/app.py` | The web server |
| `web/` | The screen |
