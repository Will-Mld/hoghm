"""Tests of the Hoghm controller, with the test agent only. Run from the agent-flow folder:
    python3 -B -m unittest tests.test_hoghm"""
import json, os, random, shutil, subprocess, sys, tempfile, time, unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

TOP = Path(__file__).resolve().parent.parent
ROOT = TOP / "app"  # the program, as the plugin brings it
sys.path.insert(0, str(ROOT))
import agent_flow as af  # noqa: E402
import hoghm as ho  # noqa: E402

os.environ["HOGHM_NO_HELPERS"] = "1"  # no test leaves a program behind
TMP = os.environ.get("FLOW_TEST_TMP") or tempfile.gettempdir()
PY = sys.executable


class Build:
    """A small way to write plans in tests."""

    def __init__(self, parallel=2):
        self.sd = {"version": "0.1", "scenarioId": "t", "title": "Test plan", "source": {"kind": "direct-graph", "identity": "test"}, "parameters": {},
                   "roles": [{"roleId": "worker", "kind": "agent-cli", "adapter": "fake"}, {"roleId": "steer", "kind": "agent-cli", "adapter": "fake-steer"}], "policies": {"maxParallel": parallel}, "tools": [],
                   "artifacts": [], "pointers": [], "ledgers": [], "nodes": [], "edges": [], "gates": [], "entryNodeId": None, "terminalNodeIds": []}
        self.prompts = {}

    def node(self, n, kind, after=(), **kw):
        self.sd["nodes"].append(dict({"nodeId": n, "kind": kind, "phase": "p", "title": "Title " + n}, **kw))
        for a in after:
            self.sd["edges"].append({"edgeId": "e%d" % (len(self.sd["edges"]) + 1), "from": a, "to": n, "type": "control"})
        if not self.sd["entryNodeId"]:
            self.sd["entryNodeId"] = n
        if kind == "terminal":
            self.sd["terminalNodeIds"].append(n)
        return self

    def agent(self, n, after=(), *lines, write=True, **kw):
        self.sd["artifacts"].append({"artifactId": n, "path": n + ".txt", "mediaType": "text/plain"})
        self.prompts["prompts/%s.md" % n] = "\n".join(["Work."] + ["FAKE: " + x for x in lines] + (['FAKE: write "{{out:%s}}" result of %s' % (n, n)] if write else []))
        kw.setdefault("inputs", [{"name": "in-" + a, "sourceType": "node-output", "sourceRef": a} for a in after if self.kind(a) == "agent"])
        return self.node(n, "agent", after, roleRef=kw.pop("role", "worker"), promptTemplate="prompts/%s.md" % n, outputs=[n], **kw)

    def check(self, n, after, code, **kw):
        self.sd["tools"].append({"toolId": "tool-" + n, "version": "1", "effect": "workspace-write", "command": ["{python}", "-c", code]})
        return self.node(n, "deterministic-check", after, toolRef="tool-" + n, **kw)

    def gate(self, n, after, target, mode="free-form", actions=("RESUME", "REWORK", "STOP"), choices=None):
        q = {"questionId": "q-" + n, "prompt": "What now?", "answerMode": mode, "required": True, "bindings": [{"bindingId": "b1", "targetId": target, "useAs": "structured-input"}]}
        if choices:
            q["choices"] = choices
        self.sd["gates"].append({"gateId": n, "allowedControlActions": list(actions), "injectionTargets": [target], "questions": [q]})
        return self.node(n, "gate", after, gateRef=n)

    def whole(self):
        """ScenarioRunner's checker wants an end step in every plan. Add one behind everything that has nothing after it."""
        if not self.sd["terminalNodeIds"]:
            froms = {e["from"] for e in self.sd["edges"]}
            self.node("the-end", "terminal", [x["nodeId"] for x in self.sd["nodes"] if x["nodeId"] not in froms])
        return self

    def kind(self, n):
        return next(x["kind"] for x in self.sd["nodes"] if x["nodeId"] == n)


