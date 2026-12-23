"""Loops, conditions, tool servers, export and import. All without a model."""
import json, os, shutil, subprocess, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import PY, ROOT, TMP, Base, Build, Survive, af, ho  # noqa: E402
import hoghm_bus as bus  # noqa: E402
import hoghm_flow as flow  # noqa: E402
import hoghm_make as maker  # noqa: E402


def loop(b, n, after, to, until, most=3, gate=True):
    """A loop step: back to 'to' until the condition holds, at most 'most' times."""
    kw = {}
    if gate:
        b.sd["gates"].append({"gateId": n, "allowedControlActions": ["RESUME", "REWORK", "STOP"], "injectionTargets": list(to)})
        kw["gateRef"] = n
    b.node(n, "loop", after, loop={"maxIterations": most + 1, "stopCondition": until}, **kw)
    for t in to:
        b.sd["edges"].append({"edgeId": "e%d" % (len(b.sd["edges"]) + 1), "from": n, "to": t, "type": "loop-back", "condition": "not yet"})
    return b


def says(b, **words):
    b.sd["policies"].setdefault("outcomes", {}).update(words)
    return b


COUNT = "import pathlib,sys\np=pathlib.Path('count.txt')\nn=int(p.read_text()) if p.exists() else 0\np.write_text(str(n+1))\nprint('round',n+1)\nsys.exit(0 if n+1>=%d else 1)"


def repeat(good_at, most=3, **kw):
    """work -> check (a command that is fine at the n-th time) -> loop -> after"""
    b = Build().agent("work").check("check", ["work"], COUNT % good_at)
    return says(loop(b, "again", ["check"], ["work"], "check is PASS", most, **kw).agent("after", ["again"]), check=["PASS", "FAIL"])


def way(word):
    """assess says a word -> small or big -> both end in report"""
    b = Build().node("start", "fan-out").agent("assess", ["start"], 'lines "{{out:assess}}" %s | because' % word, write=False)
    b.agent("small", ["assess"], condition="assess is small").agent("big", ["assess"], condition="assess is big").agent("big2", ["big"])
    b.node("join", "fan-in", ["small", "big2"]).agent("report", ["join"], inputs=[{"name": x, "sourceType": "node-output", "sourceRef": x} for x in ("small", "big2")])
    return says(b, assess=["small", "big"])


# ScenarioRunner's checker needs the package jsonschema; without it (Windows) a plan gets this one note
OWN_ONLY = ho.check_plan(Build().agent("a").whole().sd, ROOT, ROOT)[1]

class OwnWords(Base):
    def decide(self, code):
        """A command chooses the way with its own words."""
        b = Build().check("compass", [], code)
        for n, word in (("north", "north"), ("south", "south")):
            b.agent(n, ["compass"], condition="compass is " + word, inputs=[])
        self.new(says(b.node("join", "fan-in", ["north", "south"]), compass=["north", "south"]))
        return self.go()

    def test_both_words(self):
        self.assertEqual(self.decide("print('north')"), "DONE")
        self.assertEqual((self.states()["north"], self.states()["south"]), ("DONE", "SKIPPED"))

    def test_second_word(self):
        self.assertEqual(self.decide("import sys; print('sum 7'); print('South'); sys.exit(1)"), "DONE")
        self.assertEqual((self.states()["north"], self.states()["south"]), ("SKIPPED", "DONE"))

    def test_a_crash_is_no_decision(self):
        self.assertEqual(self.decide("import there_is_no_such_module"), "WAITING_FOR_MAIN")
        x = self.st()["nodes"]["compass"]
        self.assertEqual((x["state"], self.states()["south"]), ("FAILED", "WAITING"))
        self.assertIn("exit code 1, but the last line of its output is not 'south'", x["error"])
        self.assertIn("there_is_no_such_module", x["error"])


