# What the plugin gets from Hoghm, and what it may call

Hoghm is a Python program: `<python> -X utf8 -B <hoghm folder>\hoghm.py COMMAND`. All output is UTF-8. Exit code 0 = fine, 2 = a problem, said in plain words on stderr.
The plugin never writes into a run folder and never decides anything. It reads `view.json` and calls the commands below.

## Commands
| Command | What it does |
|---|---|
| `runs --project DIR --json` | list of runs, newest first (`samples/runs.json`, `samples/runs-two.json`). `controller`: alive, gone, other-os. `forMain` = number of open items. `statusWord` = the status for people. status DAMAGED has a `problem` |
| `check PLAN --project DIR --json` | `{errors, warnings, view}` (`samples/check-*.json`). Exit code 0 also when the plan is refused |
| `run PLAN --project DIR [--test-agents] --stop-with PID` | starts a new run and stays until it is over. Near the start it prints a line `Run: <run folder>` |
| `demo --home DIR\.hoghm [--test-agents] --stop-with PID` | the same for the demo (a fresh copy of its files inside DIR\.hoghm) |
| `resume RUNDIR --stop-with PID` | continues a run whose controller is gone; stays until it is over |
| `answer RUNDIR GATE --round ROUND --action RESUME\|REWORK\|STOP --stdin-json --message-id ID` | Main's answer to the displayed gate round. stdin (UTF-8, then closed): `{"words": "...", "answers": {"QUESTION ID": "text or choice"}}`. words must not be empty. answers only for questions of this gate; needed for RESUME when the question is `required` |
| `reply RUNDIR MESSAGE --words - --message-id ID` | Main's answer to a question or a proposal of an agent |
| `tell RUNDIR STEP --words - --message-id ID [--question]` | Main writes to a working agent |
| `retry RUNDIR STEP` | run a failed step again, unchanged |
| `again RUNDIR STEP --words - --message-id ID` (0.1.5) | for a failed step: the agent work before it is done again with these words, then this step |
| `approve RUNDIR --words - --message-id ID` (0.1.5) | Main's OK for a plan that waits for it. `decline` with the same arguments ends the run |
| `open RUNDIR STEP` (0.1.5) | shows the chat of this step in Air; STEP `main` = the Main chat. Only while the controller is alive |
| `guide --start-line --project DIR` (0.1.5) | prints the text that the user pastes into a new Air chat |
| `pause RUNDIR`, `unpause RUNDIR`, `stop RUNDIR` | stop ends the agents now; resume continues later |

- PID = the process number of IDEA. When IDEA ends (also after a crash), the controller stops its agents by itself and the run can be resumed.
- A message id is any text; use `idea-` plus the time.
- All commands except run, demo and resume end within about a second. They still need a background thread.
- An answer that came too late or doesn't fit is refused: exit code 2 and a sentence on stderr. Show that sentence.

## view.json in the run folder
Written after every event (several times per second when much happens), by rename. A reader can meet a moment when the file is missing or locked on Windows: try again at the next tick.
Samples: `samples/view-*.json` (running, question, gate, done, failed-and-proposal). `check-good.json` holds a planned view (it has no run fields and no messages).

- `viewVersion` 1. If it is higher, say "This Hoghm is newer than the plugin" and show what still can be shown.
- `statusWord`: the status for people; show this one, not `status`.
- `testAgents`: true when no real agent works in this run.
- `status`: RUNNING, WAITING_FOR_MAIN, PAUSED, STOPPED, DONE, ENDED_BY_MAIN, PLANNED. When no controller is alive, the status is only the last known one: show "not running" next to it unless it is DONE or ENDED_BY_MAIN.
- `steps[]`: `step` (name), `title`, `kind`, `by` (who does it), `phase`, `state` (WAITING RUNNING ASKING OPEN DONE FAILED PLANNED), `word` (the state for people), `attempt`, `started`, `ended`, `error`, `progress`, `result`,
  `files[]` {`what`: result, task, log, output; `path`} (only files that exist), `makes[]` (since 19 Dec, for an agent's step: the full paths of all its result files, also of those that don't exist yet), and the place in the picture `x y w h`.
- `edges[]`: [from, to]. `width`, `height`: size of the whole picture.
- `forMain[]`, one of:
  - `{gate, title, round, questions[{id, text, choices, required}], actions[], files[]}`: a gate. choices null = free text, else one of them. files = what Main decides on (the results of the working steps right before it).
  - `{question, step, text, blocking}`: an agent asks; `question` is the message id.
    Since 19 Dec also from the controller: `step` = "controller", `clash` = the steps that changed the same file, `files` = the report. The answer must be `CONTINUE` or `AGAIN STEP: words`, else it is refused with the reason. Nothing new starts until then. A panel that doesn't know `clash` shows it as any other question. For a panel that knows them: `choices[{label, words}]` = the answers as buttons (send `words`; when the user has typed something, `words + ": " + typed`), and `about` = the text without the part about how to answer.
  - `{proposal, step, text}`: an agent suggests a change of the plan. Not urgent.
  - `{plan: true, title, text}` (0.1.5): a new plan waits for Main's OK. Nothing has started yet. `approve` or `decline`.
  - `{failed, title, error, attempts, again[]}`: a step failed; Main can retry it, stop the run or leave it. `again` (0.1.5): titles of the steps that would work again; empty = `again` is not possible.