def diamond():
    """split -> a, b -> join -> merge -> gate -> fix -> test -> done"""
    b = Build().node("split", "fan-out").agent("a", ["split"]).agent("b", ["split"]).node("join", "fan-in", ["a", "b"]).agent("merge", ["join"])
    b.gate("ask", ["merge"], "fix").agent("fix", ["ask"]).check("test", ["fix"], "print('fine')").node("done", "terminal", ["test"])
    return b


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hoghm-", dir=TMP))
        self.project = self.d / "project"
        self.project.mkdir()
        (self.d / "home").mkdir()  # the helpers' program starts in it
        self.rd, self.procs = self.d / "run", []
        home = mock.patch.dict(os.environ, HOME=str(self.d / "home"), USERPROFILE=str(self.d / "home"))  # also the programs that a test starts stay out of the user's own home
        home.start()
        self.addCleanup(home.stop)

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.communicate()
        shutil.rmtree(self.d, ignore_errors=True)

    def save(self, b):
        b.whole()
        (self.d / "plan").mkdir(exist_ok=True)
        for f, t in b.prompts.items():
            (self.d / "plan" / f).parent.mkdir(exist_ok=True)
            (self.d / "plan" / f).write_text(t)
        (self.d / "plan" / "plan.json").write_text(json.dumps(b.sd))
        return self.d / "plan" / "plan.json"

    def new(self, b, **kw):
        ho.new_run(self.save(b), self.project, self.rd, **{"start_now": True, **kw})

    def go(self):
        return ho.Controller(self.rd, wait=False).run()

    def cli(self, *a, bg=False):
        cmd = [PY, "-B", str(ROOT / "hoghm.py"), *map(str, a)]
        if bg:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.procs.append(p)
            return p
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120)

    def answer(self, gate="ask", action="RESUME", words="fix 1 and 3", **kw):
        _, st = ho.load_run(self.rd)
        return ho.send(self.rd, "GATE", dict({"gate": gate, "round": st["gates"][gate]["round"], "action": action, "words": words, "messageId": "msg-1", "answers": {}, "redo": []}, **kw))

    def st(self):
        return ho.load_run(self.rd)[1]

    def states(self):
        return {n: x["state"] for n, x in self.st()["nodes"].items()}

    def ev(self, *kinds):
        return [e for e in ho.EventLog(self.rd / "events.jsonl").read()[0] if not kinds or e["event"] in kinds]

    def wait_for(self, fn, secs=25):
        end = time.time() + secs
        while time.time() < end:
            try:
                r = fn()
            except (OSError, ho.Problem):
                r = None
            if r:
                return r
            time.sleep(0.05)
        self.fail("waited too long")

    def order_is_right(self):
        """No step starts before everything it needs is done (looked up in the events alone)."""
        plan, _ = ho.load_run(self.rd)
        done = set()
        for e in self.ev():
            if e["event"] in ("node-started", "gate-opened") or (e["event"] == "node-done" and plan.nodes[e["node"]]["kind"] in ho.INSTANT):
                self.assertLessEqual(set(plan.before[e["node"]]), done, e)
            if e["event"] == "node-done" or (e["event"] == "gate-answered" and e["action"] == "RESUME"):
                done.add(e["node"])
            if e["event"] == "gate-answered" and e["action"] == "REWORK":
                done -= set(e["reset"])


class Plans(Base):
    def refuse(self, change, text):
        b = diamond()
        change(b)
        errs, _ = ho.check_plan(b.sd, self.save(b).parent, self.project)
        self.assertTrue(any(text in e or e.startswith("ScenarioRunner's checker: ") for e in errs), "%r not in %s" % (text, errs))
        with self.assertRaises(ho.Problem):
            ho.new_run(self.d / "plan" / "plan.json", self.project, self.rd, start_now=True)
        self.assertFalse(self.rd.exists())

    def test_good(self):
        b = diamond()
        self.assertEqual(ho.check_plan(b.sd, self.save(b).parent, self.project)[0], [])

    def test_example(self):
        p = ROOT.parent / "tests" / "example" / "example-review.scenario.json"
        self.assertEqual(ho.check_plan(af.read_json(p), p.parent, self.project)[0], [])

    def test_refused(self):
        N = lambda b, n: next(x for x in b.sd["nodes"] if x["nodeId"] == n)
        edge = lambda a, z, t="control", **k: dict({"edgeId": "x1", "from": a, "to": z, "type": t}, **k)
        for change, text in [
            (lambda b: b.sd["edges"].append(edge("test", "merge")), "circle"),
            (lambda b: b.sd["edges"].append(edge("a", "nowhere")), "unknown step"),
            (lambda b: b.sd["edges"].append(edge("merge", "fix", "branch", condition="x")), "can't read the condition"),
            (lambda b: N(b, "a").update(budget={"hours": 3}), "unknown budget field"),
            (lambda b: N(b, "a").update(budget={"timeoutSeconds": "9"}), "not a usable number"),
            (lambda b: N(b, "a").update(outputs=[]), "makes no file"),
            (lambda b: N(b, "a").update(promptTemplate="prompts/none.md"), "no prompt file"),
            (lambda b: N(b, "a").update(promptTemplate="../plan/prompts/a.md"), "no prompt file"),
            (lambda b: b.prompts.update({"prompts/a.md": "use {{wrong}}"}), "{{wrong}}"),
            (lambda b: b.sd["artifacts"][0].update(path="../a.txt"), "must stay inside"),
            (lambda b: b.sd["artifacts"][0].update(path="C:\\a.txt"), "must stay inside"),
            (lambda b: b.sd["artifacts"][1].update(path="A.txt"), "same path"),
            (lambda b: N(b, "a").update(inputs=[{"name": "x", "sourceType": "artifact", "sourceRef": "b"}]), "does not come before"),
            (lambda b: b.sd["roles"][0].update(adapter="hal"), "unknown agent 'hal'"),
            (lambda b: b.sd["roles"][0].update(policyRef="agents.none"), "there is no policies.agents.none"),
            (lambda b: b.sd["policies"].update(maxParallel=0), "maxParallel"),
            (lambda b: b.sd["policies"].update(agents={"z": {"temperature": "1"}}), "temperature"),
            (lambda b: b.sd["gates"][0].update(allowedControlActions=["STOP"]), "never be passed"),
            (lambda b: b.sd["gates"][0]["questions"][0].update(answerMode="structured"), "not possible yet"),
            (lambda b: b.sd["gates"][0]["questions"][0]["bindings"][0].update(targetId="a"), "not an agent step after this gate"),
            (lambda b: b.sd["nodes"].append({"nodeId": "l", "kind": "loop", "phase": "p", "title": "L", "loop": {"maxIterations": 2, "stopCondition": "x"}}), ""),
            (lambda b: N(b, "a").update(nodeId="../a"), ""),
            (lambda b: b.sd.update(scenarioId="../../x"), ""),
        ]:
            with self.subTest(text):
                self.refuse(change, text)

    def test_own_checks_without_scenario_runner(self):
        """Where ScenarioRunner's checker is missing, the same plans must still be refused, and the good one accepted."""
        old, ho.CHECKER = ho.CHECKER, Path("nowhere")
        try:
            errs, warn = ho.check_plan(diamond().sd, self.save(diamond()).parent, self.project)
            self.assertEqual(errs, [])
            self.assertEqual(warn, [])  # no worry about something that was never installed here
            self.test_refused()
        finally:
            ho.CHECKER = old

    def test_nonsense(self):
        for sd in (None, [], {}, {"nodes": 3}, {"nodes": [1]}, {"nodes": [{}], "edges": [{}]}):
            self.assertTrue(ho.check_plan(sd, self.d)[0], sd)


