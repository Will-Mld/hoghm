# Checks: what a change concerns
Tests say that nothing they look at is broken. A check of the Library asks something else: **a change concerns other places; was each of them changed too, or has somebody said why it can stay?** It uses no model.

| Who | does what |
|---|---|
| Hoghm | keeps the files before the work, finds what has changed, and the places that use it |
| the agent | gets the list with the tool `flow_places` and with its "done": it changes each open place, or says why it can stay |
| the check, a step of its own after the tests | finds the places once more; if one is still open, the run waits for the user |

**In a plan.** `{{hoghm}} library` lists the checks, with the case that each is for. A step names one:
```json
{"step": "places", "title": "Does everything still fit?", "after": ["tests"], "check": "concerned-places", "of": ["change"],
 "watch": ["{python}", "-B", "{project}/tools/tests.py"]}
```
- `of`: the tasks whose changes are looked at. They must work directly (`"where": "direct"`) to have the tool `flow_places`; a chat in Air reads about the check in its task, and the check itself is the same.
- `watch`, only if the user wants it: the command that runs the tests. If places are open, it runs once more under the debugger, and the panel shows what these places returned, or that no test runs them. It works for Java programs, also when Maven or Gradle starts them. It is slower than the tests alone.
- Put it after the tests. Don't give it `back`: the agent has had the list already, now it is the user's turn.
- `make` says when a check fits the files of the project but isn't in the plan. Add it, or tell the user why it isn't needed: text, new files only, a trial.

**A check that a project always wants**: copy its card into `{{project}}/.hoghm/library/checks/` and add `"always": true`. Then `make` refuses a plan without it.

**A check of your own**: a card `checks/NAME.json` in a Library with `about`, `when`, `files` (patterns such as `"*.sql"`), `question`, and `finds`:
- `{"ide": "callers"}`: the methods and fields of Java that have changed, and who uses them, from the index of the IDEA in which the project is open.
- `{"run": ["{python}", "{project}/tools/find.py"]}`: any program. It starts in the project; the environment variable `HOGHM_CHANGED` holds the changed files as a JSON list, `HOGHM_BEFORE` the folder with their old state. It prints one JSON object and ends with 0:
```json
{"members": [{"name": "orders.total", "file": "db/schema.sql", "line": 12}],
 "places": [{"name": "report.monthly", "file": "src/report.sql", "line": 40, "of": ["orders.total"], "usedBy": [], "changed": false}]}
```
`members` is what has changed, `places` who uses it. Without `changed`, a place counts as changed when its line is new. So the same check works for a column of a database, a setting or a message format.

**What it can't do.** It knows that a place was changed or explained, not that it is right. For places where a wrong answer is likely (threads, transactions), add a reviewing agent that reads the list. `{{hoghm}} places RUN STEP --fine PLACE --words "why"` says for the user that a place can stay.
