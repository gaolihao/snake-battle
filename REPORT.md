# What was measured

Everything ran on one Windows computer with 16 processor threads. The simulated people ran on it too, so they competed with the game for the processor. The game ran in Docker with PostgreSQL. Nothing here was measured on a real server or with real people.

## Snakes that taught themselves

They started from random moves and trained for 25 minutes: 12.6 million moves, using 10 processes to play and no graphics card.

![Fruit per life rose quickly to about 40 in the first 3 million moves, then slowly to 53](docs/training.svg)

Then both kinds of computer snake played in the same arenas, 6 of each, in 24 arenas for 4,000 steps each:

| | Trained | Simple rules |
|---|---|---|
| Lives | 1,435 | 2,565 |
| Moves per life | **401** | 225 |
| Length when they crashed | **80** | 46 |
| Longest | 311 | 231 |
| Made the other kind crash | **1,021 times** | 345 times |
| Time to decide one move | 0.51 ms | 0.29 ms |

When one kind crashed into the other, the trained snake was the one left alive **75% of the time (± 2%)**. The margin comes from how much the 24 arenas differed.

In Elo that's about 190 points, so trained snakes count as rated 1200 and simple ones as 1000. In the real game, the simple snakes also make a careless move now and then. They didn't in this test.

To repeat it: `python scripts/compare.py --arenas 24 --steps 4000`

## Many people at once

Every simulated person plays on their own connection, turns at random and joins again after crashing. A step should come every 125 ms.

| People | Errors | 99% of steps came within | A turn showed: usually | 99% within | Processor, one core |
|---|---|---|---|---|---|
| 100 | 0 | 131 ms | 68 ms | 122 ms | 25% |
| 200 | 0 | 144 ms | 70 ms | 125 ms | 30% |
| 390 | 0 | 190 ms | 78 ms | 363 ms | 78% |

The server allows 400 people. It never dropped a connection or lost a run. At 390, delays start to grow. Part of that is the simulated people using the same processor. Working out one step of an arena took about 0.5 ms.

This test found a problem: when a crowd arrived together, up to 40 people were put in one arena. An arena now holds 20, and a test checks it.

To repeat it, start the game with `PER_ADDRESS=2000`, then run `python scripts/loadtest.py --people 200`

## Bad connections

Linux's network simulator delayed and lost packets in both directions, with 12 people playing. The snakes were training on the same computer at the time:

| Connection | 99% of steps came within | A turn showed: usually | 99% within |
|---|---|---|---|
| Same building | 146 ms | 73 ms | 126 ms |
| 60 ms there and back, 0.1% lost | 151 ms | 113 ms | 201 ms |
| 160 ms there and back, 2% lost | 416 ms | 218 ms | 661 ms |

On the last one, the arena sometimes stalls for a moment and then catches up. That's the cost of WebSockets: when one packet is lost, the ones after it wait.

To repeat it: `sh scripts/badnetwork.sh`

## When things break

| What was done while 20 people played | What happened |
|---|---|
| Restarted the game | Everyone had to join again. No runs were lost |
| Stopped the database for a few seconds, first version | Play carried on, but 56 runs were lost |
| The same, after adding retries | Play carried on, and all 82 runs were saved |
