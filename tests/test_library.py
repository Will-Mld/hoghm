"""Hoghm's own pages and the Library: every command on the pages exists, and the cards do what they say. The examples have their own tests, beside them. No model:
    python3 -B -m unittest tests.test_library"""
import json, re, shutil, subprocess, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import PY, ROOT, Base, ho  # noqa: E402
import hoghm_bus as bus  # noqa: E402
import hoghm_library as library  # noqa: E402
import hoghm_make as maker  # noqa: E402
import hoghm_parts as parts  # noqa: E402
import hoghm_work as work  # noqa: E402

TEXTS = sorted((ROOT / "guide").rglob("*.md"))


class Lib(Base):
    def setUp(self):
        super().setUp()
        self.home = self.d / "home"  # never the user's own cards
        p = mock.patch.object(parts.Path, "home", lambda: self.home)
        p.start()
        self.addCleanup(p.stop)
        self.put(self.home / ".hoghm/library/agents/reviewer.json", {"about": "Judges.", "agent": {"agent": "claude", "model": "opus", "effort": "low"}, "session": "new", "instructions": ["agents/reviewer.md"]})
        self.put(self.home / ".hoghm/library/agents/reviewer.md", "Judge.")
        self.put(self.home / ".hoghm/library/rules/artifacts.md", "# Good files")
        self.put(self.home / ".hoghm/library/servers/idea.json", {"about": "IDEA's tools", "setup": "In IDEA: Settings"})

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def make(self, short, name="p"):
        f = self.put(self.project / ".hoghm" / "plans" / name / "short.json", short)
        before = ho.facts_of(f.with_name("plan.scenario.json"))
        target = maker.make(f, ho.check_plan)[0]
        return json.loads(target.read_text(encoding="utf-8")), ho.context.changes(before, ho.facts_of(target)) if before else []


class Pages(Lib):
    def test_the_pages_name_nothing_that_is_not_there(self):
        """Hoghm comes with five examples (as workspaces) and five ready agents; a page that promises one that isn't there would send Main into the void."""
        examples, agents = library.names("examples", self.project), library.names("agents", self.project)
        self.assertEqual(sorted(examples), ["build-and-prove", "compare-two", "ignite-race", "investigate-then-plan", "review-and-repair"])
        self.assertTrue(all(f.name == "workspace.json" and f.is_relative_to(ROOT / "library") for f in examples.values()))
        self.assertLessEqual({"decisions", "researcher", "reviewer", "supervisor", "writer"}, set(agents))
        for f in TEXTS:
            text = f.read_text(encoding="utf-8")
            for name in re.findall(r'"(?:card|supervisor)": "([a-z][\w-]*)"', text):
                self.assertIn(name, agents, f.name)
            for name in re.findall(r"workspace open ([a-z][\w-]*)", text):
                self.assertIn(name, [*examples, *work.DEMOS], f.name)

    def test_every_name_on_the_start_page_exists(self):
        start = (ROOT / "guide" / "START.md").read_text(encoding="utf-8")
        table = start.split("## The Library")[1].split("## 1.")[0]
        for name in {n for row in re.findall(r"^\| (`.*?) \|", table, re.M) for n in re.findall(r"`([\w-]+)`", row)}:
            self.assertTrue(library.page(name, self.project), name)
        everything = {x["name"] for x in library.contents(self.project)["pages"]}
        self.assertEqual({x for x in everything if "`%s`" % x not in table}, set())

    def test_the_helper_names_only_buttons_that_exist(self):
        """Hoghm's helper sends the user to the panel with these words; a word the panel doesn't show ("Resume") leaves the user searching."""
        card = (ROOT / "guide" / "agents" / "hoghm.md").read_text(encoding="utf-8")
        words = re.findall(r'"([^"]+)"', card.split("name its buttons with their own words")[1].split("**When the user wants")[0])
        panel = "\n".join(f.read_text(encoding="utf-8") for f in (ROOT.parent / "idea-plugin" / "src" / "main" / "java").rglob("*.java"))
        self.assertGreater(len(words), 20)
        self.assertEqual([w for w in words if '"%s"' % w not in panel], [])

    def test_every_command_exists(self):
        """Also its options, so a page can't tell Main something that is no longer true."""
        found, known = set(), {}
        for f in TEXTS:
            for line in re.findall(r"\{\{hoghm\}\} ([^`\n]+)`", f.read_text(encoding="utf-8")):
                command, options = line.split()[0], set(re.findall(r"(?<!\S)--[a-z-]+", line))
                if command not in known:
                    r = self.cli(command, "--help")
                    self.assertEqual(r.returncode, 0, "%s names the command '%s'" % (f.name, command))
                    known[command] = set(re.findall(r"--[a-z-]+", r.stdout))
                self.assertLessEqual(options, known[command], "%s: %s" % (f.name, line))
                found.add(command)
        self.assertGreater(len(found), 12)

    def test_commands(self):
        self.put(self.project / ".hoghm/library/examples/two-ways/short.json", '{"name": "two-ways", "steps": [{"when": "choose is A"}]}')
        r = self.cli("library", "--project", self.project)
        self.assertIn("two-ways", r.stdout)
        r = self.cli("library", "two-ways", "--project", self.project)
        self.assertIn('"when": "choose is A"', r.stdout)
        r = self.cli("library", "control", "--project", self.project)
        self.assertNotIn("{{", r.stdout)
        self.assertIn(str(self.project), r.stdout)
        self.assertEqual(self.cli("library", "nothing").returncode, 2)
        self.assertNotIn("{{", self.cli("guide", "--project", self.project, "--no-air").stdout)