class Runs(Base):
    def test_whole_run(self):
        self.new(diamond())
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.states()["fix"], "WAITING")
        self.answer()
        self.assertEqual(self.go(), "DONE")
        self.order_is_right()
        self.assertEqual((self.rd / "out" / "fix.txt").read_text(), "result of fix")
        self.assertIn("Main's answer: fix 1 and 3", (self.rd / "logs" / "fix-1.prompt.md").read_text())
        self.assertIn("You must create: " + str(self.rd / "out" / "merge.txt"), (self.rd / "logs" / "merge-1.prompt.md").read_text())
        self.assertEqual(self.st()["gates"]["ask"]["answer"]["messageId"], "msg-1")
        self.assertEqual(self.go(), "DONE")  # a finished run stays finished
        self.assertEqual(len(self.ev("run-done")), 1)

    def test_commands(self):
        r = self.cli("run", ROOT.parent / "tests" / "example" / "example-review.scenario.json", "--project", self.project, "--run-dir", self.rd, "--test-agents", "--start-now", "--no-wait")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Which findings should be fixed?", r.stdout)
        self.assertEqual(json.loads(self.cli("where", self.rd, "--json").stdout)["forMain"][0]["gate"], "choose-fixes")
        r = self.cli("answer", self.rd, "choose-fixes", "--action", "RESUME", "--words", "  ", "--message-id", "m")
        self.assertEqual(r.returncode, 2)
        self.assertIn("own words", r.stderr)
        self.assertIn("takes the message at: resume", self.cli("answer", self.rd, "choose-fixes", "--action", "RESUME", "--words", "only 2", "--message-id", "m").stdout)
        (self.project / "tests").mkdir()
        (self.project / "tests" / "test_x.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_x(self): pass\n")
        self.assertIn(": DONE", self.cli("resume", self.rd, "--no-wait").stdout)
        self.assertIn("over", self.cli("pause", self.rd).stderr)
        self.assertEqual(self.cli("draw", ROOT.parent / "tests" / "example" / "example-review.scenario.json", "--out", self.d / "p.html").returncode, 0)

    def test_parallel_and_limit(self):
        names = ["w%d" % i for i in range(5)]
        b = Build(parallel=3).node("split", "fan-out")
        for n in names:
            b.agent(n, ["split"], "sleep 0.6")
        b.node("end", "fan-in", names)
        self.new(b)
        self.assertEqual(self.go(), "DONE")
        running = most = 0
        for e in self.ev("node-started", "node-done"):
            if e["node"] in names:
                running += 1 if e["event"] == "node-started" else -1
                most = max(most, running)
        self.assertEqual(most, 3)

    def test_failure_retry_and_other_branch(self):
        b = Build().node("split", "fan-out").agent("bad", ["split"], "crash_unless %s" % (self.project / "flag"), budget={"retries": 1}).agent("good", ["split"], "sleep 1")
        b.agent("after-good", ["good"]).node("join", "fan-in", ["bad", "after-good"]).node("end", "terminal", ["join"])
        self.new(b)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.states(), {"split": "DONE", "bad": "FAILED", "good": "DONE", "after-good": "DONE", "join": "WAITING", "end": "WAITING"})
        self.assertEqual([e["again"] for e in self.ev("node-failed")], [True, False])
        self.assertIn("exit code 3", self.st()["nodes"]["bad"]["error"])
        (self.project / "flag").write_text("x")
        self.assertIn("Only a failed step", self.cli("retry", self.rd, "good").stderr)
        self.cli("retry", self.rd, "bad")
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.st()["nodes"]["bad"]["attempt"], 3)

    def test_done_needs_the_files(self):
        for line, text in (("sleep 0", "missing"), ("json " + json.dumps({"write": str(self.rd / "out" / "a.txt"), "text": ""}), "empty")):
            with self.subTest(text):
                shutil.rmtree(self.rd, ignore_errors=True)
                self.new(Build().agent("a", [], line, write=False))
                self.assertEqual(self.go(), "WAITING_FOR_MAIN")
                self.assertIn(text, self.st()["nodes"]["a"]["error"])

    def test_input_gone(self):
        b = Build().agent("one", []).gate("ask", ["one"], "two").agent("two", ["ask"], inputs=[{"name": "x", "sourceType": "artifact", "sourceRef": "one"}])
        self.new(b)
        self.go()
        (self.rd / "out" / "one.txt").unlink()
        self.answer()
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertIn("input file is missing", self.st()["nodes"]["two"]["error"])

    def test_check_fails(self):
        self.new(Build().check("c", [], "import sys; print('three tests fail'); sys.exit(4)"))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertIn("exit code 4: three tests fail", self.st()["nodes"]["c"]["error"])

    def test_timeouts_end_the_whole_tree(self):
        pids = self.project / "pids"
        b = Build().node("split", "fan-out").agent("a", ["split"], "spawn %s" % pids, "hang", budget={"timeoutSeconds": 3})
        b.check("c", ["split"], "import time; time.sleep(99)", budget={"timeoutSeconds": 1})
        self.new(b)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual([self.st()["nodes"][n]["error"] for n in "ac"], ["not finished after 3 s", "not finished after 1 s"])
        for p in pids.read_text().split():
            self.wait_for(lambda: af.proc_identity(int(p)) is None, 8)

    def test_a_turn_that_ended_with_an_error_of_the_model(self):
        """Codex's adapter says "end of turn" also when the service refused the model; only the last line tells it. Other JSON is an agent's own words."""
        error = json.dumps({"type": "error", "status": 400, "error": {"type": "invalid_request_error", "message": "The model 'm' is not supported."}})
        self.new(Build().agent("a", [], "answer Warning: no metadata||" + error))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.st()["nodes"]["a"]["error"], "the model did not work: The model 'm' is not supported.")
        for words in ('{"type": "error"}', '{"action": "RESUME"}', "{not json", error + "\nThat is what the server says.", ""):
            self.assertIsNone(af.refusal(words), words)


