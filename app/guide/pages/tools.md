# What a step can get: tool servers, skills, instructions
On an agent it is for all steps of this agent, on a step only for this one. Both lists add up.
```json
"agents": {"writer": {"agent": "codex", "model": "gpt-6.1-terra", "effort": "low", "where": "direct", "instructions": ["AGENTS.md"]}},
"steps": [{"step": "look", "title": "Look", "mcp": ["idea"], "skills": ["evidence-step"], "instructions": ["docs/rules.md"], "task": "..."}]
```
**Instructions** are files that hold for the whole step. A path counts from the plan's folder, then from the project; then the Library is looked through, so `rules/NAME.md` works too. Codex and Claude read the project's own `AGENTS.md` or `CLAUDE.md` in any case.

**Skills** are folders with a `SKILL.md`. A name is looked for in the project (`.agents/skills`, `.claude/skills`, `.codex/skills`), in the Library, then in the user's own folders. A path works too. A skill that needs commands is nothing for Claude as a worker: there it has no commands.

**Tool servers (MCP)**: a name from the Library (`facts` lists them) or one that the plan describes under `"mcp"`. The agent must work directly (`"where": "direct"`); a chat in Air has the servers of Air's own settings.

- The run gets its own copy of skills and instructions. Later changes don't reach it, and one can see afterwards what an agent was told. An export contains them.
- Before the start Hoghm looks for each file and starts each server once. If something is missing, nothing starts. `{{hoghm}} check PLAN --project {{project}} --servers` does the same without a start.
- Give a step only what it needs: every server and every skill costs attention.