class Cards(Lib):
    def plan(self, agents, **step):
        return {"name": "p", "title": "P", "agents": agents, "steps": [dict({"step": "a", "title": "A", "task": "Do it.", "agent": next(iter(agents))}, **step)]}

    def test_a_card_and_what_the_plan_says_itself(self):
        sd, _ = self.make(self.plan({"judge": {"card": "reviewer", "effort": "medium", "instructions": ["rules/artifacts.md"]}}))
        self.assertEqual(sd["policies"]["agents"]["judge"], {"card": "reviewer", "model": "opus", "effort": "medium", "where": "direct", "instructions": ["agents/reviewer.md", "rules/artifacts.md"]})
        plan = ho.Plan(sd)
        step = {s["step"]: s for s in ho.view(plan, ho.not_started(plan), planned=True)["steps"]}["a"]
        self.assertEqual((step["by"], step["card"], step["bad"]), ("reviewer · claude opus medium", "reviewer", False))
        self.assertEqual(sd["policies"]["sessions"], {"a": "new"})
        self.assertNotIn("sessions", self.make(self.plan({"judge": {"card": "reviewer"}}, session="same"))[0]["policies"])
        with self.assertRaisesRegex(maker.BadPlan, "'model' is required"):  # another program needs its own model
            self.make(self.plan({"judge": {"card": "reviewer", "agent": "grok"}}))
        with self.assertRaisesRegex(maker.BadPlan, "no agent card 'nobody'. It has: .*reviewer"):
            self.make(self.plan({"judge": {"card": "nobody"}}))

    def test_the_nearest_library_wins(self):
        x = {"about": "Mine.", "agent": {"agent": "claude", "model": "sonnet", "effort": "low"}}
        self.put(self.home / ".hoghm/library/agents/reviewer.json", x)
        self.assertEqual(self.make(self.plan({"judge": {"card": "reviewer"}}))[0]["policies"]["agents"]["judge"]["model"], "sonnet")
        self.put(self.project / ".hoghm/library/agents/reviewer.json", dict(x, agent=dict(x["agent"], model="haiku")))
        self.assertEqual(self.make(self.plan({"judge": {"card": "reviewer"}}))[0]["policies"]["agents"]["judge"]["model"], "haiku")
        self.assertIn("Mine.", [c["about"] for c in library.contents(self.project)["agents"]])

    def test_a_tool_server_by_its_name(self):
        plan = self.plan({"w": {"agent": "codex"}}, mcp=["idea"])
        with self.assertRaisesRegex(maker.BadPlan, "'idea' is not set up on this PC. In IDEA"):
            self.make(plan)
        self.put(self.home / ".hoghm/library/servers/idea.json", {"about": "IDEA", "server": {"url": "http://127.0.0.1:1/stream"}})
        policies = self.make(plan)[0]["policies"]
        self.assertEqual((policies["mcp"], policies["with"], policies["agents"]["w"]["where"]), ({"idea": {"url": "http://127.0.0.1:1/stream"}}, {"a": {"mcp": ["idea"]}}, "direct"))
        with self.assertRaisesRegex(maker.BadPlan, "no tool server 'other'"):
            self.make(self.plan({"w": {"agent": "codex"}}, mcp=["other"]))

    def test_what_is_different(self):
        plan = self.plan({"w": {"agent": "codex"}})
        self.assertEqual(self.make(plan)[1], [])
        self.assertEqual(self.make(plan)[1], [])
        plan["parallel"] = 3
        plan["steps"][0]["session"] = "new"
        plan["steps"][0]["task"] = "Do it well. " * 9
        plan["steps"].append({"step": "b", "title": "B", "after": ["a"], "ask": "Fine?"})
        self.assertEqual(self.make(plan)[1], ["The plan: steps at the same time: 2 -> 3", "New step 'B' (you decide)", "'A': another task; session: same -> new"])
        self.assertEqual(self.make(self.plan({"w": {"agent": "codex"}}))[1][1], "Step 'B' is gone")


class Facts(Lib):
    def test_facts(self):
        self.put(self.project / "AGENTS.md", "x")
        self.put(self.project / ".claude/skills/mine/SKILL.md", "---\ndescription: My own.\n---\n")
        self.put(self.home / ".hoghm/library/servers/broken.json", {"about": "B", "server": {"command": [PY, "-c", "raise SystemExit('no luck')"]}})
        with mock.patch.object(bus, "REAL", ("fake", "fake-keep", "copilot")), mock.patch.object(bus, "agent_command", lambda kind, real=bus.agent_command: None if kind == "copilot" else real(kind)):
            x = library.facts(self.project, True)
        self.assertEqual([(a["name"], a["installed"], a.get("keepsSession")) for a in x["agents"]], [("fake", True, False), ("fake-keep", True, True), ("copilot", False, None)])
        self.assertEqual(x["instructions"], ["AGENTS.md"])
        self.assertIn(("mine", "My own."), [(s["name"], s["about"]) for s in x["skills"]])
        servers = {s["name"]: s for s in x["servers"]}
        self.assertIn("no luck", servers["broken"]["problem"])
        self.assertFalse(servers["idea"]["setUp"])
        said = library.say_facts(x, True)
        for words in ("fake-keep works", "can't go on in an old session", "copilot  not here", "PROBLEM: the program ended: no luck", "NOT SET UP"):
            self.assertIn(words, said)


if __name__ == "__main__":
    unittest.main()
