"""Short Air plan checks; no Air or model calls."""
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import hoghm as ho
import hoghm_make as make

ROOT = Path(__file__).resolve().parent.parent / "app"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def sample():
    return {"name": "sample", "title": "Example", "parallel": 2,
            "agents": {"worker": {"agent": "codex"}},
            "steps": [{"step": "review", "title": "Review", "task": "Review the project."},
                      {"step": "choose", "title": "Decide", "after": ["review"], "ask": "What to fix?"},
                      {"step": "fix", "title": "Fix", "after": ["choose"], "task": "Fix the chosen items."},
                      {"step": "test", "title": "Test", "after": ["fix"], "run": ["{python}", "-c", "print('ok')"]}]}


class MakeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="make հայերեն space ")
        self.dir = Path(self.tmp.name)
        self.short = self.dir / "short.json"

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, data):
        self.short.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return self.short

    def make(self, data):
        self.save(data)
        return make.make(self.short, ho.check_plan)[0]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "hoghm.py"), *map(str, args)],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=40, creationflags=NO_WINDOW)

    def test_contract_examples(self):
        for file in (ROOT / "air" / "AIR.md", ROOT / "guide" / "START.md"):
            with self.subTest(file=file):
                raw = file.read_text(encoding="utf-8")
                data = json.loads(re.search(r"```json\s*(.*?)\s*```", raw, re.S).group(1))
                path = self.make(data)
                sd = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(ho.check_plan(sd, self.dir)[0], [])
                self.assertEqual(sd["source"]["identity"], make.MARK)

    def test_message_limit(self):
        self.assertNotIn("maxMessages", json.loads(self.make(sample()).read_text(encoding="utf-8"))["policies"])
        self.assertEqual(json.loads(self.make(dict(sample(), name="talk", messages=200)).read_text(encoding="utf-8"))["policies"]["maxMessages"], 200)
        self.assertIn("'messages'", " ".join(make.validate(dict(sample(), messages="many"))))

    def test_defaults_and_gate_through_reads(self):
        path = self.make(sample())
        sd = json.loads(path.read_text(encoding="utf-8"))
        nodes = {n["nodeId"]: n for n in sd["nodes"]}
        self.assertEqual(sd["policies"]["agents"]["worker"], {"model": "gpt-6.1-terra", "effort": "low", "where": "air"})
        self.assertEqual(nodes["fix"]["budget"], {"timeoutSeconds": 1800, "retries": 1})
        self.assertEqual(nodes["fix"]["inputs"][0]["sourceRef"], "review")
        self.assertEqual(sd["gates"][0]["injectionTargets"], ["fix"])
        self.assertEqual(sd["artifacts"][0]["path"], "review.md")

    def test_multiple_gate_targets_and_choices(self):
        plan = sample()
        plan["steps"][1].update(choices=["yes", "no"], **{"for": ["fix", "extra"]})
        plan["steps"].append({"step": "extra", "title": "Other", "after": ["choose"], "task": "Other work."})
        sd = json.loads(self.make(plan).read_text(encoding="utf-8"))
        gate = sd["gates"][0]
        self.assertEqual(gate["injectionTargets"], ["fix", "extra"])
        self.assertEqual(gate["questions"][0]["choices"], ["yes", "no"])
        self.assertEqual([x["targetId"] for x in gate["questions"][0]["bindings"]], ["fix", "extra"])

    def test_single_and_several_starts_ends(self):
        p = sample()
        p["steps"] = [p["steps"][0]]
        self.assertEqual(ho.check_plan(json.loads(self.make(p).read_text()), self.dir)[0], [])
        p["steps"].extend([{"step": "other", "title": "Other", "task": "Work."},
                           {"step": "lonely", "title": "Nobody waits", "task": "Work."}])
        sd = json.loads(self.make(p).read_text())
        edges = sd["edges"]
        self.assertEqual(sum(e["from"] == sd["entryNodeId"] for e in edges), 3)
        self.assertEqual(sum(e["to"] == sd["terminalNodeIds"][0] for e in edges), 3)

    def test_a_step_that_only_repairs_needs_no_word(self):
        """When another step decides about the way back, the repairing agent isn't asked for PASS or REWORK."""
        p = sample()
        p["steps"] += [{"step": "mend", "title": "Mend", "after": ["test"], "when": "test is FAIL", "task": "Mend it.", "back": {"to": ["fix"], "until": "test is PASS"}},
                       {"step": "look", "title": "Look", "after": ["mend", "test"], "task": "Look at it.", "back": {"to": ["fix"]}}]
        plan = self.make(p)
        words = json.loads(plan.read_text(encoding="utf-8"))["policies"]["outcomes"]
        self.assertEqual((words.get("mend"), words["look"], words["test"]), (None, ["PASS", "REWORK"], ["PASS", "FAIL"]))
        p["steps"][4]["back"]["until"] = "test is PASS and mend is PASS"
        self.assertEqual(json.loads(self.make(p).read_text(encoding="utf-8"))["policies"]["outcomes"]["mend"], ["PASS", "REWORK"])

    def test_time_limit_of_a_command(self):
        p = sample()
        p["steps"][3]["minutes"] = 40
        nodes = {n["nodeId"]: n for n in json.loads(self.make(p).read_text(encoding="utf-8"))["nodes"]}
        self.assertEqual(nodes["test"]["budget"], {"timeoutSeconds": 2400})
        del p["steps"][3]["minutes"]
        nodes = {n["nodeId"]: n for n in json.loads(self.make(p).read_text(encoding="utf-8"))["nodes"]}
        self.assertNotIn("budget", nodes["test"])  # the controller's 10 minutes
        p["steps"][3]["retries"] = 2
        with self.assertRaisesRegex(Exception, "only a task can have 'retries'"):
            self.make(p)

    def test_validation_reports_all_mistakes(self):
        changes = [
            (lambda p: p["steps"][0].update(wrong=True), "unknown field"),
            (lambda p: p["steps"][0].update(agent="missing"), "known agent"),
            (lambda p: p["steps"][0].update(ask="also"), "exactly one"),
            (lambda p: p["steps"][0].pop("task"), "exactly one"),
            (lambda p: p["steps"][0].update(after=["fix"]), "circle"),
            (lambda p: p["steps"][1].update(step="review"), "twice"),
            (lambda p: p["steps"][0].update(after=["missing"]), "unknown step"),
            (lambda p: p["steps"][0].update(makes="../elsewhere"), "inside"),
            (lambda p: p["steps"][0].update(minutes="long"), "usable"),
            (lambda p: p["steps"][0].update(after=[{}]), "texts"),
            (lambda p: p.update(agents=[]), "object"),
            (lambda p: p["steps"][0].update(reads=["fix"]), "earlier step"),
            (lambda p: p["steps"][1].update(**{"for": ["review"]}), "later task"),
            (lambda p: p["steps"][0].update(makes="C:\\outside"), "inside"),
        ]
        for change, message in changes:
            p = sample()
            change(p)
            with self.subTest(message=message):
                self.assertIn(message, " ".join(make.validate(p)))
        p = sample()
        p["steps"][0].update(wrong=1, minutes="bad", after=["missing"])
        out = " ".join(make.validate(p))
        self.assertTrue(all(word in out for word in ("unknown field", "usable", "unknown step")), out)
        self.assertIn("review", out)
        p = sample()
        p["steps"] = [dict(step="gate", title="Gate", ask="What?", choices=["yes", "no"], wrong=True)]
        out = " ".join(make.validate(p))
        self.assertIn("unknown field", out)
        self.assertIn("no agent gets this answer", out)

    def test_rerun_and_foreign_files(self):
        p = sample()
        target = self.make(p)
        p["steps"][0]["task"] = "Changed task."
        self.assertEqual(self.make(p), target)
        self.assertIn("Changed task", (self.dir / "prompts" / "review.md").read_text(encoding="utf-8"))
        target.write_text('{"foreign": true}', encoding="utf-8")
        with self.assertRaises(make.BadPlan):
            self.make(p)
        self.assertEqual(json.loads(target.read_text()), {"foreign": True})
        target.unlink()
        prompt = self.dir / "prompts" / "review.md"
        prompt.write_text("mine", encoding="utf-8")
        with self.assertRaises(make.BadPlan):
            self.make(p)
        self.assertEqual(prompt.read_text(), "mine")

    def test_guide_and_start_line(self):
        for extra, source in (([], "guide/START.md"), (["--start-line"], "air/START-LINE.txt")):
            result = self.cli("guide", "--project", self.dir, *extra)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(ho.af.typed([str(self.dir)]), result.stdout)
            if not extra:
                self.assertIn(ho.af.typed([os.path.join(str(self.dir), ".hoghm", "work", "NAME", "plan", "short.json")]), result.stdout)
            self.assertIn("hoghm.py", result.stdout)
            self.assertNotIn("{{project}}", result.stdout)
            self.assertNotIn("{{hoghm}}", result.stdout)
            self.assertIn((ROOT / source).read_text(encoding="utf-8").splitlines()[0].split("{{")[0], result.stdout)

    def test_make_cli_and_run_to_done_with_gate_answer(self):
        self.save(sample())
        result = self.cli("make", self.short)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("review: Review", result.stdout)
        project = self.dir / "project հայերեն"
        project.mkdir()
        run = self.dir / "run"
        ho.new_run(self.dir / "plan.scenario.json", project, run, test_agents=True, start_now=True)
        self.assertEqual(ho.Controller(run, wait=False).run(), "WAITING_FOR_MAIN")
        _, state = ho.load_run(run)
        gate = state["gates"]["choose"]
        ho.send(run, "GATE", {"gate": "choose", "round": gate["round"], "action": "RESUME", "words": "fix two",
                               "messageId": "test", "answers": {}, "redo": []})
        self.assertEqual(ho.Controller(run, wait=False).run(), "DONE")
        prompt = (run / "logs" / "fix-1.prompt.md").read_text(encoding="utf-8")
        self.assertIn("Main's answer: fix two", prompt)
        self.assertIn("review.md", prompt)

    def test_gate_without_agent_choices_and_for_are_refused(self):
        p = sample()
        p["steps"] = [{"step": "ask", "title": "Approve", "ask": "Publish?", "choices": ["yes", "no"]},
                      {"step": "publish", "title": "Publish", "after": ["ask"], "run": ["{python}", "-c", "pass"]}]
        error = "Step 'ask': no agent gets this answer, so choices would change nothing. Ask a question where Continue means yes."
        self.assertIn(error, make.validate(p))
        p["steps"][0].pop("choices")
        p["steps"][0]["for"] = ["publish"]
        self.assertTrue(any("later task" in e for e in make.validate(p)))

    def gate_run(self, steps, gate, starts):
        p = sample()
        p["steps"] = steps
        path = self.make(p)
        sd = json.loads(path.read_text(encoding="utf-8"))
        node_by_id = {n["nodeId"]: n for n in sd["nodes"]}
        target = sd["gates"][0]["questions"][0]["bindings"][0]["targetId"]
        self.assertNotEqual(node_by_id[target]["kind"], "agent")
        self.assertIn(target, ho.Plan(sd).downstream(gate))
        self.assertEqual(ho.check_plan(sd, self.dir)[0], [])
        bad = copy.deepcopy(sd)
        bad["gates"][0]["questions"][0]["bindings"][0]["targetId"] = sd["entryNodeId"]
        errors = ho.check_plan(bad, self.dir)[0]
        self.assertTrue(any("after this gate" in e or "ScenarioRunner" in e for e in errors), errors)
        project = self.dir / "project"
        project.mkdir(exist_ok=True)
        run = self.dir / ("run-" + gate)
        ho.new_run(path, project, run, test_agents=True, start_now=True)
        self.assertEqual(ho.Controller(run, wait=False).run(), "WAITING_FOR_MAIN")
        plan, state = ho.load_run(run)
        item = next(q for q in ho.view(plan, state, run)["forMain"] if q.get("gate") == gate)
        self.assertEqual(item["starts"], starts)
        ctl = ho.Controller(run)
        ctl.plan, ctl.st = plan, state
        ctl.air_info = {"controller": "hoghm-test", "mainChat": {"chat": "main"}}
        from unittest.mock import MagicMock
        ctl.relay = MagicMock()
        ctl.tell_main()
        text = ctl.relay.send.call_args.args[1]
        self.assertIn("- CONTINUE: %s\n" % ("'%s' starts." % starts[0] if starts else "The run is done then."), text)
        self.assertIn("If the user says no, use AGAIN or STOP, not CONTINUE.", text)
        ho.send(run, "GATE", {"gate": gate, "round": state["gates"][gate]["round"], "action": "RESUME", "words": "yes",
                               "messageId": "test", "answers": {}, "redo": []})
        self.assertEqual(ho.Controller(run, wait=False).run(), "DONE")
        self.assertEqual(ho.load_run(run)[1]["gates"][gate]["answer"]["words"], "yes")
        return sd

    def test_gate_before_command_to_done(self):
        sd = self.gate_run([{"step": "ask", "title": "Approve", "ask": "May I publish?"},
                            {"step": "publish", "title": "Publish", "after": ["ask"], "run": ["{python}", "-c", "print('done')"]}], "ask", ["Publish"])
        self.assertEqual(sd["gates"][0]["injectionTargets"], ["publish"])

    def test_final_gate_to_done(self):
        sd = self.gate_run([{"step": "review", "title": "Review", "task": "Review."},
                            {"step": "ask", "title": "Last look", "after": ["review"], "ask": "Are we done?"}], "ask", [])
        self.assertEqual(sd["gates"][0]["injectionTargets"], sd["terminalNodeIds"])

    def test_gate_target_join_and_starts_through_join(self):
        p = sample()
        p["steps"] = [{"step": "ask", "title": "Approve", "ask": "Continue?"},
                      {"step": "other", "title": "Other", "run": ["{python}", "-c", "pass"]},
                      {"step": "publish", "title": "Publish", "after": ["ask", "other"], "run": ["{python}", "-c", "pass"]}]
        sd = json.loads(self.make(p).read_text(encoding="utf-8"))
        plan = ho.Plan(sd)
        target = sd["gates"][0]["injectionTargets"][0]
        self.assertEqual(plan.nodes[target]["kind"], "fan-in")
        self.assertEqual(ho.gate_starts(plan, "ask"), ["Publish"])
        self.assertEqual(ho.check_plan(sd, self.dir)[0], [])

    def test_checker_if_available(self):
        sd = json.loads(self.make(sample()).read_text(encoding="utf-8"))
        result = ho.scenario_runner_errors(sd)
        if result is None:
            self.skipTest("ScenarioRunner checker needs jsonschema on this Python")
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()