"""Sessions of the agents, and what a step gets with it: skills, instruction files, tool servers. All without a model:
    python3 -B -m unittest tests.test_parts"""
import http.server, json, os, shutil, sys, threading, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hoghm  # noqa: E402
from test_hoghm import Base, Build, ho  # noqa: E402
from test_steer import COUNT, loop, says  # noqa: E402
import hoghm_make as maker  # noqa: E402
import hoghm_parts as parts  # noqa: E402


def keeps(b, **sessions):
    """All agents of the plan are programs that can open an old session again."""
    for r in b.sd["roles"]:
        r["adapter"] = "fake-keep"
    if sessions:
        b.sd["policies"]["sessions"] = {k.replace("_", "-"): v for k, v in sessions.items()}
    return b


def repeat(good_at, *lines, most=3, **kw):
    b = Build().agent("work", (), *lines, **kw).check("check", ["work"], COUNT % good_at)
    return says(loop(b, "again", ["check"], ["work"], "check is PASS", most).agent("after", ["again"]), check=["PASS", "FAIL"])


class Sessions(Base):
    def used(self, n):
        return [(e["session"], e["how"]) for e in self.ev("session") if e["node"] == n]

    def text(self, name):
        return (self.rd / "logs" / name).read_text(encoding="utf-8")

    def test_the_same_one_in_a_loop(self):
        self.new(keeps(repeat(3)))
        self.assertEqual(self.go(), "DONE")
        ids, hows = zip(*self.used("work"))
        self.assertEqual((len(set(ids)), hows), (1, ("new", "again", "again")))
        self.assertNotEqual(self.used("after")[0][0], ids[0])  # another step is another agent
        short, whole = self.text("work-2.again.md"), self.text("work-2.prompt.md")
        self.assertIn("\nWork.\n", whole)
        self.assertNotIn("\nWork.\n", short)
        for words in ("round 2 of at most 4", "You go on in the same session", str(self.rd / "logs" / "work-2.prompt.md"), "You must create: ", "check-1.out.txt"):
            self.assertIn(words, short)
        self.assertFalse((self.rd / "logs" / "work-1.again.md").exists())
        self.assertEqual([x["sessionNow"] for x in ho.view(*ho.load_run(self.rd), self.rd)["steps"] if x["step"] == "work"], ["again"])

    def test_a_new_one_each_time(self):
        self.new(keeps(repeat(3), work="new"))
        self.assertEqual(self.go(), "DONE")
        ids, hows = zip(*self.used("work"))
        self.assertEqual((len(set(ids)), hows), (3, ("new", "new", "new")))
        self.assertFalse((self.rd / "logs" / "work-2.again.md").exists())

    def test_steps_share_one(self):
        self.new(keeps(Build().agent("write").agent("other", ["write"]).agent("improve", ["other"]), write="author", improve="author"))
        self.assertEqual(self.go(), "DONE")
        (a, one), (b, two) = self.used("write")[0], self.used("improve")[0]
        self.assertEqual((a == b, one, two), (True, "new", "again"))
        self.assertNotEqual(self.used("other")[0][0], a)
        said = self.text("improve-1.again.md")
        self.assertIn("\nWork.\n", said)  # this step's task is new in the session, so it is told completely
        self.assertIn("Here you have worked on: 'Title write'", said)

    def test_a_program_that_cannot(self):
        self.new(repeat(2))
        self.assertEqual(self.go(), "DONE")
        self.assertEqual([how for _, how in self.used("work")], ["new", "new"])
        self.assertIn("can't open an old session", self.text("work-2.log"))

    def test_the_old_one_is_gone(self):
        self.new(keeps(repeat(2, "forget")))
        self.assertEqual(self.go(), "DONE")
        ids, hows = zip(*self.used("work"))
        self.assertEqual((len(set(ids)), hows), (2, ("new", "new")))
        self.assertIn("the old session can't be opened", self.text("work-2.log"))

    def test_open_in_air_between_two_rounds(self):
        """The user looks at the chat in Air while the work goes back: the agent goes on in a copy and still knows its task."""
        self.new(keeps(repeat(2, "opened")))
        self.assertEqual(self.go(), "DONE")
        (a, b), hows = zip(*self.used("work"))
        self.assertEqual((a != b, hows), (True, ("new", "copy")))
        self.assertIn("it goes on in the copy " + b, self.text("work-2.log"))
        self.assertTrue((self.rd / "logs" / "work-2.again.md").is_file())

    def test_after_a_failure_a_fresh_one(self):
        flag = self.project / "flag"
        b = keeps(Build().agent("a", (), "unless attempt two :: sleep 0", "crash_unless %s" % flag, budget={"retries": 1}))
        self.new(b)
        threading.Timer(1, lambda: None).start()
        run = threading.Thread(target=self.go)
        run.start()
        self.wait_for(lambda: self.ev("node-failed"))
        flag.write_text("x")
        run.join(30)
        ids, hows = zip(*self.used("a"))
        self.assertEqual((len(set(ids)), hows[-1]), (len(ids), "new"))

    def test_stop_and_go_on(self):
        flag = self.project / "flag"
        self.new(keeps(Build().agent("a", (), "sleep_if_no %s 60" % flag)))
        run = threading.Thread(target=self.go)
        run.start()
        self.wait_for(lambda: self.ev("session"))
        ho.send(self.rd, "CTRL", {"command": "stop"})
        run.join(30)
        flag.write_text("x")
        self.assertEqual(self.go(), "DONE")
        ids, hows = zip(*self.used("a"))
        self.assertEqual((len(set(ids)), hows), (1, ("new", "again")))
        self.assertIn("Your work was cut off", self.text("a-2.again.md"))

    def test_the_name_comes_first(self):
        b = Build().agent("a")
        b.prompts["prompts/a.md"] = maker.PROMPT_MARK + b.prompts["prompts/a.md"]
        self.new(b)
        self.go()
        self.assertTrue(self.text("a-1.prompt.md").startswith("Title a · Test plan\n\nWork.\n"))

    def test_refused(self):
        for sessions, words in (({"a": "x", "b": "x"}, "could run at the same time"), ({"a": "x", "c": "x"}, "the same agent, model and effort"),
                                ({"a": "Same"}, "must be same, new, or a name"), ({"a": 1}, "must be same, new, or a name"), ({"split": "new"}, "agent steps of the plan"), ({"nobody": "new"}, "agent steps of the plan")):
            with self.subTest(sessions):
                b = Build().node("split", "fan-out").agent("a", ["split"]).agent("b", ["split"]).node("j", "fan-in", ["a", "b"]).agent("c", ["j"], role="steer")
                b.sd["policies"]["sessions"] = sessions
                errs, _ = ho.check_plan(b.sd, self.save(b).parent, self.project)
                self.assertTrue(any(words in e for e in errs), errs)