class Conditions(unittest.TestCase):
    def test_reading(self):
        self.assertEqual(flow.parse_condition('a is PASS'), [("a", False, ["PASS"])])
        self.assertEqual(flow.parse_condition('a-1 is ["PASS", "Fix all and go"] and b.c is not big '), [("a-1", False, ["PASS", "Fix all and go"]), ("b.c", True, ["big"])])
        self.assertEqual(flow.condition_text('a is ["PASS","WARN"] and b is not x'), "a is PASS or WARN and b is not x")
        for bad in ("", "a", "a is", "a is PASS or", "a == 1", "a is []", 'a is ["x"', "a is x and", "a is x b is y", "__import__('os') is x", "a is [1]"):
            with self.assertRaises(ValueError, msg=bad):
                flow.parse_condition(bad)

    def test_trailing_conjunction_is_incomplete(self):
        for text in ("a is PASS and ", "a is PASS and   ", "a is [\"PASS\"] and "):
            with self.assertRaises(ValueError):
                flow.parse_condition(text)

    def test_holds(self):
        st = {"nodes": {"a": {"outcome": "PASS"}, "b": {"outcome": None}}}
        for text, want in (("a is PASS", True), ("a is not PASS", False), ('a is ["X","PASS"]', True), ("a is X", False), ("b is X", False), ("b is not X", False), ("a is PASS and b is X", False)):
            self.assertEqual(ho.holds(text, st), want, text)


class Refused(Base):
    def refuse(self, b, text):
        errs, _ = ho.check_plan(json.loads(self.save(b).read_text()), self.d / "plan", self.project)
        self.assertTrue([e for e in errs if text in e], "%s: %s" % (text, errs))

    def test_step_cannot_condition_on_itself(self):
        b = says(Build().check("a", [], "0", condition="a is PASS"), a=["PASS", "FAIL"])
        self.refuse(b, "does not come before it")

    def test_configured_malformed_server_is_refused(self):
        b = Build().agent("a", role="helped")
        b.sd["roles"].append({"roleId": "helped", "kind": "agent-cli", "adapter": "fake", "policyRef": "agents.helped"})
        b.sd["policies"].update(agents={"helped": {"mcp": ["x"]}}, mcp={"x": "bad"})
        self.refuse(b, "policies.mcp.x needs either")

    def test_loops(self):
        ok = repeat(1)
        self.assertEqual(ho.check_plan(json.loads(self.save(ok).read_text()), self.d / "plan", self.project), ([], OWN_ONLY))
        self.refuse(repeat(1, most=0), "maxIterations must be a whole number from 2")
        b = repeat(1); b.sd["nodes"][2]["loop"]["stopCondition"] = "check is fine"
        self.refuse(b, "never ends with fine")
        b = repeat(1); b.sd["nodes"][2]["loop"]["stopCondition"] = "after is PASS"
        self.refuse(b, "does not come before it")
        b = repeat(1); b.sd["nodes"][2]["loop"]["stopCondition"] = "the check passes"
        self.refuse(b, "can't read the condition")
        b = repeat(1).whole(); b.sd["edges"] = [e for e in b.sd["edges"] if e["type"] != "loop-back"]
        self.refuse(b, "has no loop-back edge")
        b = repeat(1); next(e for e in b.sd["edges"] if e["type"] == "loop-back")["to"] = "after"
        self.refuse(b, "not a working step before it")
        b = repeat(1); del b.sd["policies"]["outcomes"]
        self.refuse(b, "has no outcome to ask about")
        b = Build().agent("a").agent("b", ["a"]).whole()
        b.sd["edges"].append({"edgeId": "x", "from": "b", "to": "a", "type": "loop-back", "condition": "c"})
        self.refuse(b, "only a step of the kind 'loop' can go back")

    def test_outcomes_and_servers(self):
        b = says(Build().agent("a"), a=["yes"]); self.refuse(b, "at least two different words")
        b = says(Build().agent("a"), a=["two words", "x"]); self.refuse(b, "at least two different words")
        b = says(Build().agent("a"), nobody=["x", "y"]); self.refuse(b, "not a working step")
        b = says(Build().check("a", [], "0"), a=["x"]); self.refuse(b, "at least two different words")
        for x, why in (({"command": "npx"}, "must be a list"), ({}, "needs either"), ({"url": "file:///x"}, "must start with http"), ({"command": ["x"], "env": {"KEY": "secret"}}, "NAMES of environment"),
                       ({"command": ["x"], "env": ["KEY=secret"]}, "NAMES of environment"), ({"command": ["x"], "password": "1"}, "needs either")):
            b = Build().agent("a"); b.sd["policies"]["mcp"] = {"docs": x}
            self.refuse(b, why)
        b = Build().agent("a"); b.sd["policies"]["mcp"] = {"flow": {"command": ["x"]}}; self.refuse(b, "not a usable name")


