"""Every new run waits for the user's review: what is shown, that nothing works before the OK, and a plan in the place of another one.
    python3 -B -m unittest tests.test_start"""
import json, os, sys, threading, unittest
from pathlib import Path
from unittest import mock

import agent_flow as af
import hoghm as ho
import hoghm_make as maker
from tests.test_hoghm import Base, Build
from tests.test_parts import SERVER

PY = sys.executable
SHORT = {"name": "shop", "title": "Check the shop", "agents": {"w": {"agent": "codex", "model": "gpt-6.1-terra", "effort": "low", "where": "direct"}, "judge": {"agent": "claude", "model": "opus", "effort": "low"}},
         "steps": [{"step": "look", "title": "Look at it", "agent": "w", "task": "Read shop.py.\n\nList the mistakes."},
                   {"step": "choose", "title": "You choose", "after": ["look"], "ask": "Which ones?"},
                   {"step": "fix", "title": "Fix them", "after": ["choose"], "agent": "w", "task": "Fix them."},
                   {"step": "tests", "title": "Tests pass", "after": ["fix"], "run": ["{python}", "-m", "unittest"], "back": {"to": ["fix"], "atMost": 2}},
                   {"step": "review", "title": "Look again", "after": ["tests"], "agent": "judge", "task": "Judge it."}]}


class Start(Base):
    def setUp(self):
        super().setUp()
        (self.project / "server.py").write_text("open('server was here', 'w').close()\n" + SERVER, encoding="utf-8")

    def plan(self, mcp="server.py"):
        """A command, an agent and a tool server: each leaves a file when it has worked."""
        b = Build().check("first", [], "open('command was here', 'w').close()").agent("a", ["first"], 'write "%s" x' % (self.project / "agent was here"))
        b.sd["roles"][0]["policyRef"] = "agents.w"
        b.sd["policies"].update(agents={"w": {}}, mcp={"good": {"command": ["{python}", "{project}/" + mcp]}})
        b.sd["policies"]["with"] = {"a": {"mcp": ["good"]}}
        return b

    def traces(self):
        return sorted(f.name for f in self.project.glob("* was here"))

    def run_it(self, b, *more):
        return self.cli("run", self.save(b), "--project", self.project, "--run-dir", self.rd, "--no-wait", *more)

    def ok(self, word="approve"):
        return self.cli(word, self.rd, "--words", "fine", "--message-id", "x")

    def made(self, short, name="plan"):
        f = self.d / name / "short.json"
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(short), encoding="utf-8")
        return maker.make(f, ho.check_plan)[0]


class JustEnding(Start):
    def test_an_ok_while_the_controller_ends(self):
        """The program that made the run is just ending: the OK is not taken for heard."""
        self.assertEqual(self.run_it(self.plan()).returncode, 0)
        lock = self.rd / "controller.json"
        lock.write_text(json.dumps({"os": os.name, "pid": os.getpid(), "ident": af.proc_identity(os.getpid()), "id": "x"}))
        threading.Timer(1.5, lock.unlink).start()
        self.assertIn("No controller is working on this run now", self.ok().stdout)
        self.assertEqual(self.cli("resume", self.rd, "--no-wait").returncode, 0)
        self.assertTrue(self.ev("plan-approved"))


