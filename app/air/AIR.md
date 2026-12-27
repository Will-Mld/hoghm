# Hoghm in Air: the contract of this version

What it is for: somebody describes the work in an ordinary chat in JetBrains Air. That chat writes the plan into the project, and the plan's agents work as chats in Air too. The controller, the agents and the first chat talk with each other over one bus.

Tried in the real Air: a controller that a chat has started goes on after the chat's turn has ended, `air-ide` still works for it, it can start chats in Air, and it talks with them over the folder of `agent-relay`.

## 1. Who is who
- **Main chat**: the Air chat ("Codex + messages") in which the user describes the plan. It speaks for the user, so only its messages count as Main's.
- **Air agent**: a step of the plan that runs as its own Air session. **Direct agent**: today's kind, a child process of Hoghm. A plan can mix them.
- **Bus**: the folder `data` of the relay (`AGENT_RELAY_DATA` overrides it). Hoghm registers there as `hoghm-` + 4 hex digits, kind `hoghm`, and repeats that every 4 s. The relay's code is not changed for this.
- `air-ide`: from PATH, else the one that JetBrains Air has put beside itself. `HOGHM_AIR_IDE` names a stand-in for tests (a `.py` file is run with our Python).

## 2. The plan
`policies.agents.<name>.where`: `"air"` or `"direct"` (default). Any other value is refused.
`"air"` is possible for the adapters codex, agy and copilot; agy and copilot give the warning "not tried in Air yet". For grok and the test agents it is refused. With `--test-agents` every agent is a direct test agent, also those with `"air"`.

## 3. Commands
| Command | What it does |
|---|---|
| `air-run PLAN --project DIR [--no-group]` | Run by the Main chat in its shell. Checks the plan, makes the run folder, starts the controller in the background, prints `Run: <folder>`, `Controller: hoghm-ab12` and one sentence: end your turn now, the controller writes to you. Ends within about 15 s |
| `air-resume RUN [--no-group]` | The same for a run that stopped. The chat that calls it becomes the Main chat |
| `approve RUN --words W --message-id ID` | Main's OK for the plan. `decline` with the same arguments ends the run (ENDED_BY_MAIN). `--words -` reads stdin, as everywhere |
| `open RUN STEP` (or `main` as STEP) | shows that chat in Air. The controller does it, because `air-ide` works only inside Air. Only while the controller is alive; else refused with the chat's title |
- `air-run` and `air-resume` outside an Air chat, or from a chat that is not on the bus, are refused in one plain sentence that says what to do. `air-ide` exit code 4 = the sandbox blocks it: say "run the same command again outside the sandbox".
- The agent id for `session start`: for codex the id that `air-ide whoami` gives for the Main chat if that is a "+ messages" chat. In general `acp.dynamic.` + hex of `acp.<slug>`, slug = the name in Air's list in lower case with one hyphen for each run of other characters ("Codex + messages" -> `acp.codex-messages`).
- `resume RUN` (also from the plugin) is refused while unfinished steps run in Air: "Continue this run from its Main chat in Air". `runs --json` and `view.json` say it with `needsAir: true`.
- A run made by `air-run` waits for Main's OK before any step starts. `forMain` then holds `{"plan": true, "title": ..., "text": "Start this plan?"}`, the status is WAITING_FOR_MAIN. Approval is an event with the words and the message id, like a gate.

