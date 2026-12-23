# Four days on an island: the biggest demo
A game with puzzles. Nobody needs its gold; it shows everything that a plan can do, in one picture of 30 steps. Don't take it as a start for a real plan; look up how a thing is written.

| What you need | Look at |
|---|---|
| six agents at the same time, each with its own check and its own way back | `scout-1` to `check-6` |
| a program decides the way, with its own words | `compass` (north or south), `weather` (calm or storm) |
| steps that run only then, and what comes after them | `bridge`, `tower`, `mine`; `boat`, `boat-check`, `dive`; `shelter` |
| one step that waits for all ways, taken or not | `camp`: it names `compass` and `weather` in `after`, which surely run |
| agents that must talk to finish | `council-a`, `-b`, `-c`: each has a third of a code |
| three agents that go back together | `council-check` |
| a loop around everything: the next day | `treasure` goes back to `day`, at most twice |
| the user decides when the rounds are used up | every `back` with `atMost` |

In a real run of two days (18 Dec 2026, Sol as Main, Terra as workers) 32 agent sessions ended right in 4 min 48 s. Then every step that was done again got a new agent; now it goes on in its session.

To try it: choose it in the Library, or `demo --name island`. Played, no model works: played agents solve no puzzles, so the island takes their answers as right; you see the rounds of the six scouts, the ways, the council and the days to the end.
