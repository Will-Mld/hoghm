"""The Hoghm home: versions, launchers, further homes, and the one chat with Hoghm in Air. No model:
    python3 -B -m unittest tests.test_home"""
import json, os, shutil, subprocess, sys, threading, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import ROOT, Base, Build, ho  # noqa: E402
from test_helpers import Help  # noqa: E402
import hoghm_air as air  # noqa: E402
import hoghm_care as care  # noqa: E402
import hoghm_chat as chat  # noqa: E402
import hoghm_helpers as helpers  # noqa: E402
import hoghm_home  # noqa: E402
import hoghm_library as library  # noqa: E402


class Homes(Base):
    def setUp(self):
        super().setUp()
        self.h = self.d / "my home"
        p = mock.patch.dict(os.environ, {"HOGHM_HOME": str(self.h), "HOME": str(self.d / "home"), "USERPROFILE": str(self.d / "home")})
        p.start()
        self.addCleanup(p.stop)
        (self.d / "home").mkdir(exist_ok=True)

    def packed(self, version, build):
        """A packed Hoghm, as it is in the plugin."""
        d = self.d / ("zip-" + build)
        shutil.copytree(ROOT, d, ignore=lambda folder, names: [n for n in names if n in ("tests", "docs", "idea-plugin", "idea-plugin-tests", "tools", ".git", "__pycache__", "evidence") or n.endswith(".zip")])
        (d / "VERSION").write_text(version + "\n")
        (d / "BUILD").write_text(build + "\n")
        return d

    def put(self, d, *more):
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(d / "hoghm.py"), "home", "install", "--json", "--hoghm-home", str(self.h), *more], capture_output=True, text=True, encoding="utf-8")
        return json.loads(r.stdout) if r.returncode == 0 else r.stderr

    def test_versions(self):
        self.h.mkdir()
        a = self.packed("0.4.0", "app-0.4.0-aaaa")
        x = self.put(a)
        self.assertEqual((x["version"], x["home"], x["app"], x["note"]), ("0.4.0", str(self.h), str(self.h / "app/app-0.4.0-aaaa"), None))
        (self.h / "library/rules").mkdir(parents=True)
        (self.h / "library/rules/mine.md").write_text("mine")
        # the launcher leads to it, from any folder, and works in this home
        run = self.h / "bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm")
        env = {k: v for k, v in os.environ.items() if k != "HOGHM_HOME"}
        shown = json.loads(subprocess.run([str(run), "home", "--json"], capture_output=True, text=True, env=env, cwd=self.d).stdout)
        self.assertEqual((shown["home"], shown["version"]), (str(self.h), "0.4.0"))
        self.assertIn("app-0.4.0-aaaa` (its own pages", (self.h / "AGENTS.md").read_text(encoding="utf-8"))
        explained = (self.h / "README.md").read_text(encoding="utf-8")  # everything that lies here is explained to people
        self.assertEqual([x.name for x in self.h.iterdir() if x.name[0] != "." and "`%s`" % x.name not in explained and x.name != "README.md"], [])
        # the same version with other files counts; a newer one counts; an older one changes nothing
        self.assertEqual(self.put(self.packed("0.4.0", "app-0.4.0-bbbb"))["app"], str(self.h / "app/app-0.4.0-bbbb"))
        self.assertEqual(self.put(self.packed("0.10.0", "app-0.10.0-cccc"))["version"], "0.10.0")
        x = self.put(a)
        self.assertEqual((x["version"], x["app"]), ("0.10.0", str(self.h / "app/app-0.10.0-cccc")))
        self.assertIn("newer Hoghm 0.10.0", x["note"])
        self.assertIn("keeper.py", run.read_text())  # it chooses the version, see test_keeper
        self.assertEqual(json.loads(subprocess.run([str(run), "home", "--json"], capture_output=True, text=True, env=env, cwd=self.d).stdout)["version"], "0.10.0")
        self.assertEqual(sorted(d.name for d in (self.h / "app").iterdir()), ["app-0.10.0-cccc", "app-0.4.0-aaaa", "app-0.4.0-bbbb"])  # a run may still work with the old ones
        self.assertEqual((self.h / "library/rules/mine.md").read_text(), "mine")
        # a home of a later kind is not touched
        d = json.loads((self.h / "home.json").read_text())
        (self.h / "home.json").write_text(json.dumps(dict(d, format=2, version="2.0.0")))
        self.assertIn("belongs to a newer Hoghm (2.0.0)", self.put(a))

    def test_its_python_comes_along_and_stays(self):
        py = self.d / "python"
        (py / "bin").mkdir(parents=True)
        (py / "BUILD").write_text("python-9.9\n")
        exe = "python.exe" if os.name == "nt" else "bin/python3"
        (py / exe).write_text("x")
        a = self.packed("0.4.0", "app-0.4.0-aaaa")
        self.assertEqual(self.put(a, "--python", str(py))["python"], str(self.h / "python/python-9.9" / exe))
        self.assertIn("python-9.9", (self.h / "bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm")).read_text())
        self.assertEqual(self.put(a)["python"], str(self.h / "python/python-9.9" / exe))

    def test_two_at_once(self):
        a, got = self.packed("0.4.0", "app-0.4.0-aaaa"), []
        ts = [threading.Thread(target=lambda: got.append(self.put(a))) for _ in range(4)]
        [t.start() for t in ts]
        [t.join(180) for t in ts]
        self.assertEqual([type(x) for x in got], [dict] * 4, got)  # else what the failing ones said
        self.assertEqual([x["app"] for x in got], [str(self.h / "app/app-0.4.0-aaaa")] * 4)
        self.assertEqual([x.name for x in (self.h / "app").iterdir()], ["app-0.4.0-aaaa"])
        self.assertFalse((self.h / ".lock").exists())

    def test_old_versions_go(self):
        self.put(self.packed("0.4.0", "app-0.4.0-aaaa"))
        for n in range(6):
            d = self.h / "app" / ("app-0.3.%d-x" % n)
            d.mkdir()
            os.utime(d, (time.time() - (100 - n) * 86400,) * 2)
        self.put(self.packed("0.4.1", "app-0.4.1-bbbb"))
        self.assertEqual(sorted(d.name for d in (self.h / "app").iterdir()), ["app-0.3.4-x", "app-0.3.5-x", "app-0.4.0-aaaa", "app-0.4.1-bbbb"])

    def test_further_homes(self):
        team = self.d / "team"
        for h, words in ((self.h, "mine"), (team, "of the team")):
            (h / "library/rules").mkdir(parents=True)
            (h / "library/rules/colour.md").write_text("# %s\n" % words)
        (team / "library/rules/only-there.md").write_text("# there\n")
        self.assertIsNone(library.page("only-there", self.project))
        r = self.cli("home", "add", team)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("also:     %s" % team, r.stdout)
        self.assertEqual(library.page("only-there", self.project), "# there\n")
        self.assertEqual(library.page("colour", self.project), "# mine\n")  # the main home is nearer
        self.assertEqual({x["name"]: x["source"] for x in library.shelf(self.project)["rules"] if x["name"] in ("colour", "only-there")}, {"colour": "home", "only-there": str(team)})
        shutil.rmtree(team)
        self.assertIn("NOT THERE: %s" % team, self.cli("home").stdout)  # a drive that is away hides nothing else
        self.assertFalse({x["name"]: x["ok"] for x in care.check(self.project)}["Hoghm home"])
        self.cli("home", "drop", team)
        self.assertEqual(hoghm_home.read("settings.json")["also"], [])
        self.assertIn("is the main home already", self.cli("home", "add", self.h).stderr)

    def test_a_run_goes_on_in_its_home(self):
        self.h.mkdir()
        self.new(Build().agent("a").gate("ask", ("a",), "b").agent("b", ("ask",)))
        self.assertEqual(json.loads((self.rd / "events.jsonl").read_text().splitlines()[0])["home"], str(self.h))
        with mock.patch.dict(os.environ):
            del os.environ["HOGHM_HOME"]
            self.assertEqual(hoghm_home.settle(None, self.rd), self.h)
            self.assertEqual(os.environ["HOGHM_HOME"], str(self.h))  # its helpers and agents work in the same one
            self.assertEqual(hoghm_home.settle(str(self.d / "home"), self.rd), self.d / "home")  # what the user says counts
        self.assertIn("This Hoghm home is not there", self.cli("where", self.rd, "--hoghm-home", self.d / "nowhere").stderr)


