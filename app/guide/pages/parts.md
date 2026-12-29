# What Hoghm is made of
```
          USER                                                 USER
            │                                                    │
            v                                                    v
 ┌─ JetBrains Air ────────────────────┐        ┌─ IDEA panel ────────────────────────────┐
 │ chat "Main"           chat "Hoghm" │        │ runs, questions, Library, Hoghm's talk  │
 └───┬────────────────────────┬───────┘        └──────────┬─────────────────────────┬────┘
     │ A                      │ B                         │ C                       │ D
     │                        v                           v                         │
     │ ┌─ SHARED CODEX SERVER ─────────────┐      ┌─ HELPERS' PROGRAM ─────────┐    │
     │ │ Hoghm's one chat with you;        │<─ G ─│ one for all projects; no   │    │
     │ │ Codex's app-server, kept by Hoghm │      │ model. Wakes hoghm,        │    │
     │ └───────────────────────────────────┘      │ decisions, supervisor and  │    │
     │                                            │ your own helpers           │    │
     │                                            └─────────────┬──────────────┘    │
     │                                                          │ E (both ways)     │
     │                                                          │                   │
     │                                                          │                   │
     v                                                          v                   v
 ┌─ CONTROLLER: one for each run; no model ───────────────────────────────────────────────┐
 │ keeps the order of the plan; writes each event down before it acts on it               │
 └──────────────────────────────────────────┬─────────────────────────────────────────────┘
                                            │ F (both ways)
                                            v
                              agents of the steps (Codex, Claude, ...)

 ┌─ KEEPER: no model ─────────────────────────────────────────────────────────────────────┐
 │ names the version of Hoghm that counts, tries a new one, goes back if it fails.        │
 │ hoghm.cmd and Air's chat "Hoghm" start through it; the panel runs the version          │
 │ that it names.                                                                         │
 └────────────────────────────────────────────────────────────────────────────────────────┘
```
| Line | From and to | How |
|---|---|---|
| A | chat "Main" and the controller, both ways | Air's messages program (`agent-relay`, run by Node.js): message files on disk |
| B | chat "Hoghm" to the shared Codex server | `hoghm-air.py`, through the keeper. It tells the helpers' program when a turn begins and ends, so that Air and the panel don't talk into the chat at the same time |
| C | panel to the helpers' program | "Ask" runs `hoghm.py ask`; the answer comes back the same way |
| D | panel and the controller | the panel runs `hoghm.py` (`run` makes a run, `approve` starts it, `answer`, `pause` ...) and reads each run's `view.json` |
| E | controller and the helpers' program, both ways | files: a step's question to a helper and its answer; what the supervisor hears, and its advice |
| F | controller and the agents of the steps, both ways | steps that Hoghm starts itself: a named pipe and the tools `flow_where`, `flow_send`, `flow_done`, `flow_propose` and `flow_places`. Steps that are chats in Air: the controller opens them with Air's command `air-ide`, and the messages go through Air's messages program, with its tool `message_agent` |
| G | helpers' program to the shared Codex server | the Codex chats of the helpers |

The programs in boxes use no model and decide nothing about content. The controller writes each event of a run down before it acts on it. It tries the tool servers of a plan after the user has said yes, before the first step starts.

| Part | File in Hoghm's program folder | What it does | Look here when |
|---|---|---|---|
| Controller | `hoghm.py` | runs a plan: order, parallel steps, conditions, loops, gates, time limits | a step doesn't start, or a run waits |
| Conditions | `hoghm_flow.py` | reads "review is PASS" | a step was skipped |
| Plan maker | `hoghm_make.py` | turns `short.json` into the full plan and checks it | a plan is refused |
| Plan format | `agent_flow.py` | the form of the full plan; the talk with agent programs | an agent program doesn't answer |
| Bus | `hoghm_bus.py`, `flow_tools.py` | messages between agents and controller: a named pipe, and the tools `flow_where`, `flow_send`, `flow_done`, `flow_propose` and `flow_places` | a message did not arrive |
| Air | `hoghm_air.py`, `agent-relay/` | the same messages for chats in Air | a chat in Air hears nothing |
| Helpers | `hoghm_helpers.py` | keeps the questions to helpers, wakes them, keeps the talk | no answer from `hoghm` |
| Hoghm's chat | `hoghm_chat.py`, `hoghm_share.py` | one chat with `hoghm` in Air and in the panel at the same time | the chat is "a copy", or can't be opened |
| Claude | `claude_acp.py` | makes Claude Code an agent of a step | only Claude's steps fail |
| Tools of a step | `hoghm_parts.py` | finds skills, instructions and tool servers, and tries them before the start | "nothing starts, something is missing" |
| Library | `hoghm_library.py` | finds pages, rules, examples, agents, tool servers | a name isn't found |
| Workspaces | `hoghm_work.py` | opens and saves workspaces (wish, context, plan, files), the demos, the Main chat of a workspace | a workspace or a file is refused; Main is not made |
| Checks | `hoghm_places.py`, `HoghmWatch.java` | keeps the files before the work, finds the places that a change concerns, runs the tests under the debugger | a check says that IDEA has not answered |
| Parallel edits | `hoghm_edits.py` | notices when one step's change to a file gets lost | a question from `controller` |
| Decisions | `hoghm_memory.py` | copies what the user decided into the project's store | "why was X decided?" |
| Packages | `hoghm_package.py` | export and import of a plan or a finished run | an export is refused |
| Check and repair | `hoghm_care.py` | `doctor`, `fix`, hiding and deleting runs | something on this PC is missing |
| Home and versions | `hoghm_home.py`, `hoghm_keeper.py` | one folder for all projects; which version counts | after an update |

Where each part comes from and where it lies: page `install`. Who the agents are and what they may do: page `roles`.
