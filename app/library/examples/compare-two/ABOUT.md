# Two solutions, one choice
**Take it when** there are several ways and it is cheaper to try two than to argue.

What it shows: two different models with the same goal, each in its own folder; a judge who knows neither; the user chooses with fixed words; only the chosen way goes on (`when`), the other step is skipped.

**Change:** the goal (the same words in both tasks; here: a search of `project/products.txt` that forgives small mistakes), the points of the comparison in their order. Can a program measure it (time, size, tests)? Put a `run` step before the judge and let the judge read it.

In a real run of 21 Dec 2026 (Sol 6.2 low in the user's place, Claude opus low for solution A and the judge, Terra low for solution B) 4 agent sessions ended right in 1 min 55 s: the judge chose A, the user took A, B was skipped, and `python search.py chocolat` shows three chocolates.
