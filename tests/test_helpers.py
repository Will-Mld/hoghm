"""Helpers: agents without a step that are asked over the bus (W42), the Hoghm agent with its console, and the commands end and by-hand (W45). No model:
    python3 -B -m unittest tests.test_helpers"""
import json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import ROOT, Base, Build, ho  # noqa: E402
import agent_flow as af  # noqa: E402
import hoghm_helpers as helpers  # noqa: E402
import hoghm_parts as parts  # noqa: E402


class Help(Base):
    def setUp(self):
        super().setUp()
        self.rd = self.project / ".hoghm" / "run"
        p = mock.patch.object(parts.Path, "home", lambda: self.d / "home")  # never the user's own cards
        p.start()
        self.addCleanup(p.stop)
        self.card("hoghm", instructions=["agents/hoghm.md"])
        self.card("support")
        self.threads = []

    def tearDown(self):
        if self.threads:
            helpers.stop()
            for t in self.threads:
                t.join(20)
                self.assertFalse(t.is_alive())
        super().tearDown()

    def card(self, name, **kw):
        f = self.project / ".hoghm/library/agents" / (name + ".json")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(dict({"about": "Helps with " + name, "onCall": True, "agent": {"agent": "fake-keep"}}, **kw)))

    def program(self):
        h = helpers.Helpers()
        t = threading.Thread(target=h.run, daemon=True)
        t.start()
        self.threads.append(t)
        self.wait_for(lambda: helpers.alive())
        return h

    def talk(self, *kinds):
        return [e for e in ho.EventLog(helpers.place() / "talk.jsonl").read()[0] if not kinds or e["event"] in kinds]

    def ask(self, text, **kw):
        return helpers.ask(self.project, text, seconds=40, **kw)


class FirstWords(Help):
    """Hoghm speaks first in the panel. Its program says it, without a model, and only what is true on this PC."""
    def hello(self, programs=(), relay=True, entry=True):
        import hoghm_care as care
        there = (self.d / "relay", relay)
        with mock.patch.object(helpers.bus, "agent_command", lambda kind: ["x"] if kind in programs else None), mock.patch.object(care, "relay_entry", lambda: there if relay else (None, False)), \
                mock.patch.object(care, "relay_old", lambda f: False), mock.patch.object(care, "hoghm_entry", lambda: helpers.hoghm_home.home() / "bin" / "hoghm-air.py" if entry else None):
            f = helpers.hoghm_home.home() / "bin" / "hoghm-air.py"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
            start = time.monotonic()
            x = helpers.hello(self.project)
            self.assertLess(time.monotonic() - start, 1)
        return x, [o["id"] for o in x["offers"]]

    def test_only_what_is_possible(self):
        self.card("hoghm", agent={"agent": "codex"})
        x, offers = self.hello(("codex", "claude"))
        self.assertEqual((x["first"], offers), (True, ["demo", "library", "plan", "air"]))
        self.assertIn("Codex, Claude Code", x["text"])
        self.assertIn("What do you want to get done?", x["text"])
        x, offers = self.hello(("codex",), relay=False, entry=False)
        self.assertEqual(offers, ["demo", "library", "plan", "air"])  # a plan is made in the panel, it needs no chat for planning
        self.assertIn("Not ready in Air yet", x["text"])
        x, offers = self.hello(("claude",))
        self.assertEqual(offers, ["demo", "library"])
        self.assertIn("To answer you I need Codex. Start a Codex chat in JetBrains Air once", x["text"])
        x, offers = self.hello()
        self.assertEqual(offers, ["demo", "library"])
        self.assertIn("I have found no agent program on this PC yet", x["text"])
        self.assertIn("Do you want to see it?", x["text"])
        self.assertFalse(helpers.place().exists())  # looking writes nothing

    def test_first_only_once(self):
        self.program()
        self.assertTrue(self.hello(("codex",))[0]["first"])
        self.assertEqual(self.cli("helpers", "hello", "--away", "--json", "--project", self.project).returncode, 0)
        self.assertFalse(self.hello(("codex",))[0]["first"])
        (helpers.place() / helpers.AWAY).unlink()
        self.ask("FAKE: answer ok")
        self.assertFalse(self.hello(("codex",))[0]["first"])

    def test_hoghm_knows_what_it_has_said(self):
        h = self.program()
        said = "Hello, I am Hoghm. What do you want to get done?"
        self.assertEqual(self.ask("FAKE: answer ok", seen=said)["text"], "ok")
        words = lambda who: h.words({"who": who, "helper": "hoghm", "text": "?", "project": str(self.project)}, {"about": "x"}, False)  # noqa: E731
        self.assertIn("Go on from there and don't greet again", words({"from": "user", "hello": "Another first word"}))
        self.assertNotIn(said, words({"from": "user", "hello": said}))  # once is enough
        self.assertNotIn("Go on from there", words({"from": "user"}))

    def test_the_command_takes_both(self):
        self.program()
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "hoghm.py"), "ask", "--stdin-json", "--json", "--project", str(self.project)], input=json.dumps({"words": "status", "hello": "Hello"}), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNone(json.loads(r.stdout)["problem"])
        self.assertIn("There is no question", self.cli("ask", "--project", self.project).stderr)


