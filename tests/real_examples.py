"""Examples of the Library, each opened as a workspace and run once to its end with real agents, one after the other, at most 30 minutes each.
Main's decisions and the Start after the review come from gpt-6.1-terra low (it gets the question and the result files as text); the workers are the plan's own,
and a plan that names a model outside ALLOWED is not run. Restartable: an example with a result is skipped. HOGHM_APP: another Hoghm than this one.
Linux, with Air's codex-acp in ~/.cache, Codex and Claude Code signed in:
    python3 -B tests/real_examples.py FOLDER NAME...       results in FOLDER/real-NAME.json, the runs in FOLDER/t-real/NAME"""
import json, os, sys, threading, time
from pathlib import Path

L = Path(sys.argv[1]).resolve()
sys.path.insert(0, os.environ.get("HOGHM_APP") or str(Path(__file__).resolve().parent.parent / "app"))
os.environ.update(HOGHM_NO_HELPERS="1", HOGHM_HOME=str(L / "t-real/home"))
import agent_flow as af  # noqa: E402
import hoghm as ho  # noqa: E402
import hoghm_bus as bus  # noqa: E402
import hoghm_work as work  # noqa: E402

LIMIT, stop = 30 * 60, threading.Event()
ALLOWED = {"codex gpt-6.1-terra low", "codex gpt-6.2-sol low", "claude opus low"}


def decide(task, item, files):
    """Terra 6.1 low in the user's place: a JSON answer to one thing that the run asks."""
    text = "\n\n".join(["You decide in the place of a user who wants this:\n" + task,
                        "The run asks:\n" + json.dumps(item, ensure_ascii=False, indent=1),
                        *("File %s:\n%s" % (f, Path(f).read_text(encoding="utf-8", errors="replace")[:6000]) for f in files if Path(f).is_file()),
                        'Decide as that user would, reasonably and briefly. Don\'t read files or run commands: everything is here. Answer with one line of JSON only: '
                        '{"action": "RESUME" or "REWORK" or "STOP", "words": "your short answer in the user\'s words", "answers": {"QUESTION-ID": "one of its choices"}}. '
                        'RESUME = yes, go on; REWORK = do the work before it again (say why in words); STOP = end the run. For a question of an agent only "words" counts.'])
    acp = af.Acp(bus.agent_command("codex"), dict(ho.agent_env("codex", "gpt-6.1-terra", "low"), INITIAL_AGENT_MODE="read-only"), str(L), lambda p: {"outcome": "cancelled"}, lambda s: None)
    try:
        chat, _, problem, _ = ho.open_session(acp, "codex", {"cwd": str(L), "mcpServers": []}, None, "gpt-6.1-terra", "low", time.time() + 60, stop, lambda s: None)
        acp.request("session/prompt", {"sessionId": chat, "prompt": [{"type": "text", "text": text}]}, time.time() + 180, stop)
        said = acp.last_words(0)
    finally:
        acp.kill()
    d = json.loads(next(x for x in reversed(said.splitlines()) if x.strip().startswith("{")))  # no answer is a problem of this test, never a "yes"
    if d.get("action") not in ("RESUME", "REWORK", "STOP") or not d.get("words"):
        raise ValueError("no decision: %s" % said[:300])
    return d


