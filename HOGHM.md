# Hoghm: how to use it
**Main** is you, or the chat that speaks for you. A **step** is work for an agent, a command, or a question to you (a **gate**).

Hoghm runs a workflow in the order you set. Steps can run in parallel, and the plan can pause for you to decide what happens next.
The agents can write to each other and to Main; every message goes through the controller and is saved.
Three demos are in `app/demo`, five examples in `app/library/examples`; each one is a workspace. Python 3.10 or newer, with no extra packages. Real agents run on Windows and Linux, with the programs and sign-ins that are already there.

## Commands
Run them in the folder `app`, or write `python app/hoghm.py` in place of `python hoghm.py`.
```
python hoghm.py check   PLAN [--project DIR] [--json]   is the plan fine?
python hoghm.py draw    PLAN --out plan.html            the picture before a run
python hoghm.py run     PLAN --project DIR [--test-agents] [--no-wait] [--start-now] [--instead RUN]
python hoghm.py approve RUN --words yes | decline RUN --words no   your OK for a new run, or put it away
python hoghm.py answer  RUN STEP --action STOP --words "..." --message-id ID   end the run for good at a failed step
python hoghm.py where   RUN [--json]                    where are we, what is next?
python hoghm.py session RUN STEP|main [--json]          the chat of a step: its program, its file, can Air show it
python hoghm.py answer  RUN GATE --round ROUND --action RESUME|REWORK|STOP --words "Main's own words" --message-id ID
                        [--answer QUESTION=CHOICE] [--redo STEP]
python hoghm.py messages RUN [--json]                   all messages
python hoghm.py reply   RUN MESSAGE --words "..."       Main's answer to a question or a proposal (MESSAGE is its id, such as m57)
python hoghm.py tell    RUN STEP --words "..." [--question]   Main writes to a working agent
python hoghm.py retry   RUN STEP                        run a failed step again
python hoghm.py again   RUN STEP --words "..." --message-id ID   work again behind a failed step
python hoghm.py end     RUN STEP --words "why"          end one working step now; it counts as failed
python hoghm.py by-hand RUN STEP --words "..."          the user has made the result file; go on with it
python hoghm.py ask     "..." [--project DIR] [--helper NAME]   ask the Hoghm agent (or another helper) in plain words
python hoghm.py yes | no REF [--project DIR]            the user's answer to a command that it wants to carry out
python hoghm.py helpers [start|stop|history|chat] [--project DIR]   the helpers, and the talk with them; chat = the id of Hoghm's chat in Air
python hoghm.py do      "pause RUN" [--project DIR]    one command as the user would say it: pause, unpause, resume, tell, retry, stop, end, again, by-hand, hide, fix
python hoghm.py home    [show|add|drop|install] [FOLDER]   the Hoghm home; further homes whose Library counts too
python hoghm.py home use before|VERSION                another version that is in the home counts from now on
python hoghm.py memory [WORDS] [--project DIR] [--json]          what the user decided in the project's runs (--retire ID --words "why")
python hoghm.py library [NAME] | facts [--try]          the Library; what can be used on this PC
python hoghm.py make    short.json                      the full plan from a short one, and what is different from before
python hoghm.py pause | unpause | stop   RUN
python hoghm.py resume  RUN [--no-wait]                 continue after a stop, a crash or a restart of the PC
python hoghm.py runs    --project DIR [--json]          all runs of a project, the newest first
                        (--all: also the hidden ones)
python hoghm.py hide | unhide RUN...                    put runs out of the list and back; nothing is deleted
python hoghm.py delete  RUN... [--yes]                  delete runs for good; without --yes it only says what would go
python hoghm.py doctor  [--project DIR] [--json]        is everything there that Hoghm needs?
python hoghm.py fix     helpers|air-chat|air-hoghm      repair one thing that doctor has found
python hoghm.py demo    --home DIR [--name NAME] [--test-agents] | --list [--json]   a demo on a fresh copy inside DIR; without a name the first one
python hoghm.py workspace open NAME|FOLDER|FILE [--project DIR] [--json]   a new workspace in the project, from a demo, an example, a folder or a file
python hoghm.py workspace save RUN|WORKSPACE --out FILE [--hide TEXT] [--allow TEXT]   a workspace with its newest results as one file, after the check for private data
python hoghm.py main    RUN|WORKSPACE [--project DIR] [--new] [--show] [--json]   the Main chat of a workspace in Air: made once, then remembered
```
`--test-agents` asks no model: a test agent writes every file. Use it to try a plan for free.
**A new run waits for you.** `run` shows the plan: who does what, what repeats, what you decide, which accounts are used. Workflow steps and automatic tool-server checks wait for `approve`. Use `--start-now` in a script to start right away. A Main chat in Air can talk with you before you approve the workflow.
Something should be different? Change the plan and start it with `--instead RUN`: the new one says what is different and takes the place of the old one.
`--words -` reads Main's words from the standard input (UTF-8), so no quoting is needed.
`answer ... --stdin-json` reads `{"words": ..., "answers": {QUESTION: TEXT}}` from the standard input instead.
For `answer`, pass the round shown with the question in `where RUN`. Omitting `--round` means round 1. In Air, reply to the current prompt. Use the panel and the Hoghm program from the same release.
`--stop-with PID` (run, resume, demo): when that process ends, the run stops cleanly and can be continued. The IDEA plugin gives its own process number.
`--no-wait` leaves when only Main can go on. Answer, then `resume`. Without it the controller stays and takes the answer by itself.
With real agents leave `--no-wait` out: then an agent that asked Main keeps its chat. Otherwise its step starts again after the answer, and the new attempt only gets the old messages.
Use the same system (Windows or WSL) for all commands of one run.