class Waits(Start):
    def test_nothing_works_before_the_ok(self):
        r = self.run_it(self.plan())
        self.assertEqual((r.returncode, self.traces()), (0, []), r.stderr)
        self.assertEqual(set(self.states().values()), {"WAITING"})
        self.assertIn("waits for your OK. Nothing has started", r.stdout)
        self.assertIn('approve %s --words yes' % self.rd, r.stdout)
        self.assertEqual([(x["status"], x["statusWord"], x["forMain"]) for x in [af.read_json(self.rd / "view.json")] for x in [dict(x, forMain=len(x["forMain"]))]], [("WAITING_FOR_MAIN", "waits for your OK", 1)])
        self.assertEqual(self.cli("resume", self.rd, "--no-wait").returncode, 0)  # stopped and continued: it still waits
        self.assertEqual((set(self.states().values()), self.traces()), ({"WAITING"}, []))
        self.assertIn("at: resume", self.ok().stdout)
        self.assertEqual(self.cli("resume", self.rd, "--no-wait").returncode, 0)
        self.assertEqual((self.st()["over"], self.traces()), ("DONE", ["agent was here", "command was here", "server was here"]))
        self.assertIn("not waiting", self.ok().stderr)

    def test_a_controller_that_lives_takes_the_ok(self):
        p = self.cli("run", self.save(self.plan()), "--project", self.project, "--run-dir", self.rd, bg=True)
        self.wait_for(lambda: self.ev("controller-started"))
        self.cli("stop", self.rd)
        self.assertIn("waits for your OK", p.communicate(timeout=30)[0])
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: len(self.ev("controller-started")) == 2)
        self.assertEqual((ho.status_of(self.st()), self.traces()), ("WAITING_FOR_MAIN", []))
        self.assertEqual(self.ok().stdout.strip(), "Saved.")
        self.wait_for(lambda: self.st()["over"])
        p.communicate(timeout=30)
        self.assertEqual(len(self.traces()), 3)

    def test_a_script_and_an_old_run_start_at_once(self):
        self.assertEqual(self.run_it(self.plan(), "--start-now").returncode, 0)
        self.assertEqual(len(self.traces()), 3)
        self.rd = self.d / "old"  # of 0.5.1: nobody had asked for a review
        self.new(self.plan(), start_now=False)
        f = self.rd / "events.jsonl"
        e = json.loads(f.read_text(encoding="utf-8"))
        f.write_text(json.dumps({k: v for k, v in e.items() if k not in ("review", "changed")}) + "\n", encoding="utf-8")
        self.assertEqual(self.go(), "DONE")

    def test_the_trial_of_an_older_keeper(self):
        """The keeper of 0.5.1 tries a new version with a run of its own and knows no --start-now."""
        p = self.d / "hoghm-trial-x" / "project"
        p.mkdir(parents=True)
        r = self.cli("run", self.save(Build().check("one", [], "print(1)")), "--project", p, "--run-dir", self.rd, "--no-wait")
        self.assertEqual((r.returncode, self.st()["over"]), (0, "DONE"), r.stderr)

    def test_the_demo_waits_too(self):
        r = self.cli("demo", "--home", self.d / "h", "--test-agents", bg=True)
        run = self.wait_for(lambda: [x for x in (self.d / "h").glob("demo/*/project/.hoghm/*") if ho.lock_owner(x) == "alive" and (x / "view.json").is_file()])[0]
        v = af.read_json(run / "view.json")
        self.assertEqual((v["statusWord"], v["forMain"][0]["costs"]), ("waits for your OK", "No account is used: test agents play the work."))
        ho.send(run, "CTRL", {"command": "stop"})
        r.communicate(timeout=30)

    def test_put_away(self):
        self.run_it(self.plan())
        self.assertEqual((self.ok("decline").stdout.strip(), self.st()["over"], self.traces(), ho.lock_owner(self.rd)), ("Saved.", "ENDED_BY_MAIN", [], "gone"))
        self.assertEqual(af.read_json(self.rd / "view.json")["forMain"], [])
        self.assertIn("not waiting", self.ok().stderr)


class Servers(Start):
    def test_a_server_that_does_not_work_fails_its_step_after_the_ok(self):
        (self.project / "bad.py").write_text("raise SystemExit('no luck')", encoding="utf-8")
        self.new(self.plan("bad.py"))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual((self.states()["first"], self.states()["a"], self.traces()), ("DONE", "FAILED", ["command was here"]))  # the other step doesn't need it
        item = af.read_json(self.rd / "view.json")["forMain"][0]
        self.assertEqual((item["failed"], item["attempts"]), ("a", 1))
        self.assertIn("the tool server 'good' does not work: ", item["error"])
        self.assertIn("no luck", (self.rd / "logs" / "a-1.log").read_text(encoding="utf-8"))
        self.cli("retry", self.rd, "a")
        self.assertEqual((self.go(), self.st()["nodes"]["a"]["attempt"]), ("WAITING_FOR_MAIN", 2))
        (self.project / "bad.py").write_text(SERVER, encoding="utf-8")
        self.cli("retry", self.rd, "a")
        self.assertEqual((self.go(), self.st()["nodes"]["a"]["attempt"]), ("DONE", 3))

    def test_repaired_while_the_controller_works(self):
        (self.project / "bad.py").write_text("raise SystemExit('no luck')", encoding="utf-8")
        self.new(self.plan("bad.py"))
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: self.states()["a"] == "FAILED")
        (self.project / "bad.py").write_text(SERVER, encoding="utf-8")
        self.cli("retry", self.rd, "a")
        self.wait_for(lambda: self.st()["over"] == "DONE")
        p.communicate(timeout=30)