def one(name):
    out_file = L / ("real-%s.json" % name)
    if out_file.is_file() and json.loads(out_file.read_text(encoding="utf-8")).get("end"):
        return
    res = {"example": name, "started": af.now(), "decisions": [], "retries": []}
    save = lambda: out_file.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")  # noqa: E731
    project = L / "t-real" / name
    project.mkdir(parents=True, exist_ok=True)
    x = work.open_it(name, project)
    who = (lambda p: sorted({" ".join(filter(None, p.agent(n))) for n in p.nodes if p.nodes[n]["kind"] == "agent"}))(ho.Plan(af.read_json(x["plan"])))
    if set(who) - ALLOWED:
        res.update(end="NOT RUN", who=who, why="the plan names %s; only %s are used here" % (", ".join(sorted(set(who) - ALLOWED)), ", ".join(sorted(ALLOWED))))
        return save()
    rd = ho.new_run(x["plan"], x["project"])
    res.update(run=str(rd), workspace=x["folder"])
    save()
    t0, failed = time.time(), {}
    while time.time() - t0 < LIMIT:
        status = ho.Controller(rd, wait=False).run()
        if status in ("DONE", "STOPPED", "ENDED_BY_MAIN", "FAILED"):
            break
        plan, st = ho.load_run(rd)
        items = ho.view(plan, st, rd)["forMain"]
        if not items:
            time.sleep(2)
            continue
        for q in items:
            files = [f["path"] for f in q.get("files") or []]
            if q.get("plan"):  # the review: the user has looked at the plan and starts it
                res["decisions"].append({"about": "Start this plan?", "kind": "review", "said": {"action": "OK"}})
                ho.send(rd, "PLAN", {"action": "OK", "words": "Start", "messageId": "sol-start"})
                continue
            if "failed" in q:
                failed[q["failed"]] = failed.get(q["failed"], 0) + 1
                res["retries"].append({"step": q["failed"], "error": q["error"][:500]})
                if failed[q["failed"]] > 1:
                    ho.send(rd, "CTRL", {"command": "stop"})
                else:
                    ho.send(rd, "CTRL", {"command": "retry", "node": q["failed"]})
                continue
            d = decide(x["task"], {k: v for k, v in q.items() if k != "files"}, files)
            res["decisions"].append({"about": q.get("title") or q.get("text"), "kind": "gate" if "gate" in q else "question", "said": d})
            if "gate" in q:
                g = plan.gates[q["gate"]]
                answers = {y["questionId"]: (d.get("answers") or {}).get(y["questionId"]) or d["words"] for y in g.get("questions") or []}
                action = d.get("action") if d.get("action") in q.get("actions", ["RESUME"]) else "RESUME"
                ho.send(rd, "GATE", {"gate": q["gate"], "round": q["round"], "action": action, "words": d.get("words") or "yes", "messageId": "sol-%d" % len(res["decisions"]), "answers": answers, "redo": []})
            else:
                ho.send(rd, "ANSWER", {"replyTo": q.get("question") or q.get("proposal"), "words": d.get("words") or "yes", "messageId": "sol-%d" % len(res["decisions"])})
        save()
    else:
        ho.send(rd, "CTRL", {"command": "stop"})
        ho.Controller(rd, wait=False).run()
    plan, st = ho.load_run(rd)
    ev = ho.EventLog(rd / "events.jsonl").read()[0]
    agents = [e for e in ev if e["event"] == "node-started" and plan.nodes[e["node"]]["kind"] == "agent"]
    res.update(end=ho.status_of(st), seconds=round(time.time() - t0), agentTurns=len(agents),
               sessions=len({(e["node"], e.get("session")) for e in ev if e["event"] == "session"}),
               backRounds=sum(1 for e in ev if e["event"] == "gate-answered" and e.get("action") == "REWORK") + sum(max(0, x["attempt"] - 1) for n, x in st["nodes"].items() if plan.nodes[n]["kind"] == "agent"),
               states={n: [x["state"], x["attempt"], x.get("outcome")] for n, x in st["nodes"].items() if not n.startswith("hoghm-")},
               who=sorted({" ".join(filter(None, plan.agent(n))) for n in plan.nodes if plan.nodes[n]["kind"] == "agent"}))
    save()


for n in sys.argv[2:]:
    print(time.strftime("%H:%M:%S"), "start", n, flush=True)
    try:
        one(n)
    except Exception as e:  # the next one goes on
        print("PROBLEM", n, repr(e), flush=True)
    print(time.strftime("%H:%M:%S"), "end", n, flush=True)
