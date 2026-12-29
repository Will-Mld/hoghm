# What a step shows in the panel
The panel shows texts, questions and files by itself. If the result of a step is a list of places, comparisons or a choice, the step can write a file `STEP.show.json` beside its result file (a command: into `{out}`). The panel draws it when the step waits for the user, and after the run.
```json
{"title": "Two queries still use the old column", "waits": true, "words": "Change the two queries.",
 "blocks": [
  {"text": "The column 'total' holds cents now.", "kind": "plain"},
  {"row": {"mood": "bad", "text": "report.monthly", "file": "src/report.sql", "line": 40, "note": "not changed"}},
  {"row": {"mood": "good", "text": "report.daily", "file": "src/daily.sql", "line": 8, "note": "changed too"}},
  {"text": "ERROR: 589 is not 5.89", "kind": "mono"},
  {"choices": ["Change both queries", "Leave them, the report ends in January"]}]}
```
- `title`: one line. `waits`: the user has something to do. `words`: what "Send back" says when the user writes nothing.
- `text` with `kind`: `plain`, `hint` (small and grey) or `mono` (output of a program).
- `row`: `mood` is `good`, `bad`, `untested` or `rests`; `file` counts from the project, and a click opens it at `line`; `in`: 1 moves it to the right. `compare`: a list of `{"file", "left", "right", "names"}`, opened as IDEA's comparison; `left` and `right` count from the run's folder, without `right` it is the file as it is now.
- `choices`: a click puts the answer into the text field; the user can still change it.

Only files of the project and of the run can be opened. Text is shown as it is, never as HTML.
