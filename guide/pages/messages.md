# Messages: the bus
Every run has one bus. The controller saves a message first and then delivers it.

| Kind | From, to | What for |
|---|---|---|
| INFO | agent to agent, agent to Main, Main to agent | something the other should know |
| QUESTION | the same ways | with "blocking" the asker waits; the time doesn't count for its limit |
| QUESTION | agent to helper | help without a step of its own; `hoghm` is always there |
| ANSWER | back to the asker | |
| PROPOSAL | agent to Main | a better plan. It is shown, not applied |
| SYNC | agent to everybody who looks | one line of progress |
| CTRL | user to controller | stop, pause and so on. Agents can't send it |

For a plan this means:
- Agents can only talk while they work. Two steps that should talk must run at the same time, and their tasks must say so: "Agree with the agent of step `check` on the file format before you write."
- A helper can always be asked, without a step in the plan: see `helpers`.
- A step's name is its address, so give steps clear names.
- An important result belongs into a file. A message is for the moment; after the round it is over.
- 10 messages to others per step and attempt; `"messages": 30` in the plan changes that. Answers are free.
- If two wait for each other, or the asked one ends, the controller says so and the asker goes on.
- A message from an agent approves nothing. Only the user's words open a gate.
- An agent's question to the user needs its reason (`why`): what it found, and why it can't decide. It can also say what happens with each answer (`answers`); these become buttons. Without a reason it gets the question back once.
- A question from `controller` means: two steps worked at the same time, and the change of one is not in the file any more. Nothing new starts until it is answered. Show the user the report that the question names (what is missing, and the copy of the lost version). The answer begins with `CONTINUE` (fine as it is) or `AGAIN STEP: words` (this step puts its change in again).

## A question to the user that needs no searching
With every question the user sees who asks (step 3 of 6), why, the results of the steps right before it, and what each answer does. Hoghm adds this by itself. In an `ask` step of a plan you can help it:
- `"why": "Each repair takes about an hour."` is the reason for the question.
- `"pick": "merge"` names the step whose result has a numbered list (1. 2. 3.). The user ticks points of this list, and the next agents get the words of these points. Tell the agent of that step: "Write one numbered list." Without `pick` Hoghm finds the list only when one file stands before the question and the question asks for a choice ("Which findings should be fixed?").
- An answer can be `1, 3`, `all` or `none`, also with own words behind it: `1, 3: but keep the name`.

In an Air chat an agent writes the reason below its question: `WHY: ...`, and for the answers `IF yes: what happens then`.
