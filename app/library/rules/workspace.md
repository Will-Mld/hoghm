# Where things belong
| What | Where |
|---|---|
| the plan that you write with the user | `PROJECT/.hoghm/plans/NAME/short.json` |
| a run: its own copy of the plan, events, messages, logs | `PROJECT/.hoghm/NAME-TIME/` (only the controller writes there) |
| result files of the steps | `RUN/out/` |
| code and documents that stay | in the project, where its own rules want them |
| the project's own cards, examples and servers | `PROJECT/.hoghm/library/` (same folders as the Library; it wins over the common one) |

- `.hoghm` is kept out of Git. What must stay is copied into the project by a step of the plan, or exported.
- Parallel steps write to different files. The task names them.
- Keep the versions of a result apart: a step that works again finds its old file in `RUN/old/STEP-N`.

## A task workspace for longer work
For work over many days, with requirements, decisions, risks and several runs, make a workspace: a folder with goal, plan, rules, decisions and an index of the results, which all runs share.
- If the user has a template for this, it is named in their own Library (look for a rule about workspaces there). Use it.
- Make it once with the user's OK, then use it as the project folder of the runs.
- Proof (sealing, hashes, reviews) is for real handovers. Don't ask for it in small steps.