class InAir(Help):
    """The agent "Hoghm" between Air and its program."""
    A, B = "/work/shop", "/work/other"

    def setUp(self):
        super().setUp()
        self.agent, self.air = [], []
        self.home = str(hoghm_home.home())
        Path(self.home).mkdir(parents=True, exist_ok=True)
        self.b = chat.Between(self.agent.append, self.air.append)

    def say(self, method, n=None, **p):
        self.b.from_air({"jsonrpc": "2.0", "method": method, "params": p, **({"id": n} if n else {})})
        return self.agent[-1] if self.agent else None

    def back(self, n, **r):
        self.b.from_agent({"jsonrpc": "2.0", "id": n, "result": r})
        return self.air[-1]

    def test_every_project_sees_the_one_chat(self):
        helpers.share(lambda d: d["chats"].update(hoghm={"id": "T1", "in": self.A}))
        a, b = chat.name_in(self.A, "T1"), chat.name_in(self.B, "T1")
        self.assertNotEqual(a, b)
        self.assertEqual(chat.real(a)[0], "T1")
        uuid = "01a00000-1111-7222-8333-444444444444"
        self.assertEqual((chat.real(uuid), chat.real(chat.name_in(self.A, uuid))[0]), ((uuid, None), uuid))
        for n, (p, name) in enumerate(((self.A, a), (self.B, b)), 1):
            self.assertEqual(self.say("session/list", n, cwd=p, _meta={"x": 1})["params"], {"cwd": self.home, "_meta": {"x": 1}})
            self.assertEqual(self.back(n, sessions=[{"sessionId": "T1", "cwd": self.home, "title": "Hoghm"}], nextCursor=None)["result"]["sessions"], [{"sessionId": name, "cwd": p, "title": "Hoghm"}])
        self.assertEqual(self.say("_session/batch_get", 3, sessionIds=[a, b])["params"]["sessionIds"], ["T1"])
        self.assertEqual([(x["sessionId"], x["cwd"]) for x in self.back(3, sessions=[{"sessionId": "T1", "cwd": self.home}])["result"]["sessions"]], [(a, self.A), (b, self.B)])
        self.say("_session/list/subscribe", 4, cwd=self.B)
        self.back(4, subscriptionId="s")
        self.b.from_agent({"method": "_session/list/changes", "params": {"subscriptionId": "s", "sessions": [{"sessionId": "T1", "cwd": self.home}], "removed": ["T0"]}})
        self.assertEqual(self.air[-1]["params"], {"subscriptionId": "s", "sessions": [{"sessionId": b, "cwd": self.B}], "removed": [chat.name_in(self.B, "T0")]})

    def test_what_belongs_to_others_stays_away(self):
        helpers.share(lambda d: (d["apart"].update(T2="", T3=helpers.mark(self.A)), d["chats"].update(hoghm={"id": "T1", "in": self.A})))
        rows = [{"sessionId": x, "cwd": self.home} for x in ("T1", "T2", "T3")]
        self.assertEqual([chat.real(x["sessionId"])[0] for x in self.b.rows(rows, self.A)], ["T1", "T3"])
        self.assertEqual([chat.real(x["sessionId"])[0] for x in self.b.rows(rows, self.B)], ["T1"])

    def test_open_ask_and_hear(self):
        name = chat.name_in(self.A, "T1")
        servers = [{"name": "idea", "cwd": self.A}]
        m = self.say("session/load", 1, sessionId=name, cwd=self.A, mcpServers=servers)["params"]
        self.assertEqual(m, {"sessionId": "T1", "cwd": self.home, "mcpServers": servers, "additionalDirectories": [self.A]})
        self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"cwd": self.home}}})
        self.assertEqual(self.air[-1]["params"], {"sessionId": name, "update": {"cwd": self.home}})  # what the agent does stays true
        self.back(1)
        self.say("session/prompt", 2, sessionId=name, prompt=[{"type": "text", "text": "hi"}])
        self.wait_for(lambda: self.agent[-1]["method"] == "session/prompt")
        self.assertEqual([x["text"] for x in self.agent[-1]["params"]["prompt"]], ["(I am in the project shop now: /work/shop)\n", "hi"])
        self.assertEqual(helpers.shared()["chats"]["hoghm"], {"id": "T1", "in": self.A, "name": False})
        with self.assertRaises(helpers.Busy):
            helpers.begin_talk("hoghm")
        self.assertEqual(self.back(2, stopReason="end_turn")["result"], {"stopReason": "end_turn"})
        self.assertEqual(self.agent[-1]["params"], {"sessionId": "T1", "title": "Hoghm"})
        heard = len(self.air)
        self.back("hoghm-1", title="Hoghm")
        self.assertEqual(len(self.air), heard)  # the answer to our own question is not Air's
        helpers.begin_talk("hoghm")  # somebody asks in the panel: the next question waits
        self.say("session/prompt", 3, sessionId=name, prompt=[{"type": "text", "text": "again"}])
        time.sleep(0.5)
        self.assertEqual(self.agent[-1]["method"], "session/set_title")
        helpers.end_talk("hoghm")
        self.wait_for(lambda: self.agent[-1]["method"] == "session/prompt")
        self.assertEqual([x["text"] for x in self.agent[-1]["params"]["prompt"]], ["again"])  # still the same project
        self.back(3, stopReason="end_turn")
        helpers.begin_talk("hoghm")
        self.say("session/prompt", 4, sessionId=name, prompt=[{"type": "text", "text": "x"}])
        self.say("session/cancel", sessionId=name)
        self.wait_for(lambda: self.air[-1].get("id") == 4)
        self.assertEqual(self.air[-1]["result"], {"stopReason": "cancelled"})
        helpers.end_talk("hoghm")

    def test_a_new_chat_in_air_is_the_same_chat(self):
        """The user begins a new chat with Hoghm: the new tab leads into the one chat, and Air's list still has one row for it."""
        helpers.share(lambda d: d["chats"].update(hoghm={"id": "T1", "in": self.A}))
        self.say("_session/list/subscribe", 1, cwd=self.A)
        self.back(1, subscriptionId="s")
        first = chat.name_in(self.A, "T1")
        self.say("session/load", 2, sessionId=first, cwd=self.A, mcpServers=[])
        self.back(2, models={})
        m = self.say("session/new", 3, cwd=self.A, mcpServers=[])
        self.assertEqual((m["method"], m["params"]), ("session/load", {"cwd": self.home, "mcpServers": [], "additionalDirectories": [self.A], "sessionId": "T1"}))
        told = len(self.air)
        for kind in ("user_message_chunk", "agent_message_chunk", "available_commands_update"):
            self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"sessionUpdate": kind}}})
        self.assertEqual(len(self.air), told)  # Air doesn't know the new name yet
        self.back(3, models={"x": 1})
        second = chat.name_in(self.A, "T1")
        self.assertEqual((second, chat.real(second)), (first + "-2", ("T1", helpers.mark(self.A))))
        self.assertEqual(self.air[told:], [
            {"jsonrpc": "2.0", "id": 3, "result": {"models": {"x": 1}, "sessionId": second}},
            {"method": "session/update", "params": {"sessionId": second, "update": {"sessionUpdate": "available_commands_update"}}},
            {"jsonrpc": "2.0", "method": "_session/list/changes", "params": {"subscriptionId": "s", "sessions": [], "removed": [first]}},
            {"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": second, "update": {"sessionUpdate": "session_info_update", "title": "Hoghm"}}}])
        self.say("session/list", 4, cwd=self.A)
        self.assertEqual([x["sessionId"] for x in self.back(4, sessions=[{"sessionId": "T1", "cwd": self.home}])["result"]["sessions"]], [second])
        self.say("_session/batch_get", 5, sessionIds=[first, second])
        self.assertEqual([x["sessionId"] for x in self.back(5, sessions=[{"sessionId": "T1", "cwd": self.home}])["result"]["sessions"]], [second])
        self.assertEqual(chat.name_in(self.B, "T1"), "T1-" + helpers.mark(self.B))  # the other project keeps its name
        # both tabs hear the talk; a question of the agent goes to the tab in which the user has asked
        told = len(self.air)
        self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"sessionUpdate": "agent_message_chunk"}}})
        self.assertEqual([x["params"]["sessionId"] for x in self.air[told:]], [first, second])
        self.say("session/prompt", 6, sessionId=first, prompt=[])
        self.wait_for(lambda: self.agent[-1]["method"] == "session/prompt")
        self.b.from_agent({"id": 70, "method": "session/request_permission", "params": {"sessionId": "T1"}})
        self.assertEqual(self.air[-1]["params"]["sessionId"], first)
        self.back(6)
        asked = len(self.agent)
        self.say("session/close", 7, sessionId=first)
        self.assertEqual((self.air[-1], len(self.agent)), ({"jsonrpc": "2.0", "id": 7, "result": {}}, asked))  # the other tab still has the chat
        told = len(self.air)
        self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"sessionUpdate": "agent_message_chunk"}}})
        self.assertEqual([x["params"]["sessionId"] for x in self.air[told:]], [second])
        self.assertEqual(self.say("session/close", 9, sessionId=second)["params"], {"sessionId": "T1"})
        self.say("session/new", 8, cwd=self.A, mcpServers=[])
        self.back(8)
        self.assertEqual((self.air[-2]["params"]["removed"], self.air[-1]["params"]["update"]["title"]), ([second], "Hoghm"))
        self.assertEqual(chat.name_in(self.A, "T1"), first + "-3")
        # cleaning up in Air: the rows go, the chat goes only with the last one
        asked = len(self.agent)
        for n, (method, name, left) in enumerate((("session/delete", first + "-3", second), ("_session/archive", first, second)), 10):
            self.say(method, n, sessionId=name)
            self.assertEqual((self.air[-1], len(self.agent)), ({"jsonrpc": "2.0", "id": n, "result": {}}, asked))
            self.assertEqual(chat.name_in(self.A, "T1"), left)
        self.say("session/new", 12, cwd=self.A, mcpServers=[])
        self.back(12)
        self.assertEqual(chat.name_in(self.A, "T1"), first + "-4")  # no name comes twice
        self.say("session/delete", 13, sessionId=second)
        self.assertEqual(self.say("session/delete", 14, sessionId=first + "-4"), {"jsonrpc": "2.0", "id": 14, "method": "session/delete", "params": {"sessionId": "T1"}})

    def test_the_last_entry_in_one_project(self):
        """The user deletes the last entry in one project: it goes from this list, the chat stays for the other projects and comes back when the user asks for it."""
        helpers.share(lambda d: d.update(chats={"hoghm": {"id": "T1", "in": self.A}}, projects=[self.A, self.B]))
        a, b, rows = chat.name_in(self.A, "T1"), chat.name_in(self.B, "T1"), [{"sessionId": "T1", "cwd": self.home}]
        self.say("session/delete", 1, sessionId=a)
        self.assertEqual((self.air[-1], self.agent), ({"jsonrpc": "2.0", "id": 1, "result": {}}, []))
        self.assertEqual(self.b.rows(rows, self.A), [])
        self.assertEqual([x["sessionId"] for x in self.b.rows(rows, self.B)], [b])
        self.assertEqual(chat.another(self.A, "T1"), a + "-2")
        self.assertEqual([x["sessionId"] for x in self.b.rows(rows, self.A)], [a + "-2"])
        self.say("session/delete", 2, sessionId=a + "-2")
        self.say("session/new", 3, cwd=self.A, mcpServers=[])  # a new chat with Hoghm leads into the one chat also then
        self.back(3)
        self.assertEqual(chat.name_in(self.A, "T1"), a + "-3")
        self.say("session/delete", 4, sessionId=a + "-3")
        self.assertEqual(self.say("session/delete", 5, sessionId=b)["params"], {"sessionId": "T1"})  # nobody has it in the list any more: now the chat itself goes

    def test_the_chat_has_a_title_for_people(self):
        old = "You are the helper 'hoghm' in Hoghm, a controller for workflows"
        helpers.share(lambda d: (d["chats"].update(hoghm={"id": "T1", "in": self.A}), d.update(copies=["T2", "T3"])))
        rows = self.b.rows([{"sessionId": "T1", "title": old}, {"sessionId": "T2", "title": "My talk"}, {"sessionId": "T3"}], self.A)
        self.assertEqual([x.get("title") for x in rows], ["Hoghm", "My talk", None])
        self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"sessionUpdate": "session_info_update", "title": old}}})
        self.assertEqual(self.air[-1]["params"]["update"]["title"], "Hoghm")

    def test_older_chats_stay_out_of_the_list(self):
        """Hoghm's folder also has chats of an earlier installation, and one that was the one chat before: only the one chat and the user's copies are listed."""
        helpers.share(lambda d: d["chats"].update(hoghm={"id": "T1", "in": self.A}))
        self.say("session/fork", 1, sessionId=chat.name_in(self.A, "T1"), cwd=self.A, mcpServers=[])
        self.assertEqual(self.back(1, sessionId="T5")["result"]["sessionId"], chat.name_in(self.A, "T5"))
        self.assertEqual(helpers.shared()["copies"], ["T5"])
        self.say("session/list", 2, cwd=self.A)
        rows = [{"sessionId": x, "cwd": self.home, "title": "Hoghm"} for x in ("T0", "T1", "T5", "T6")]
        self.assertEqual([chat.real(x["sessionId"])[0] for x in self.back(2, sessions=rows)["result"]["sessions"]], ["T1", "T5"])
        self.say("_session/batch_get", 3, sessionIds=[chat.name_in(self.A, "T0"), chat.name_in(self.A, "T1")])
        self.assertEqual([chat.real(x["sessionId"])[0] for x in self.back(3, sessions=rows[:2])["result"]["sessions"]], ["T1"])

    def test_air_shows_only_the_users_own_words(self):
        """When Air opens the chat again, it shows the user's questions without what Hoghm's program told the agent around them; the hello is nobody's question.
        Air takes the chat's title from the first of them, so before this it was Hoghm's first words."""
        def shown(text):
            told = len(self.air)
            self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": text}}}})
            return self.air[-1]["params"]["update"]["content"]["text"] if len(self.air) > told else None
        q = helpers.Helpers.__new__(helpers.Helpers)
        import hoghm
        q.ho, q.dir, q.st, q.runs = hoghm, Path(self.home), {"asked": {}}, lambda project: "No run is going on."
        with mock.patch("hoghm_care.check", lambda project: []), mock.patch("hoghm_care.say_check", lambda found: "All is well."):
            framed = q.words({"who": {"from": "user"}, "helper": "hoghm", "text": "What comes from where?\nAnd why?", "project": self.A}, {"about": "You help."}, False)
            hello = q.words({"who": {"from": "user"}, "helper": "hoghm", "text": helpers.HELLO, "project": self.A}, {"about": "You help."}, True)
        self.assertTrue(framed.startswith(chat.OLD_TITLE))
        self.assertEqual(shown(framed), "What comes from where?\nAnd why?")
        self.assertIsNone(shown(hello))
        self.assertIsNone(shown("(I am in the project shop: /work/shop)\n"))
        self.assertEqual(shown("(I am in the project shop: /work/shop)\nFix the test."), "Fix the test.")
        self.assertEqual(shown("My own words, also about the user asks in the panel."), "My own words, also about the user asks in the panel.")
        self.b.from_agent({"method": "session/update", "params": {"sessionId": "T1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": framed}}}})
        self.assertEqual(self.air[-1]["params"]["update"]["content"]["text"], framed)

    def test_an_opened_chat_is_called_hoghm(self):
        """Air names a chat that it takes over by its first words: the one chat gets "Hoghm" after it is opened, unless the user has named it."""
        helpers.share(lambda d: (d["chats"].update(hoghm={"id": "T1", "in": self.A}), d.update(copies=["T2"])))
        self.say("session/list", 1, cwd=self.A)
        self.back(1, sessions=[{"sessionId": "T1", "cwd": self.home, "title": "You are the helper 'hoghm' in Hoghm"}, {"sessionId": "T2", "cwd": self.home}])
        for n, x in ((2, "T1"), (3, "T2")):
            self.say("session/load", n, sessionId=chat.name_in(self.A, x), cwd=self.A, mcpServers=[])
            self.back(n, models={})
        titles = [(x["params"]["sessionId"], x["params"]["update"]["title"]) for x in self.air if x.get("method") == "session/update"]
        self.assertEqual(titles, [(chat.name_in(self.A, "T1"), "Hoghm")])
        self.say("session/list", 4, cwd=self.A)
        self.back(4, sessions=[{"sessionId": "T1", "cwd": self.home, "title": "My plans"}])
        told = len(self.air)
        self.say("session/load", 5, sessionId=chat.name_in(self.A, "T1"), cwd=self.A, mcpServers=[])
        self.back(5, models={})
        self.assertEqual([x.get("id") for x in self.air[told:]], [5])

    def test_the_one_chat_is_gone(self):
        """Deleted in Air: the new chat is really new, and it becomes the one."""
        helpers.share(lambda d: (d["chats"].update(hoghm={"id": "T1", "in": self.A}), d["doors"].update({helpers.mark(self.B): {"chat": "T1", "last": 4, "open": [3, 4]}})))
        self.say("session/new", 1, cwd=self.B, mcpServers=[])
        self.b.from_agent({"jsonrpc": "2.0", "id": 1, "error": {"code": -32603, "message": "no rollout found"}})
        self.assertEqual((self.agent[-1]["method"], self.agent[-1]["params"]["cwd"]), ("session/new", self.home))
        name = self.back(1, sessionId="T9")["result"]["sessionId"]
        self.assertEqual(name, chat.name_in(self.B, "T9"))
        self.say("session/prompt", 2, sessionId=name, prompt=[])
        self.wait_for(lambda: self.agent[-1]["method"] == "session/prompt")
        self.back(2)
        self.assertEqual(self.agent[-1]["params"], {"sessionId": "T9", "title": "Hoghm"})
        self.assertEqual(helpers.shared()["chats"]["hoghm"], {"id": "T9", "in": self.B})  # the one that the user talks in is the chat, also for the panel
        self.assertEqual(chat.name_in(self.B, "T9"), name)

    def test_the_panel_and_air_talk_in_the_same_chat(self):
        self.program()
        self.assertEqual(self.ask("x\nFAKE: answer 1 {how}")["text"], "1 new")
        self.assertEqual(json.loads(self.cli("helpers", "chat", "--json", "--project", self.project).stdout), {"session": None, "agent": "acp.dynamic.6163702e686f67686d", "listed": False})  # Air can't show it yet
        f = chat.air.air_list()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"agent_servers": {"Hoghm": {"command": "python", "args": [str(hoghm_home.home() / "bin" / "hoghm-air.py")]}}}), encoding="utf-8")
        x = json.loads(self.cli("helpers", "chat", "--json", "--project", self.project).stdout)
        one = helpers.shared()["chats"]["hoghm"]["id"]
        self.assertEqual(x, {"session": chat.name_in(self.project, one), "agent": "acp.dynamic.6163702e686f67686d", "listed": True})
        self.say("session/prompt", 2, sessionId=x["session"], prompt=[{"type": "text", "text": "in Air"}])
        self.wait_for(lambda: self.agent and self.agent[-1]["method"] == "session/prompt")
        self.assertEqual(self.agent[-1]["params"]["sessionId"], one)
        self.back(2)
        self.assertEqual(self.ask("x\nFAKE: answer 2 {how}")["text"], "2 again")

    def test_who_keeps_a_projects_memory_belongs_to_it(self):
        self.card("keeper", keeps="decisions")
        self.program()
        other = self.d / "other"
        shutil.copytree(self.project / ".hoghm/library", other / ".hoghm/library")
        self.assertEqual(self.ask("FAKE: answer 1 {how}", helper="keeper")["text"], "1 new")
        self.assertEqual(helpers.ask(other, "FAKE: answer 2 {how}", helper="keeper", seconds=40)["text"], "2 new")
        self.assertEqual(self.ask("FAKE: answer 3 {how}", helper="keeper")["text"], "3 again")
        chats = helpers.shared()
        self.assertEqual(sorted(chats["apart"].values()), sorted([helpers.mark(self.project), helpers.mark(other)]))

    def test_the_old_talk_is_still_there(self):
        """0.3 kept the talk in the project."""
        old = helpers.before_home(self.project)
        old.mkdir(parents=True)
        (old / "talk.jsonl").write_text("".join(json.dumps(x) + "\n" for x in (
            {"seq": 1, "at": "2026-12-19T20:00:00Z", "event": "asked", "id": "k-1", "helper": "hoghm", "who": {"from": "user"}, "text": "What is MAPLE?"},
            {"seq": 2, "at": "2026-12-19T20:00:09Z", "event": "answered", "id": "k-1", "text": "A tree.", "problem": None, "commands": [{"number": 1, "line": "stop run", "state": "ASKS", "said": None}], "key": "hoghm:user"})))
        x, = helpers.history(self.project)
        self.assertEqual((x["question"], x["text"], x["commands"][0]["state"], x["projectDir"]), ("What is MAPLE?", "A tree.", "DECLINED", str(self.project)))
        self.assertIn("You: A tree.", helpers.Helpers().before({"project": str(self.project), "helper": "hoghm"}))

    def test_airs_list(self):
        f = air.air_list()
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"default_mcp_settings": {"x": 1}, "agent_servers": {"Mine": {"command": "y"}}}))
        with self.assertRaisesRegex(care.Trouble, "not installed in its home"):
            care.air_hoghm()
        start = hoghm_home.home() / "bin/hoghm-air.py"
        start.parent.mkdir(parents=True, exist_ok=True)
        start.write_text("")
        find = lambda: next(x for x in care.check(self.project) if x["name"] == "Hoghm in Air")
        self.assertEqual((find()["ok"], find()["fix"]), (None, "air-hoghm"))
        self.assertIn("restart IDEA once", care.air_hoghm())
        d = json.loads(f.read_text())
        self.assertEqual((d["default_mcp_settings"], d["agent_servers"]["Mine"], d["agent_servers"]["Hoghm"]["args"][-1]), ({"x": 1}, {"command": "y"}, str(start)))
        self.assertEqual(len(list(f.parent.glob("*.bak"))), 1)
        self.assertEqual(find()["ok"], True)
        self.assertIn("Nothing to do", care.air_hoghm())
        f.write_text("not json")
        with self.assertRaisesRegex(care.Trouble, "Nothing is changed"):
            care.air_hoghm()


if __name__ == "__main__":
    unittest.main()