class ReadableAndApart(Help):
    """20 Dec, the first evening with the ZIP: Hoghm's agent was told to read a guide that it must not read, and its chats lay between the user's own ones."""
    def said(self, helper, card, again=False):
        return helpers.Helpers().words({"who": {"from": "user"}, "helper": helper, "text": "?", "project": str(self.project)}, card, again)

    def test_the_guide(self):
        said = self.said("hoghm", {"about": "x", "instructions": ["agents/hoghm.md"]})
        self.assertIn("Read this first: %s\n" % (ROOT / "guide/agents/hoghm.md"), said)
        self.assertIn("Hoghm's own files: %s" % ROOT, self.said("hoghm", {}, True))  # also when the chat goes on in another project

    def test_a_card_of_the_user_too(self):
        mine = self.d / "home/.hoghm/library/rules/mine.md"
        mine.parent.mkdir(parents=True)
        mine.write_text("my rule")
        self.assertIn("Read this first: %s\n" % mine, self.said("support", {"instructions": ["rules/mine.md"]}))

    def test_codex_chats_lie_beside_those_of_air(self):
        home, beside = self.d / "home", self.d / "codex-air"
        with mock.patch.dict(os.environ):
            os.environ.pop("CODEX_HOME", None)
            self.assertNotIn("CODEX_HOME", ho.agent_env("codex", "m", "low", beside_air=True))  # a PC without such chats
            beside.mkdir()
            (home / ".jetbrains").mkdir(parents=True)
            (home / ".jetbrains/acp.json").write_text(json.dumps({"agent_servers": {"Codex + messages": {"command": "node", "args": [], "env": {"CODEX_HOME": str(beside)}}}}))
            self.assertNotIn("CODEX_HOME", ho.agent_env("codex", "m", "low", beside_air=True))  # nobody has signed in there
            (beside / "auth.json").write_text("{}")
            self.assertEqual(ho.agent_env("codex", "m", "low", beside_air=True)["CODEX_HOME"], str(beside))
            self.assertNotIn("CODEX_HOME", ho.agent_env("codex", "m", "low"))  # a run from before goes on where its chats are
            self.assertNotIn("CODEX_HOME", ho.agent_env("claude", "m", "low", beside_air=True))
            os.environ["CODEX_HOME"] = "/mine"
            self.assertEqual(ho.agent_env("codex", "m", "low", beside_air=True)["CODEX_HOME"], "/mine")


