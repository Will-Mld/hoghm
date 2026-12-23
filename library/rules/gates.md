# Good gates
A gate is a question to the user. The plan waits there; other branches go on.

**Put one**
- before something that can't be undone, costs money, leaves this PC or installs something;
- where there are two good ways and the user's taste or goal decides;
- after an investigation, before the expensive work;
- at the end, if the result goes into real use.

**Don't put one** for things that a check can decide (tests, a file that must exist), or only to show progress.

**A good question**
- can be answered without reading the logs: the step before it makes a short file with what is needed for the decision;
- says what "Continue" means: "Publish version 1.2 now?";
- has `choices` when there are clear ways, and the later steps ask for them with `when`;
- is one question. For two decisions take two gates.

A check that can say no is not a gate: a failed `run` step inside a loop (`back`) sends the work back by itself, also when the loop stands on a later step and its `until` names the `run` step. Outside a loop a failed `run` step stops its branch and the user decides.

The user can always send the work back with words. So plan which steps then work again: the ones right before the gate.
