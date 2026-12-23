# How an ordinary chat takes part
An ordinary chat is one that Hoghm has not started: Codex or Claude Code in a terminal, in an app, or in Air. Such a chat can take part in one way only: as Main (the first two rows). The other two rows are about chats that Hoghm starts and keeps itself. An Air chat that can send messages is not a step of a run for that alone: the controller takes messages only from the chats of its own steps and from Main.

| Way | What the chat is then | Does it hear from the run by itself? | How |
|---|---|---|---|
| **Main, in Air** | the Main chat | yes: questions, failures, the end | take "Codex + messages" in Air's list (`{{hoghm}} fix air-chat` puts it there), open it in this project, describe the work, then follow the page `START`. The run finds this chat through Air's messages program, so it must be a chat of this project |
| **Main, outside Air** | the Main chat | no, it looks with `where` | any chat that can run commands: let it run `{{hoghm}} guide --no-air --project {{project}}` and follow what that prints; the user starts the plan, and the chat passes on the answers with Hoghm's commands |
| **A helper of its own** | an agent that every step can ask | yes, when it is asked | a card in `library/agents/NAME.json` with `"onCall": true` (page `helpers`). Hoghm starts and keeps its session (it may go on with an earlier one); not your open chat |
| **A step** | an agent of the run | yes | put it into the plan. Hoghm starts and keeps its session (it may go on with an earlier one); not your open chat |

**The commands for a chat outside Air.** RUN is the run's folder; `{{hoghm}} runs --project {{project}}` lists them.
| To | Command |
|---|---|
| see where the run is | `{{hoghm}} where RUN` |
| read what the agents write to each other | `{{hoghm}} messages RUN` |
| write to a working step, in the user's words | `{{hoghm}} tell RUN STEP --words "..."` |
| answer an agent's question | `{{hoghm}} reply RUN m57 --words "..."` |
| pass on the user's answer to a gate with one question in free words | `{{hoghm}} answer RUN GATE --round N --action RESUME --words "..." --message-id chat` (N stands beside the question) |
| the same, when the gate has choices or several questions | add `--answer QUESTION=ANSWER` for each question (`{{hoghm}} where RUN --json` shows their names) |
| ask Hoghm, when the user wants it | `{{hoghm}} ask "..." --project {{project}}` |

**What is not possible now:** an open ordinary chat can't join the bus under a name of its own, so that the steps write to it and it answers. The controller takes messages only from agents that it has started, and from the one Main chat. What such a chat sends with `tell`, `reply` and `answer` counts as Main's words, so it must come from the user. `where` and `messages` only read; `ask` asks Hoghm's helper.