class Supervisor(Help):
    """A helper that listens to the messages between the agents and may give advice. It is no step."""
    def setUp(self):
        super().setUp()
        self.card("lead", onCall=False, listens=True)

    def plan(self, says, kind="INFO", **kw):
        b = Build().agent("a", (), "tool flow_send " + json.dumps({"type": kind, "to": "b" if kind == "INFO" else "main", "text": "The price is 5.\nFAKE: answer " + says}), **kw)
        b.gate("ask", ["a"], "b").agent("b", ["ask"], "notes %s" % (self.d / "notes"))
        b.sd["policies"]["supervisor"] = "lead"
        return b

    def heard(self):
        return self.st().get("heard")

    def test_it_hears_and_advises(self):
        self.program()
        self.new(self.plan("{how}|TO b: Ask for the unit.|It may be euros.|TO a: Too late for you."))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        info, to_b, to_main = self.st()["messages"].values()
        self.assertEqual((info["from"], info["to"]), ("a", "b"))
        self.assertEqual((to_b["from"], to_b["type"], to_b["to"], to_b["text"]), ("lead", "INFO", "b", "Ask for the unit.\nIt may be euros."))
        self.assertEqual((to_main["to"], to_main["text"]), ("main", "(about 'a', which can't hear it now) Too late for you."))
        self.assertEqual((self.heard()["id"], self.heard()["times"]), (None, 1))
        self.answer()
        self.assertEqual(self.go(), "DONE")
        told = (self.rd / "logs" / "b-1.prompt.md").read_text()
        self.assertIn("lead -> b, INFO:\n| Ask for the unit.\n| It may be euros.", told)
        self.assertEqual(self.heard()["times"], 1)  # its own words, the gate and steps that went well don't wake it
        asked = [e for e in self.talk("asked")]
        self.assertEqual(len(asked), 1)
        self.assertIn("INFO from a to b:\n> The price is 5.", asked[0]["text"])
        self.assertIn("The agents' steps now: a: ", asked[0]["text"])

    def test_silence(self):
        self.program()
        self.new(self.plan("NOTHING"))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual((len(self.st()["messages"]), self.heard()["id"], self.heard()["problem"]), (1, None, None))

    def test_a_red_step_wakes_it(self):
        self.program()
        b = Build().agent("a").check("test", ["a"], "print('FAKE: answer TO main: The test looks in the wrong folder.'); print('red'); raise SystemExit(1)")
        b.gate("ask", ["test"], "b").agent("b", ["ask"])
        b.sd["policies"].update(supervisor="lead", outcomes={"test": ["green", "red"]})
        self.new(b)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.heard()["times"], 1)
        self.assertIn("Step 'test' (Title test) has ended: red. Its output: %s" % (self.rd / "logs" / "test-1.log"), self.talk("asked")[0]["text"])

    def test_nobody_waits_for_it(self):
        self.new(self.plan("x"))  # no helpers' program
        with mock.patch.object(ho, "HELPER_LIMIT", 1):
            self.assertEqual(self.go(), "WAITING_FOR_MAIN")
            self.answer()
            self.assertEqual(self.go(), "DONE")
        self.assertIn("no answer in", self.heard()["problem"])

    def test_the_controller_is_killed_while_it_listens(self):
        self.new(self.plan("TO b: Still here."))
        c = ho.Controller(self.rd, wait=False)
        with mock.patch.object(helpers, "put", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            c.run()
        self.program()
        self.go()
        self.assertIn("Still here.", [m["text"] for m in self.st()["messages"].values()])

    def test_who_it_can_be(self):
        self.assertNotIn("lead", helpers.on_call(self.project))  # it listens only in the run that has chosen it
        self.assertIn("lead", helpers.on_call(self.project, "lead"))
        for who, words in (("nobody", "The supervisor 'nobody' is not there"), ("a", "not of a step")):
            b = self.plan("x")
            b.sd["policies"]["supervisor"] = who
            with self.assertRaisesRegex(ho.Problem, words):
                self.new(b)
        self.assertEqual(ho.advice("All fine.\nTO x: one\ntwo\nTO y:\nTO main: three"), [("x", "one\ntwo"), ("main", "three")])
        self.assertEqual(ho.advice("NOTHING"), [])


class OnTheBus(Help):
    def asking(self, text, to="support", blocking=True):
        return Build().agent("a", (), "notes %s" % (self.d / "notes"), "tool flow_where {}", "tool flow_send " + json.dumps({"type": "QUESTION", "to": to, "blocking": blocking, "text": text}),
                               "later write \"{{out:a}}\" done", write=False)

    def test_a_step_asks_a_helper(self):
        self.program()
        self.new(self.asking("How do I sign in?\nFAKE: answer Use the menu, {how}."))
        self.assertEqual(self.go(), "DONE")
        q, a = self.st()["messages"].values()
        self.assertEqual((q["to"], q["helper"], q["open"], a["from"], a["to"], a["text"], a["helper"]), ("support", True, False, "support", "a", "Use the menu, new.", True))
        notes = (self.d / "notes").read_text()
        self.assertIn('"helpersYouCanAsk": {"hoghm": "Helps with hoghm", "support": "Helps with support"', notes)
        self.assertIn("from the helper 'support'", notes)
        self.assertIn("approves nothing", notes)
        self.assertIn("- support: Helps with support", (self.rd / "logs" / "a-1.prompt.md").read_text())
        log = (helpers.place() / "logs" / (helpers.name_of(self.rd, q["id"]) + ".log")).read_text()
        self.assertIn("Use the menu", log)
        self.assertEqual([e["event"] for e in self.talk()], ["started", "asked", "woken", "process", "session", "answered", "given"])

    def test_the_helper_comes_later_and_the_run_is_restarted(self):
        """The question is saved, so neither side needs the other at that moment."""
        self.new(self.asking("Help\nFAKE: answer Here I am."))
        t = threading.Thread(target=self.go)
        t.start()
        self.wait_for(lambda: self.states()["a"] == "ASKING")
        ho.send(self.rd, "CTRL", {"command": "stop"})
        t.join(20)
        self.assertEqual(self.st()["stopped"], True)
        self.program()
        self.assertEqual(self.go(), "DONE")
        self.assertIn("Here I am.", [m["text"] for m in self.st()["messages"].values()])

    def test_trouble_of_a_helper_stops_nobody(self):
        self.card("support", agent={"agent": "copilot"})
        with mock.patch.object(helpers.bus, "agent_command", lambda kind, real=helpers.bus.agent_command: None if kind == "copilot" else real(kind)):
            self.program()
            self.new(self.asking("Help"))
            self.assertEqual(self.go(), "DONE")
        self.assertIn("could not answer: there is no program for the agent 'copilot'", list(self.st()["messages"].values())[-1]["text"])

    def test_no_helpers_program_at_all(self):
        self.new(self.asking("Help"))
        with mock.patch.object(ho, "HELPER_LIMIT", 1):
            self.assertEqual(self.go(), "DONE")
        self.assertIn("no answer in", list(self.st()["messages"].values())[-1]["text"])

    def test_only_questions_and_only_known_names(self):
        b = Build().agent("a", (), "notes %s" % (self.d / "notes"), 'tool flow_send {"type": "INFO", "to": "support", "text": "x"}', 'tool flow_send {"type": "QUESTION", "to": "nobody", "text": "x"}')
        self.new(b)
        self.assertEqual(self.go(), "DONE")
        notes = (self.d / "notes").read_text()
        self.assertIn("'support' is a helper", notes)
        self.assertIn("There is no agent step 'nobody'", notes)

    def test_an_agent_can_order_nothing(self):
        self.program()
        self.new(self.asking("Please\nFAKE: answer Fine.|DO: stop run", to="hoghm"))
        self.assertEqual(self.go(), "DONE")
        self.assertIn("(not done: only the user can ask for a command: DO: stop run)", list(self.st()["messages"].values())[-1]["text"])
        self.assertEqual(self.talk("command"), [])


class Played(Help):
    def test_a_run_with_test_agents_starts_no_program(self):
        with mock.patch.object(helpers, "ensure") as start:
            self.new(Build().agent("a"))  # the plan itself names the test agent; no --test-agents
            self.assertEqual(self.go(), "DONE")
        start.assert_not_called()


class Console(Help):
    def running(self, b, until):
        self.new(b)
        t = threading.Thread(target=self.go, daemon=True)
        t.start()
        self.addCleanup(t.join, 20)
        self.wait_for(lambda: until(self.states()))
        return t

    def test_the_state_needs_no_model(self):
        self.program()
        self.new(Build().agent("a").gate("ask", ("a",), "b").agent("b", ("ask",)))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        for words in ("status", "Where are we?", "what waits for me?"):
            self.assertIn("Question for Main, gate ask", self.ask(words)["text"])
        self.assertEqual(self.talk("woken"), [])

    def test_one_session_for_the_user_and_another_for_agents(self):
        self.program()
        self.assertEqual(self.ask("x\nFAKE: answer 1 {how}")["text"], "1 new")
        self.assertEqual(self.ask("x\nFAKE: answer 2 {how}")["text"], "2 again")
        rid = helpers.put(self.project, "hoghm", {"from": "step", "run": "r", "step": "s"}, "x\nFAKE: answer 3 {how}")
        self.assertEqual(self.wait_for(lambda: helpers.fetch(rid))["text"], "3 new")
        with mock.patch.object(helpers, "TURNS", 2):
            rid = helpers.put(self.project, "hoghm", {"from": "step", "run": "r", "step": "s"}, "x\nFAKE: answer 4 {how}")
            self.assertEqual(self.wait_for(lambda: helpers.fetch(rid))["text"], "4 again")
            rid = helpers.put(self.project, "hoghm", {"from": "step", "run": "r", "step": "s"}, "x\nFAKE: answer 5 {how}")
            self.assertEqual(self.wait_for(lambda: helpers.fetch(rid))["text"], "5 new")  # long talks of agents drift
            self.assertEqual(self.ask("x\nFAKE: answer 6 {how}")["text"], "6 again")  # the user's talk stays one chat

    def opened_elsewhere(self, n=-1):
        """As if the user looks at the chat in Air."""
        f = Path(tempfile.gettempdir()) / "hoghm-fake-sessions" / (self.talk("session")[n]["session"] + ".open")
        f.touch()
        self.addCleanup(f.unlink)

    def test_the_chat_is_open_in_air(self):
        """19 Dec: Codex lets only one program write into a chat. Hoghm took a new chat that knew nothing, and said nothing."""
        self.program()
        self.assertEqual(self.ask("x\nFAKE: answer 1 {how}")["text"], "1 new")
        self.opened_elsewhere()
        self.assertEqual(self.ask("x\nFAKE: answer 2 {how}")["text"], helpers.LOCKED + "\n2 again")
        self.assertEqual(self.ask("x\nFAKE: answer 3 {how}")["text"], "3 again")  # the copy is the chat now, and that is said only once
        a, b, c = [e["session"] for e in self.talk("session")]
        self.assertTrue(a != b == c)

    def test_no_copy_possible(self):
        no = Path(tempfile.gettempdir()) / "hoghm-fake-sessions" / "no-copies"
        self.program()
        self.ask("What is MAPLE?\nFAKE: answer A tree.")
        no.touch()
        self.addCleanup(no.unlink)
        self.opened_elsewhere()
        with mock.patch.object(helpers.Helpers, "words", autospec=True, side_effect=helpers.Helpers.words) as words:
            self.assertEqual(self.ask("y\nFAKE: answer 2 {how}")["text"], helpers.ANEW + "\n2 new")
        self.assertIn("The user: What is MAPLE?\nFAKE: answer A tree.\nYou: A tree.", [c.args[4] for c in words.call_args_list if len(c.args) > 4][0])

    def test_a_note_on_the_way_is_no_answer(self):
        """19 Dec: a tool was refused, the agent ended its turn, and its first note was shown as the answer."""
        self.program()
        self.assertEqual(self.ask("x\nFAKE: halfway I'll read the instructions first.")["text"], "done (fake)")
        log = next((helpers.place() / "logs").glob("*.log")).read_text()
        self.assertIn("the turn ended without an answer", log)

    def test_one_trouble_does_not_end_the_chat(self):
        self.program()
        self.assertEqual(self.ask("x\nFAKE: answer 1 {how}")["text"], "1 new")
        self.assertTrue(self.ask("x\nFAKE: crash")["problem"])
        self.assertEqual(self.ask("x\nFAKE: answer 3 {how}")["text"], "3 again")

    def test_commands(self):
        self.program()
        flag = self.d / "flag"
        t = self.running(Build().agent("a", (), "notes %s" % (self.d / "notes"), "sleep_if_no %s 60" % flag).agent("b", ("a",)), lambda s: s["a"] == "RUNNING")
        x = self.ask("pause it\nFAKE: answer I pause it.|DO: pause run")
        self.assertEqual((x["text"], x["commands"][0]["state"]), ("I pause it.", "DONE"))
        self.wait_for(lambda: self.st()["paused"])
        x = self.ask("FAKE: answer ok|DO: tell run a: use  blue|DO: tell run a: use {how} red\nTell a: use blue")
        self.assertEqual([c["state"] for c in x["commands"]], ["DONE", "ASKS"])  # the second ones are not the user's words
        self.wait_for(lambda: [m["text"] for m in self.st()["messages"].values()] == ["use  blue"])
        x = self.ask("%s\nFAKE: answer |DO: explode run|DO: stop|DO: tell run a|DO: pause other|DO: end run a: too slow" % "end a")
        self.assertEqual([c["state"] for c in x["commands"]], ["REFUSED", "ASKS"])
        self.assertIn("There is no run 'other'", x["commands"][0]["said"])
        self.assertEqual(x["text"].count("(not possible: "), 3)
        self.assertEqual(self.states()["a"], "RUNNING")  # nothing before the yes
        ref = x["commands"][1]["ref"]
        self.assertIn("Done", self.ask("yes", confirm={"ref": ref, "yes": True})["text"])
        self.assertEqual((self.states()["a"], self.st()["nodes"]["a"]["error"]), ("FAILED", "ended by the user: too slow"))
        self.assertIn("Nothing waits", self.ask("yes", confirm={"ref": ref, "yes": True})["problem"])
        self.assertIn("Nothing waits", self.ask("yes", confirm={"ref": "k-nonsense", "yes": True})["problem"])
        t.join(20)
        flag.touch()
        x = self.ask("again\nFAKE: answer |DO: retry run a|DO: unpause run|DO: resume run")
        self.assertEqual([c["state"] for c in x["commands"]], ["DONE"] * 3)
        self.wait_for(lambda: self.st()["over"] == "DONE", 40)
        self.assertEqual(self.st()["nodes"]["a"]["attempt"], 2)
        self.wait_for(lambda: ho.lock_owner(self.rd) == "gone")

    def test_no_to_a_command(self):
        self.program()
        self.new(Build().agent("a"))
        x = self.ask("stop\nFAKE: answer |DO: stop run")
        self.assertEqual(self.ask("no", confirm={"ref": x["commands"][0]["ref"], "yes": False})["text"], "Not done: The user said no.")
        self.assertEqual(self.talk("command")[-1]["state"], "DECLINED")
        rid = helpers.put(self.project, "hoghm", {"from": "step", "run": "r", "step": "s"}, "x\nFAKE: answer not for the console")
        self.wait_for(lambda: helpers.fetch(rid))
        x, = json.loads(self.cli("helpers", "history", "--json", "--project", self.project).stdout)
        self.assertEqual((x["question"][:4], x["text"], x["commands"][0]["state"]), ("stop", "", "DECLINED"))
        self.assertIn("You: stop", self.cli("helpers", "history", "--project", self.project).stdout)

    def test_a_gate_stays_the_users(self):
        self.program()
        self.new(Build().agent("a").gate("ask", ("a",), "b").agent("b", ("ask",)))
        self.go()
        x = self.ask("say yes\nFAKE: answer |DO: answer run ask: yes|DO: approve run")
        self.assertEqual((x["commands"], x["text"].count("(not possible: ")), ([], 2))
        self.assertEqual(self.states()["ask"], "OPEN")

    def test_by_hand(self):
        self.program()
        self.running(Build().agent("a", (), "hang").agent("b", ("a",)), lambda s: s["a"] == "RUNNING")
        r = self.cli("by-hand", self.rd, "a", "--words", "I did it")
        self.assertEqual(r.returncode, 2)
        self.assertIn("expected file is missing", r.stderr)
        self.assertEqual(self.states()["a"], "RUNNING")
        (self.rd / "out").mkdir(exist_ok=True)
        (self.rd / "out" / "a.txt").write_text("mine")
        r = self.cli("by-hand", self.rd, "a", "--words", "I did it")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Saved."), r.stderr)
        self.wait_for(lambda: self.st()["over"] == "DONE")
        self.assertIn("done by hand", self.cli("where", self.rd).stdout)
        self.assertIn("over", self.cli("end", self.rd, "b", "--words", "x").stderr)

    def test_end_needs_a_working_step(self):
        self.new(Build().agent("a").gate("ask", ("a",), "b").agent("b", ("ask",)))
        self.go()
        for step in ("a", "ask", "nobody"):
            self.assertIn("only a step that is working", self.cli("end", self.rd, step, "--words", "x").stderr)
            self.assertIn("finished by hand", self.cli("by-hand", self.rd, step, "--words", "x").stderr)


class PlansFromTheTalk(Help):
    """23 Dec: a beginner told Hoghm in the panel what was wanted, and was sent to Air or to a JSON file. Now Hoghm's answer holds the plan."""
    GOOD = {"name": "haiku", "title": "Write a haiku", "agents": {"w": {"agent": "codex", "model": "gpt-6.1-terra", "effort": "low"}},
            "steps": [{"step": "write", "title": "Write it", "task": "Write a haiku into haiku.txt."}, {"step": "check", "title": "Check it", "after": ["write"], "task": "Count the syllables."}]}

    def said(self, plan, first="PLAN:", words="Two steps."):
        return "FAKE: answer %s|%s|%s|END PLAN" % (words, first, json.dumps(plan))

    def runs(self):
        return ho.runs_of(self.project)

    def test_a_plan_waits_for_the_user(self):
        self.program()
        self.ask("I like winter.\nFAKE: answer What do you want?")
        x = self.ask("Two agents, please.\n" + self.said(self.GOOD))
        self.assertEqual((x["text"], x["problem"], [c["state"] for c in x["commands"]]), ("Two steps.", None, ["DONE"]), x)
        self.assertIn("Write a haiku", x["commands"][0]["said"])
        run, = self.runs()
        self.assertEqual((run["runDir"], run["status"], run["controller"]), (x["commands"][0]["run"], "WAITING_FOR_MAIN", "gone"))
        self.assertFalse((self.project / "haiku.txt").exists())
        task = (self.project / ".hoghm/work/haiku/TASK.md").read_text(encoding="utf-8")
        self.assertLess(task.index("I like winter."), task.index("Two agents, please."))
        self.assertEqual(helpers.history(self.project)[-1]["commands"][0]["run"], run["runDir"])
        x = self.ask("Shorter.\n" + self.said(dict(self.GOOD, title="A short one"), "PLAN instead %s:" % run["run"]))
        self.assertEqual(x["commands"][0]["state"], "DONE", x)
        open_ones = [r for r in self.runs() if r["status"] == "WAITING_FOR_MAIN"]
        self.assertEqual([r["runDir"] for r in open_ones], [x["commands"][0]["run"]])
        self.assertIn("Two agents, please.", (Path(self.project) / ".hoghm/work/haiku-2/TASK.md").read_text(encoding="utf-8"))

    def test_a_refused_plan_goes_back_to_the_agent(self):
        self.program()
        bad = dict(self.GOOD, steps=[{"step": "write", "title": "x", "task": "x", "after": ["nobody"]}])
        with mock.patch.object(helpers, "REFUSED", "%s\n" + self.said(self.GOOD, words="Corrected.")):
            x = self.ask("go\n" + self.said(bad))
        self.assertEqual((x["text"], x["commands"][0]["state"], len(self.runs())), ("Corrected.", "DONE", 1), x)
        with mock.patch.object(helpers, "REFUSED", "%s\n" + self.said(bad)):
            x = self.ask("go\n" + self.said(bad))
        self.assertIn("could not make a plan", x["problem"])
        self.assertEqual((len(self.runs()), sorted(d.name for d in (self.project / ".hoghm/work").iterdir())), (1, ["haiku"]))  # nothing is left of it

    def test_a_refusal_is_not_hidden(self):
        """The agent may answer a refusal with words alone: then the user must hear that there is no plan."""
        self.program()
        bad = dict(self.GOOD, steps=[{"step": "write", "title": "x", "task": "x", "after": ["nobody"]}])
        with mock.patch.object(helpers, "REFUSED", "%s\nFAKE: answer I have changed it."):
            x = self.ask("go\n" + self.said(bad))
        self.assertIn("I have changed it.", x["text"])
        self.assertIn("No plan was made", x["text"])
        self.assertEqual((x["commands"], self.runs()), ([], []))

    def test_an_offer_that_was_cut_off(self):
        """The new run is there, the old one was not put away yet, and the program did not say so."""
        import hoghm_planned as planned
        first = planned.make(str(self.project), self.GOOD, "x")
        old = planned.offer(str(self.project), first)[2]
        made = dict(planned.make(str(self.project), dict(self.GOOD, title="Second"), "y"), instead=old)
        real = subprocess.run

        def slow(args, **kw):
            real([a for a in args if a not in ("--instead", old)], **kw)
            raise subprocess.TimeoutExpired(args, 90)
        with mock.patch.object(planned.subprocess, "run", slow):
            done, said, run = planned.offer(str(self.project), made)
        self.assertTrue(done, said)
        self.assertEqual([r["runDir"] for r in self.runs() if r["status"] == "WAITING_FOR_MAIN"], [run])
        self.assertTrue((Path(old) / "hidden").exists())
        self.assertEqual(planned.offer(str(self.project), made)[2], run)  # asked again: the same one

    def test_only_the_user_gets_a_plan(self):
        self.program()
        rid = helpers.put(self.project, "hoghm", {"from": "step", "run": "r", "step": "s"}, "x\n" + self.said(self.GOOD))
        self.wait_for(lambda: helpers.fetch(rid))
        self.assertEqual((helpers.fetch(rid)["commands"], self.runs()), ([], []))

    def test_the_block(self):
        import hoghm_planned as planned
        for text in ("PLAN:\n{\"a\": 1}\nEND PLAN", "Hi\n```json\nPLAN:\n{\"a\": 1}\nEND PLAN\n```\nBye", "PLAN:\n```json\n{\"a\": 1}\n```\nEND PLAN"):
            rest, short, instead = planned.taken(text)
            self.assertEqual((short, instead), ({"a": 1}, None), text)
            self.assertNotIn("`", rest)
        self.assertEqual(planned.taken("I plan: nothing"), ("I plan: nothing", None, None))
        for text in ("PLAN:\n{\"a\": 1}", "PLAN:\n{a}\nEND PLAN", "PLAN:\n[]\nEND PLAN", "PLAN:\n{}\nEND PLAN\nPLAN:\n{}\nEND PLAN"):
            self.assertRaises(planned.Trouble, planned.taken, text)


class Crash(Help):
    def test_killed_at_every_event(self):
        """The program is killed right after each of its events. Nothing is lost and no command is given up."""
        self.new(Build().agent("a"))
        n = 0
        while n < 40:
            n += 1
            h = helpers.Helpers()
            (helpers.place() / "talk.jsonl").unlink(missing_ok=True)
            (self.rd / "inbox").mkdir(exist_ok=True)
            [f.unlink() for f in (self.rd / "inbox").glob("*.json")]
            rid = helpers.put(self.project, "hoghm", {"from": "user"}, "x\nFAKE: answer fine|DO: pause run")
            real, count = h.emit, [0]

            class Killed(BaseException):
                pass

            def emit(kind, **kw):
                e = real(kind, **kw)
                count[0] += 1
                if count[0] == n:
                    raise Killed()
                return e
            h.emit = emit
            t = threading.Thread(target=self.quiet, args=(h.run, Killed))
            t.start()
            self.wait_for(lambda: not t.is_alive() or (helpers.place() / "answers" / (rid + ".json")).exists() and count[0] >= 8)
            over = t.is_alive()
            if over:
                helpers.stop()
                t.join(20)
            else:
                h = self.program()
                self.wait_for(lambda: helpers.fetch(rid))
                helpers.stop()
                self.threads.pop().join(20)
            a = helpers.fetch(rid)
            self.assertEqual((a["text"], a["commands"][0]["state"]), ("fine", "DONE"), n)
            self.assertGreaterEqual(len(list((self.rd / "inbox").glob("*.json"))), 1)
            helpers.fetched(rid)
            if over:
                break
        self.assertGreater(n, 7)

    def quiet(self, run, kind):
        try:
            run()
        except kind:
            pass

    def test_strange_questions(self):
        """Damaged or strange files end neither the program nor the next question."""
        inbox = helpers.place() / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "1.json").write_text("{")
        (inbox / "2.json").write_text("[]")
        for k, who in enumerate(({}, {"from": "user", "confirm": "x"}, {"from": "user", "confirm": {"ref": 5, "yes": "yes"}}, {"from": "step"})):
            (inbox / ("q%d.json" % k)).write_text(json.dumps({"id": "q%d" % k, "helper": "hoghm", "who": who, "text": "FAKE: answer fine", "project": str(self.project)}))
        self.program()
        self.assertEqual(self.ask("x\nFAKE: answer ok")["text"], "ok")
        for k in (0, 1, 2):
            self.assertTrue(helpers.fetch("q%d" % k)["problem"])
        self.assertEqual(self.wait_for(lambda: helpers.fetch("q3"))["text"], "fine")

    def test_only_one_program(self):
        self.program()
        with self.assertRaisesRegex(ho.Problem, "already there"):
            helpers.Helpers().run()
        self.assertTrue(helpers.alive())

    def test_by_command_line(self):
        env = {k: v for k, v in os.environ.items() if k != "HOGHM_NO_HELPERS"}
        with mock.patch.dict(os.environ, env, clear=True):
            r = self.cli("ask", "x\nFAKE: answer hello|DO: stop run", "--project", self.project)
            self.assertIn("hello\nWaits for your yes: stop run\n  yes k-", r.stdout)
            ref = r.stdout.split("  yes ")[1].split()[0]
            self.assertIn("Refused: There is no run 'run'", self.cli("yes", ref, "--project", self.project).stdout)
            self.assertIn("is there.", self.cli("helpers", "--project", self.project).stdout)
            x = json.loads(self.cli("ask", "x\nFAKE: answer hello", "--json", "--project", self.project).stdout)
            self.assertEqual(x["id"], json.loads(self.cli("helpers", "history", "--json", "--project", self.project).stdout)[-1]["id"])
            away = self.project.with_name("moved")  # nothing holds the folder, also on Windows
            self.project.rename(away)
            away.rename(self.project)
            self.assertIn("is not there", self.cli("helpers", "stop", "--project", self.project).stdout)


if __name__ == "__main__":
    unittest.main()
