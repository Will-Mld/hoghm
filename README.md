# Hoghm
Hoghm runs workflows with several coding agents (Codex, Claude Code, Gemini, Grok, Copilot) in JetBrains IDEs or in a terminal. The plan is a file. An ordinary program keeps the order, runs steps in parallel, repeats work until a check is green, and stops where you decide. Everything is saved at once, so a run goes on after a crash.

```
 you describe the work ──► an agent writes the plan ──► you say OK
        ┌──────────────────────────────────────────────────┘
        ▼
 step ─► step ─┬─► step ─┬─► check ── no ─► back, at most 3 times
               └─► step ─┘      └─ yes ─► ⏸ you decide ─► step
        agents ask each other and you; Hoghm passes it on and keeps it
```

## Start
1. Install the plugin's ZIP: Settings | Plugins | ⚙ | Install Plugin from Disk. You need Windows, a project on a Windows drive, and an IDE of the version 2026.2 or newer.
2. Install at least one agent program and sign in, for example the Codex CLI or Claude Code.
3. Open **Hoghm** at the bottom. The welcome message shows what you can do with your setup. Try a demo in **Library**, or say what you want to get done: Hoghm makes the plan, and it waits under **Workflows** until you press **Start**. With JetBrains Air and Codex you can also describe the work to Main, a chat in Air, which makes the plan there.

In a terminal on Windows or Linux, with Python 3.10 or newer and no packages:
```
python hoghm.py guide --project FOLDER --no-air     what an agent reads before it writes a plan
python hoghm.py make short.json                     the full plan from a short one, checked
python hoghm.py run plan.scenario.json --project FOLDER
```
The workflow waits for your approval. In the terminal, use `python hoghm.py approve RUN --words yes` with the run shown. In scripts, add `--start-now` to the `run` command to start right away. [Command guide](HOGHM.md) All three demos can be played without an account. In the panel, choose **Play it** in **Library**.

## Good to know
- Agents can change files of the project. Keep it in Git.
- Use the panel and the Hoghm program from the same release. When answering a workflow question from the terminal, use `answer --round` with the round shown by `where`. The default is round 1.
- Hoghm comes with three demos and a Library: five examples and five ready agents. Each example is a workspace, with a wish, a plan and the files it needs: `workspace open NAME --project FOLDER` copies it into your project. Your own go into the `library` of the Hoghm home or into the project's `.hoghm/library`.
- In the Island demo, the compass uses the scout's last number when you accept their work at the repeat limit, so the day can continue.
- The panel works on Windows. The terminal program runs on Windows and Linux. To open a workspace chat in Air, set up JetBrains Air with Codex.
- What leaves your computer, and what doesn't: [PRIVACY.md](PRIVACY.md). Other people's work in the ZIP: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Folders
| Folder | What is in it |
|---|---|
| `hoghm*.py`, `agent_flow.py`, `claude_acp.py`, `flow_tools.py` | the program; only Python's standard library |
| `guide` | the pages that agents read, and Hoghm's own helper |
| `demo`, `library` | the three demos; the examples, ready agents and rules of the Library |
| `agent-relay`, `air` | messages to and from chats in JetBrains Air |
| `idea-plugin`, `idea-plugin-tests` | the plugin, and its test in an IDEA without a window |
| `tests` | all tests: `python -B -m unittest discover -s tests` |
| `tools/release` | how a new version is made: [ABOUT.md](tools/release/ABOUT.md) |

## Before you commit
Once in each copy: `git config core.hooksPath tools/release/hooks`. Then every commit is checked for private and secret things first; your own words stand in `.release/private-words.txt`, which never goes into Git.

## Contact

William Molodchenko, molodchw@gmail.com. Bug reports and questions about the plugin are also welcome as
GitHub issues: https://github.com/Will-Mld/hoghm/issues

## License

Free to use for any purpose, commercial included. The source is available under the same terms as the licensor's
Codewalk (PolyForm Strict 1.0.0 with an additional permission, noncommercial). See [LICENSE.md](LICENSE.md).
