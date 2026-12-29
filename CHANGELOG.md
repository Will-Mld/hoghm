# What is new in Hoghm

## 0.9.2
The first public version with the checks of 0.9.0 and 0.9.1.
- The Library's group "Hoghm with your code" has a demo: a price changes from euros to cents, and one place is left out. Hoghm gets the project (about 30 KB) from this repository when you open it, checks it against a known checksum, and opens it in a window of its own.
- The Library lists checks. Before, the panel left them out.
- "Stop there in the debugger" saves the open files in a way that IDEA allows. Before, IDEA could report an error, although the debugger worked.
- JetBrains Air has Workflows of its own. Where both could be meant, we call ours h-workflows.

## 0.9.1
A trial.
- Checks are a part of the Library now (`checks/NAME.json`, page `checks`). A step names one: `"check": "concerned-places", "of": ["change"]`. Hoghm keeps the files before the work and finds by itself which methods and fields have changed; no names in the plan. What finds the places is IDEA's index or any program. `make` says when a check fits the project but isn't in the plan, and refuses a plan without a check that the project always wants.
- Agents have a fifth tool, `flow_places`: which places use what I have changed, and which are open? "Done" is answered with the open places first. An agent can say why a place can stay; the panel shows its reason as the agent's words.
- With `watch`, the tests run once more under the debugger when places are open: the panel shows what they returned there, or that no test runs them. "Stop there in the debugger" runs the tests until the program uses this class, and IDEA's debugger stops at the line.
- Any step can show rows, comparisons and choices in the panel (page `show`).
- Clearer words: "Refund.amount uses Tariff.price, but was not changed." The users of a result stand below it, with their own links.
- Demo projects say step by step what to look at. The Library can get them from an address and open them; none is public yet.
- `run` of a step may contain the same word twice.
- Replaces `hoghm_concerned.py` and the command `concerned` of 0.9.0.

## 0.9.0
A trial.
- Who is concerned: a step of a plan can ask IDEA's index who uses a method (`hoghm_concerned.py`, `{hoghm}` in a step's command). The panel lists these places; those that nobody has looked at stop the workflow. A click opens the editor at the line, or the change as IDEA's comparison. "It is fine…" says why a place stays as it is. Java only.
- When an agent has failed twice, the panel shows both tries with what failed, their changes, the question behind it and the possible answers.
- Two demo projects for IDEA in `demo-projects`. A project with a folder `.hoghm-demo` offers its demo in the panel.

## 0.8.0
- The panel works in IDEA on Linux and macOS, too. There it uses the Python of the computer, 3.10 or newer, and finds it also when IDEA was not started in a terminal. If there is none, the panel says what to do. Linux and macOS are a beta.
- Hoghm finds Air on Linux and macOS.
- The talk with Hoghm stays at its end when a message arrives while the panel changes its size.
- Two agents that change the same file within the same moment: Main is asked about a lost change also when the reports come in the wrong order.
- After a crash Hoghm waits until the old agents are really gone, so that a last change of theirs is not missed.
- A tool server that ends at once: its own words are shown, not "Broken pipe".
- Start pressed at once after a plan appeared: the workflow begins now. Sometimes only the OK was saved.
- When one step renames a file that another step has just changed, Hoghm no longer asks because the report of the rename came a moment later.
- On Linux and macOS, Hoghm goes on when an update has moved Python to another place.

## 0.7.6
- The Library no longer gives up after 15 seconds when the PC is busy: it waits longer, tries again by itself, and keeps the list that it has. If it still can't be read, there is a button to try again.
- With real agents in Air, Hoghm asks for one chat at a time whether it may join the group, and waits for your answer. So "Allow for This Session" also counts for the other chats. After a no it doesn't ask again.
- The line about Main's chat goes away when the workflow has started, and the hint for planning in the talk goes away when you open another page.
- A plan that gets its OK in Air or in a terminal is shown in the panel, also when another workflow was shown before. While you are writing an answer the panel stays where it is, and a line with a button leads to the new workflow.
- "Open the results" begins with what the last steps made, for example the picture of the coding puzzle or the final board, and lists the files of the earlier steps below.
- When a question has fixed answers, Main is told how to send one, and an answer that is just one of them is understood. Before, "White" was refused in the checkers demo.

## 0.7.5
- Say what you want in the talk with Hoghm, and it makes the plan: it stands under Workflows with its Start button. This needs neither Air nor a file. If you want something different before it starts, say it there too. "Plan your own work" now leads there.
- One press on Start is always enough, and the panel says at once that the workflow is starting. Before, the OK could be saved without anything starting, when no program was working on the plan.
- Hoghm finds the Air that comes with IDEA, not only an updated one. If that Air is too old to show the agents as chats, Main says so and offers to work without them.
- "Plan your work in Air" first looks whether Air has the agent "Codex + messages", and offers to add it.
- After the installation IDEA says once that Hoghm is ready, with a button that opens it. The Library says "Loading…" until its list is there.

## 0.7.4
- Checkers and the coding puzzle with real agents: Main opens in Air, and the chats of all agents stand together in one group there. The Library says so, and that Air asks for your OK first.
- A slow start of Hoghm no longer makes the panel take it for an old version. Before, a demo with real agents could then start past Main, without a group in Air. Now the panel asks again until Hoghm answers.
- If Air still has "Codex + messages" of an older Hoghm, a demo or an example says so before it starts, and one button renews it.