class SessionsSurvive(test_hoghm.Survive):
    """Kill the controller after every single event of a run whose agents go on in their sessions: it always ends right."""
    test_many_crashes_in_one_run = test_killed_controller_leaves_no_agent = test_stop_and_resume = test_pause = test_one_controller_only = None
    test_lock_of_another_program_with_the_same_number = test_other_system = test_damage_is_noticed = test_plan_copy = None

    def test_crash_after_every_event(self):
        test = "import pathlib,sys;sys.exit(0 if '\"loop-back\"' in pathlib.Path(sys.argv[1],'events.jsonl').read_text() else 1)"
        for how in ("whole", "half"):
            n, went_on = 0, 0
            while True:
                n += 1
                shutil.rmtree(self.rd, ignore_errors=True)
                b = Build().agent("make").check("test", ["make"], test)
                b.sd["tools"][0]["command"].append(str(self.rd))
                self.new(keeps(says(loop(b, "again", ["test"], ["make"], "test is PASS").agent("last", ["again"]), test=["PASS", "FAIL"]), make="one", last="one"))
                r = self.crash(n, how)
                if r.returncode == 0:
                    break
                self.assertEqual(r.returncode, 9, r.stderr)
                for _ in range(5):
                    if self.go() == "DONE":
                        break
                self.assertEqual(self.st()["over"], "DONE", "event %d %s\n%s" % (n, how, (self.rd / "events.jsonl").read_text()[-5000:]))
                self.assertEqual(self.st()["nodes"]["again"]["rounds"], 1)
                uses = self.ev("session")
                # a session that was written down is never lost: everything after it goes on there
                self.assertEqual({e["session"] for e in uses}, {uses[0]["session"]}, "event %d %s" % (n, how))
                went_on += sum(e["how"] == "again" for e in uses)
            self.assertGreater(n, 12)
            self.assertGreater(went_on, 20)