- `unclear[]` (since 19 Dec): `{steps, files[{path, why}], more, at}`: files that changed while these steps worked at the same time, without a report. For information only.
- `messages[]`: `id at type from to replyTo text blocking open delivered`. `from`/`to` are step names, `main` or `controller`.
- 0.1.5: a gate item has `starts`: titles of what Continue starts (empty = the run is done then). Show it as a small line: "Continue starts: Fix them".
- 0.1.5: `needsAir` (also in the list of runs): steps of this run work as sessions in JetBrains Air, so only a chat in Air can continue it (`air-resume RUNDIR`); `resume` is refused.
  `air`: null or `{controller, mainChat: {session, chat}}`. A step: `where` ("air" or "direct"), `air`: null or `{session, chat, title}`.
- 0.1.8: loops, conditions and ways not taken (`samples/view-loops.json`).
  - A step can have the state `SKIPPED`: its way was not taken. `word` says it. Such a step is finished; it needs nobody.
  - New step fields: `outcome` (the word with which it ended, or null), `onlyIf` (its condition for people, or null), `tools` (names of its MCP servers), and for the kind `loop`: `wentBack` (rounds so far) and `atMost`.
  - `lines[]`: all lines of the picture, ready to draw: `{from, to, back, points[[x,y],...]}` in the same units as the boxes. 2 points = to the next column (draw it as the curve that `edges` had), 6 points = above the steps that it passes, 4 points with `back` true = a loop goes back: dashed, in the attention colour, the arrow points up into the box.
    The last point is the tip of the arrow. `edges` stays for older plugins. A run from before has no `lines`: then draw `edges` as until now.
  - `labels[]`: `{step, x, y, text, end}`: small text at this baseline; `end` true = the text ends at x, else it starts there. `step` is the step that the label is about (for a condition on a line: the step where the line ends). Use it when a label must be shown in another place, such as a tooltip; never guess it from the position.
  - A loop that went back often enough asks Main like a gate, but with an empty `questions` list: the `title` is the question. RESUME = accept as it is, REWORK = allow more rounds, STOP = end the run.
