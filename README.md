# Hoghm
Hoghm runs workflows with several coding agents (Codex, Claude Code, Gemini, Grok, Copilot) in JetBrains IDEs or in a terminal. The plan is a file. An ordinary program keeps the order, runs steps in parallel, repeats work until a check is green, and stops where you decide. Everything is saved at once, so a run goes on after a crash.

**Free to use, also at work and in commercial projects.** The limits in the [license](LICENSE.md) are about changing and reusing the source code.

```
 you describe the work ──► an agent writes the plan ──► you say OK
        ┌──────────────────────────────────────────────────┘
        ▼
 step ─► step ─┬─► step ─┬─► check ── no ─► back, at most 3 times
               └─► step ─┘      └─ yes ─► ⏸ you decide ─► step
        agents ask each other and you; Hoghm passes it on and keeps it
```

## Start
1. Install the plugin's ZIP: Settings | Plugins | ⚙ | Install Plugin from Disk. You need an IDE of the version 2026.2 or newer, on Windows, Linux (beta) or macOS (beta), and a project on this computer, not in WSL. On Linux and macOS you also need Python 3.10 or newer; on Windows the plugin brings its own.
2. Install at least one agent program and sign in, for example the Codex CLI or Claude Code.
3. Open **Hoghm** at the bottom. The welcome message shows what you can do with your setup. Try a demo in **Library**, or say what you want to get done: Hoghm makes the plan, and it waits under **Workflows** until you press **Start**. With JetBrains Air and Codex you can also describe the work to Main, a chat in Air, which makes the plan there.

In a terminal, with Python 3.10 or newer and no packages:
```
python app/hoghm.py guide --project FOLDER --no-air     what an agent reads before it writes a plan
python app/hoghm.py make short.json                     the full plan from a short one, checked
python app/hoghm.py run plan.scenario.json --project FOLDER
```
The workflow waits for your approval. In the terminal, use `python app/hoghm.py approve RUN --words yes` with the run shown. In scripts, add `--start-now` to the `run` command to start right away. [Command guide](HOGHM.md) All demos can be played without an account. In the panel, choose **Play it** in **Library**.

## All tests are green. Is the change finished?
In a Java project, a plan can ask IDEA's index which places a change concerns. Each of them must be changed too, or somebody says why it can stay. What was left out goes back to the agent or comes to you, with what the tests got from it under the debugger. Say "check that every place still fits" when you describe the work, or play the demo: **Library**, "Hoghm with your code". Tried in IntelliJ IDEA on Windows so far.

## Tried on real work
Hoghm built, tested and deployed a ticket sale on Apache Ignite: three servers, one of them stopped in the middle of the sale. When a check failed after the test deployment, the workflow put the previous build and data back, had the code repaired and went on. We also interrupted the deployment at eight different points; after one correction of the deployment step, the workflow went on correctly each time. The plan is in the Library as "Ticket sale on Apache Ignite".

## Good to know
- Agents can change files of the project. Keep it in Git.
- Use the panel and the Hoghm program from the same release. When answering a workflow question from the terminal, use `answer --round` with the round shown by `where`. The default is round 1.
- JetBrains Air has Workflows of its own. Where both could be meant, we call Hoghm's **h-workflows**.
- Hoghm comes with three demos, a fourth one that it gets from GitHub when you open it, and a Library: five examples and five ready agents. Each example is a workspace, with a wish, a plan and the files it needs: `workspace open NAME --project FOLDER` copies it into your project. Your own go into the `library` of the Hoghm home or into the project's `.hoghm/library`.
- The panel and the terminal program work on Windows, Linux and macOS. In IDEA, Linux and macOS are a beta: real agents in Air were not tried there yet. Projects in WSL don't work in the panel yet. To open a workspace chat in Air, set up JetBrains Air with Codex.
- What leaves your computer, and what doesn't: [PRIVACY.md](PRIVACY.md). Other people's work in the ZIP: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Folders
| Folder | What is in it |
|---|---|
| `app` | the program, as the plugin brings it: `hoghm.py` and its modules, only Python's standard library |
| `app/guide` | the pages that agents read, and Hoghm's own helper |
| `app/demo`, `app/library` | the three demos; the examples, ready agents and rules of the Library |
| `app/agent-relay`, `app/air` | messages to and from chats in JetBrains Air |
| `idea-plugin`, `idea-plugin-tests` | the plugin, and its test in an IDEA without a window |
| `tests` | all tests: `python -B -m unittest discover -s tests -t .`; `tests/real_codex.py` tests the chat with a real Codex, on Windows |
| `tools/release` | how a new version is made: [ABOUT.md](tools/release/ABOUT.md) |

## Before you commit
Once in each copy: `git config core.hooksPath tools/release/hooks`. Then every commit is checked for private and secret things first; your own words stand in `.release/private-words.txt`, which never goes into Git.

## Contact

William Molodchenko, molodchw@gmail.com. Bug reports and questions about the plugin are also welcome as
GitHub issues: https://github.com/Will-Mld/hoghm/issues

## License

Free to use for any purpose, commercial included. The source is available under the same terms as the licensor's
Codewalk (PolyForm Strict 1.0.0 with an additional permission, noncommercial). See [LICENSE.md](LICENSE.md).
