"""The examples and the ready agents of the Library: every example is a workspace, opened as the user opens it and played to its end. Test agents do the work, the commands of the plans are real. No model:
    python3 -B -m unittest tests.test_examples"""
import json, os, subprocess, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_library import PY, Lib, ho, library  # noqa: E402
import hoghm_parts as parts  # noqa: E402
import hoghm_work as work  # noqa: E402

MINE = parts.LIBRARY
NAMES = ["build-and-prove", "compare-two", "ignite-race", "investigate-then-plan", "review-and-repair"]


class Examples(Lib):
    def play(self, name, first_choice=0, change=None):
        """Main says yes to everything, and takes the first choice (or another one) where there are choices."""
        x = work.open_it(name, self.project)
        if change:
            change(Path(x["project"]))
        self.rd, asked = ho.new_run(x["plan"], x["project"], test_agents=True, start_now=True), []
        for _ in range(60):
            if self.go() == "DONE":
                return asked
            plan, st = ho.load_run(self.rd)
            open_now = ho.open_questions(plan, st)
            self.assertTrue(open_now, self.states())
            for q in open_now:
                self.assertIn("gate", q, (q, self.states()))
                asked.append(q["gate"])
                g = plan.gates[q["gate"]]
                self.answer(q["gate"], words="yes", answers={x["questionId"]: x["choices"][first_choice] if x.get("choices") else "yes" for x in g.get("questions") or []})
        self.fail("no end: %s" % self.states())

    def test_review_and_repair(self):
        self.assertEqual(self.play("review-and-repair"), ["choose"])
        st = self.st()["nodes"]
        self.assertEqual((st["fix"]["attempt"], st["check"]["attempt"], st["tests"]["outcome"]), (2, 2, "PASS"))  # the first look sends it back once; the tests of the invoices pass
        self.assertIn("agents-reviewer.md", (self.rd / "logs" / "check-1.prompt.md").read_text(encoding="utf-8"))
        self.assertIn("Review invoice.py, only what has to do with money", (self.rd / "logs" / "review-a-1.prompt.md").read_text(encoding="utf-8"))

    def test_exact_chain(self):
        """The commands only pretend: round 1 the race is red, round 2 UAT is red, round 3 is green."""
        def fake(project):
            (project / "ship" / "ship.py").write_text("""import pathlib, sys
f = pathlib.Path("calls.txt"); step = sys.argv[1]
done = f.read_text().split() if f.exists() else []
f.write_text(" ".join(done + [step]))
r = (done + [step]).count("build")
if (r == 1 and step in ("race", "tested")) or (r == 2 and step in ("uat", "uatok")):
    print("red"); sys.exit(1)
""")
            self.ship = project
        self.assertEqual(self.play("ignite-race", change=fake), ["ok", "ok"])  # every build needs its own OK
        tests, out = "build unit start race crash tested ", "commit push deploy uat uatok "
        self.assertEqual((self.ship / "calls.txt").read_text(), tests + tests + out + "back " + tests + out + "report")

    def test_build_and_prove(self):
        self.assertEqual(self.play("build-and-prove"), ["ok", "take"])
        self.assertIn("XIV becomes 14", (self.rd / "logs" / "design-1.prompt.md").read_text(encoding="utf-8"))

    def test_investigate_then_plan(self):
        self.assertEqual(self.play("investigate-then-plan"), ["way"])
        self.assertTrue((self.rd / "out" / "next.md").is_file())  # the page names this file

    def test_compare_two(self):
        for choice, taken, left in ((0, "use-a", "use-b"), (1, "use-b", "use-a")):
            with self.subTest(taken):
                self.play("compare-two", choice)
                self.assertEqual((self.states()[taken], self.states()[left]), ("DONE", "SKIPPED"))


class Workspaces(Lib):
    def test_every_example_is_one(self):
        shelf = {x["name"]: x for x in library.shelf(self.project)["examples"]}
        self.assertEqual(sorted(library.names("examples", self.project)), NAMES)
        for name in NAMES:
            with self.subTest(name):
                w = MINE / "examples" / name
                card, task, talk = json.loads((w / "workspace.json").read_text(encoding="utf-8")), (w / "TASK.md").read_text(encoding="utf-8"), json.loads((w / "talk.json").read_text(encoding="utf-8"))
                self.assertEqual((card["name"], card["workspace"]), (name, 1))
                self.assertTrue(card["title"] and card["about"] and card["needs"] and (w / "ABOUT.md").is_file() and (w / "CONTEXT.md").is_file() and (w / "project").is_dir())
                self.assertGreater(len(task), 80)
                self.assertNotRegex((w / "plan/short.json").read_text(encoding="utf-8"), r"\b(GOAL|TOPIC)\b")  # a real wish, no word to fill in
                self.assertEqual([t["who"] for t in talk], ["you", "main", "you", "main"])
                self.assertEqual(talk[0]["text"], task.strip())
                self.assertTrue(talk[-1]["text"].endswith("Shall I start?"))
                self.assertEqual({k: shelf[name][k] for k in ("title", "needs", "workspace")}, {"title": card["title"], "needs": card["needs"], "workspace": name})

    def test_make_and_check(self):
        for name in NAMES:
            with self.subTest(name):
                x = work.open_it(name, self.project)
                folder = Path(x["folder"])
                for cmd in (["make", folder / "plan/short.json"], ["check", x["plan"], "--project", x["project"], "--json"]):
                    r = subprocess.run([PY, "-X", "utf8", "-B", str(Path(ho.__file__)), *map(str, cmd)], capture_output=True, text=True, timeout=120, cwd=self.project, env=self.env())
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(json.loads(r.stdout)["errors"], [])

    def env(self):
        return dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))


class Cards(Lib):
    def test_the_custodian_of_decisions(self):
        card = library.card("agents", "decisions")
        self.assertEqual((card["onCall"], card["keeps"], card["agent"]), (True, "decisions", {"agent": "claude", "model": "opus", "effort": "low"}))

    def test_every_card_finds_its_rules(self):
        for f in sorted((MINE / "agents").glob("*.json")):
            for x in json.loads(f.read_text(encoding="utf-8")).get("instructions", []):
                self.assertTrue((MINE / x).is_file(), "%s: %s" % (f.name, x))


del Lib
if __name__ == "__main__":
    unittest.main()
