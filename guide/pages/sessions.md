# Sessions: the same agent or a new one
| In the plan | What happens when the step is done again |
|---|---|
| nothing, or `"session": "same"` | its agent goes on and remembers its work. It is told only what is new |
| `"session": "new"` | a fresh agent with the whole task |
| `"session": "author"` (any name) | all steps with this name are one agent, in this order |

On a step, on an agent (for all its steps), or on the plan (`"session": "new"` for everybody).

**Same** for somebody who writes and repairs: it knows why it did something, and needs less time and fewer tokens.
**New** for somebody who judges. A judge that has seen the work grow finds less. Long work also drifts inside one long session; then put the facts into files and take a new one.
**A name** when one agent should do several steps: first the design, later the repair of the same design.

- After a failed attempt a fresh agent starts in any case, with the whole task.
- After a stop or a crash the agent goes on in its session and looks at what is already there.
- Steps that share a name need the same agent, model and effort, and may never run at the same time. The check refuses it otherwise.
- Codex and Claude can open an old session. If a program can't, a new session starts and the log says so.
- The user looks at the chat of a step in Air between two rounds: then Air's own Codex has it open, and the step's Codex can't write into it. The agent goes on in a copy that knows everything. (The chat with `hoghm` has no such limit: everybody there shares one Codex.)

## From a step to its chat
`{{hoghm}} session RUN STEP` (or `main`, with `--json` for programs) says which program had the chat, its id, the file where the program keeps it, and whether Air can show it now.
- Hoghm finds the file by its name, in the home that the step really used. It never reads it.
- A chat of a step in Air: Air can show it.
- A Codex chat that Hoghm has started itself, in the Codex home of Air's "Codex + messages": Air can show it when its step doesn't work. While the step works, its agent has the chat open, and Codex lets only one program write into a chat. After the step the user can go on in it; if the step is done again later, its agent goes on in a copy. Other chats: the file has all of it.
- A test agent, a command and a question of the user have no chat; the answer says so.