class Ways(Base):
    def test_only_one_way_is_taken(self):
        for word, want in (("small", {"small": "DONE", "big": "SKIPPED", "big2": "SKIPPED"}), ("big", {"small": "SKIPPED", "big": "DONE", "big2": "DONE"})):
            shutil.rmtree(self.rd, ignore_errors=True)
            self.new(way(word))
            self.assertEqual(self.go(), "DONE")
            states = self.states()
            self.assertEqual({k: states[k] for k in want}, want)
            self.assertEqual((states["join"], states["report"]), ("DONE", "DONE"))
            text = (self.rd / "logs" / "report-1.prompt.md").read_text()
            self.assertIn("was skipped", text)
            self.assertEqual(self.st()["nodes"]["assess"]["outcome"], word)

    def test_a_wrong_word_fails_the_step(self):
        b = way("maybe"); self.new(b)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertIn("must be one of these words: small, big", self.st()["nodes"]["assess"]["error"])

    def test_edge_condition_and_gate_choice(self):
        for choice, states in (("Fix all", ("DONE", "SKIPPED")), ("Nothing", ("SKIPPED", "DONE"))):
            shutil.rmtree(self.rd, ignore_errors=True)
            b = Build().agent("look").gate("ask", ["look"], "fix", "choice", choices=["Fix all", "Nothing"]).agent("fix", ["ask"]).agent("note", ["ask"])
            for e in b.sd["edges"]:
                if e["from"] == "ask":
                    e.update(type="branch", condition='ask is ["%s"]' % ("Fix all" if e["to"] == "fix" else "Nothing"))
            self.new(b)
            self.assertEqual(self.go(), "WAITING_FOR_MAIN")
            self.answer(answers={"q-ask": choice})
            self.assertEqual(self.go(), "DONE")
            self.assertEqual((self.states()["fix"], self.states()["note"]), states)