class Review(Start):
    def item(self):
        return ho.open_questions(*ho.load_run(self.rd), self.rd)[0]

    def test_what_is_shown(self):
        ho.new_run(self.made(SHORT), self.project, self.rd)
        x = self.item()
        self.assertEqual([(s["step"], s["after"], s["by"]) for s in x["steps"]], [("look", [], "codex gpt-6.1-terra low"), ("choose", ["look"], "you decide"), ("fix", ["choose"], "codex gpt-6.1-terra low"), ("tests", ["fix"], "a command"), ("review", ["tests"], "claude opus low")])
        self.assertEqual([s["task"] for s in x["steps"]], ["Read shop.py.\n\nList the mistakes.", "Which ones?", "Fix them.", "python -m unittest", "Judge it."])
        self.assertEqual([s["back"] for s in x["steps"]], [None, None, None, "Goes back to 'Fix them' until 'Tests pass' says PASS, at most 2 times; then you decide.", None])
        self.assertEqual((x["plan"], x["title"], x["decides"], x["changed"]), (True, "Check the shop", ["You choose"], []))
        self.assertEqual(x["costs"], "Your accounts are used: Codex (gpt-6.1-terra low) in 2 steps, Claude (opus low) in 1 step. Steps that repeat use them again.")
        self.assertEqual([e["answer"] for e in x["effects"]], ["Start", "Discard", "Change it with Main"])
        self.assertEqual(x["effects"][0]["text"], "'Look at it' starts.")

    def test_no_account(self):
        ho.new_run(self.made(SHORT), self.project, self.rd, test_agents=True)
        self.assertEqual((self.item()["costs"], self.item()["steps"][0]["by"]), ("No account is used: test agents play the work.", "test agent"))
        self.rd = self.d / "two"
        self.new(Build().check("one", [], "print(1)"), start_now=False)
        self.assertEqual(self.item()["costs"], "No agent works in this plan, so no account is used.")

    def test_a_condition(self):
        s = json.loads(json.dumps(SHORT))
        s["steps"][4]["when"] = "tests is PASS"
        ho.new_run(self.made(s), self.project, self.rd)
        self.assertEqual(self.item()["steps"][4]["onlyIf"], "tests is PASS")


class Instead(Start):
    def test_another_plan_in_its_place(self):
        old = ho.new_run(self.made(SHORT), self.project, self.rd)
        s = json.loads(json.dumps(SHORT))
        s["title"] = "Check the whole shop"
        s["steps"][0]["task"] = "Read everything."
        s["steps"][2].update(agent="judge", title="Repair them")
        s["steps"][3]["back"]["atMost"] = 5
        s["steps"][4:] = [{"step": "last", "title": "The last word", "after": ["tests"], "ask": "Fine?"}]
        r = self.cli("run", self.made(s, "other"), "--project", self.project, "--run-dir", self.d / "new", "--instead", old, "--no-wait")
        self.assertEqual(r.returncode, 0, r.stderr)
        changed = ["The plan: title: Check the shop -> Check the whole shop", "New step 'The last word' (you decide)", "Step 'Look again' is gone", "'Look at it': another task",
                   "'Repair them': title: Fix them -> Repair them; who does it: codex gpt-6.1-terra low -> claude opus low",
                   "'Tests pass': goes back: to fix until tests is PASS, at most 2 -> to fix until tests is PASS, at most 5"]
        self.assertEqual(ho.open_questions(*ho.load_run(self.d / "new"), self.d / "new")[0]["changed"], changed)
        self.assertIn("Different from the plan before:\n- The plan: title", r.stdout)
        self.assertEqual((self.st()["over"], self.st()["replacedBy"], ho.lock_owner(old)), ("ENDED_BY_MAIN", "new", "gone"))
        self.assertTrue((old / "hidden").is_file())
        self.rd = self.d / "new"
        self.assertEqual(ho.status_of(self.st()), "WAITING_FOR_MAIN")

    def test_the_same_plan(self):
        old = ho.new_run(self.made(SHORT), self.project, self.rd)
        new = ho.new_run(self.made(SHORT), self.project, self.d / "new", instead=old)
        self.assertEqual(ho.load_run(new)[1]["changed"], ["Nothing is different."])

    def test_its_controller_lives(self):
        p = self.cli("run", self.save(self.plan()), "--project", self.project, "--run-dir", self.rd, bg=True)
        self.wait_for(lambda: self.ev("controller-started"))
        ho.new_run(self.save(self.plan()), self.project, self.d / "new", instead=self.rd)
        p.communicate(timeout=30)
        self.assertEqual((self.st()["over"], self.traces()), ("ENDED_BY_MAIN", []))

    def test_not_for_a_run_that_has_started(self):
        self.new(self.plan())
        with self.assertRaisesRegex(ho.Problem, "has started already"):
            ho.new_run(self.save(self.plan()), self.project, self.d / "new", instead=self.rd)
        self.assertFalse((self.d / "new").exists())
        self.assertFalse((self.rd / "hidden").exists())


if __name__ == "__main__":
    unittest.main()
