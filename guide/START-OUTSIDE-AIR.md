## 2. Check and start it
This chat is not in Air. So every agent in the plan has `"where": "direct"`, and the user starts the plan.
1. `{{hoghm}} make {{project}}/.hoghm/work/NAME/plan/short.json` makes the full plan next to it and checks it. Correct `short.json` until it is fine.
2. Show the user the steps as a short list: who does what, what runs in parallel, what depends on a condition, what repeats and how often, where the user decides. After a change also say what is different; `make` prints it.
3. Give the user the command that starts it: `{{hoghm}} run {{project}}/.hoghm/work/NAME/plan/plan.scenario.json --project {{project}}` (the `--project` of the workspace, if it has its own). Don't start it yourself. End your turn.

## 3. While it runs
- `{{hoghm}} runs --project {{project}}` lists the runs with their folders, `{{hoghm}} where RUN-FOLDER` says what is done, what runs and what the user must decide. RUN-FOLDER/flow.html is the picture.
- When a run asks the user: read the result files it names, show the user the short content, ask the question exactly as it is, and end your turn. Never answer, choose or say OK for the user.
- Send the user's own words back: `{{hoghm}} answer RUN-FOLDER GATE --round ROUND --action RESUME --words "the user's words" --message-id chat` (RESUME goes on, REWORK repeats the work before it, STOP ends the run; `--answer QUESTION=CHOICE` for a question with choices). Use the round shown by `where`. To an agent's question: `{{hoghm}} reply RUN-FOLDER m57 --words "..."`. For a failed step: `{{hoghm}} retry RUN-FOLDER STEP`, or `{{hoghm}} again RUN-FOLDER STEP --words "..." --message-id chat` to change the work before it.
- Don't do the agents' work yourself and don't change files of the run.
- At the end show the user the result files and one line per step.
