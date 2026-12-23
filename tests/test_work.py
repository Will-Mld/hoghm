"""Workspaces, the demos and the Main chat. Test agents only:
    python3 -B -m unittest tests.test_work"""
import json, os, re, shutil, subprocess, sys, threading, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from tests.test_hoghm import PY, ROOT, Base, Build, af, ho  # noqa: E402
import hoghm_air as air  # noqa: E402
import hoghm_bus as bus  # noqa: E402
import hoghm_home  # noqa: E402
import hoghm_library as library  # noqa: E402
import hoghm_memory as memory  # noqa: E402
import hoghm_package as package  # noqa: E402
import hoghm_parts as parts  # noqa: E402
import hoghm_work as work  # noqa: E402

ME = {"home": "/srv/zorvak", "names": ["zorvak"], "hosts": ["PC-ZORVAK"]}  # the made-up user and PC of these tests


class Work(Base):
    def setUp(self):
        super().setUp()
        self.home = self.d / "home"
        for p in (mock.patch.object(parts.Path, "home", lambda: self.home), mock.patch.object(package, "identity", lambda: ME)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def template(self, name="garden", **files):
        """A workspace of the user's own, with {project} in a task and in a command."""
        w = self.d / "mine" / name
        self.put(w / "workspace.json", {"workspace": 1, "name": name, "title": "The garden", "about": "Counts the trees.", "needs": "Codex"})
        self.put(w / "TASK.md", "How many trees are there? Բարև")
        self.put(w / "CONTEXT.md", "The list is {project}/trees.txt, notes are in {workspace}.")
        self.put(w / "talk.json", [{"who": "you", "text": "Count."}, {"who": "main", "text": "Shall I start?"}, {"who": "nobody", "text": "x"}])
        self.put(w / "plan/short.json", {"name": "garden", "title": "The garden", "agents": {"a": {"agent": "codex", "model": "gpt-6.1-terra", "effort": "low"}}, "steps": [
            {"step": "count", "title": "Count", "task": "Count the lines of {project}/trees.txt."},
            {"step": "look", "title": "Look", "after": ["count"], "run": ["{python}", "-c", "import sys; print(open(sys.argv[1]).read())", "{project}/trees.txt"]}]})
        self.put(w / "project/trees.txt", "oak\nlime {project}\n")
        for k, v in files.items():
            self.put(w / k, v)
        return w

    def finish(self, run, say="yes"):
        """Play a run to its end; Main answers every question with a yes. Returns what was asked."""
        self.rd, asked = Path(run), []
        for _ in range(40):
            if self.go() == "DONE":
                return asked
            plan, st = ho.load_run(self.rd)
            open_now = ho.open_questions(plan, st)
            self.assertTrue(open_now, self.states())
            for q in open_now:
                if q.get("plan"):
                    ho.send(self.rd, "PLAN", {"action": "OK", "words": "yes", "messageId": "m"})
                elif "question" in q or "proposal" in q:
                    asked.append(q["step"])
                    ho.send(self.rd, "ANSWER", {"replyTo": q.get("question") or q["proposal"], "words": say, "messageId": "m"})
                else:
                    self.assertIn("gate", q, (q, self.states()))
                    asked.append(q["gate"])
                    self.answer(q["gate"], words=say, answers={x["questionId"]: say for x in plan.gates[q["gate"]].get("questions") or []})
        self.fail("no end: %s" % self.states())


class Opened(Work):
    def test_a_copy_with_its_plan_and_its_folders(self):
        self.project = self.project.rename(self.d / "my own 'project' & Ձմեռ")  # a name that needs care, and that Windows allows
        source = self.template()
        x = work.open_it(str(source), self.project)
        w = self.project / ".hoghm/work/garden"
        self.assertEqual({k: x[k] for k in ("folder", "title", "about", "plan", "project", "task")}, {"folder": str(w), "title": "The garden", "about": "Counts the trees.", "plan": str(w / "plan/plan.scenario.json"),
                                                                                                      "project": str(w / "project"), "task": "How many trees are there? Բարև"})
        self.assertEqual(x["talk"], [{"who": "you", "text": "Count."}, {"who": "main", "text": "Shall I start?"}])
        self.assertEqual((w / "CONTEXT.md").read_text(), "The list is %s/trees.txt, notes are in %s." % ((w / "project").as_posix(), w.as_posix()))  # one form on every PC: forward slashes
        self.assertIn("Count the lines of %s/trees.txt." % (w / "project").as_posix(), (w / "plan/prompts/count.md").read_text())
        self.assertEqual(json.loads((w / "plan/plan.scenario.json").read_text())["tools"][0]["command"][-1], "%s/trees.txt" % (w / "project").as_posix())
        self.assertEqual((w / "project/trees.txt").read_text(), "oak\nlime {project}\n")  # the files of the project stay as they are
        self.assertEqual((self.project / ".hoghm/.gitignore").read_text(), "*\n")
        self.assertEqual(json.loads(self.cli("check", x["plan"], "--project", x["project"], "--json").stdout)["errors"], [])

    def test_never_over_one_that_is_there(self):
        source = self.template()
        names = [Path(work.open_it(str(source), self.project)["folder"]).name for _ in range(3)]
        self.assertEqual(names, ["garden", "garden-2", "garden-3"])
        (self.project / ".hoghm/work/garden/CONTEXT.md").write_text("learned: %s/trees.txt" % (self.project / ".hoghm/work/garden/project"))
        x = Path(work.open_it(str(self.project / ".hoghm/work/garden"), self.project)["folder"])  # a copy of an opened one has its own folders
        self.assertEqual((x.name, (x / "CONTEXT.md").read_text()), ("garden-4", "learned: %s/trees.txt" % (x / "project").as_posix()))
        self.assertIn((x / "project").as_posix(), (x / "plan/prompts/count.md").read_text())

    def test_without_files_of_its_own_the_agents_work_in_the_users_project(self):
        source = self.template()
        shutil.rmtree(source / "project")
        (self.project / "trees.txt").write_text("oak\n")
        x = work.open_it(str(source), self.project)
        self.assertEqual(x["project"], str(self.project))
        run = ho.new_run(x["plan"], x["project"], test_agents=True)
        self.assertEqual((self.finish(run), run.parent), ([], self.project / ".hoghm"))
        self.assertEqual(af.read_json(run / "view.json")["workspace"]["folder"], x["folder"])

    def test_by_name_and_by_command(self):
        r = self.cli("workspace", "open", "puzzle", "--project", self.project, "--json")
        x = json.loads(r.stdout)
        self.assertEqual((x["title"], Path(x["plan"]).is_file(), x["notes"]), ("Four agents and a coding puzzle", True, []))
        r = self.cli("workspace", "open", "nothing-here", "--project", self.project)
        self.assertEqual((r.returncode, "checkers, puzzle, island" in r.stderr, "Traceback" in r.stderr), (2, True, False))
        self.put(self.home / ".hoghm/library/examples/old/short.json", json.loads((self.template() / "plan/short.json").read_text()))  # an example in the form of 0.5
        x = json.loads(self.cli("workspace", "open", "old", "--project", self.project, "--json").stdout)
        self.assertEqual((Path(x["folder"]).name, x["title"], x["project"]), ("old", "The garden", str(self.project)))

    def test_what_cant_be_used_leaves_nothing(self):
        bad = self.template("bad")
        self.put(bad / "plan/short.json", {"name": "x", "title": "x", "agents": {}, "steps": [{"step": "a", "title": "A", "task": "x", "colour": "red"}]})
        empty = self.put(self.d / "mine/empty/TASK.md", "x").parent
        linked = self.template("linked")
        os.symlink("/etc/hostname", linked / "project/hostname")
        for what, said in ((bad, "colour"), (empty, "no plan"), (linked, "is a link")):
            with self.assertRaisesRegex(work.Trouble, said):
                work.open_it(str(what), self.project)
        with mock.patch.object(package, "MAX_TOTAL", 10), self.assertRaisesRegex(work.Trouble, "too many or too big"):
            work.open_it(str(self.template("big")), self.project)
        self.assertEqual([x.name for x in (self.project / ".hoghm/work").glob("*")], [])


class Runs(Work):
    def test_a_run_knows_its_workspace(self):
        x = work.open_it(str(self.template()), self.project)
        run = ho.new_run(x["plan"], x["project"], test_agents=True)
        self.assertEqual(self.finish(run), [])
        v = af.read_json(run / "view.json")
        self.assertEqual(v["workspace"], {k: x[k] for k in ("folder", "title", "task", "talk")})
        self.assertEqual([r["runDir"] for r in ho.runs_of(self.project)], [str(run)])  # the panel of the user's project lists it
        self.assertEqual(memory.runs(self.project), [run / "events.jsonl"])
        alone = ho.new_run(self.save(Build().agent("a", [])), self.project, self.d / "alone")
        self.assertIsNone(ho.view(*ho.load_run(alone), alone)["workspace"])

    def test_agents_may_write_there_and_only_there(self):
        x = work.open_it("puzzle", self.project)
        own, run = Path(x["project"]), ho.new_run(x["plan"], x["project"], test_agents=True)
        decide = ho.project_rights(own, run, lambda m: None)
        ask = lambda p: decide({"toolCall": {"kind": "edit", "title": "e", "locations": [{"path": str(p)}]}, "options": [{"optionId": "y", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]})["optionId"]
        self.assertEqual([ask(p) for p in (own / "show.py", run / "out/x.md", own / ".hoghm/x", self.project / "x.py", Path(x["folder"]) / "CONTEXT.md")], ["y", "y", "n", "n", "n"])

    def test_a_lost_change_is_noticed_there(self):
        """Two steps change the same file of the workspace at the same time: the change that got lost leads to a question, as everywhere."""
        x = work.open_it("checkers", self.project)
        f, flag = Path(x["project"]) / "checkers.py", lambda n: str(self.d / (n + ".flag"))
        b = Build(3).node("split", "fan-out").agent("a", ["split"], "wait " + flag("read"), 'rmw "%s" 5 0 A-edit' % f, "write %s x" % flag("wrote"))
        b.agent("b", ["split"], 'rmw "%s" 20 %s+%s B-edit' % (f, flag("read"), flag("wrote"))).node("join", "fan-in", ["a", "b"]).agent("last", ["join"])
        self.rd = ho.new_run(self.save(b), x["project"], start_now=True)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertTrue([m for m in self.st()["messages"].values() if m.get("clash")])

    def test_where_nobody_in_air_can_show_the_agents_they_work_in_the_background(self):
        x = work.open_it("puzzle", self.project)
        here = ho.load_run(ho.new_run(x["plan"], x["project"]))
        in_air = ho.load_run(ho.new_run(x["plan"], x["project"], self.d / "r2", air_info={"controller": "hoghm-1", "mainChat": {"session": "s", "chat": "codex-1"}, "agent": "m"}))
        self.assertEqual([(p.location("select"), ho.needs_air(p, st)) for p, st in (here, in_air)], [("direct", False), ("air", True)])

    def test_the_seat_of_a_workspace(self):
        self.assertEqual(parts.seat("/srv/games/.hoghm/work/garden/project"), Path("/srv/games"))
        self.assertEqual(parts.seat("/srv/games/.hoghm/demo/20261221-1/project"), Path("/srv/games"))
        for x in ("/srv/games", "/srv/games/project", "/srv/work/garden/project", "/project"):
            self.assertEqual(parts.seat(x), Path(x))
        mine = self.put(self.project / ".hoghm/library/rules/mine.md", "# mine")
        x = work.open_it("puzzle", self.project)
        self.assertEqual(library.names("rules", x["project"]).get("mine"), mine)  # the user's own Library counts for it too

    def test_a_small_one_around_a_plan_of_the_user(self):
        folder = self.project / ".hoghm/plans/garden"
        shutil.copytree(self.template() / "plan", folder)
        (self.project / "trees.txt").write_text("oak\n")
        self.assertEqual(self.cli("make", folder / "short.json").returncode, 0)
        run = ho.new_run(folder / "plan.scenario.json", self.project, test_agents=True)
        self.assertIsNone(ho.view(*ho.load_run(run), run)["workspace"])
        self.assertEqual(work.belongs(run, make=False), (None, run))
        w, _ = work.belongs(run)
        self.assertEqual((w, work.belongs(run)), (self.project / ".hoghm/work/garden", (w, run)))
        self.assertEqual(ho.view(*ho.load_run(run), run)["workspace"], {"folder": str(w), "title": "The garden", "task": "", "talk": []})
        self.assertEqual((w / "plan/short.json").read_text(), (folder / "short.json").read_text())
        self.assertEqual(self.cli("make", w / "plan/short.json").returncode, 0)  # so Main can change it there


class Saved(Work):
    def done(self):
        """A workspace with a finished run."""
        x = work.open_it("puzzle", self.project)
        (Path(x["folder"]) / "CONTEXT.md").write_text("The user said: only easy ones. Look at %s/show.py" % x["project"], encoding="utf-8")
        self.put(Path(x["folder"]) / "main.json", {"session": "123e4567-e89b-12d3-a456-426614174000"})
        run = ho.new_run(x["plan"], x["project"], test_agents=True)
        self.assertEqual(self.finish(run, "2"), ["select", "choose"])
        return x, run

    def test_one_file_there_and_back(self):
        x, run = self.done()
        out = self.d / "puzzle.hoghm.json"
        r = self.cli("workspace", "save", run, "--out", out, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        for form in (self.d.as_posix(), json.dumps(str(self.d))[1:-1]):  # no folder of this PC, in either way of writing it
            self.assertNotIn(form, out.read_text(encoding="utf-8"))
        self.assertNotIn("123e4567", out.read_text(encoding="utf-8"))  # the chats stay on this PC
        other = self.d / "other home/other project"
        other.mkdir(parents=True)
        with mock.patch.dict(os.environ, HOME=str(other.parent), USERPROFILE=str(other.parent)):
            r = self.cli("workspace", "open", out, "--project", other, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        y = json.loads(r.stdout)
        w = Path(y["folder"])
        self.assertEqual((w, y["title"], y["task"], y["talk"]), (other / ".hoghm/work/puzzle", x["title"], x["task"], x["talk"]))
        self.assertEqual((w / "CONTEXT.md").read_text(), "The user said: only easy ones. Look at %s/show.py" % (w / "project").as_posix())
        self.assertEqual((w / "project/puzzle.py").read_text(), (Path(x["project"]) / "puzzle.py").read_text())
        self.assertIn("2. Eight queens.", (w / "results/out/select.md").read_text())
        history = json.loads((w / "results/history.json").read_text())
        self.assertEqual([(d["kind"], d["words"]) for d in history["decisions"] if d["kind"] != "plan"], [("answer", "2"), ("gate", "2")])
        self.assertTrue([m for m in history["messages"] if m["to"] == "review"])
        self.assertTrue(any("It runs these programs" in n and "unittest" in n for n in y["notes"]), y["notes"])
        self.assertFalse((w / "plan/played").exists())  # what test agents do is never taken from a file
        again = ho.new_run(y["plan"], y["project"], test_agents=True)
        self.assertEqual(self.finish(again), ["choose"])

    def test_private_things_are_found_before(self):
        x, run = self.done()
        (Path(x["folder"]) / "CONTEXT.md").write_text("ask zorvak, password = hunter2x")
        out = self.d / "x.json"
        r = self.cli("workspace", "save", x["folder"], "--out", out)
        self.assertEqual((r.returncode, out.exists()), (2, False))
        self.assertIn("file CONTEXT.md, line 1: looks like a key", r.stderr)
        with self.assertRaisesRegex(work.Trouble, "user name of this PC"):
            work.save(x["folder"], out, hide=["hunter2x"])
        work.save(x["folder"], out, hide=["hunter2x"], allow=["zorvak"])
        self.assertIn("password = [hidden]", json.loads(out.read_text())["workspace"]["files"]["CONTEXT.md"])

    def test_one_that_has_not_run(self):
        x, out = work.open_it(str(self.template()), self.project), self.d / "x.json"
        self.put(Path(x["folder"]) / "results/out/a.md", "from before")
        (Path(x["project"]) / "photo.jpg").write_bytes(b"\0\1")
        notes = work.save(x["folder"], out)
        self.assertIn("project/photo.jpg (no text (binary))", notes[0])
        y = work.open_it(str(out), self.project)
        self.assertEqual((y["title"], y["about"], y["needs"], Path(y["folder"]).name), ("The garden", "Counts the trees.", "Codex", "garden-2"))
        self.assertEqual((Path(y["folder"]) / "results/out/a.md").read_text(), "from before")
        self.assertIn((Path(y["project"]) / "trees.txt").as_posix(), (Path(y["folder"]) / "plan/prompts/count.md").read_text())

    def test_older_files_are_still_taken(self):
        x, run = self.done()
        for name, more in (("plan.json", ()), ("pack.json", ("--results",))):
            out = self.d / name
            self.assertEqual(self.cli("export", run, "--out", out, *more).returncode, 0)
            y = work.open_it(str(out), self.project)
            self.assertEqual((y["title"], Path(y["plan"]).is_file(), y["task"], y["project"]), (x["title"], True, "", str(self.project)))
            self.assertEqual((Path(y["folder"]) / "results/out/select.md").is_file(), bool(more))
            self.assertFalse((Path(y["folder"]) / "plan/package-results").exists())
        new = self.d / "new.json"
        work.save(run, new)
        target, _ = ho.import_plan(new, self.d / "imported")  # and 0.5.1 can read the plan and the results of a new file
        self.assertTrue(target.is_file() and (self.d / "imported/package-results/out/select.md").is_file())

    def test_a_file_of_somebody_else_is_data(self):
        x, out = work.open_it(str(self.template()), self.project), self.d / "x.json"
        work.save(x["folder"], out)
        good = json.loads(out.read_text(encoding="utf-8"))
        before = sorted(str(f) for f in self.d.rglob("*") if f != out)
        for name, said in (("../evil.txt", "not a plain"), ("project/../../evil.txt", "not a plain"), ("/srv/evil.txt", "not a plain"), ("C:/evil.txt", "not a plain"), ("project/CON.txt", "Windows can't"),
                           (".hoghm/x", "does not belong"), ("main.json", "does not belong"), ("plan/played/count.md", "does not belong"), ("project/TREES.txt", "same name")):
            bad = json.loads(json.dumps(good))
            bad["workspace"]["files"][name] = "FAKE: crash"
            with self.subTest(name), self.assertRaisesRegex(work.Trouble, said):
                work.open_it(str(self.put(out, bad)), self.project)
        for change in (lambda b: b["workspace"].update(files=[]), lambda b: b["workspace"].update(name=["x"]), lambda b: b.update(workspace="x"), lambda b: b.update(title=None), lambda b: b.update(hoghmPlan=7),
                       lambda b: b["workspace"]["files"].update({"plan/plan.scenario.json": "{"}), lambda b: b["workspace"]["files"].update({"project/a": "x", "project/a/b": "x"}),
                       lambda b: b["workspace"]["files"].update({"project/a": "x" * (package.MAX_FILE + 1)})):
            bad = json.loads(json.dumps(good))
            change(bad)
            with self.assertRaises(work.Trouble):
                work.open_it(str(self.put(out, bad)), self.project)
        self.assertEqual(sorted(str(f) for f in self.d.rglob("*") if f != out), before)
        strange = dict(good, workspace=dict(good["workspace"], name="../../x y", title="T"))
        self.assertEqual(Path(work.open_it(str(self.put(out, strange)), self.project)["folder"]), self.project / ".hoghm/work/x-y")

    def test_a_project_that_is_too_big_for_a_file_is_named(self):
        x, out = work.open_it(str(self.template()), self.project), self.d / "x.json"
        with mock.patch.object(package, "MAX_FILES", 12):
            for k in range(20):
                self.put(Path(x["project"]) / ("f%d.txt" % k), "x")
            self.assertIn("project (too many or too big files)", work.save(x["folder"], out)[0])
            self.assertFalse([n for n in json.loads(out.read_text())["workspace"]["files"] if n.startswith("project/")])


class Demos(Work):
    def test_there_are_three(self):
        found = json.loads(self.cli("demo", "--list", "--json").stdout)
        self.assertEqual([(x["name"], x["title"]) for x in found], [("checkers", "Three agents play checkers"), ("puzzle", "Four agents and a coding puzzle"), ("island", "Four days on an island")])
        self.assertTrue(all(x["about"] for x in found))
        self.assertEqual(self.cli("demo").returncode, 2)
        self.assertIn("There is no demo 'x'", self.cli("demo", "--home", self.project / ".hoghm", "--name", "x").stderr)

    def test_which_ones_get_a_group_in_air(self):
        """The list knows it from the short plan, the copy from the made one: they must agree."""
        listed = {x["name"]: x["group"] for x in work.demos()}
        self.assertEqual(listed, {"checkers": True, "puzzle": True, "island": False})
        for name, group in listed.items():
            self.assertEqual(work.open_it(name, self.project)["group"], group, name)

    def test_is_airs_program_ours(self):
        import hoghm_care
        f = self.home / "relay.mjs"
        for there, old in ((True, True), (True, False), (False, True)):
            with mock.patch.object(hoghm_care, "relay_entry", lambda: (f, there)), mock.patch.object(hoghm_care, "relay_old", lambda x: old):
                x = work.main_chat("air", look=True)
                self.assertEqual((x["listed"], x["old"], x["session"]), (there, there and old, None))

    def test_each_one_is_a_workspace(self):
        for name in work.DEMOS:
            with self.subTest(name):
                w = ROOT / "demo" / name
                card, task, talk = work.card(w), (w / "TASK.md").read_text(encoding="utf-8"), json.loads((w / "talk.json").read_text(encoding="utf-8"))
                self.assertTrue(card["needs"].startswith("Played: nothing") and (w / "CONTEXT.md").is_file() and (w / "project").is_dir())
                self.assertEqual(([t["who"] for t in talk], talk[0]["text"]), (["you", "main"] * 2, task.strip()))
                self.assertTrue(talk[-1]["text"].endswith("Shall I start?"))
                self.assertFalse(library.names("examples", self.project).get(name))  # it stands once in the Library, under the demos

    def play(self, name, say):
        run = ho.new_demo(self.project / ".hoghm", True, name)
        asked = self.finish(run, say)
        v = af.read_json(run / "view.json")
        self.assertTrue(v["testAgents"])
        self.assertGreater(len(v["workspace"]["task"]), 50)
        self.assertEqual((run.parents[2].parent, parts.seat(v["project"])), (self.project / ".hoghm/demo", self.project))
        return run, asked, v

    def test_checkers_is_the_first_one(self):
        """A whole game: White breaks a rule once and is sent back, Black wins, and the arbiter knows what the user has said."""
        run, asked, v = self.play(None, "White")
        self.assertEqual(asked, ["bet"])
        st = self.st()["nodes"]
        self.assertEqual({n: (st[n]["attempt"], st[n].get("outcome")) for n in ("white", "white-check", "black-check", "arbiter", "final")},
                         {"white": (9, None), "white-check": (9, "PASS"), "black-check": (8, "PASS"), "arbiter": (8, "over"), "final": (1, "PASS")})
        self.assertIn("who can capture must capture", (run / "logs/white-check-3.out.txt").read_text(encoding="utf-8"))
        report = (run / "out/report.md").read_text(encoding="utf-8")
        self.assertTrue(report.startswith("WINNER: Black") and "You said White: not this time." in report, report)
        self.assertIn("The game is over. Black wins", (run.parents[1] / "game/BOARD.md").read_text(encoding="utf-8"))

    def test_the_console_window(self):
        """It takes one of the fixed answers, says so when it gets another word, and ends with what the last step shows."""
        p = subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(ROOT / "demo/demo.py"), "--mode", "free", "--no-browser"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             env=dict(os.environ, HOGHM_NO_HELPERS="1", HOME=str(self.home), HOGHM_HOME=str(self.home / ".hoghm")))
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.kill)
        limit = threading.Timer(120, p.kill)  # a question without an answer must not hang the tests
        limit.start()
        self.addCleanup(limit.cancel)
        said, words = [], {"Start this plan?": ["yes"], "Type one of these: White, Black": ["perhaps", "black"]}
        for line in p.stdout:
            said.append(line)
            for k in [k for k in words if k in "".join(said)]:  # other lines may come between
                for w in words.pop(k):
                    p.stdin.write(w + "\n")
                    p.stdin.flush()
        p.stdin.close()
        text = "".join(said)
        saved = re.search(r"Everything is saved in: (.+)", text)
        if saved:
            self.addCleanup(shutil.rmtree, Path(saved[1].strip()).parents[2], True)
        self.assertEqual(p.wait(30), 0, text)
        self.assertIn("Please type one of these: White, Black", text)
        self.assertNotIn("Note:", text)
        self.assertIn("The game is over. Black wins", text)

    def test_the_rules_of_checkers(self):
        c = {}
        exec((ROOT / "demo/checkers/project/checkers.py").read_text(encoding="utf-8").split("if __name__")[0], c)
        at = lambda **b: {"board": b, "turn": "White", "moves": [], "over": None}
        for side, board, ways in (("White", dict(a1="w", c5="b"), [["a1", "b2"]]), ("White", dict(a1="w", b2="b", f2="w"), [["a1", "c3"]]),  # must capture
                                  ("White", dict(a1="w", b2="b", d4="b"), [["a1", "c3", "e5"]]), ("White", dict(c3="b", b2="b"), []),  # and go on; no piece
                                  ("White", dict(c3="W"), [["c3", x] for x in ("b2", "b4", "d2", "d4")])):  # a king goes in all directions
            self.assertEqual(sorted(c["allowed"](board, side)), ways)
        s = at(b4="w", d6="b", a5="b")
        c["play"](s, ["b4", "c5"])
        self.assertEqual((s["turn"], s["over"], c["allowed"](s["board"], "Black")), ("Black", None, [["d6", "b4"]]))
        c["play"](s, ["d6", "b4"])
        self.assertEqual(s["over"], "Black wins: White can't move any more.")
        s = dict(at(e5="w", a5="b"), moves=["x"] * 23)
        c["play"](s, ["e5", "f6"])
        self.assertEqual((s["board"]["f6"], s["over"]), ("W", "White wins after 12 moves each: White has 2 points, Black 1 (a king counts 2)."))

    def test_the_puzzle_is_the_one_that_was_chosen(self):
        for say, title, seen in (("1", "Rain between the walls", "Water between the walls: 17"), ("2", "Eight queens", "No queen attacks another one."), ("3", "The way out", "The shortest way has 18 steps.")):
            with self.subTest(title):
                run, asked, v = self.play("puzzle", say)
                self.assertEqual(asked, ["select", "choose"])
                st, own = self.st()["nodes"], run.parents[1]
                self.assertEqual((st["solve"]["attempt"], st["review"]["attempt"], st["review"]["outcome"]), (2, 2, "PASS"))
                self.assertIn(title, (own / "puzzle.py").read_text(encoding="utf-8"))
                self.assertIn(seen, (own / "ANSWER.svg").read_text(encoding="utf-8"))
                self.assertEqual([(m["from"], m["type"]) for m in v["messages"] if "main" not in (m["from"], m["to"])][:2], [("draw", "QUESTION"), ("review", "ANSWER")])  # the agents really talk
                self.assertEqual([x.split(".")[0] for x in (run / "out/select.md").read_text(encoding="utf-8").splitlines()], ["1", "2", "3"])  # a list that can be ticked
                shutil.rmtree(run.parents[2])

    def test_island(self):
        """Played agents solve no puzzles; the island takes their answers as right, so the game goes to its end: a scout with a new rule is sent back once, three days, and Main decides when the days are used up."""
        self.assertEqual(self.play("island", "yes")[1], ["hoghm-loop-treasure"])
        st = self.st()["nodes"]
        self.assertEqual((st["day"]["attempt"], st["scout-1"]["attempt"], st["final"]["state"]), (3, 4, "DONE"))
        self.assertRegex((self.rd / "logs" / "final-1.out.txt").read_text(encoding="utf-8", errors="replace"), r"^PASS: 3 days, gold \d+")

    def test_the_real_way_has_the_same_plan(self):
        for name in work.DEMOS:
            run = ho.new_demo(self.project / ".hoghm", False, name)
            plan, st = ho.load_run(run)
            self.assertFalse(st["testAgents"])
            self.assertFalse((run / "plan/v1/played").exists())
            self.assertFalse([n for n in plan.nodes if "FAKE:" in "".join(f.read_text() for f in (run / "plan/v1/prompts").glob("*.md"))])
            self.assertTrue(work.card(st["workspace"]["folder"])["needs"])


class Main(Work):
    """The chat itself is a test agent here; with the real Codex and the real messages program: tests/real_main.py."""

    def setUp(self):
        super().setUp()
        relay = self.put(self.d / "agent-relay/agent-relay.mjs", "x")
        self.put(self.home / ".jetbrains/acp.json", {"agent_servers": {"Codex + messages": {"command": "node", "args": [str(relay), "codex"], "env": {}}}})
        self.calls = []
        real = af.Acp

        def acp(command, env, cwd, *a, **kw):
            self.calls.append({"cwd": cwd, "env": env})
            return real(command, env, cwd, *a, **kw)
        for p in (mock.patch.object(bus, "agent_command", lambda kind: [PY, "-B", str(ROOT / "fake_agent.py"), "--keep"]), mock.patch.object(af, "Acp", acp)):
            p.start()
            self.addCleanup(p.stop)

    def open(self):
        return Path(work.open_it(str(self.template(**{"CONTEXT.md": "The oak is old.\nFAKE: answer Hello! You want to know how many trees there are."})), self.project)["folder"])

    def test_it_is_made_once_and_remembered(self):
        w = self.open()
        self.assertEqual(work.main_chat(w, look=True), {"session": None, "agent": air.dynamic("Codex + messages"), "listed": True, "old": True, "said": None})  # the relay of this test is a made-up file
        x = work.main_chat(w)
        self.assertEqual((x["said"], x["listed"], len(self.calls)), ("Hello! You want to know how many trees there are.", True, 1))
        self.assertTrue(x["session"].startswith("s-"))
        self.assertEqual((self.calls[0]["cwd"], self.calls[0]["env"]["INITIAL_AGENT_MODE"]), (str(self.project), "read-only"))
        self.assertEqual(json.loads(self.calls[0]["env"]["CODEX_CONFIG"])["model"], "gpt-6.2-sol")
        self.assertEqual((work.main_chat(w), work.main_chat(w, look=True), len(self.calls)), (x, x, 1))
        y = work.main_chat(w, again=True)
        self.assertNotEqual(y["session"], x["session"])
        self.assertEqual((json.loads((w / "main.json").read_text())["before"], work.main_chat(w)["session"]), ([x["session"]], y["session"]))

    def test_what_it_is_told(self):
        w = self.open()
        x = work.facts(w)
        text = work.first_words(w, self.project, x)
        for words in ("How many trees are there? Բարև", "The oak is old.", x["plan"], x["project"], "- count: Count (codex gpt-6.1-terra low)", "- look: Look (", "; after count", "This plan has not run yet.", "start nothing", "<guide>\n# You are the Main chat", "## The workspace"):
            self.assertIn(words, text)
        self.assertTrue(text.startswith("The garden\n"))
        guide = (w / "GUIDE.md").read_text(encoding="utf-8")
        self.assertIn(str(ROOT / "hoghm.py"), guide)
        self.assertNotIn("{{", guide)
        run = ho.new_run(x["plan"], x["project"], test_agents=True)
        self.assertIn("- %s: " % run, work.first_words(w, self.project, x))
        waits = ho.new_run(x["plan"], x["project"], self.project / ".hoghm/work/garden/project/.hoghm/w", air_info={"controller": "hoghm-1", "mainChat": {"session": "s", "chat": "codex-1"}, "agent": "m"})
        self.assertIn("--instead %s" % waits, work.first_words(w, self.project, x))  # it takes the place of the one that waits for a yes

    def test_for_a_run_and_for_a_plan_of_the_user(self):
        x = work.open_it("puzzle", self.project)
        run = ho.new_run(x["plan"], x["project"], test_agents=True)
        one = work.main_chat(run)
        self.assertEqual(work.main_chat(x["folder"], look=True)["session"], one["session"])
        alone = ho.new_run(self.save(Build().agent("a", [])), self.project, self.project / ".hoghm/alone")
        self.assertIsNone(work.main_chat(alone, look=True)["session"])
        self.assertFalse((self.project / ".hoghm/work/t").exists())  # only looking makes nothing
        two = work.main_chat(alone)
        self.assertTrue((self.project / ".hoghm/work/t/main.json").is_file())
        self.assertEqual((work.main_chat(alone)["session"], self.calls[-1]["cwd"]), (two["session"], str(self.project)))

    def test_without_air_nothing_is_made(self):
        w = self.open()
        (self.home / ".jetbrains/acp.json").unlink()
        self.assertEqual(work.main_chat(w), {"session": None, "agent": air.dynamic("Codex + messages"), "listed": False, "old": False, "said": None})
        self.assertEqual(self.calls, [])
        r = self.cli("main", w, "--project", self.project, "--show", "--json")
        self.assertEqual((r.returncode, json.loads(r.stdout)["listed"]), (0, False))
        r = self.cli("main", self.project)
        self.assertEqual((r.returncode, "neither" in r.stderr, "Traceback" in r.stderr), (2, True, False))

    def test_the_model_of_air_counts(self):
        home = self.home / ".codex"
        for text, want in (('model = "m-1"\nmodel_reasoning_effort = "high"\n[x]\nmodel = "other"\n', ("m-1", "high")), ('[x]\nmodel = "other"\n', ("gpt-6.2-sol", "low")), ("broken", ("gpt-6.2-sol", "low"))):
            self.put(home / "config.toml", text)
            self.assertEqual(work.default_model(), want)

    def test_problems_are_said_in_a_sentence(self):
        w = self.open()
        (w / "CONTEXT.md").write_text("FAKE: crash")
        with self.assertRaisesRegex(work.Trouble, "Main could not be made"):
            work.main_chat(w)
        (w / "CONTEXT.md").write_text("FAKE: hang")
        with self.assertRaisesRegex(work.Trouble, "did not answer within 2 seconds"):
            work.main_chat(w, seconds=2)
        self.assertFalse((w / "main.json").exists())
        with mock.patch.object(bus, "agent_command", lambda kind: None), self.assertRaisesRegex(work.Trouble, "no Codex"):
            work.main_chat(w)

    def test_the_chat_that_starts_a_run_is_main(self):
        w = self.open()
        x = work.facts(w)
        run = ho.new_run(x["plan"], x["project"], test_agents=True)
        with mock.patch.dict(os.environ, CODEX_THREAD_ID="my-chat"):
            work.started_by(run)
        self.assertEqual(work.main_chat(run)["session"], "my-chat")
        self.assertEqual(self.calls, [])


del Base
if __name__ == "__main__":
    unittest.main()