SERVER = """import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" in m:
        r = {"tools": [{"name": "look"}, {"name": "ask"}]} if m["method"] == "tools/list" else {"protocolVersion": "2025-06-18", "capabilities": {}}
        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}}), flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
"""


class Given(Base):
    def setUp(self):
        super().setUp()
        for f, words in (("AGENTS.md", "Be kind."), ("docs/rules.md", "One file per thing."), (".agents/skills/count/SKILL.md", "---\nname: count\ndescription: >-\n  Counts\n  things.\n---\nCount."),
                         (".agents/skills/count/more/deep.txt", "deep"), ("server.py", SERVER), ("bad.py", "import sys\nsys.exit('no luck')")):
            (self.project / f).parent.mkdir(parents=True, exist_ok=True)
            (self.project / f).write_text(words, encoding="utf-8")

    def plan(self, **of_b):
        b = Build().agent("a").agent("b", ["a"])
        b.sd["roles"][0]["policyRef"] = "agents.w"
        b.sd["policies"].update(agents={"w": {"instructions": ["AGENTS.md"]}}, mcp={"good": {"command": ["{python}", "{project}/server.py"]}, "bad": {"command": ["{python}", "{project}/bad.py"]}})
        b.sd["policies"]["with"] = {"b": of_b}
        return b

    def test_each_step_gets_its_own(self):
        self.new(self.plan(skills=["count"], instructions=["docs/rules.md"], mcp=["good"]))
        (self.project / "docs/rules.md").write_text("changed later")
        self.assertEqual(self.go(), "DONE")
        a, b = [(self.rd / "logs" / (x + "-1.prompt.md")).read_text(encoding="utf-8") for x in "ab"]
        home = self.rd / "plan" / "v1" / "with"
        self.assertIn(str(home / "instructions" / "AGENTS.md"), a)
        self.assertNotIn("rules.md", a)
        self.assertNotIn("SKILL.md", a)
        for x in (home / "instructions" / "AGENTS.md", home / "instructions" / "docs-rules.md", home / "skills" / "count" / "SKILL.md"):
            self.assertIn(str(x), b)
        self.assertIn("(Counts things.)", b)
        self.assertEqual((home / "instructions" / "docs-rules.md").read_text(), "One file per thing.")  # what it was at the start
        self.assertEqual((home / "skills" / "count" / "more" / "deep.txt").read_text(), "deep")
        shown = {x["step"]: x for x in ho.view(*ho.load_run(self.rd), self.rd)["steps"]}
        self.assertEqual((shown["a"]["skills"], shown["b"]["skills"], shown["b"]["instructions"], shown["b"]["tools"]), ([], ["count"], ["AGENTS.md", "docs/rules.md"], ["good"]))

    def test_there_and_back(self):
        plan = self.save(self.plan(skills=["count"], instructions=["docs/rules.md"]))
        ho.af.write_json(self.d / "one.json", ho.export_plan(plan, self.project))
        target, _ = ho.import_plan(self.d / "one.json", self.d / "copy")
        other = self.d / "other project"
        other.mkdir()
        errs, _ = ho.check_plan(json.loads(target.read_text(encoding="utf-8")), target.parent, other)  # nothing of it is in that project
        self.assertEqual(errs, [])
        ho.new_run(target, other, self.rd, start_now=True)
        self.assertEqual((self.rd / "plan/v1/with/skills/count/more/deep.txt").read_text(), "deep")

    def test_refused(self):
        for of_b, words in (({"skills": ["nothing"]}, "skill 'nothing' (a folder with SKILL.md) was not found"), ({"instructions": ["no.md"]}, "instruction file 'no.md' was not found"), ({"mcp": ["other"]}, "names from policies.mcp"),
                            ({"tools": []}, "are known"), ({"skills": "count"}, "a list of texts"), ({"instructions": ["docs/rules.md", "docs-rules.md"]}, "too much alike")):
            with self.subTest(of_b):
                b = self.plan(**of_b)
                errs, _ = ho.check_plan(b.sd, self.save(b).parent, self.project)
                self.assertTrue(any(words in e for e in errs), errs)
        b = self.plan(skills=["nothing"])
        errs, warn = ho.check_plan(b.sd, self.save(b).parent)  # without the project nobody can know
        self.assertEqual(errs, [])
        self.assertTrue(any("maybe it is in the project" in w for w in warn))

    def test_the_check_tries_the_servers(self):
        for name, code, words in (("good", 0, "Tool server good: look, ask"), ("bad", 2, "Nothing was started")):
            b = self.plan(mcp=[name])
            r = self.cli("check", self.save(b), "--project", self.project, "--servers")
            self.assertEqual(r.returncode, code, r.stdout + r.stderr)
            self.assertIn(words, r.stdout + r.stderr)
        self.assertIn("no luck", r.stderr)

    def test_server_at_an_address(self):
        class Web(http.server.BaseHTTPRequestHandler):
            stream = False

            def do_POST(self):
                m = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "id" not in m:
                    self.send_response(202); self.send_header("Content-Length", "0"); self.end_headers()
                    return
                if m["method"] == "tools/list" and self.headers.get("Mcp-Session-Id") != "77":
                    self.send_error(400)
                    return
                body = json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [{"name": "list_projects"}]}}).encode()
                body = b"event: message\ndata: " + body + b"\n\n" if self.stream else body
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream" if self.stream else "application/json"); self.send_header("Mcp-Session-Id", "77"); self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        try:
            x = {"url": "http://127.0.0.1:%d/mcp" % web.server_port}
            for Web.stream in (False, True):
                self.assertEqual(parts.try_server(parts.server_entry(x, "idea", self.project, self.d), self.project), (["list_projects"], None))
        finally:
            web.shutdown()
            web.server_close()
        tools, problem = parts.try_server(parts.server_entry(x, "idea", self.project, self.d), self.project, 3)
        self.assertTrue(tools is None and problem)

    def test_a_silent_server(self):
        t = time.time()
        tools, problem = parts.try_server(parts.server_entry({"command": ["{python}", "-c", "import time; time.sleep(60)"]}, "x", self.project, self.d), self.project, 1)
        self.assertIn("no answer to 'initialize'", problem)
        self.assertLess(time.time() - t, 10)

    def test_the_short_plan(self):
        short = {"name": "s", "title": "S", "mcp": {"good": {"command": ["{python}", "{project}/server.py"]}}, "agents": {"w": {"agent": "codex", "instructions": ["AGENTS.md"]}}, "steps": [
            {"step": "look", "title": "Look", "task": "Look.", "mcp": ["good"], "skills": ["count"]}, {"step": "write", "title": "Write", "after": ["look"], "task": "Write.", "session": "author"},
            {"step": "judge", "title": "Judge", "after": ["write"], "task": "Judge.", "session": "new"}, {"step": "mend", "title": "Mend", "after": ["judge"], "task": "Mend.", "session": "author"}]}
        folder = self.d / "short"
        folder.mkdir()
        (folder / "short.json").write_text(json.dumps(short))
        sd = json.loads(maker.make(folder / "short.json", ho.check_plan)[0].read_text(encoding="utf-8"))
        self.assertEqual(sd["policies"]["sessions"], {"write": "author", "judge": "new", "mend": "author"})
        self.assertEqual(sd["policies"]["with"], {"look": {"mcp": ["good"], "skills": ["count"]}})
        self.assertEqual(sd["policies"]["agents"]["w"], {"model": "gpt-6.1-terra", "effort": "low", "where": "direct", "instructions": ["AGENTS.md"]})  # a chat in Air could not get the plan's servers
        for change, words in (({"session": "author"}, "must be same or new"), ({"steps": [dict(short["steps"][0], mcp=["no"])]}, "no tool server 'no'"), ({"steps": [dict(short["steps"][0], session="NEW")]}, "'session' must be same"),
                              ({"steps": [{"step": "t", "title": "T", "run": ["x"], "skills": ["count"]}]}, "only a task can have 'skills'"), ({"agents": {"w": {"agent": "codex", "where": "air"}}}, "Air's settings")):
            with self.subTest(words):
                self.assertTrue(any(words in e for e in maker.validate(dict(short, **change))), maker.validate(dict(short, **change)))


if __name__ == "__main__":
    unittest.main()