## What it holds, and what it leaves free
- A step starts only when all steps before it are done.
- A step is done only when its files exist and are not empty, and a check only when its command ends with 0. What an agent says doesn't count.
- A gate opens only with an answer that fits: right gate, right round, allowed action, Main's words, message id.
- Inside a step the agent is free. It may read and change files in the whole project.
- Two steps that work at the same time may change the same file. If one change gets lost, nothing new starts and Main is asked: `reply RUN m57 --words "CONTINUE"` (fine as it is) or `--words "AGAIN fix: words"` (the step `fix` puts its change in again). Changes that no agent reported are only listed by `where`. What nobody reported and what nobody can see stands in `guide/pages/limits.md`.
- A failed step doesn't stop branches that don't need it. In Workflows, you can try the failed step again, send work back with instructions, mark the step done by hand, or end the run for good. A finished run flags a failed or skipped final check.

## Ways, loops, tool servers, one file
In the short plan (`short.json`); the guide for the Main chat explains the same.
| Field | Where | What it does |
|---|---|---|
| `"says": ["small", "big"]` | task, run | The words a step can end with. An agent writes one on the first line of its result. A command uses exit code 0 for the first word. For another word, it returns 1 and prints that word on its last nonblank line. Other exit codes fail the step. For exactly `PASS`, `FAIL`, any nonzero exit code means FAIL. Without custom words, a command says PASS or FAIL. A task that checks work says PASS or REWORK. |
| `"when": "assess is big"` | any step | the step runs only then, else it is skipped, and so is everything that only comes after it. Also `is not`, several words `is ["a", "b"]`, parts joined with `and`. For an `ask` step the words are its `choices` |
| `"back": {"to": ["fix"], "atMost": 3}` | the checking step | if it doesn't say the first word, the steps in `to` and all after them work again with its report. After the last round Main accepts (RESUME), allows as many rounds again (REWORK) or stops (STOP) |
| `"back": {"to": ["build"], "until": "tested is green", "atMost": 5}` | a step that repairs | another step decides, here `tested`. The repairing agent isn't asked for PASS or REWORK |
| `"minutes": 40` | task, run | the time limit. Left out: a task 30, a command 10. A command is never repeated by itself |
| `"mcp": {"docs": {"command": [...], "env": ["DOCS_KEY"]}}` or `{"url": "https://..."}` | the plan | tool servers. `env` holds names only; the values come from the controller's own environment |
| `"mcp": ["docs"]` | an agent | this agent gets them. Only for `"where": "direct"` |
| `"why": "..."` | ask | why the question is asked. The user sees it beside the question |
| `"pick": "merge"` | ask | the task before it whose numbered list the user ticks. An answer like `1, 3`, `all` or `none` gives the next agents the words of these points |
| `"messages": 200` | the plan | how many INFO and QUESTION messages an agent may send to other agents during one step, if 10 are not enough. Answers are free |
| `"reads": ["choose", "tests"]` | task | may also name an `ask` step (the user's answer) or a `run` step (its output) |

- A test run (`run --test-agents`) goes once around each loop whose check is an agent.
- `export PLAN-OR-RUN --out FILE` writes the plan with all its texts into one JSON file. `import FILE --to NEW-FOLDER` checks it and unpacks it; it starts nothing and names the programs that the plan would start. `export RUN --results --out FILE` also carries the results, the decisions, the messages and what each step did (`--lessons FILE` adds a text); it first looks for private data (patterns only) and refuses with a list until the user says `--hide TEXT` or `--allow TEXT` for each; `package FILE` shows everything in it; an import puts the results in `package-results` beside the plan, as information only (code: `hoghm_package.py`).
- `guide --no-air`: the guide for a Main chat outside Air, for example in a terminal on a server. There the user starts the plan.
- Real agents also work on Linux; Hoghm finds the programs that JetBrains Air has put there.

## Claude as a worker
`{"agent": "claude", "model": "opus", "effort": "low"}` in the short plan. `claude_acp.py` starts the user's own, unchanged Claude Code (`claude -p`) with its documented options; it signs in by itself with the user's plan and uses the limits of that plan. An ANTHROPIC_API_KEY in the environment is not passed on, so nothing is billed by accident.
- Before every tool Claude asks the controller (a hook), so the same rights hold as for the other agents: files of the project and `out/`, the tools of `flow` and of the plan's own servers, nothing else. It has no command tool.
- It reads the project's own CLAUDE.md and settings, not the user's personal ones, and no memory.
- Messages reach it between two turns, not in the middle of one. Only `"where": "direct"`: a chat in Air can't use the plan (Anthropic's terms, JetBrains' help page "Use Claude subscription").
- Programs: `%USERPROFILE%\.local\bin\claude.exe` or the one of npm, on Linux `~/.local/bin/claude`.

## Sessions, skills, instructions, the Library, helpers
Main reads all this in Hoghm's own pages (`app/guide/START.md` and `app/guide/pages`); here is only where things are.
- **Session:** `"session"` on a step, an agent or the plan: `"same"` (default: a step that is done again goes on in its session and gets a short message), `"new"`, or on steps a name that they share. After a failed try, or if the program can't open the old session, a new one starts; the log says so.
- **Per step or agent:** `"skills"`, `"instructions"`, `"mcp"`. They are checked before the start, and the run keeps its copies in `plan/v1/with`. The tool servers are tried after your OK (or with `check --servers`): a step whose server doesn't work has failed with the reason; repair it, then `retry`.
- **Library:** `PROJECT/.hoghm/library`, then `library` in the Hoghm home, then further homes; the nearest entry with a name wins. Cards: `agents/NAME.json` (+ `.md`), `servers/NAME.json`. To use IDEA's tools, write `servers/idea.json` in one of them: `{"about": "IDEA's tools", "server": {"url": "..."}}`, with the address from IDEA (Settings | AI | MCP Server).
- **Helpers:** agents without a step, `hoghm` first (gpt-6.2-sol, xhigh; change it with an own card `agents/hoghm.json`). Their program `hoghm_helpers.py` uses no model itself, works for all projects in `HOME/helpers`; `talk.jsonl` there has every question, answer and command. With the variable `HOGHM_NO_HELPERS` it never starts.
- **Memory (decisions):** a helper whose card has `"keeps": "decisions"` (the Library includes one) answers "why was X decided?" from `PROJECT/.hoghm/memory/decisions.jsonl`. `hoghm_memory.py` fills the store from the runs without a model (gate answers, answers to agents' questions and proposals, plan OK/NO, again, by-hand, end) and only adds lines; it runs with `hoghm memory [WORDS] --project DIR [--json]` and before the helper is woken. `--retire ID --words "why"` takes an entry out of use. A gate answer that looks like a secret is not kept.

## The Hoghm home
- One folder for all projects, `.hoghm` in your user folder, or the one in the settings. In it: Hoghm's program in versions, Python, the helpers with their talks and chats, your own Library. A project's `.hoghm` keeps its runs and its own Library.
- A newer version counts when the keeper (`keeper/` in the home) has put its questions to it and the answers are right. An older one never replaces it. Runs that work with an old version finish with it.
- `--hoghm-home FOLDER` at any command uses another home. A run remembers its home.
- `home add FOLDER`: the Library of that home counts too, after your own. Nothing is written there.
- The chat with Hoghm is the agent "Hoghm" in Air (`fix air-hoghm` puts it into Air's list). It is in every project's list, always the same chat, and it can be open in several places and in the panel at once. Opening a new Hoghm tab in Air shows the same chat. Removing it from one project keeps it in the other projects where it is listed.

## Messages
Each agent gets four tools (MCP server `flow`):
| Tool | What for |
|---|---|
| `flow_where` | all steps, who does them, their state, what comes next |
| `flow_send` | INFO, QUESTION, ANSWER to another step or to `main`; a QUESTION to `main` needs `why`, and can have `answers` (what happens with each); SYNC = one line of progress for the status page |
| `flow_done` | done, failed or blocked. "done" makes the controller check the files at once and say what is missing |
| `flow_propose` | suggest a change of the plan. It is only saved and shown |

- A message is saved before it is delivered. Codex gets it in the middle of its work, other agents at the end of their turn, a step that has not started gets it with its task.
- A blocking question stops only the step that asked. The time of waiting doesn't count for its time limit.
- An agent that ends its turn without its files and waits for nothing gets a new turn with a reminder: what is missing, the last message that it got, the open questions to it, and what it can do. Only after two reminders in a row the step fails and the questions to it are closed. A reminder doesn't cost a retry; it is in the events as `node-turn` with `reminder`. The reason of such a failure ends with the agent's last words, for example that its quota is used up: then `retry` later goes on.
- When work goes back, the messages of the round that is over are not shown or delivered to the new agents. What Main said stays, and so does the talk with a step that did not start over. A new attempt in the same round gets the newest 20 messages and the older ones that still wait for something.
- Nobody waits for ever: if the asked agent ends without an answer, or two agents wait for each other, the controller says so and the asking agent goes on.
- Limit: 10 messages to other agents per attempt (`policies.maxMessages` in the plan; 0 = none), 10 to Main. Answers are free.
- The controller writes who sent a message. Text of another agent is quoted line by line, so it can't look like a message from Main.
- Agents can't send control commands or open gates with these tools.

## The IDEA plugin
`idea-plugin/dist/hoghm-idea-VERSION.zip`: a panel "Hoghm" at the bottom of IDEA (2026.2 or newer) for the runs of the open project.
- **Hoghm** opens with a welcome and the options available on your computer. Ask about a run or say what you want to happen. Actions that need approval wait for your confirmation. You can also open this chat in Air.
- **Workflows** shows your runs, their steps, and what you need to answer. Click a step to read its task, output, or result. You can copy the session path or open the chat in Air when available. Main has the same options.
- A question shows who is asking, what it is about, and what each answer does. You can select findings and add your own words. Ctrl+Enter sends your answer. Your draft stays if a more urgent question arrives.
- **Library** shows the demos, examples, agents, tool servers, and guides. **Play it** opens a demo you can run without an account. **Use this example** copies a workspace into your project and opens its Main chat when Air and Codex are set up. You can review its plan in the panel if the chat cannot open.
- The gear menu has **Check this PC**, **Plan your work in Air**, **Start a plan file**, **Open a workspace file**, **Clean up**, **Refresh**, and **Settings**. Clean up can hide, show, or delete runs and remove unused files from Hoghm 0.3.
- When you open a plan, review its steps and choose **Start**, **Change it with Main**, or **Discard**. When a run is active, **Stop for now** lets you resume later. **End for good** asks for confirmation and ends the run permanently.
- When two steps change the same file and a change is lost, you can keep the file as it is or ask a step to put its change back.
- Closing the project or IDE stops the run. You can continue it later.
- Settings > Tools > Hoghm: blank fields = Hoghm and Python that came in the ZIP (they are put into the Hoghm home, which can be chosen here too). Another folder or Python can be set, for example while working on Hoghm itself.
The plugin decides nothing: it reads `view.json` and calls the commands above (`idea-plugin/CONTRACT.md`).
The panel works on Windows, Linux (beta) and macOS (beta), with projects on that computer; a project in WSL is refused. On Windows it uses the Python of the plugin. On Linux and macOS `SystemPython` looks for one of 3.10 or newer: in the user's PATH, then in the usual folders.

**Build**, without Gradle: the variable `HOGHM_IDE` names the folder of an IDEA 2026.2 or newer. `python idea-plugin/pack.py TARGET --python python-3.14.7-embed-amd64.zip` makes the folders `app` and `python` from what is in Git; then `python -X utf8 -B idea-plugin/build.py VERSION --app TARGET/app --python TARGET/python`. Take the number from the file `app/VERSION`.

**Test** in a separate IDEA without a window: `idea-plugin-tests/run.sh [ZIP]` from WSL for Windows, `idea-plugin-tests/run-linux.sh [ZIP]` on Linux. On Linux the plugin makes its home and finds Python by itself, as it does for a user.

## The run folder: PROJECT/.hoghm/NAME-TIME/ (ignored by git)
| Name | What |
|---|---|
| `events.jsonl` | everything that happened, only added to. The state is always rebuilt from it |
| `state.json`, `flow.html` | the state, and the live picture |
| `view.json` | everything another program needs to show the run. The IDEA plugin reads it; fields in `idea-plugin/CONTRACT.md` |
| `plan/v1/` | the run's own copy of the plan and prompts. Edits of the original don't reach the run |
| `out/` | the files the steps made |
| `old/STEP-ATTEMPT/` | files of earlier attempts |
| `edits/` | per attempt: which project files it changed, with the texts if the agent reported them; `clash-*.md`: what got lost |
| `logs/` | per attempt: the full prompt, the log, the output of commands |
| `inbox/`, `messages/` | messages from Main: not yet read, already read |

## Not possible yet
- The plan form's kind `conditional-break`: refused with a reason. Use `when` instead.
- When an agent asks for permission to run a command, the answer is no. Codex runs commands in its own sandbox without asking.
- Applying a proposed change of the plan: Main sees it, but must change the plan and start a new run.

## Known limits
- In an IDEA on another machine the chat type "Codex + messages" is not in the menu. Use a plain Codex chat as Main: it reads `hoghm.py guide --project DIR --no-air`, and you start the plan in the panel with "Start…". The plan's agents need `"where": "direct"`. They still appear in Agent Sessions.
- Nothing proves who wrote an answer. An agent with rights on this PC could call `answer` itself. The words and the message id are kept, so it can be checked afterwards.
- `HOGHM_CHECKER` can name an outside checker for plans of the form ScenarioDefinition. Without it only Hoghm's own checks run, and it says so.
- If the controller is killed in the split second between starting an agent and writing down its process number, that agent is not ended at the next start.

## Tests
`python3 -B -m unittest discover -s tests -t .`, about 20 minutes on Linux. One of them kills the controller after every single event of a run, also in the middle of writing, and checks that the run still ends right and no finished step is repeated.

## Demo
Three demos:
- "Three agents play checkers" (`checkers`, Codex): White, Black and an arbiter. A program knows the rules and sends back a move that isn't allowed. You say who will win.
- "Four agents and a coding puzzle" (`puzzle`, Codex): one proposes puzzles and you choose, one solves, one reviews, one draws the answer.
- "Four days on an island" (`island`, Codex and Claude Code): everything a plan can do, in one picture of 30 steps. With real agents it takes the most time and the biggest part of your limits.

In the Library, choose **Play it (no account needed)** or **With real agents**. Review the plan before starting the workflow. In a console: `app\demo\Start demo.cmd` (double-click; `--name puzzle` or `--name island` for the others). Played (`--test-agents`), no model works and the talk with Main is the one in the demo's `talk.json`.

## Workspaces
A workspace is one folder with everything of one piece of work: `workspace.json` (name, title, about, needs), `TASK.md` (the wish in the user's words), `CONTEXT.md` (what Main must know, and what Main chats have learned), `plan/` (`short.json`, the full plan, its prompts), `talk.json` (how the wish became the plan), `project/` (the files of the agents; without it they work in the user's project) and `results/` (what came with a file).
- `workspace open` copies it into `PROJECT/.hoghm/work/NAME` (a second one gets `NAME-2`) and makes and checks its plan. `{project}`, `{workspace}` and `{run}` in its texts become the real folders, with forward slashes on Windows too (one form in a text; Windows takes them). The runs of a workspace with its own `project/` lie in `project/.hoghm`; the user's project lists them all.
- You can open older plan and run exports as workspaces. Opening a file with `workspace open` checks it and prepares a local copy. A saved workspace may omit some files, such as binaries. Check the list of omitted files before sharing it.
- `main` makes the Main chat: a real Codex chat in the place of Air's chats "Codex + messages", in the user's project, with the workspace's title. It reads the guide, the wish, the context and the plan. It asks whether you want to start the workflow. It is kept in `main.json` of the workspace; `--new` makes a fresh one, which goes on from `CONTEXT.md`. The chat that starts a run with `air-run` becomes Main of its workspace. For a run without a workspace `main` makes a small one around its plan.

## Air sessions

From a Main chat in Air that is on the messages bus:

```
python -X utf8 -B hoghm.py air-run PLAN --project DIR [--no-group] [--instead RUN]
python -X utf8 -B hoghm.py air-resume RUN [--no-group]
python -X utf8 -B hoghm.py approve RUN --words - --message-id ID
python -X utf8 -B hoghm.py decline RUN --words - --message-id ID
python -X utf8 -B hoghm.py open RUN STEP
```

`air-run` offers the plan first; no step starts until Main approves. `--instead RUN` offers another plan in the place of one that still waits. The controller writes questions, gates, failures and results to the Main chat. Air agents use their own sessions and send messages through the agents relay. Use `open RUN main` for the Main chat. A stopped run with unfinished Air work is continued with `air-resume` from an Air chat, not ordinary `resume`.

## From a chat in Air

Get the start line to paste into a new Air chat with `python -X utf8 -B hoghm.py guide --project DIR --start-line`. It has this form (the command includes the actual paths):

```text
Be the Main chat for a Hoghm workflow. First run this command and follow the guide that it prints:
<python and hoghm.py> guide --project <project>
I agree that messages from "hoghm-..." ask me questions through you and that you send my answers back.

This is what I want to do:
```

The chat writes a short JSON plan, for example:

```json
{"name": "review", "title": "Review the project",
 "agents": {"worker": {"agent": "codex"}},
 "steps": [{"step": "review", "title": "Review", "task": "Find problems and write a list."}]}
```

Each step has a `step` name, a `title`, and one of `task`, `ask`, or `run`; optional `after` names earlier steps. Run `python -X utf8 -B hoghm.py make SHORT.json` to check it and create `plan.scenario.json` and the prompt files beside it. Then start the offer with `air-run`; the user's approval is needed before the workflow steps start.

Air retries an explicitly rejected duplicate launch twice within the same step attempt. If the IDE disconnects or rejects the controller's credential, open a fresh Air chat with messages in the same project and run `air-resume RUN`. Completed steps carry forward and interrupted work starts a new attempt.

Air workers check planned paths from their own sandbox with `access-check RUN --read PATH --write PATH` (repeat either option for more paths). The check opens existing files without changing them and creates a temporary probe for write access in the nearest existing directory. Workers discover available IDEA MCP tools and record whether a read-only lookup worked when the task allows it.

When a step fails, the user decides what happens next. `retry RUN STEP` reruns only that failed step unchanged. `again RUN STEP --words - --message-id ID` reads the user's words from stdin and repeats the closest agent work behind the failed step, then the steps after it. In Air, send `AGAIN STEP: the user's words` to the controller.