## 0.7.3
- The demos are new. Three agents play checkers: two players and an arbiter, and you say who will win. Four agents and a coding puzzle: you choose it, one solves it, one reviews it, one draws the answer. Four days on an island: the biggest one, everything a plan can do. All three can be played without an account. The two demos with a small shop are gone.
- The example "Design, OK, build, prove" has a new subject: Roman numerals.
- The console window of the demos takes answers to questions with fixed choices.
- When the model's service refuses a model or ends with an error, Hoghm says so with the reason. Before, a step without a result file counted as done, and Main's first words could be the error.
- The plugin says that it needs Windows, so IDEA on Linux and macOS doesn't offer it.
- The licence texts of Expat, mpdecimal and Zstandard are part of the plugin.

## 0.7.2
- The licence is part of the plugin: free to use, with the source under PolyForm Strict 1.0.0 and an additional permission for noncommercial changes. The plugin page links to the source, issues, licence, privacy notice and documentation.
- The option that lets programs on this PC use the panel now uses only public parts of IDEA.
- The privacy notice names Antigravity's own folder for Hoghm's chats.

## 0.7.1
- Air lists only Hoghm's one chat and the copies you make of it. Older Hoghm chats, from an earlier installation or an earlier chat, no longer appear in the list. They stay on disk.
- When Air opens Hoghm's chat, it shows only your own questions, not the instructions Hoghm adds around them. The chat is called "Hoghm" again, not by Hoghm's first instructions.
- Antigravity chats of "Antigravity + messages" and of Hoghm's steps are kept in their own folder, so Air's own Antigravity agent no longer lists each of them a second time. Your Antigravity sign-in is used as before. Renew the messages program with "Check this PC" once.
- When you ask Main for a workflow but not to start it yet, Main still offers it, so it appears in the Workflows tab and waits for your OK.

## 0.7.0
- Programs on this PC can use the Hoghm panel, for tests and for recording videos. It is off by default; turn it on in Settings, Tools, Hoghm. It answers only on this computer and only with a key that it makes at each start.
- Hoghm's chat in the panel no longer shows the hello that opens the chat in Air as if you had written it, so the panel greets you once.
- Hoghm's helper names the panel's buttons as the panel shows them, and writes paths so that Air shows them whole.
- The pages about Hoghm itself (its parts, what comes from where, roles, and how a chat takes part) were corrected after an independent review.
- When you choose a second example while the first one is still being opened, the panel asks you to wait a moment.

## 0.6.0
- The Hoghm panel greets you locally and shows the options available on your computer.
- The Library includes two demos, six examples, ready-to-use agents, and guides. Play either demo without an account. Open an example as a workspace with its own task, plan, and files.
- In the Island example, the compass uses the scout's last number when you accept their work at the repeat limit, so the day can continue.
- A workspace can open in Air with a Main chat that already knows the task and plan. Save a workspace and its latest results as one file, then open it in another project.
- New workflows wait for your approval. Review the steps, decisions, and accounts first. Start, discard, or ask Main to revise the plan. Review what changed before starting the new plan. In terminal scripts, use `run --start-now` to start right away.
- Questions show who is asking, which step it concerns, why it was asked, and what each answer does. When a question lists findings, select the ones to send back and add your own words.
- A finished run flags a failed or skipped final check. If a step fails and you want to stop the run permanently, choose End for good.
- Copy the chat session path for a step or for Main, or open its chat in Air when available. The shared Hoghm chat appears as Hoghm in Air. Removing it from one project keeps it in your other projects.
- Hoghm spots more conflicts when agents edit the same file. It catches an edit under a renamed file's old name or a change moved under a different condition or loop.
- The panel has Hoghm, Workflows, and Library pages. Workflow buttons match the run's state. Use the gear menu for Clean up, which can remove unused files from Hoghm 0.3.
- A run can keep going when a full disk briefly prevents a message from reaching a helper. Hoghm retries the message when it can.

## 0.5.1
- When a run asks you to decide, your answer in the JetBrains panel or Air applies only to the round you saw. An answer from an earlier round is refused. If the panel moves to another question while you confirm Stop, the confirmation is canceled.
- Use the panel and the Hoghm program from the same release. In Air, use the current prompt when replying after an update or rollback.
- In the terminal or in a script, use `answer --round` with the number shown by `where`. Leaving out the number means round 1.
- Commands with custom outcomes use exit code 0 for the first outcome. For another outcome, update your command to return code 1 and print that outcome on its last nonblank line. Other exit codes fail the step and let you decide what happens next. For steps with exactly PASS and FAIL, any nonzero exit code still means FAIL.

## 0.5.0
- Hoghm comes without ready examples, rules and agents. It uses those in your own Library (the folder `library` in the Hoghm home) and in the project's `.hoghm/library`. Its own pages and its helper `hoghm` are in `guide`.
- A new version counts only after a short trial. When the trial fails, the version before goes on by itself. `hoghm home` shows which version counts and which one was refused, and why; `hoghm home use before` goes back.
- A run goes on with the version that began it.
- A command step of a plan can end with more than two words.
- On Linux a run starts also when the path of the temporary folder is long.

## 0.4.0
- The Hoghm home: one folder for the program, its helpers and your Library, for all projects.
- One chat with Hoghm, in the panel and in JetBrains Air, open in several places at once.