class Gates(Base):
    def test_rework(self):
        self.new(diamond())
        self.go()
        self.answer(action="REWORK", words="too vague, name the lines")
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        st = self.st()
        self.assertEqual([st["nodes"][n]["attempt"] for n in ("a", "b", "merge", "fix")], [1, 1, 2, 0])
        self.assertEqual(st["gates"]["ask"], {"round": 2, "answer": None})
        self.assertIn("too vague, name the lines", (self.rd / "logs" / "merge-2.prompt.md").read_text())
        self.assertIn(str(self.rd / "old" / "merge-1"), (self.rd / "logs" / "merge-2.prompt.md").read_text())
        self.assertEqual((self.rd / "old" / "merge-1" / "merge.txt").read_text(), "result of merge")
        self.answer(action="REWORK", redo=["a"])
        self.go()
        self.assertEqual([self.st()["nodes"][n]["attempt"] for n in ("a", "b", "merge")], [2, 1, 3])
        self.answer()
        self.assertEqual(self.go(), "DONE")
        self.order_is_right()

    def test_old_answer_does_not_open_a_new_round(self):
        self.new(diamond())
        self.go()
        self.answer(action="REWORK")
        late = self.answer()  # written for round 1, read after the rework
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        refused = self.ev("message-refused")
        self.assertEqual([e["msg"] for e in refused], [late])
        self.assertEqual(self.states()["fix"], "WAITING")

    def test_same_message_twice(self):
        self.new(diamond())
        self.go()
        mid = self.answer(action="REWORK")
        self.go()
        shutil.copy(self.rd / "messages" / (mid + ".json"), self.rd / "inbox" / (mid + ".json"))
        self.go()
        self.assertEqual(len(self.ev("gate-answered")), 1)
        self.assertEqual(list((self.rd / "inbox").iterdir()), [])

    def test_wrong_messages(self):
        self.new(diamond())
        self.go()
        (self.rd / "inbox" / "m-1.json").write_text("{ not json")
        (self.rd / "inbox" / "m-2.json").write_text(json.dumps({"id": "m-2", "type": "GATE", "from": "agent-a", "body": {"gate": "ask"}}))
        (self.rd / "inbox" / "m-3.json").write_text(json.dumps({"id": "m-9", "type": "CTRL", "from": "main", "body": {"command": "stop"}}))
        (self.rd / "inbox" / "m-4.json").write_text("[1]")
        for i, body in enumerate(({"action": "BRANCH"}, {"words": ""}, {"messageId": None}, {"gate": "none"}, {"action": "REWORK", "redo": ["fix"]},
                                  {"action": "REWORK", "redo": ["join"]}, {"answers": {"other": "x"}}, {"answers": 7})):
            b = dict({"gate": "ask", "round": 1, "action": "RESUME", "words": "yes", "messageId": "m", "answers": {}, "redo": []}, **body)
            ho.send(self.rd, "GATE", b)
        ho.send(self.rd, "DANCE", {})
        ho.send(self.rd, "CTRL", {"command": "explode"})
        ho.send(self.rd, "CTRL", {"command": "retry", "node": "a"})
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(len(self.ev("message-refused")), 15)
        self.assertEqual(self.ev("gate-answered"), [])

    def test_choice(self):
        b = Build().agent("a", []).gate("ask", ["a"], "z", mode="choice", choices=["red", "blue"]).agent("z", ["ask"])
        self.new(b)
        self.go()
        for given in ({}, {"q-ask": "green"}):
            with self.assertRaises(ho.Problem):
                ho.check_answer(*ho.load_run(self.rd), {"gate": "ask", "round": 1, "action": "RESUME", "words": "w", "messageId": "m", "answers": given})
        plan, st = ho.load_run(self.rd)
        said = lambda words: ho.check_answer(plan, st, {"gate": "ask", "round": 1, "action": "RESUME", "words": words, "messageId": "m", "answers": {}})
        self.assertEqual([said(w)["q-ask"] for w in ("blue", "Blue.", " “BLUE” ")], ["blue"] * 3)  # 23 Dec: "White" was refused
        for words in ("not blue", "red or blue", "I think blue"):  # nobody guesses; the refusal says how it is written
            with self.assertRaisesRegex(ho.Problem, r"q-ask = red \| blue"):
                said(words)
        self.answer(answers={"q-ask": "blue"}, words="take blue please")
        self.assertEqual(self.go(), "DONE")
        self.assertIn("Main's answer: blue", (self.rd / "logs" / "z-1.prompt.md").read_text())

    def test_stop_at_gate(self):
        b = Build().node("split", "fan-out").agent("a", ["split"]).agent("slow", ["split"], "sleep 60").gate("ask", ["a"], "z").agent("z", ["ask"])
        self.new(b)
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: self.states()["ask"] == "OPEN")
        self.answer(action="STOP", words="enough")
        self.assertIn("ENDED BY MAIN", p.communicate(timeout=30)[0])
        self.assertEqual(self.go(), "ENDED_BY_MAIN")
        self.assertEqual(self.states()["z"], "WAITING")

    def test_rework_ends_running_work_that_is_out_of_date(self):
        pids = self.project / "pids"
        b = Build(parallel=3).agent("a", []).node("split", "fan-out", ["a"]).agent("slow", ["split"], "spawn %s" % pids, "sleep_if_no %s 60" % (self.project / "fast"))
        b.gate("ask", ["split"], "z").agent("z", ["ask"])
        self.new(b)
        p = self.cli("resume", self.rd, "--no-wait", bg=True)
        self.wait_for(lambda: self.states()["ask"] == "OPEN" and pids.exists() and len(pids.read_text().split()) == 2)
        first = pids.read_text().split()
        (self.project / "fast").write_text("x")
        self.answer(action="REWORK", redo=["a"])
        p.communicate(timeout=40)
        for q in first:
            self.wait_for(lambda: af.proc_identity(int(q)) is None, 8)
        st = self.st()
        self.assertEqual([st["nodes"][n]["attempt"] for n in ("a", "slow")], [2, 2])
        self.assertEqual(ho.status_of(st), "WAITING_FOR_MAIN")
        self.order_is_right()


