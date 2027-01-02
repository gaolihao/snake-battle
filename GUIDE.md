# How Snake Battle works

Read this next to the code. It explains the main choices, so you can explain them too.

![Browsers send turns to one Python server, which sends back what changed 8 times a second and saves runs in PostgreSQL. Playing alone runs the same arena code inside the browser.](docs/architecture.svg)

## One message, from key to screen

1. You press an arrow key. `web/game.js` sends `{"type":"turn","direction":0}` over a WebSocket, which stays open in both directions.
2. `snake/app.py` checks the message and puts the turn in your snake's short queue. Two turns can wait, so a quick up-then-left works.
3. Eight times a second, `snake/arena.py` moves every snake one square, using the rules in `snake/world.py`.
4. The arena sends everyone the same short message: who moved which way, who crashed, and what fruit appeared.
5. The browser applies it to its own copy and slides the snakes to their new squares.

**Why does the server decide everything?** If browsers decided, someone could change their copy and never crash, and two people could disagree about who hit whom.

**Why send only changes?** Every snake's full body would be a much bigger message, and it would grow as snakes do. A new visitor gets the whole arena once, then only changes. The risk is that a copy slowly drifts from the truth, so `test_browsers_never_drift_from_the_server` plays random games and compares them.

**Why does your own turn show before the server answers?** Waiting for the answer made the controls feel slow: about 180 ms from key to turn, even on one computer. So `web/ahead.js` draws your own snake a moment ahead, where it will be when your keys reach the server. Each turn says which step it's meant for, and the server makes it in that step. At the distance of a server 70 ms away, a turn now shows after about 90 ms, and most of that is waiting for the next square. The server still decides everything, and each of its steps corrects the guess. The cost is that you can see yourself move for about a tenth of a second after a crash that already happened.

## Slow people don't slow others

Each browser has its own queue of messages. The arena only adds to queues and never waits for a connection. If one has 40 messages waiting (5 seconds), it's closed, and the browser joins again with a fresh copy.

## Saving scores

A rating is Elo, as in chess. The arena never ends, so every crash counts as a small match between the snake that crashed and the one it hit.

- **Two crashes at the same moment** could both read a rating of 1000 and overwrite each other. `save_crash` locks both players' rows first, always in the same order, so two saves can't wait for each other forever.
- **The database is slow or down.** Saving happens beside the game. Runs wait and are tried again for about a minute. New visitors can still play, without a saved score.
- **Who you are.** There are no passwords. The first time you play, the server makes a long random key that your browser keeps. The database has only a hash of it, so a leaked database doesn't let anyone play as you.

## Snakes that taught themselves

`scripts/train.py` starts with a network that moves at random. Nobody shows it how to play.

- **What it sees** (`describe` in `snake/learned.py`): a 15 × 15 window around its head, turned so that it always faces up. That way it learns "wall ahead" once, not four times. It also gets the free space behind each move and the direction of the nearest fruit.
- **What it's rewarded for**: +1 for fruit, +4 when another snake crashes into it, −8 for crashing.
- **How it learns**: PPO, a common reinforcement learning method. Play a little, see which moves went better than expected, make those more likely, and repeat. A small change each time keeps it from forgetting what works.
- **Who it plays**: copies of itself, and in some arenas also snakes that follow simple rules, so it doesn't only learn to beat itself.

Playing needs only NumPy, so the server doesn't have to install PyTorch. All trained snakes in an arena are decided together, which is much faster than one by one.

## The public page can play with or without the server

GitHub Pages can only send files, so the [public page](https://gaolihao.github.io/snake-battle/) connects to the game server on AWS. Browsers say which website a connection comes from, and the server only lets in its own page and the one in `PUBLIC_PAGE`.

**If the server doesn't answer within 5 seconds, the page plays alone instead**, so the link keeps working when the server is off. You can also choose to play alone. Then the same Python code runs inside your browser with Pyodide, which is Python built for browsers.

- **One set of rules.** `snake/solo.py` starts a normal arena and passes on the same messages, so the screen hardly knows the difference. A JavaScript copy of the rules could slowly become different.
- **It runs in a worker**, a separate thread, so a slow step doesn't freeze the drawing.
- **It waits for you.** Nobody else is in that arena, so it pauses when you switch tabs. On the server it can't, because other people are still playing.
- **The costs:** the first visit has to download Python and NumPy, you only play against computer snakes, and those scores stay in your browser, where you could change them.

`python scripts/build_page.py site` builds it. The result goes on the `gh-pages` branch. The server's address is in that script, so build the page again if the address changes.

## How it's tested

- **The rules** are tested with small drawn arenas, and with random games that check nothing impossible happens.
- **The server** is tested with real connections. Random games check that every browser's copy stays the same as the server's.
- **The scores** run the same tests with and without PostgreSQL, including the database stopping halfway.
- **The page** is played in a real browser (`tests/test_page.py`) at the size of a computer, a phone, and a phone on its side. It starts, crashes, checks the saved run, and plays again. Playing by hand first showed problems no other test could see, such as a button below the edge of a phone's screen.

GitHub runs all of this after every change.

## What it can't do yet

- All arenas are in one process on one server. For more people, run several and send each visitor to one of them. Arenas don't share anything except the database, so that would work.
- A restart ends everyone's run. It's saved, but they have to join again.
- Someone could lose on purpose to a friend to raise their rating.
- The trained snakes see only 7 squares away, so they don't plan far ahead.

## Questions to expect

- *Why WebSockets and not normal requests?* The server has to speak first, 8 times a second.
- *Why TCP and not UDP?* Browsers make WebSockets easy, and each message needs the ones before it. The cost is a short stall when a packet is lost. See the poor connection in [REPORT.md](REPORT.md).
- *Why does Python keep up?* A step is a few milliseconds of work, 8 times a second.
- *What would you do first with ten times more people?* Several processes, then measure again.
- *How do you know the trained snakes are better, not luckier?* Many arenas, both kinds in each one, and a margin of error.