class Loops(Base):
    def test_goes_back_until_it_is_right(self):
        self.new(repeat(3))
        self.assertEqual(self.go(), "DONE")
        self.assertEqual([e["round"] for e in self.ev("loop-back")], [1, 2])
        st = self.st()
        self.assertEqual((st["nodes"]["work"]["attempt"], st["nodes"]["check"]["attempt"], st["nodes"]["after"]["attempt"]), (3, 3, 1))
        self.assertEqual(st["nodes"]["again"]["rounds"], 2)
        text = (self.rd / "logs" / "work-2.prompt.md").read_text()
        self.assertIn("round 2 of at most 4", text)
        self.assertIn("check-1.out.txt", text)
        self.assertTrue((self.rd / "old" / "work-1" / "work.txt").is_file(), "the earlier result is kept")

    def test_first_time_right(self):
        self.new(repeat(1))
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.ev("loop-back"), [])

    def test_then_main_decides(self):
        self.new(repeat(99))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(len(self.ev("loop-back")), 3)
        plan, st = ho.load_run(self.rd)
        q = ho.open_questions(plan, st)[0]
        self.assertIn("'Title check' says FAIL after 3 more rounds", q["title"])
        self.answer("again", "REWORK", "try the other way")  # up to three more rounds
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(len(self.ev("loop-back")), 6)
        text = (self.rd / "logs" / "work-5.prompt.md").read_text()
        self.assertIn("try the other way", text)
        self.assertIn("check-4.out.txt", text)
        self.assertNotIn("What Main said earlier", text)
        self.assertIn("What Main said earlier, when work before or in this step was sent back. It counts more than the task above:\n- try the other way",
                      (self.rd / "logs" / "work-6.prompt.md").read_text(), "still known in the next round")
        self.answer("again", "RESUME", "leave it")
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.states()["after"], "DONE")

    def test_stop_at_the_end_of_the_rounds(self):
        self.new(repeat(99, most=1))
        self.go()
        self.answer("again", "STOP", "enough")
        self.assertEqual(self.go(), "ENDED_BY_MAIN")

    def test_without_a_gate_the_loop_fails(self):
        self.new(repeat(99, most=1, gate=False))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertIn("after 1 more rounds still", self.st()["nodes"]["again"]["error"])

    def test_trouble_around_it_is_not_a_round(self):
        """A check that can't run is a failed step for Main, not a verdict about the work."""
        b = repeat(1)
        b.sd["tools"][0]["command"] = ["/no/such/program"]
        self.new(b)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.ev("loop-back"), [])
        self.assertEqual(self.states()["check"], "FAILED")

    def test_parallel_branches_in_a_loop(self):
        b = Build(parallel=3).node("split", "fan-out").agent("a", ["split"]).agent("b", ["split"]).agent("c", ["split"]).node("join", "fan-in", ["a", "b", "c"]).check("check", ["join"], COUNT % 2)
        says(loop(b, "again", ["check"], ["a", "b"], "check is PASS").node("end", "terminal", ["again"]), check=["PASS", "FAIL"])
        self.new(b)
        self.assertEqual(self.go(), "DONE")
        self.assertEqual({n: self.st()["nodes"][n]["attempt"] for n in "abc"}, {"a": 2, "b": 2, "c": 1})

    def test_loop_in_a_loop(self):
        """The inner rounds start from zero in each outer round."""
        inner = "import pathlib,sys\np=pathlib.Path('i.txt')\nn=int(p.read_text()) if p.exists() else 0\np.write_text(str(n+1))\nsys.exit(n%2==0)"
        b = Build().agent("plan").agent("work", ["plan"]).check("test", ["work"], inner)
        loop(b, "small-loop", ["test"], ["work"], "test is PASS", 1).check("review", ["small-loop"], COUNT % 3)
        says(loop(b, "big-loop", ["review"], ["plan"], "review is PASS", 2).node("end", "terminal", ["big-loop"]), test=["PASS", "FAIL"], review=["PASS", "FAIL"])
        self.new(b)
        self.assertEqual(self.go(), "DONE")
        self.assertEqual([(e["node"], e["round"]) for e in self.ev("loop-back")], [("small-loop", 1), ("big-loop", 1), ("small-loop", 1), ("big-loop", 2), ("small-loop", 1)])

    def test_main_inside_a_loop_does_not_start_the_count_again(self):
        """Main sends work back at a gate inside the loop: the loop still goes back at most as often as the plan says."""
        b = Build().agent("plan").agent("work", ["plan"]).gate("ask", ["work"], "more").agent("more", ["ask"]).check("check", ["more"], COUNT % 99)
        self.new(says(loop(b, "again", ["check"], ["plan"], "check is PASS", 2).node("end", "terminal", ["again"]), check=["PASS", "FAIL"]))
        for action in ("RESUME", "REWORK", "RESUME", "REWORK", "RESUME"):
            self.assertEqual(self.go(), "WAITING_FOR_MAIN")
            self.answer("ask", action)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual([e["round"] for e in self.ev("loop-back")], [1, 2])
        self.assertEqual(self.states()["again"], "OPEN")
        self.answer("again", "REWORK", "two more")  # at the loop itself Main allows new rounds
        self.go()
        self.assertEqual(self.st()["nodes"]["again"]["rounds"], 0)

    def test_the_checking_agent_hears_what_main_said(self):
        b = Build().agent("plan").agent("work", ["plan"]).gate("ask", ["work"], "judge").agent("judge", ["ask"], 'lines "{{out:judge}}" PASS | fine', write=False).agent("other", ["plan"])
        self.new(says(b.node("end", "terminal", ["judge", "other"]), judge=["PASS", "REWORK"]))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.answer("ask", "REWORK", "keep the old name")
        self.go(); self.answer("ask", "RESUME", "fine"); self.assertEqual(self.go(), "DONE")
        logs = self.rd / "logs"
        self.assertIn("\n- keep the old name", (logs / "judge-1.prompt.md").read_text())
        self.assertIn("Main asks you to do this step again: keep the old name", (logs / "work-2.prompt.md").read_text())
        self.assertNotIn("keep the old name", (logs / "other-1.prompt.md").read_text())

    def test_picture_and_data(self):
        b = repeat(2); self.new(b); self.go()
        page = (self.rd / "flow.html").read_text()
        self.assertEqual(page.count('class="line back"'), 1)
        self.assertIn("back until check is PASS, at most 3 times", page)
        v = json.loads((self.rd / "view.json").read_text())
        self.assertEqual(v["loops"], [{"from": "again", "to": ["work"], "until": "check is PASS", "atMost": 3}])
        step = next(x for x in v["steps"] if x["step"] == "again")
        self.assertEqual((step["wentBack"], step["atMost"]), (1, 3))
        self.assertNotIn(["again", "work"], v["edges"])
        self.assertEqual([(x["from"], x["to"], len(x["points"])) for x in v["lines"] if x["back"]], [("again", "work", 4)])
        self.assertEqual(sorted([x["from"], x["to"]] for x in v["lines"] if not x["back"]), sorted(v["edges"]))
        self.assertEqual([x["text"] for x in v["labels"]], ["back until check is PASS, at most 3 times"])
        self.assertEqual([x["step"] for x in v["labels"]], [x["step"] for x in v["steps"] if x["kind"] == "loop"])
        self.assertTrue(all(0 <= x <= v["width"] and 0 <= y <= v["height"] for line in v["lines"] for x, y in line["points"]))