class Survive(Base):
    def finish(self, left=80):
        """Start again until it is over; answer the gate once when it asks."""
        while left:
            left -= 1
            s = self.go()
            if s == "DONE":
                return
            self.assertEqual(s, "WAITING_FOR_MAIN")
            if not list((self.rd / "inbox").iterdir()) and not self.ev("gate-answered"):
                self.answer()
        self.fail("never done")

    def all_right(self):
        self.assertEqual(set(self.states().values()), {"DONE"})
        self.order_is_right()
        for k in ("run-done", "gate-answered"):
            self.assertEqual(len(self.ev(k)), 1, k)
        done = [e["node"] for e in self.ev("node-done")]
        self.assertEqual(len(done), len(set(done)), "a step was done twice")
        for n in ("a", "b", "merge", "fix"):
            self.assertEqual((self.rd / "out" / (n + ".txt")).read_text(), "result of " + n)
        saved = af.read_json(self.rd / "state.json")
        self.assertEqual(saved, dict(self.st(), status="DONE"), "state.json and the events disagree")

    def crash(self, n, how):
        return subprocess.run([PY, "-B", str(ROOT.parent / "tests" / "crash_controller.py"), str(self.rd), str(n), how], capture_output=True, text=True, timeout=60)

    def test_crash_after_every_event(self):
        for how in ("whole", "half"):
            n = 0
            while True:
                n += 1
                shutil.rmtree(self.rd, ignore_errors=True)
                self.new(diamond())
                r = self.crash(n, how)
                if r.returncode == 0:  # it reached the gate before event n: crash in the second half
                    break
                self.assertEqual(r.returncode, 9, r.stderr)
                self.finish()
                self.all_right()
            self.assertGreater(n, 12)
            before, n = n, 0
            while True:
                n += 1
                shutil.rmtree(self.rd, ignore_errors=True)
                self.new(diamond())
                self.go()
                self.answer()
                r = self.crash(n, how)
                if r.returncode == 0:
                    break
                self.assertEqual(r.returncode, 9, r.stderr)
                self.finish()
                self.all_right()
            self.assertGreater(n, 6)

    def test_many_crashes_in_one_run(self):
        for seed in range(4):
            rnd = random.Random(seed)
            shutil.rmtree(self.rd, ignore_errors=True)
            self.new(diamond())
            for _ in range(60):
                r = self.crash(rnd.randint(3, 9), rnd.choice(["whole", "half"]))
                if "DONE" in r.stdout:
                    break
                if r.returncode == 0 and not self.ev("gate-answered"):
                    self.answer()
            self.finish()
            self.all_right()

    def test_killed_controller_leaves_no_agent(self):
        pids = self.project / "pids"
        self.new(Build().agent("a", [], "spawn %s" % pids, "sleep_if_no %s 60" % (self.project / "fast")))
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: pids.exists() and len(pids.read_text().split()) == 2 and self.ev("process-started"))
        first = pids.read_text().split()
        self.assertEqual(json.loads(self.cli("where", self.rd, "--json").stdout)["controller"], "alive")
        p.kill()
        p.wait()
        self.assertEqual(json.loads(self.cli("where", self.rd, "--json").stdout)["controller"], "gone")
        self.assertIn("No controller is working on it", self.cli("where", self.rd).stdout)
        (self.project / "fast").write_text("x")
        self.assertEqual(self.go(), "DONE")
        for q in first:
            self.wait_for(lambda: af.proc_identity(int(q)) is None, 8)
        self.assertEqual(self.st()["nodes"]["a"]["attempt"], 2)

    def test_half_written_files_of_a_killed_controller_go_away(self):
        self.new(Build().agent("a"))
        mine, other = self.rd / "view.json.tmp4711", self.rd / "out" / "x.tmp4711"
        for f in (mine, other):
            f.parent.mkdir(exist_ok=True)
            f.write_text("{")
        self.assertEqual(self.go(), "DONE")
        self.assertEqual((mine.exists(), other.exists()), (False, True))  # files of agents are not ours

    def test_stop_and_resume(self):
        self.new(Build().agent("a", []).agent("b", ["a"], "sleep_if_no %s 60" % (self.project / "fast")).agent("c", ["b"]))
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: self.states()["b"] == "RUNNING")
        self.cli("stop", self.rd)
        self.assertIn("STOPPED", p.communicate(timeout=30)[0])
        self.assertIn("Nothing to stop", self.cli("stop", self.rd).stderr)
        (self.project / "fast").write_text("x")
        self.assertEqual(self.go(), "DONE")
        self.assertEqual([self.st()["nodes"][n]["attempt"] for n in "abc"], [1, 2, 1])

    def test_pause(self):
        self.new(Build().agent("a", [], "sleep 3").agent("b", ["a"]))
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: self.states()["a"] == "RUNNING")
        self.cli("pause", self.rd)
        self.wait_for(lambda: self.states()["a"] == "DONE")
        time.sleep(1)
        self.assertEqual((self.states()["b"], ho.status_of(self.st())), ("WAITING", "PAUSED"))
        self.cli("unpause", self.rd)
        self.assertIn(": DONE", p.communicate(timeout=30)[0])

    def test_one_controller_only(self):
        self.new(Build().agent("a", [], "sleep 3"))
        many = [self.cli("resume", self.rd, bg=True) for _ in range(4)]
        said = [p.communicate(timeout=40)[0] for p in many]
        self.assertEqual(sum(": DONE" in s for s in said), 1, said)
        self.assertEqual(sum("Another controller" in s for s in said), 3, said)
        self.assertEqual(len(self.ev("node-started")), 1)

    def test_lock_of_another_program_with_the_same_number(self):
        self.new(Build().agent("a", []))
        (self.rd / "controller.json").write_text(json.dumps({"os": os.name, "pid": os.getpid(), "ident": "0|other", "id": "x"}))
        self.assertEqual(self.go(), "DONE")

    def test_other_system(self):
        self.new(Build().agent("a", []))
        (self.rd / "controller.json").write_text(json.dumps({"os": "other", "pid": 1, "ident": "x", "id": "x"}))
        with self.assertRaises(ho.Problem):
            self.go()
        self.assertEqual(ho.Controller(self.rd, wait=False, force=True).run(), "DONE")

    def test_damage_is_noticed(self):
        self.new(diamond())
        self.go()
        f = self.rd / "events.jsonl"
        good = f.read_bytes()
        lines = good.splitlines(True)
        for bad in (lines[:3] + [b"{]\n"] + lines[4:], lines[:3] + lines[4:], [b"\n"] + lines):
            f.write_bytes(b"".join(bad))
            with self.assertRaises(ho.Problem):
                self.go()
        f.write_bytes(good)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")

    def test_plan_copy(self):
        b = diamond()
        self.new(b)
        self.go()
        (self.d / "plan" / "prompts" / "fix.md").write_text("something else")  # the original: no effect
        self.answer()
        self.assertEqual(self.go(), "DONE")
        (self.rd / "plan" / "v1" / "prompts" / "fix.md").write_text("something else")  # the run's copy: refused
        with self.assertRaises(ho.Problem):
            self.go()


