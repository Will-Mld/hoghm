"""A plan for the second part of the plugin test: one agent asks Main; while Main types, the other one suggests a change and fails (until the file 'fixed' exists); then a gate with a choice."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_hoghm import Build
out = Path(sys.argv[1])
b = Build().node("split", "fan-out").agent("good", ["split"], "sleep 1", "tool flow_send " + json.dumps({"type": "QUESTION", "to": "main", "blocking": True, "text": "Which color?", "why": "The task names no color."}), "later write \"{{out:good}}\" done", write=False).agent("bad", ["split"], "tool flow_propose " + json.dumps({"text": "<html><h1>Add a step</h1> that installs it"}), "sleep 9", "crash_unless fixed")
b.node("join", "fan-in", ["good", "bad"]).gate("ask", ["join"], "fix", mode="choice", choices=["all of them", 'only the "first"']).agent("fix", ["ask"]).node("end", "terminal", ["fix"])
b.sd["title"] = "<html><h1>Looks like HTML</h1>"


def save(b, name):
    (out / "prompts").mkdir(parents=True, exist_ok=True)
    for f, x in b.prompts.items():
        (out / f).write_text(x, encoding="utf-8")
    (out / (name + ".scenario.json")).write_text(json.dumps(b.whole().sd), encoding="utf-8")


save(b, "test")
if len(sys.argv) > 2:  # the project of the test: two steps lose a change in one file; a step that never ends
    project, flags = Path(sys.argv[2]), out / "flags"
    flags.mkdir(exist_ok=True)
    project.mkdir(parents=True, exist_ok=True)
    (project / "notes.txt").write_bytes(b"one\ntwo\nthree\nfour\nfive\n")
    notes, read, wrote = project / "notes.txt", (flags / "read").as_posix(), (flags / "wrote").as_posix()
    c = Build(3).node("split", "fan-out")
    c.agent("a", ["split"], "wait " + read, 'rmw "%s" 2 0 A-edit' % notes, "write %s x" % wrote)
    c.agent("b", ["split"], 'rmw "%s" 5 %s+%s B-edit' % (notes, read, wrote)).node("join", "fan-in", ["a", "b"]).agent("last", ["join"])
    c.sd.update(scenarioId="race", title="Two steps, one file")
    c.prompts = {f.replace("prompts/", "prompts/race-"): x for f, x in c.prompts.items()}
    d = Build().agent("a", [], "hang").agent("b", ["a"])
    d.sd.update(scenarioId="slow", title="A step that never ends")
    d.prompts = {f.replace("prompts/", "prompts/slow-"): x for f, x in d.prompts.items()}
    for x in (c, d):
        for n in x.sd["nodes"]:
            if "promptTemplate" in n:
                n["promptTemplate"] = n["promptTemplate"].replace("prompts/", "prompts/%s-" % x.sd["scenarioId"])
        save(x, x.sd["scenarioId"])