class LoopsSurvive(Survive):
    """Kill the controller after every single event of a run with a loop and a way not taken: the end is always the same."""
    test_many_crashes_in_one_run = test_killed_controller_leaves_no_agent = test_stop_and_resume = test_pause = test_one_controller_only = None
    test_lock_of_another_program_with_the_same_number = test_other_system = test_damage_is_noticed = test_plan_copy = None

    def test_crash_after_every_event(self):
        # right in the second round; the run's own record says which round it is, so a repeated check says the same
        test = "import pathlib,sys;sys.exit(0 if '\"loop-back\"' in pathlib.Path(sys.argv[1],'events.jsonl').read_text() else 1)"
        for how in ("whole", "half"):
            n = 0
            while True:
                n += 1
                shutil.rmtree(self.rd, ignore_errors=True)
                b = Build().agent("make").check("test", ["make"], test)
                b.sd["tools"][0]["command"].append(str(self.rd))
                loop(b, "again", ["test"], ["make"], "test is PASS").agent("yes", ["again"], condition="test is PASS").agent("no", ["again"], condition="test is FAIL").node("join", "fan-in", ["yes", "no"])
                self.new(says(b, test=["PASS", "FAIL"]))
                r = self.crash(n, how)
                if r.returncode == 0:
                    break
                self.assertEqual(r.returncode, 9, r.stderr)
                for _ in range(5):
                    if self.go() == "DONE":
                        break
                st = self.st()
                self.assertEqual({k: st["nodes"][k]["state"] for k in ("again", "yes", "no", "join")}, {"again": "DONE", "yes": "DONE", "no": "SKIPPED", "join": "DONE"}, "event %d %s" % (n, how))
                self.assertEqual(st["nodes"]["again"]["rounds"], 1)
                self.assertEqual(len(self.ev("run-done")), 1)
            self.assertGreater(n, 12)


class RoundsSurvive(Base):
    """Kill the controller after every single event of a run whose agents talk, need a reminder and go back once: no round hears the one before."""
    crash = Survive.crash

    def test_crash_after_every_event(self):
        test = "import pathlib,sys;sys.exit(0 if '\"loop-back\"' in pathlib.Path(sys.argv[1],'events.jsonl').read_text() else 1)"
        say = lambda kind, to, text, **kw: "tool flow_send " + json.dumps(dict(kw, type=kind, to=to, text=text))
        n = 0
        while True:
            n += 1
            shutil.rmtree(self.rd, ignore_errors=True)
            b = Build().node("split", "fan-out").agent("a", ["split"], "sleep 0.3", "later later " + say("ANSWER", "b", "the game is over"), "later later write {{out:a}} x", write=False)
            b.agent("b", ["split"], say("QUESTION", "a", "Tell me when", blocking=True), "refused :: write {{out:b}} x", "later write {{out:b}} x", write=False)
            b.node("join", "fan-in", ["a", "b"]).check("test", ["join"], test)
            b.sd["tools"][0]["command"].append(str(self.rd))
            self.new(says(loop(b, "again", ["test"], ["a", "b"], "test is PASS").node("end", "terminal", ["again"]), test=["PASS", "FAIL"]))
            r = self.crash(n, "whole")
            for _ in range(5):
                if r.returncode == 0 or self.go() == "DONE":
                    break
            self.assertEqual(set(self.states().values()), {"DONE"}, "event %d" % n)
            self.assertEqual((len(self.ev("loop-back")), self.ev("node-failed")), (1, []), "event %d: a reminder must not cost an attempt" % n)
            self.assertTrue(any(e.get("reminder") for e in self.ev("node-turn")))
            self.assertEqual(af.read_json(self.rd / "state.json"), dict(self.st(), status="DONE"), "event %d" % n)
            back = self.ev("loop-back")[0]["seq"]
            for x in "ab":
                first = next(e for e in self.ev("node-started") if e["node"] == x and e["seq"] > back)
                text = (self.rd / "logs" / ("%s-%d.prompt.md" % (x, first["attempt"]))).read_text()
                self.assertNotIn("Messages of this step so far", text, "event %d" % n)
            if r.returncode == 0:
                break
            self.assertEqual(r.returncode, 9, r.stderr)
        self.assertGreater(n, 35)