class Others(Base):
    def test_rights(self):
        log = []
        run = self.project / ".hoghm" / "r"
        decide = ho.project_rights(self.project, run, log.append)
        ask = lambda kind, *paths: decide({"toolCall": {"kind": kind, "locations": [{"path": str(p)} for p in paths]}, "options": [
            {"optionId": "y", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]})["optionId"]
        P = self.project
        self.assertEqual([ask("edit", P / "src" / "a.py"), ask("read", run / "state.json"), ask("edit", run / "out" / "x.md"), ask("edit", "src/b.py")], ["y"] * 4)
        self.assertEqual([ask("edit", run / "events.jsonl"), ask("edit", run / "inbox" / "m.json"), ask("edit", self.d / "x"), ask("edit", P / ".." / "x"),
                          ask("edit", P / "a", self.d / "x"), ask("read", self.d / "x"), ask("execute"), ask("edit"), ask("edit", str(P) + "-2/x")], ["n"] * 9)
        as_address = (lambda p: "/" + p.as_posix()) if os.name == "nt" else (lambda p: p.as_uri())  # /D:/x, as Antigravity writes it
        self.assertEqual([ask("edit", as_address(p)) for p in (P / "a", run / "out" / "x.md", run / "events.jsonl", self.d / "x")], ["y", "y", "n", "n"])

    def test_picture(self):
        b = diamond()
        b.sd["nodes"][1]["title"] = "<script>alert('x')</script> & a very long title that goes on"
        self.new(b)
        self.go()
        page = (self.rd / "flow.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", page)
        self.assertEqual(page.count("<rect"), len(b.sd["nodes"]))
        self.assertEqual(page.count('class="line"'), len(b.sd["edges"]))
        self.assertIn("What now?", page)
        tags, p = [], HTMLParser()
        p.handle_starttag = lambda t, a: tags.append(t) if t not in ("meta", "path", "rect", "br") else None
        p.handle_endtag = lambda t: self.assertEqual(tags.pop(), t)
        p.feed(page.replace("/>", ">"))
        self.assertEqual(tags, [])

    def test_run_folder_in_project(self):
        rd = ho.new_run(self.save(Build().agent("a", [])), self.project, start_now=True)
        self.assertEqual(rd.parent, (self.project / ".hoghm").resolve())
        self.assertEqual((self.project / ".hoghm" / ".gitignore").read_text(), "*\n")
        with self.assertRaises(ho.Problem):
            ho.new_run(self.save(Build().agent("a", [])), self.project, rd, start_now=True)

    def test_agent_settings_reach_the_prompted_agent(self):
        b = Build().agent("a", [])
        b.sd["roles"][0]["policyRef"] = "agents.x"
        b.sd["policies"]["agents"] = {"x": {"model": "m-1", "effort": "low"}}
        self.new(b)
        self.assertEqual(self.go(), "DONE")
        self.assertIn("model=m-1 effort=low", (self.rd / "logs" / "a-1.log").read_text())


class ForPrograms(Base):
    """What the IDEA plugin uses."""

    def cli_in(self, text, *a):
        return subprocess.run([PY, "-B", str(ROOT / "hoghm.py"), *map(str, a)], input=text.encode("utf-8"), capture_output=True, timeout=60)

    def test_view(self):
        self.new(diamond())
        self.go()
        v = af.read_json(self.rd / "view.json")
        self.assertEqual((v["viewVersion"], v["status"], v["runDir"], v["forMain"][0]["gate"]), (1, "WAITING_FOR_MAIN", str(self.rd.resolve()), "ask"))
        x = {s["step"]: s for s in v["steps"]}
        self.assertEqual([f["what"] for f in x["merge"]["files"]], ["result", "task", "log"])
        self.assertTrue(all(Path(f["path"]).is_file() for s in v["steps"] for f in s["files"]))
        self.assertEqual((x["ask"]["word"], x["fix"]["files"]), ("asks Main", []))
        self.assertEqual((x["fix"]["makes"], x["ask"]["makes"]), ([str(self.rd / "out" / "fix.txt")], []))  # named before it exists: the user may make it by hand
        self.assertIn(["join", "merge"], v["edges"])
        boxes = [(s["x"], s["y"], s["x"] + s["w"], s["y"] + s["h"]) for s in v["steps"]]
        for i, a in enumerate(boxes):
            self.assertTrue(0 <= a[0] and a[2] <= v["width"] and 0 <= a[1] and a[3] <= v["height"], a)
            for b in boxes[i + 1:]:
                self.assertTrue(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], "boxes overlap")

    def test_check_json(self):
        good, bad = diamond(), Build().agent("a", [])
        d = json.loads(self.cli("check", self.save(good), "--json").stdout)
        self.assertEqual((d["errors"], d["view"]["status"], d["view"]["steps"][0]["state"]), ([], "PLANNED", "PLANNED"))
        bad.sd["roles"][0]["adapter"] = "hal"
        d = json.loads(self.cli("check", self.save(bad), "--json").stdout)
        self.assertEqual(d["view"], None)
        self.assertIn("hal", d["errors"][0])
        self.assertTrue(json.loads(self.cli("check", self.d / "none.json", "--json").stdout)["errors"])

    def test_runs_and_demo(self):
        self.assertEqual(json.loads(self.cli("runs", "--project", self.project, "--json").stdout), [])
        self.project = self.project.rename(self.d / "my own project")  # the test agent must manage spaces too
        one = ho.new_run(self.save(Build().agent("a", [])), self.project, start_now=True)
        ho.Controller(one, wait=False).run()
        p = self.cli("demo", "--home", self.project / ".hoghm", "--test-agents", "--start-now", bg=True)
        runs = self.wait_for(lambda: [r for r in ho.runs_of(self.project) if r["status"] == "WAITING_FOR_MAIN"])
        self.assertEqual((runs[0]["status"], runs[0]["controller"]), ("WAITING_FOR_MAIN", "alive"))
        v = self.wait_for(lambda: [x for x in [af.read_json(Path(runs[0]["runDir"]) / "view.json")] if x["status"] == "WAITING_FOR_MAIN"])[0]
        self.assertEqual((v["testAgents"], v["statusWord"]), (True, "waits for Main"))
        # the question and the board begin together, so on a slow PC the question can be there first
        self.wait_for(lambda: next(x for x in af.read_json(Path(runs[0]["runDir"]) / "view.json")["steps"] if x["step"] == "board")["state"] == "DONE")
        ho.send(runs[0]["runDir"], "CTRL", {"command": "stop"})
        p.communicate(timeout=30)
        (self.project / ".hoghm" / "broken").mkdir()
        (self.project / ".hoghm" / "broken" / "events.jsonl").write_text("{\n")
        got = json.loads(self.cli("runs", "--project", self.project, "--json").stdout)
        self.assertEqual([(r["status"], r["controller"]) for r in got], [("STOPPED", "gone"), ("DONE", "gone"), ("DAMAGED", "gone")])
        self.assertTrue(got[2]["problem"])
        self.assertEqual((self.project / ".hoghm" / ".gitignore").read_text(), "*\n")

    def test_words_from_the_standard_input(self):
        self.new(diamond())
        self.go()
        words = 'Fix "1" & 2\nբարև, привет %PATH% ^ $HOME'
        r = self.cli_in(words.replace("\n", "\r\n"), "answer", self.rd, "ask", "--action", "RESUME", "--words", "-", "--message-id", "m")  # as Windows pipes it
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.st()["gates"]["ask"]["answer"]["words"], words)
        self.assertEqual(self.cli_in("  ", "answer", self.rd, "ask", "--action", "RESUME", "--words", "-", "--message-id", "m").returncode, 2)

    def test_several_answers_from_the_standard_input(self):
        b = diamond()
        q = b.sd["gates"][0]["questions"]
        other = lambda n: [dict(q[0]["bindings"][0], bindingId=n)]
        q.append(dict(q[0], questionId="why", prompt="Why?", bindings=other("b2")))
        q.append(dict(q[0], questionId="how", prompt="How?", bindings=other("b3"), answerMode="choice", choices=['the "long" way', "no"]))
        self.new(b)
        self.go()
        item = af.read_json(self.rd / "view.json")["forMain"][0]
        self.assertEqual([x["required"] for x in item["questions"]], [True] * 3)
        self.assertEqual([Path(f["path"]).name for f in item["files"]], ["merge.txt"])
        say = lambda d: self.cli_in(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False), "answer", self.rd, "ask", "--action", "RESUME", "--stdin-json", "--message-id", "m")
        for bad in ("", "[]", "{}", {"words": 1}, {"words": "x", "answers": {"why": None}}, {"words": " "}, {"words": "x", "answers": {"why": "y"}}):
            r = say(bad)
            self.assertEqual(r.returncode, 2, (bad, r.stderr))
            self.assertNotIn(b"Traceback", r.stderr)
        self.assertEqual(self.cli("answer", self.rd, "ask", "--action", "RESUME", "--message-id", "m").returncode, 2)
        told = {"q-ask": "all = բոլորը\n& more", "why": 'because "so"', "how": 'the "long" way'}
        r = say({"words": "go on", "answers": told})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.st()["gates"]["ask"]["answer"]["answers"], told)

    def test_ends_with_its_starter(self):
        """IDEA closes or crashes: the agents end, and the run can be continued."""
        self.new(Build().agent("a", [], "sleep_if_no %s 60" % (self.project / "fast")))
        starter = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
        self.procs.append(starter)
        p = self.cli("resume", self.rd, "--stop-with", starter.pid, bg=True)
        self.wait_for(lambda: self.states()["a"] == "RUNNING" and self.st()["nodes"]["a"]["process"])
        pid = self.st()["nodes"]["a"]["process"]["pid"]
        time.sleep(2)
        self.assertIsNone(p.poll())
        starter.kill()
        starter.wait()
        self.assertIn("STOPPED", p.communicate(timeout=30)[0])
        self.wait_for(lambda: not af.pid_alive(pid), 8)
        (self.project / "fast").write_text("x")
        self.assertEqual(self.go(), "DONE")


if __name__ == "__main__":
    unittest.main()
