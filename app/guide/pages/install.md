# What comes from where, and where it lies
```
 Hoghm's plugin (one ZIP)           JetBrains Air                      your own programs
 ──────────────────────────         ───────────────────────────        ──────────────────────────
 the panel in IDEA                  the window with the chats          Claude Code, Antigravity,
 Hoghm's program, its pages,        Codex's agent program (codex-acp)    Grok, Copilot: only if a
   its Library and three demos        with Codex in it                   plan uses them, each with
 a Python of its own                Node.js                              your own sign-in
 Air's messages program             the command air-ide
   (agent-relay, run by Node.js)
```
| On this PC | What lies there | Put there by |
|---|---|---|
| `USER\.hoghm`, the Hoghm home | `app\app-VERSION-...` (the program with its pages, Library and demos; one folder for each version), `python`, `keeper`, `bin` (`hoghm.cmd`, `hoghm-air.py`), `helpers`; `library` only when you make a Library of your own | the plugin, when the panel starts the first time, and after each update of the plugin |
| `PROJECT\.hoghm` | plans, workspaces, runs, results, decisions | Hoghm, when you start or open something in this project |
| `USER\AppData\Local\Hoghm\agent-relay` | Air's messages program, and in `data` the messages that wait | the repair `air-chat`, after your click: it puts the program there and the entry into Air's list. When Air's list names the program in another folder already, that folder is used: the repair renews the program there (a copy of the old files stays beside them) and leaves Air's list as it is; when it is new enough, the repair changes nothing |
| `USER\.jetbrains\acp.json` | Air's list of agents | Air. Hoghm adds the entries "Hoghm" and "Codex + messages" only after your click; it keeps all other entries, and a copy of the old list stays beside it |
| `USER\AppData\Local\JetBrains\IDEA-FOLDER\acp-agents` | Codex's agent program and Node.js | Air |
| `USER\.codex`, `USER\.claude`, ... | the agents' chats and sign-ins | the agent programs |

**What the plugin does by itself:** it unpacks its program and Python into the Hoghm home. Nothing is downloaded. A new version lies beside the old one and counts only after a short trial; when the trial fails, the old one goes on. The very first version counts at once, also when a check went wrong (the check says what).

**What happens only after a click of the user** (or `{{hoghm}} fix NAME`), because it changes Air's list; IDEA must be restarted once:
| Entry in Air's list | Repair | What it gives |
|---|---|---|
| "Hoghm" | `air-hoghm` | the one chat with Hoghm, in every project |
| "Codex + messages" | `air-chat` | a Codex chat that can be the Main chat of a run, and steps that are chats in Air |

These are the two entries that Hoghm's repairs look after. Other entries in the list stay as they are.

**Three ways to an agent**
| Way | Program | Used for |
|---|---|---|
| Codex through Air's agent program | the newest `codex-acp` that Air has installed, with the Codex inside it, run by Node.js (this PC's, else Air's). A Codex of your own is not enough for this | steps with `"agent": "codex"`, the helper `hoghm` |
| Claude Code, through Hoghm's own small adapter | `claude` of this PC | steps with `"agent": "claude"`, `supervisor`, `decisions` |
| another program that speaks the agent protocol (ACP) | `agy`, `grok`, `copilot` of this PC | steps that name it |

**Where the chats are kept**
- Codex chats that Hoghm starts itself (steps and helpers): the first of these that is set: `CODEX_HOME` of the program that started Hoghm; `codexHome` in the Hoghm home's `settings.json` (a full path, and somebody has signed in there); the Codex folder that the entry "Codex + messages" names, when somebody has signed in there; else Codex's usual folder, `USER\.codex`. Steps that are chats in Air keep their chats where their entry in Air's list says.
- Claude's chats: `CLAUDE_CONFIG_DIR` when it is set, else `USER\.claude`.
- Antigravity chats that Hoghm starts, and those of "Antigravity + messages": `USER\.gemini\antigravity-air`. agy's settings are copied there once; the sign-in is the same. They are apart from agy's usual folder `antigravity-cli`, because Air's own agent "Antigravity" lists the chats there, and each of ours would be in the list twice.
- Air's own copy of a chat, only for showing it: IDEA's folder in `AppData\Local\JetBrains`, below `acp` (the place may change with Air's version). Air calls the chat `local:...` there; that is not its real id.

**Is everything there?** `{{hoghm}} doctor --project {{project}}` says it for this PC, with the repairs. `{{hoghm}} facts --try` also starts each agent program once and opens a session, without a word to a model, and tries the tool servers. It doesn't start Claude Code (Claude shows whether it is signed in only at its first step), and it can't see how much of your plan with a provider is left.

**To remove Hoghm:** remove the plugin; delete the Hoghm home; take the entries "Hoghm" and "Codex + messages" out of Air's list. Deleting a project's `.hoghm` folder deletes its plans, runs, results and decisions for good. Air's messages program and its waiting messages (`data`) lie where Air's list names `agent-relay.mjs`, usually `AppData\Local\Hoghm\agent-relay`. Other entries of the list may name the same program: look at the list before you delete that folder. The agents' own chats and sign-ins stay where the agent programs keep them.