class Short(Base):
    PLAN = {"name": "fix-loop", "title": "Fix until the tests pass", "parallel": 2, "mcp": {"docs": {"command": ["{python}", "x.py"], "env": ["DOCS_KEY"]}},
            "agents": {"worker": {"agent": "codex", "where": "direct", "mcp": ["docs"]}},
            "steps": [{"step": "assess", "title": "How big?", "task": "Look.", "says": ["small", "big"]},
                      {"step": "design", "title": "Design", "after": ["assess"], "when": "assess is big", "task": "Design."},
                      {"step": "fix", "title": "Fix", "after": ["assess", "design"], "task": "Fix."},
                      {"step": "docs", "title": "Docs", "after": ["assess"], "task": "Docs."},
                      {"step": "tests", "title": "Tests", "after": ["fix"], "run": ["{python}", "-c", "pass"], "back": {"to": ["fix"], "atMost": 2}},
                      {"step": "judge", "title": "Judge", "after": ["tests", "docs"], "task": "Judge.", "back": {"to": ["fix", "docs"]}},
                      {"step": "end", "title": "Report", "after": ["judge"], "task": "Report."}]}

    def short(self, change=None):
        p = json.loads(json.dumps(self.PLAN))
        if change:
            change(p)
        (self.d / "s").mkdir(exist_ok=True)
        f = self.d / "s" / "short.json"
        f.write_text(json.dumps(p))
        return f

    @unittest.skipIf(OWN_ONLY, "only ScenarioRunner's checker sees this in the full plan")
    def test_overlapping_output_paths_are_refused(self):
        for paths in (("out", "out/child.md"), ("out/child.md", "out")):
            short = {"name": "overlap", "title": "Overlap", "agents": {"worker": {"agent": "fake"}}, "steps": [
                {"step": "one", "title": "One", "task": "One", "makes": paths[0]},
                {"step": "two", "title": "Two", "task": "Two", "after": ["one"], "makes": paths[1]}]}
            self.assertTrue(any("conflicts" in e for e in maker.validate(short)))
            b, prompts, _ = maker.build(short)
            for f, words in prompts.items():
                (self.d / "plan" / f).parent.mkdir(parents=True, exist_ok=True)
                (self.d / "plan" / f).write_text(words, encoding="utf-8")
            errs, _ = ho.check_plan(b, self.d / "plan", self.project)
            self.assertTrue(any("path conflicts" in e for e in errs), errs)

    def test_make_and_dry_run(self):
        os.environ["DOCS_KEY"] = "x"
        self.addCleanup(os.environ.pop, "DOCS_KEY")
        target, _, warnings = maker.make(self.short(), ho.check_plan)
        self.assertEqual(warnings, OWN_ONLY)
        sd = json.loads(target.read_text())
        self.assertEqual(sd["policies"]["outcomes"], {"assess": ["small", "big"], "tests": ["PASS", "FAIL"], "judge": ["PASS", "REWORK"]})
        ho.new_run(target, self.project, self.rd, test_agents=True, start_now=True)
        self.assertEqual(self.go(), "DONE")
        st = self.st()
        self.assertEqual(st["nodes"]["design"]["state"], "SKIPPED")
        self.assertEqual([e["node"] for e in self.ev("loop-back")], ["hoghm-loop-judge"], "a rehearsal goes around each agent's loop once")
        self.assertEqual(st["nodes"]["docs"]["attempt"], 2)

    @unittest.skipIf(os.name == "nt", "links need special rights on Windows")
    def test_a_link_to_nowhere_is_not_followed(self):
        f = self.short()
        (f.parent / "prompts").mkdir()
        (f.parent / "prompts" / "fix.md").symlink_to(self.d / "outside.md")
        with self.assertRaises(maker.BadPlan) as e:
            maker.make(f, ho.check_plan)
        self.assertIn("was not made by Hoghm", str(e.exception))
        self.assertFalse((self.d / "outside.md").exists())

    def test_a_checker_reads_the_answer_and_the_output(self):
        p = {"name": "x", "title": "X", "agents": {"w": {"agent": "codex", "where": "direct"}},
             "steps": [{"step": "look", "title": "Look", "task": "Look."}, {"step": "choose", "title": "Choose", "after": ["look"], "ask": "Which?"},
                       {"step": "fix", "title": "Fix", "after": ["choose"], "task": "Fix."}, {"step": "tests", "title": "Tests", "after": ["fix"], "run": ["{python}", "-c", "print(1)"]},
                       {"step": "check", "title": "Check", "after": ["tests"], "reads": ["choose", "tests", "fix"], "task": "Check."}]}
        target, _, _ = maker.make(self.short(lambda q: (q.clear(), q.update(p))), ho.check_plan)
        ho.new_run(target, self.project, self.rd, test_agents=True, start_now=True)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.answer("choose", words="only number two")
        self.assertEqual(self.go(), "DONE")
        text = (self.rd / "logs" / "check-1.prompt.md").read_text()
        for want in ("Main's answer: only number two", str(self.rd / "logs" / "tests-1.out.txt"), str(self.rd / "out" / "fix.md")):
            self.assertIn(want, text)

    def test_refused(self):
        def step(p, n):
            return next(s for s in p["steps"] if s["step"] == n)
        for change, why in ((lambda p: step(p, "tests")["back"].update(to=["end"]), "must be an earlier task or run"),
                            (lambda p: step(p, "tests")["back"].update(atMost=0), "whole number from 1 to 49"),
                            (lambda p: step(p, "design").update(when="if big"), "must look like"),
                            (lambda p: step(p, "design").update(when="assess is huge"), "never ends with huge"),
                            (lambda p: step(p, "design").update(when="docs is x"), "does not come before it"),
                            (lambda p: step(p, "assess").update(says=["one"]), "at least two"),
                            (lambda p: p["agents"]["worker"].update(where="air"), "Air's settings"),
                            (lambda p: p["agents"]["worker"].update(mcp=["other"]), "no tool server 'other'"),
                            (lambda p: step(p, "fix").update(after=["tests"]), "use 'back'")):
            with self.assertRaises(maker.BadPlan) as e:
                maker.make(self.short(change), ho.check_plan)
            self.assertIn(why, str(e.exception))


