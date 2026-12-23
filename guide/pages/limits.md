# What Hoghm can't do
Say it to the user before you plan around it.

- Change a plan while it runs. A new plan is a new run; it can read the files of the old one.
- Skip a step by hand. The user can end a working step, or make an agent's result by hand and go on with it; to leave a step out, plan a condition (`when`).
- Prevent that two parallel steps change the same file. It notices when a change gets lost or undone, when a new line stands under another condition or loop now, and when one step renames a file while another one goes on with the old name. Then it starts nothing new and asks the user (see `messages.md`). Spaces, line breaks and quotes don't count. It doesn't see what a script wrote, a line that is in the file twice and lost once, or a condition that only got other words. So give each step its own files.
- Ask the agent of a step that is over. A helper (a card with `"onCall": true`) can always be asked, but it changes nothing.
- See whether a subscription's quota is used up. The step fails then, with the reason; `retry` later, or let another agent do it.
- Prove who typed an answer. The words and the message are kept, so it can be checked afterwards.
- Undo what an agent did in the project. Use Git: plan a commit, or work on a branch.
- Work on another PC, or start by itself at a time of day. A Hoghm home on a shared drive can give its Library to several people, but each one runs their own Hoghm.
- Claude as a worker runs no commands and works only in the background, not as a chat in Air. Grok works only in the background too.
