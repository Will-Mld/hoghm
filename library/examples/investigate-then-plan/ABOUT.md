# Find out first, then plan
**Take it when** the user knows the goal but nobody knows yet what has to be done.

Two runs, one after the other:
1. **This plan.** Three questions at the same time, one result, a check of its facts, the user chooses the way, and the last step describes phases and gates.
2. **The plan that comes out of it.** When this run is done, read `RUN/out/next.md` and `RUN/out/findings.md`, discuss them with the user, and write the second `short.json`. Its tasks name the files of the first run with their full path, so the agents can read them. `build-and-prove` is often a good base for it.

Why two runs: the user sees the second plan completely before saying yes, and the facts of the first one stay as they were.

**Change:** the topic (here: why the daily report of a shop and its till sometimes don't agree), and the questions: each one for one agent, without overlap. Is the history of the project important? Add a question with the skill or server that can look there.

In a real run of 21 Dec 2026 (Sol 6.2 low in the user's place, Terra low as the three finders, Claude opus low as writer and judge) 6 agent sessions ended right in 3 min 5 s: the findings named the day in UTC, orders written twice and the state "Paid" with a capital letter; the judge said PASS at the first look; `next.md` holds phases and the user's chosen way, and no file of the project was changed.