## 4. An Air agent's step
1. The full prompt goes to `logs/STEP-N.prompt.md`, as today. The session gets a short first message: the title of the step first (Air makes the session's title from it), then: read that file and do exactly what it says. Reason: a command line is limited to 32767 characters.
2. `air-ide --json session start --agent ID --model M --effort E TEXT`. The answer has `localSessionId`; the row of `session list --json` with this `resource` gives `_meta["x-air-ij"].agentSessionId`. The chat's name on the bus = kind + `-` + the first 4 hex digits of sha256(agentSessionId).
   Wait at most 90 s for it, then the attempt fails with a clear reason. The event `air-session` keeps step, attempt, session, chat and title.
3. While it works: the bus entry's status `working`/`idle` says whether a turn runs. A posted message leaves the chat's inbox at once when it was delivered into a running turn, or at the end of the turn that it started. So a turn is over when the inbox is empty and the status is idle (both twice in a row, 1 s apart).
4. The same rules as for direct agents: the step is done when its files exist and nothing blocks; time limit; retries; waiting for an answer doesn't count as work. If the turn ends without the files and without a question, the controller reminds the agent, at most twice in a row, before the attempt fails (since 18 Dec the same for direct agents and for Air, where a new attempt means a new session).
5. Stop, time limit, rework: Hoghm can't end an Air session. It posts one notice "This attempt is over. End your turn and change nothing more." and goes on. Messages of that chat are refused from then on.
6. If the chat's bus entry is older than 60 s while the agent should work, the attempt fails: "the chat is not connected in Air any more".

## 5. What agents write (tool `message_agent` of the MCP server `agents`, to `hoghm-ab12`)
The first word says what it is, upper or lower case. Everything after the first colon is the text, over as many lines as needed.
| Message | Same as today's tool call |
|---|---|
| `DONE` (text after it is fine) | flow_done done. Hoghm doesn't see what a chat in Air changes, so the chat names each changed project file in this message, one line each: `CHANGED path` |
| `FAILED: why`, `BLOCKED: why` | flow_done |
| `QUESTION: text` | flow_send QUESTION to main, blocking |
| `QUESTION to STEP: text` | the same to another step |
| `INFO to STEP: text`, `INFO to main: text` | flow_send INFO |
| `ANSWER m57: text` | flow_send ANSWER, replyTo m57 |
| `PROGRESS: text` | SYNC |
| `PROPOSAL: text` | flow_propose |
| `WHERE` | flow_where; the answer comes as a message |
- They go through the same `Controller.tool` as today, so all limits and refusals are the same. The call id comes from the relay's message id, so a repeated message is not saved twice.
- Every message to an idle chat costs a turn. So Hoghm answers only when something was refused or asked for. Silence = saved. The prompt says so.
- A message that fits no form: nothing is saved, the answer names the forms.
- The prompt of an Air step explains these forms instead of the flow tools. Messages of others are shown to it like today (`for_agent`), with the matching hint how to answer.
- Who sent it: the relay writes the chat's name. Messages from chats that don't belong to a working step or to Main are refused and counted, not answered.

## 6. What the Main chat gets and writes
Hoghm posts one message to the Main chat for each new thing: the plan waits for an OK; a question of an agent; an open gate; a failed step; a suggestion; the end of the run with the result files. It quotes the text, asks the chat to put it to the user exactly, and shows the form of the answer. Each item and gate round once (event `main-told`), again after `air-resume` if still open.
| From the Main chat | What it does |
|---|---|
| `PLAN OK: words` / `PLAN NO: words` | approve / decline |
| `ANSWER m57: words` | reply. When two steps changed the same file the controller asks; then the words begin with `CONTINUE` or with `AGAIN STEP` |
| `GATE choose CONTINUE 2: words` (also AGAIN, STOP) | answer round 2 with RESUME, REWORK, or STOP. Omitting the round means round 1. More than one question: one line `question-id = answer` each |
| `AGAIN STEP: words` | for a failed step: the agent step(s) before it (or the step itself, if an agent does it) work again with these words and the reason of the failure, then the plan goes on from there |
| `RETRY STEP`, `TELL STEP: words`, `PAUSE`, `GO ON`, `STOP`, `WHERE` | as the commands |
- They go the same way as the commands (`send` into the run's inbox after the same checks), with `messageId` = `air:` + the relay's id. A refusal comes back with its reason.
- The panel and the commands work at the same time. The first answer counts; a later one is refused with the reason.

## 7. One group per run
The controller asks once: `air-ide group create "<plan title> <time>"`. That asks the user in Air (exit 3, CONFIRMATION_PENDING). The run never waits for it. Once `group list` shows the group, every agent's session is moved into it, also the chats that were opened before the user's yes. A short run can be over before that yes: the controller then looks for the group for 60 more seconds and moves the chats late; nothing more is written into the closed run. Chats are moved one after the other: Air can ask for each move, and "Allow for This Session" doesn't cover a question that waits already. So while a move waits for the user's answer (up to 10 minutes), the next one isn't asked; after a no, or without an answer, no more moves are asked in this run. No group is never an error.

## 8. When Air ends
Every 20 s `air-ide whoami`. If it can't reach the IDE (exit 4, no answer) for 60 s, the run stops cleanly (`run-stopped`, reason "Air is closed") and can be continued with `air-resume`. Cut-off steps start again as new attempts; a chat of the old attempt that is still there gets the notice of 4.5.

## 9. For other programs (view.json, additions)
- top level: `needsAir` (bool), `air`: null or `{"controller", "mainChat": {"session", "chat"}}`.
- a step: `where` ("air" or "direct") for agents, and `air`: null or `{"session", "chat", "title"}`.
- `viewVersion` stays 1.
- `logs/air.log`: every call of `air-ide` and what came back, shortened. Environment values are never written down.

## 10. The short plan form: `make SHORT.json`
A model writes the short form; Hoghm makes the full plan next to it (`plan.scenario.json` and `prompts/STEP.md`) and checks it. Output: the path, then the steps in order, one line each.
```json
{"name": "game-review", "title": "Two agents review the game", "parallel": 2,
 "agents": {"reader": {"agent": "codex", "model": "gpt-6.1-terra", "effort": "low", "where": "air"}},
 "steps": [
  {"step": "review-a", "title": "Review the rules", "agent": "reader", "task": "Review ...", "makes": "review-a.md"},
  {"step": "review-b", "title": "Review the score", "agent": "reader", "task": "Review ..."},
  {"step": "merge", "title": "One list", "agent": "reader", "after": ["review-a", "review-b"], "task": "Make one list ..."},
  {"step": "choose", "title": "You choose", "after": ["merge"], "ask": "Which findings should be fixed?", "for": ["fix"]},
  {"step": "fix", "title": "Fix them", "agent": "reader", "after": ["choose"], "reads": ["merge"], "task": "Fix ...", "minutes": 15},
  {"step": "tests", "title": "Tests pass", "after": ["fix"], "run": ["{python}", "-B", "-m", "unittest"]}]}
```
- A step has exactly one of `task` (an agent), `ask` (a gate) or `run` (a command as a list; it must end with 0). `agent` can be left out when there is only one.
- `after`: the steps before it. Left out = it starts at the beginning. `reads`: steps whose files it gets; left out = the agent steps right before it, also through a gate. `makes`: file name(s), default `STEP.md`. `minutes`: default 30. `retries`: default 1 for agents.
- `ask` with `choices`: a list. `for`: the steps that get the answer; left out = the next agent steps after the gate. A gate allows Continue, Again, Stop.
  No agent step after it (a question before a command, or at the end): the answer is only recorded, Continue means yes, and `choices` is an error.
- `where` left out = `"air"` for codex, else `"direct"`. `model` and `effort` left out = gpt-6.1-terra, low for codex; for other agents they must be given.
- The start, the waiting for several steps and the end are added by `make`. The result must pass Hoghm's check.
- Unknown fields, unknown names and missing things are errors in plain words with the step's name; all errors at once. An existing `plan.scenario.json` made by `make` is replaced; any other file is never overwritten.

## 11. `guide`
`guide --project DIR` prints `guide/START.md` with `{{hoghm}}` = the full command (`<python> -X utf8 -B <folder>\hoghm.py`) and `{{project}}` filled in. `guide --start-line` prints the short text that the user pastes into a new Air chat (`air/START-LINE.txt`, same places).
