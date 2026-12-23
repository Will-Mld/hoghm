# Helpers: agents without a step
A helper has a card but no step in the plan. An agent that works in a step can ask it at any time; it answers and sleeps again. You don't plan for it.

**`hoghm` is always there.** It knows the runs of all projects and the Library. Agents ask it when a tool, a start or a sign-in fails, or when they don't know what Hoghm can do. The user asks it in Air or in the panel, in plain words.

**How an agent asks:** a QUESTION on the bus to the helper's name; every step's agent gets the list of names. With "blocking" it waits for the answer. If the helper doesn't answer in 20 minutes or has a problem, the agent is told so and goes on.

**How the user asks:** in Air, in the chat "Hoghm" (the panel's button "Ask Hoghm" opens it); or in the panel's console; or `{{hoghm}} ask "why does check repeat?" --project {{project}}`.
- It is the same chat everywhere, in every project. It may be open in several places at once; each of them hears all. A new chat with the agent "Hoghm" in Air is one more tab of it.
- In Air it looks at everything by itself. When it changes something (it runs `{{hoghm}} do "pause RUN"`), Air asks the user first.
- In the console "status" is answered at once, without a model. If the user wants something done there, `hoghm` turns the words into commands. At once: pause, go on, a failed step again, a message to an agent if the user gave it word for word, after a colon or in quotes ("tell fix: round half up"). Only after a yes (`{{hoghm}} yes REF`): stop, end a step, send work back, finish a step by hand, and a message in other words.
- It remembers. It also looks after Hoghm itself: it knows the check (`{{hoghm}} doctor`) and can repair a few things after a yes.
- It answers no gate, starts no run and changes no plan.
- You are the Main chat, not the user: use `ask` only when the user tells you to, and never `yes`.

**What the user decided** is kept for each project. Hoghm copies the decisions from the runs by itself, without a model, into `{{project}}/.hoghm/memory/decisions.jsonl`. An agent that looks after them is a card with `"keeps": "decisions"` in a Library; `hoghm` can look there too. It answers "why was X decided?" with the fact, the user's own words, the date and the source (run, event, gate or message), or "I don't know". Only the user's words count as decisions; what an agent asked or proposed is marked as the agent's. The same question decided in another way later is kept beside the old answer; both are shown. A password or key in an answer is never kept.
- Look yourself, without a model: `{{hoghm}} memory WORDS --project {{project}}` (`--json` for programs).
- The user wants an entry out of use: `{{hoghm}} memory --retire ID --words "why" --project {{project}}`. The entry stays, marked as retired. Do this only when the user asks.

**An own helper for this project:** a card in `{{project}}/.hoghm/library/agents/NAME.json` with `"onCall": true`, for example somebody who knows the old system:
```json
{"about": "Knows the old billing system. Ask it what a field means.", "onCall": true,
 "agent": {"agent": "claude", "model": "opus", "effort": "low"}, "instructions": ["docs/old-billing.md"]}
```
**A supervisor listens to a run.** With `"supervisor": "NAME"` at the top of `short.json` the helper of that name hears every message between the agents, and which step went wrong. It may send up to three pieces of advice each time, to agents that work or still wait for their start, or to you. Advice is an INFO: it stops nobody, approves nothing, and nobody waits for it. It is no step, so it is not in the picture. It is woken at most 40 times in one run; each time costs a model call. Take it for long or delicate work with several agents. Its card has `"listens": true`. Hoghm brings none: it must be in the Library of the user or of this project.

For a helper of all projects put the card into the Hoghm home (`library/agents` there; `{{hoghm}} home` says where it is). A helper reads the whole project and changes nothing. For work that changes files plan a step.

`{{hoghm}} helpers --project {{project}}` says who is there. One small program in the Hoghm home works for all projects; it starts with the first run or question and ends by itself after 12 quiet hours. If it is missing, runs go on without it.