class OneFile(Base):
    def test_import_rejects_prompt_named_as_destination_plan(self):
        b = Build().agent("a")
        b.sd["nodes"][0]["promptTemplate"] = "plan.scenario.json"
        plan = self.save(b)
        (plan.parent / "plan.scenario.json").write_text("the task")
        exported = ho.export_plan(plan)
        source = self.d / "export.json"
        source.write_text(json.dumps(exported))
        with self.assertRaises(ho.Problem):
            ho.import_plan(source, self.d / "copy")
        self.assertFalse((self.d / "copy").exists())

    def test_there_and_back(self):
        """Export, import in another folder, export again: the same plan, also from a run."""
        plan = self.save(repeat(2))
        one, two, three = self.d / "one.json", self.d / "two.json", self.d / "three.json"
        self.assertEqual(self.cli("export", plan, "--out", one).returncode, 0)
        r = self.cli("import", one, "--to", self.d / "copy")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("It runs these programs", r.stdout)
        self.cli("export", self.d / "copy" / "plan.scenario.json", "--out", two)
        self.assertEqual(json.loads(one.read_text()), json.loads(two.read_text()))
        ho.new_run(self.d / "copy" / "plan.scenario.json", self.project, self.rd, start_now=True)
        self.assertEqual(self.go(), "DONE")
        self.cli("export", self.rd, "--out", three)
        self.assertEqual(json.loads(one.read_text()), json.loads(three.read_text()))

    def test_refused(self):
        good = ho.export_plan(self.save(repeat(2)))
        f = self.d / "x.json"
        for change, why in ((lambda d: d.update(hoghmPlan=2), "not a plan exported"), (lambda d: d["texts"].update({"../evil.md": "x"}), "unusable name"), (lambda d: d["texts"].update({"C:\\evil.md": "x"}), "unusable name"),
                            (lambda d: d["texts"].update({"/evil.md": "x"}), "unusable name"), (lambda d: d["texts"].clear(), "refused"), (lambda d: d["plan"]["nodes"].pop(0), "refused")):
            d = json.loads(json.dumps(good))
            change(d)
            f.write_text(json.dumps(d))
            r = self.cli("import", f, "--to", self.d / "new")
            self.assertEqual(r.returncode, 2, why)
            self.assertIn(why, r.stderr)
            self.assertFalse((self.d / "new").exists())
        (self.d / "full").mkdir(); (self.d / "full" / "x").write_text("x")
        f.write_text(json.dumps(good))
        self.assertIn("not empty", self.cli("import", f, "--to", self.d / "full").stderr)