- 0.2.1: `makes`, `choices`, `about` (19 Dec).
- 0.2.0: the console, ending a step, sessions (19 Dec). Samples: `samples/console-*.json`, `samples/view-sessions.json`.
  - `ask - --project DIR --json`: the user's words on stdin (UTF-8, then closed) go to the Hoghm agent. Answers on stdout: `{id, text, problem, commands: [{number, line, state, said, ref}]}`; `id` is the one in the history. `line` `plan NAME`: Hoghm has made a plan from the user's words; then `run` is the folder of the workflow that waits for the user's Start. "status" takes a second, other questions up to 15 minutes: never wait in the window's thread. Exit code 1 = `problem` says why; 2 = a sentence on stderr.
    Command states: `DONE`, `REFUSED` (`said` = why), `ASKS` (waits for the user's click; `line` is what would happen), `DECLINED`.
  - `yes REF --project DIR --json`, `no REF ...`: the user's click on a command that `ASKS`. The same answer form; `text` says what happened.
  - `helpers history --json --project DIR`: the last 50 questions of the user: `[{id, at, helper, question, text, problem, commands}]`, the oldest first. `text` null = no answer yet.
  - `end RUNDIR STEP --words - --message-id ID`: ends a step whose state is RUNNING or ASKING; then it has FAILED. `by-hand RUNDIR STEP --words - --message-id ID`: for an agent's step that is RUNNING, ASKING or FAILED: the user has made its result files (kind `result` in `files`); refused with a sentence when a file is missing. Both can take up to 40 seconds.
  - New fields of agent steps: `session` (what the plan says: "same", "new" or a shared name), `sessionNow` (null, "new" = started fresh, "again" = goes on in its old session), `skills`, `instructions` (lists of names). A new file kind `again`: the short text for an agent that goes on.
- 0.3.0 (19 Dec): one ZIP, cleaning the list, the Library, the check, from a box to its chat. Samples: `samples/library.json`, `samples/doctor.json`.
  - `runs --json`: each run has `hidden` (true = the user has put it out of the list).
  - `hide RUNDIR...`, `unhide RUNDIR...`: out of the list and back; nothing is deleted. `delete RUNDIR... --yes`: deletes for good. All three take many folders; a running run is refused with a sentence and then nothing happens to the others either. stdout = one sentence for the user, also when Windows keeps one of them because a file is open.
  - `library --json --project DIR`: `{pages, rules, examples, agents, servers, skills, packages}`, each a list of `{name, about, file, source}`. `source`: hoghm (comes with Hoghm), home (the user's own), project. Agents also have `agent` (program, model, effort as one text), `onCall` (true = a helper that can be asked; false = works only as a step), `rules` (a text file or null), `state` ("working", "asleep" or null).
  - `doctor --project DIR --json`: `[{name, ok, text, fix}]`; ok true, false, or null = only a note. `fix NAME --project DIR` repairs it (up to 90 s); stdout = one sentence.
  - view.json: `air.agent` and `project` together with a chat's `session` name a chat in Air. A step also has `card` (the Library's name of its agent, or null; `by` already begins with it) and `bad` (true = done, but it ended with a word like red or REWORK: paint it like FAILED, keep its `word`).
  - `sessionNow` can be "copy": the agent goes on in a copy of its chat, because the chat was open in Air.
  - `helpers history`: entries also have `project` and `projectDir`. It is one talk for all projects of the user.
- 0.4.0 (20 Dec): the Hoghm home, and the chat with Hoghm in Air. Samples: `samples/home.json`, `samples/chat.json`.
  - The program no longer runs from a copy that the plugin makes. It lives in the **Hoghm home**, a folder of the user (default `%USERPROFILE%\.hoghm`), together with the helpers and the user's own library. All projects share it. A project keeps only its runs and its own library in `PROJECT\.hoghm`.
  - `home install --hoghm-home HOME --python PYTHONFOLDER --json`, started from the files in the ZIP (`PLUGIN\python\python.exe -X utf8 -B PLUGIN\app\hoghm.py ...`): puts this version into the home, up to 60 s the first time, under a second later. `{home, version, app, python, note}`: from now on use `app` (folder with hoghm.py) and `python` (the program). `note`: a sentence or null, for example when the home has a newer Hoghm: then that one is used, and `app` names it. Exit code 2 = a sentence on stderr.
  - Every other command finds its home from the place of its own files. Only a program folder that the user has set by hand needs `--hoghm-home HOME`; it can stand at the end of any command.
  - `home show --json`: `{home, version, app, python, also[], missing[], helpers, library}`. `also`: further homes whose Library is used too (of a team, for example); `missing` = those whose folder is not there now. `home add FOLDER --json`, `home drop FOLDER --json`: change that list and print the same.
  - `helpers chat --json --project DIR`: the one chat of the user with Hoghm, as Air knows it in this project: `{session, agent, listed}`. `listed` false: Air doesn't have the agent "Hoghm" yet; `fix air-hoghm` adds it. The first time ever it asks Hoghm for a short hello and takes up to two minutes; after that under a second.
  - `library --json`: `source` can also be the path of a further home.
- 0.6.0 (21 Dec): the review before the start, questions with their context, workspaces with a Main chat, from a step to its session, Hoghm's first words.
  - **Review before the start.** Every new run waits for the user: `run`, `demo` and `air-run` make the run, and nothing works before `approve`. A script that wants no pause says `--start-now`. `run` and `air-run` take `--instead RUNDIR`: the new run stands in the place of one that has not started; that one is ended and hidden.
    The item in `forMain`: `{plan: true, title, text, steps[{step, title, kind, by, task, after[], onlyIf, back}], decides[titles], costs, changed[]}`. `task` = the words for the agent, or the question, or the command. `back` = a sentence about what repeats, or null. `costs` = a sentence: which programs with an account work, or that none does. `changed` = sentences, what is different from the run that it replaces; empty = the first one.
    Buttons: Start = `approve`, Discard = `decline`, Change it with Main = `main RUNDIR` (below).
    Details: `after` = names of steps (`step`), `decides` = titles. `effects.answer` here: "Start", "Discard", "Change it with Main". `statusWord`: "waits for your OK". `run`, `air-run` and `demo` start their tool servers only after the OK; one that doesn't work makes its step fail, like any other failed step.
    `approve` and `decline` need no `--message-id` any more. `decline` also works at once when no controller is alive. After `approve` such a run needs `resume`.
  - **Questions with context.** Every item of `forMain` has `asker` `{title, place}` (`place`: "step 3 of 6", or null for the controller) and `effects[{answer, text}]`: what happens after each answer. `answer` is the action (RESUME, REWORK, STOP), the choice, or the words of a button.
    A question of an agent: `why` = its reason (a text; null in runs of older versions). Gates and questions: `background[{title, text, path, more}]` = the content that the decision is about, up to 4000 characters each; `more` = the file has more. A question of a gate can have `items[{id, text}]`: the numbered findings, to be ticked. The answer is then "1, 3", "all" or "none"; own words stay possible.
    Details: a question of an agent can have `choices[{label, words}]`, as a lost change has them: show them as buttons and send `words` with `reply`; own words stay possible. Its `effects` then have the same words; `answer` "" = any answer. A failed step: "RETRY", "AGAIN", "BY-HAND", "STOP". A lost change: its `choices` words. A loop that asked often enough asks in the name of the step that checks.
    `why` is there for gates too: from the plan (`"why"` of an ask step), or null; loops, failed steps and lost changes always say it. Numbers can have own words behind them: "1, 3: but keep the name".
  - **The end of a run.** `runs --json` and view.json: `end` = null (not over), "good", "bad" (the last check or review said no) or "untested" (a check was skipped or failed and the run went on). `statusWord` says it in words. Paint bad like FAILED, untested in the attention colour.
    Details: `end` is null also when the user has ended the run (status ENDED_BY_MAIN). "bad": the last step that checks (a command, or a step with a word like FAIL or REWORK) has said such a word. "untested": a check was left out by a condition, and nothing later has checked that work; or a step has said UNTESTED.
  - **A way out.** A failed step can be the end: `answer RUNDIR STEP --action STOP --words W --message-id ID` (no `--round`), also when no controller works. In the effects of a failed step it is "STOP"; the others are "RETRY", "AGAIN", "BY-HAND". Air: `GATE STEP STOP: words`.
  - **From a step to its session.** `session RUNDIR STEP|main --json`: `{agent, id, file, air, note}`. `file` = the full path of the session file, or null. `air` = `{session, agent}`: Air can show this chat now; else null and `note` says why in one sentence. It is asked when the user opens the menu, never for each view.
    Details: `agent` = "codex", "claude", "agy", ... or "test agent"; `id` = the program's own id of the chat (Codex: its thread). Open `air` with `air.agent` as the agent. A Codex chat that Hoghm has started itself has `air` only when its step doesn't work and Air's Codex keeps its chats in the same home (then `air.session` is the chat's id and `air.agent` "Codex + messages"); tried with real Codex: while the step works a second program is refused, after it it goes on in the chat. `note` is null when there is nothing to say.
  - **Workspaces.** A workspace is a folder: `workspace.json` `{workspace: 1, name, title, about, needs}`, `TASK.md` (the user's wish), `CONTEXT.md` (what Main must know), `plan/`, and perhaps `project/`, `results/` and `talk.json` (how the wish became the plan: `[{who: "you"|"main", text}]`). The demo and the examples of the Library are workspaces.
    `workspace open NAME|FOLDER|FILE --project DIR --json`: a copy in the project, with a checked plan: `{folder, group, title, about, plan, project, task, talk}`. `group` (0.7.4): agents of the plan are chats in Air, which stand in one group when Main starts it. A few seconds, no model.
    `main RUNDIR|WORKSPACE --project DIR --json`: the Main chat that knows it, made when there is none yet (up to 3 minutes, one model call; `--show` only looks and makes nothing): `{session, agent, listed, old, said}`. `old` (0.7.4): Air starts another version of the messages program than ours; `fix air-chat` renews it, then IDEA must be restarted. `main air --show --json` asks only that, without a workspace. `said` = Main's first words. `listed` false: Air has no "Codex + messages"; `fix air-chat` adds it. Open the chat as Hoghm's own chat is opened.
    `workspace save RUNDIR|WORKSPACE --out FILE [--hide TEXT] [--allow TEXT]`: all of it as one file, after the check for private data. `workspace open FILE` takes it in.
    view.json: `workspace` = null or `{folder, title, task, talk}`.
    `demo --list --json`: `[{name, title, about, group}]`; `demo --home DIR/.hoghm --name NAME`: that one. Without a name: the first.
    `library --json`: examples also have `title`, `needs` (programs, time, money, in words) and `workspace` (the name that `workspace open` takes). `workspace open --json` also has `needs` and `notes` (what the user should know, such as the programs its plan starts).
    Samples: `samples/demo-list.json`, `samples/workspace-open.json`, `samples/main.json`, `samples/library.json`.
  - **Hoghm's first words.** `helpers hello --project DIR --json`: `{first, text, offers[{id, label}]}`, without a model, under a second. `first` = the panel opens with them. `offers`, in this order when they are possible: demo, library, plan, air. `helpers hello --away`: never open with them by itself again.
    `ask --stdin-json --project DIR --json`, stdin `{"words": ..., "hello": the text that stood above the question or ""}`. `ask -` stays.
  - **Old files.** `doctor --json` has the line "Old files" with `fix` "old-files" when program files of Hoghm 0.3 are left; `fix old-files` deletes them, and only them. Clean up offers it.
- Unknown fields and unknown values must not break the plugin.