class ToolServers(Base):
    def test_programs_that_name_the_server(self):
        """Word for word what Antigravity 1.5.29 and Grok 1.0.113 send."""
        agy = lambda server, tool, **kw: dict({"name": "call_mcp_tool", "kind": "execute", "title": "MCP Tool " + tool, "rawInput": {"Arguments": {}, "ServerName": server, "ToolName": tool}}, **kw)
        grok = lambda title, **kw: dict({"kind": "other", "title": title, "rawInput": {"variant": "UseTool", "tool_name": title, "tool_input": {}}}, **kw)
        for call in (agy("flow", "flow_send"), grok("flow__flow_send")):
            self.assertTrue(bus.is_our_tool(call)); self.assertFalse(bus.is_plan_tool(call, ["board"]))
        for call in (agy("board", "start"), grok("board__start")):
            self.assertTrue(bus.is_plan_tool(call, ["board"])); self.assertFalse(bus.is_plan_tool(call, ["docs"])); self.assertFalse(bus.is_our_tool(call))
        for call in (agy("mail", "flow_send"), agy("flow", "other"), grok("mail__flow_send"), agy("board", "start", name="run_command"), agy("board", "start", title="MCP Tool stop"),
                     grok("board__start", rawInput={"variant": "Bash", "command": "board__start"}, kind="execute")):
            self.assertFalse(bus.is_our_tool(call) or bus.is_plan_tool(call, ["board"] if call["title"] != "MCP Tool flow_send" else []), call)

    def test_they_reach_only_their_step(self):
        b = Build().agent("with", role="helped").agent("without", ["with"])
        b.sd["roles"].append({"roleId": "helped", "kind": "agent-cli", "adapter": "fake", "policyRef": "agents.helped"})
        b.sd["policies"].update(agents={"helped": {"mcp": ["docs", "web"]}}, mcp={"docs": {"command": ["{python}", "{project}/x.py"], "env": ["PATH", "HOGHM_NOT_SET"]}, "web": {"url": "https://example.org/mcp"}})
        self.new(b, test_agents=True)  # a real run would try these servers first, and they aren't there
        c = ho.Controller(self.rd, wait=False)
        c.plan, c.st = ho.load_run(self.rd)
        docs, web = (c.tool_server(x) for x in ("docs", "web"))
        self.assertEqual((docs["command"], docs["args"], docs["env"]), (sys.executable, [str(self.project) + "/x.py"], [{"name": "PATH", "value": os.environ["PATH"]}]))
        self.assertEqual((web["type"], web["url"]), ("http", "https://example.org/mcp"))
        self.assertEqual(c.run(), "DONE")
        self.assertIn("MCP servers for this step: docs, web", (self.rd / "logs" / "with-1.prompt.md").read_text())
        self.assertNotIn("MCP servers for this step", (self.rd / "logs" / "without-1.prompt.md").read_text())
        self.assertNotIn(os.environ["PATH"], (self.rd / "plan" / "v1" / "scenario.json").read_text())

    def test_permission(self):
        rights = ho.project_rights(self.project, self.rd, lambda m: None, ["docs"])
        ask = lambda title, kind="other": rights({"toolCall": {"title": title, "kind": kind}, "options": [{"kind": "allow_once", "optionId": "yes"}, {"kind": "reject_once", "optionId": "no"}]})["optionId"]
        for title in ("mcp__docs__search", "docs/search", "docs.search", "Tool: docs/search"):
            self.assertEqual(ask(title), "yes", title)
        for title, kind in (("mcp__other__search", "other"), ("docs/search", "execute"), ("rm -rf docs/search", "execute"), ("other docs/search", "other"), ("docs", "other"), ("mydocs/search", "other")):
            self.assertEqual(ask(title, kind), "no", title)


if __name__ == "__main__":
    unittest.main()
