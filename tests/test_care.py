"""Hoghm looks after itself: the list of runs can be cleaned, the check and its repairs, one chat for all projects. No model:
    python3 -B -m unittest tests.test_care"""
import json, os, shutil, sys, threading, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import ROOT, Base, Build, ho  # noqa: E402
from test_helpers import Help  # noqa: E402
import agent_flow as af  # noqa: E402
import hoghm_air as air  # noqa: E402
import hoghm_care as care  # noqa: E402
import hoghm_home  # noqa: E402
import hoghm_helpers as helpers  # noqa: E402
import hoghm_library as library  # noqa: E402


class List(Help):
    def runs(self, *names):
        out = []
        for n in names:
            self.rd = self.project / ".hoghm" / n
            self.new(Build().agent("a", (), "answer ok"))
            self.assertEqual(self.go(), "DONE")
            out.append(self.rd)
        return out

    def names(self, *more):
        return sorted(Path(x.split()[-1]).name for x in self.cli("runs", "--project", self.project, *more).stdout.splitlines() if ".hoghm" in x)

    def test_hide_and_back(self):
        one, two = self.runs("one", "two")
        r = self.cli("hide", one)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "1 run hidden."), r.stderr)
        self.assertEqual((self.names(), self.names("--all")), (["two"], ["one", "two"]))
        self.assertEqual({x["run"]: x["hidden"] for x in json.loads(self.cli("runs", "--json", "--project", self.project).stdout)}, {"one": True, "two": False})
        self.assertEqual(self.cli("unhide", one).stdout.strip(), "1 run in the list again.")
        self.assertEqual(self.names(), ["one", "two"])

    def test_delete_says_first_what_goes(self):
        one, two = self.runs("one", "two")
        self.assertIn("This would delete for good: 1 run,", self.cli("delete", one).stdout)
        self.assertTrue(one.is_dir())
        self.assertEqual(self.cli("delete", one, "--yes").stdout.strip(), "1 run deleted.")
        self.assertEqual(sorted(x.name for x in one.parent.iterdir() if x.is_dir() and x.name not in ("library", "helpers")), ["two"])

    def test_only_folders_of_runs_and_none_that_works(self):
        one, two = self.runs("one", "two")
        for bad in (self.project, self.project / ".hoghm", one / "out", "", self.d):
            r = self.cli("delete", "--yes", one, bad)
            self.assertEqual(r.returncode, 2, bad)
            self.assertIn("not the folder of a run", r.stderr)
        ho.take_lock(two, "busy")
        for what in (("hide",), ("delete", "--yes")):
            r = self.cli(*what, one, two)
            self.assertEqual(r.returncode, 2)
            self.assertIn("two is still running. Stop it first.", r.stderr)
        self.assertEqual(self.names(), ["one", "two"])  # nothing happened to the other one either

    def test_a_demo_goes_with_its_shop(self):
        demo = self.project / ".hoghm/demo/20261219-1"
        run = demo / "project/.hoghm/demo-1"
        run.mkdir(parents=True)
        (run / "events.jsonl").write_text("{}\n")
        (demo / "project" / "shop.py").write_text("x")
        self.assertEqual(care.delete([run]), "1 run deleted.")
        self.assertFalse(demo.exists())

    @unittest.skipUnless(os.name == "nt", "only Windows holds open files")
    def test_an_open_file_keeps_the_run_whole(self):
        one, = self.runs("one")
        with open(one / "events.jsonl"):
            said = care.delete([one])
        self.assertIn("Not deleted, because another program has a file of it open: one.", said)
        self.assertTrue((one / "events.jsonl").is_file())


class OldFiles(Help):
    """What Hoghm 0.3 has left goes, and nothing else."""
    def test_only_those_that_nothing_needs(self):
        h, place = hoghm_home.home(), self.d / "programs" / "Hoghm"
        left = [place / "app-0.3.0-e3fa5bcf", place / "app-0.3.1-13b72ef8", place / "python-3.14.7", h / "talking-hoghm"]
        stay = [place / "agent-relay", place / "app-0.4.0-11111111", place / "my app-0.3.0", h / "helpers"]
        for d in left + stay:
            d.mkdir(parents=True)
            (d / "x.txt").write_text("x")
        (h / "console.json").write_text("{}")
        listed = self.d / "acp.json"
        with mock.patch.object(air, "relay_home", lambda: place / "agent-relay"), mock.patch.object(air, "air_list", lambda: listed):
            self.assertEqual(care.old_files(), [])  # no home.json: this PC still works in the old way
            (h / "home.json").write_text("{}")
            self.assertEqual(sorted(care.old_files()), sorted(left[:3]))  # no new list of chats yet, so the old one counts
            (h / "helpers" / "chats.json").write_text("{}")
            listed.write_text(json.dumps({"agent_servers": {"Hoghm": {"command": str(place / "python-3.14.7" / "python.exe").replace("/", "\\")}}}))
            self.assertNotIn(left[2], care.old_files())  # Air starts it
            listed.write_text("{}")
            x = next(x for x in care.check(self.project) if x["name"] == "Old files")
            self.assertEqual((x["ok"], x["fix"]), (None, "old-files"))
            self.assertEqual(care.fix("old-files", self.project), "The files of Hoghm 0.3 are deleted.")
            self.assertEqual(([d.exists() for d in left + [h / "console.json"]], [d.is_dir() for d in stay]), ([False] * 5, [True] * 4))
            self.assertEqual(care.fix("old-files", self.project), "There is nothing to delete.")
            self.assertNotIn("Old files", [x["name"] for x in care.check(self.project)])


class Check(Help):
    def test_the_check(self):
        found = {x["name"]: x for x in json.loads(self.cli("doctor", "--json", "--project", self.project).stdout)}
        self.assertEqual([found[x]["ok"] for x in ("Hoghm", "Python", "Files", "Project folder", "Runs")], [True] * 5)
        self.assertIn(care.version(), found["Hoghm"]["text"])
        self.assertIn("asleep", found["Helpers"]["text"])

    def test_old_program_files(self):
        self.program()
        self.assertFalse(helpers.old_program())
        with mock.patch.object(helpers, "stamp", lambda: "another"):
            self.assertEqual({x["name"]: x["fix"] for x in care.check(self.project)}["Helpers"], "helpers")
            self.wait_for(lambda: not helpers.alive())  # it ends by itself; the next question starts the new one

    def test_unknown_repair(self):
        r = self.cli("fix", "everything", "--project", self.project)
        self.assertEqual(r.returncode, 2)
        self.assertIn("There are: helpers, air-hoghm, old-files, air-chat.", r.stderr)

    def test_air_chat(self):
        """Air's list gets the chat type, other entries stay, and the mailboxes are beside the program that Air starts."""
        if not air.node():
            self.skipTest("no Node.js here")
        home = self.d / "home"
        acp = home / ".jetbrains/acp.json"
        acp.parent.mkdir(parents=True)
        acp.write_text(json.dumps({"agent_servers": {"Mine": {"command": "x"}}}))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.d / "local"), "HOME": str(home), "USERPROFILE": str(home)}):
            os.environ.pop("AGENT_RELAY_DATA", None)
            self.assertIn('"Codex + messages"', care.air_chat())
            got = json.loads(acp.read_text())["agent_servers"]
            self.assertEqual(sorted(got), ["Codex + messages", "Mine"])
            self.assertEqual(air.relay_program(), self.d / "local/Hoghm/agent-relay/agent-relay.mjs")
            self.assertEqual(air.hub(), self.d / "local/Hoghm/agent-relay/data")
            self.assertIn("Nothing to do", care.air_chat())
            self.assertEqual({x["name"]: x["ok"] for x in care.check(self.project)}["Chats in Air"], True)


class OneChat(Help):
    def second(self):
        """Another project. It needs no program of its own."""
        other = self.d / "other"
        shutil.copytree(self.project / ".hoghm/library", other / ".hoghm/library")
        return other

    def test_one_chat_for_all_projects(self):
        self.program()
        other = self.second()
        self.assertEqual(self.ask("first\nFAKE: answer one {how}")["text"], "one new")
        self.assertEqual(helpers.ask(other, "second\nFAKE: answer two {how}", seconds=40)["text"], "two again")
        self.assertEqual(self.ask("third\nFAKE: answer three {how}")["text"], "three again")
        self.assertEqual([(x["question"].split("\n")[0], x["project"]) for x in helpers.history(self.project)], [("first", self.project.name), ("second", "other"), ("third", self.project.name)])

    def test_the_hello_for_air_is_not_the_users_words(self):
        """The panel makes Hoghm's chat in Air with a hello that nobody typed: the talk in the panel doesn't show it as the user's question."""
        self.program()
        with mock.patch.object(helpers, "HELLO", "Say hello.\nFAKE: answer hi {how}"):
            self.assertEqual(self.ask(helpers.HELLO)["text"], "hi new")
            self.assertEqual(self.ask("first\nFAKE: answer one {how}")["text"], "one again")
            self.assertEqual([x["question"].split("\n")[0] for x in helpers.history(self.project)], ["first"])

    def test_both_at_once_wait_for_each_other(self):
        self.program()
        other, got = self.second(), []
        ts = [threading.Thread(target=lambda p=p, i=i: got.append(helpers.ask(p, "FAKE: sleep 1\nFAKE: answer %d {how}" % i, seconds=60)["text"])) for i, p in enumerate((self.project, other))]
        for t in ts:
            t.start()
            self.wait_for(lambda: (helpers.place() / "talking/hoghm/controller.json").exists() or got)
        for t in ts:
            t.join(60)
        self.assertEqual(sorted(x.split()[1] for x in got), ["again", "new"])
        self.assertFalse((helpers.place() / "talking/hoghm/controller.json").exists())

    def test_hoghm_hides_a_run_and_asks_before_a_repair(self):
        self.program()
        self.new(Build().agent("a", (), "answer ok"))
        self.go()
        a = self.ask("clean\nFAKE: answer ok|DO: hide run|DO: fix air-chat|DO: hide nothing")
        self.assertEqual([c["state"] for c in a["commands"]], ["DONE", "ASKS", "REFUSED"])
        self.assertTrue((self.rd / "hidden").is_file())


class Renew(Help):
    def test_an_older_messages_program_is_noticed_and_renewed(self):
        there = self.d / "relay"
        shutil.copytree(ROOT / "agent-relay", there)
        (there / "data").mkdir()
        (there / "data/waiting").write_text("x")
        acp = self.d / "home/.jetbrains/acp.json"
        acp.parent.mkdir(parents=True)
        acp.write_text(json.dumps({"agent_servers": {"Codex + messages": {"command": "node", "args": [str(there / "agent-relay.mjs"), "codex"]}}}))
        line = lambda: next(x for x in care.check(self.project) if x["name"] == "Chats in Air")  # noqa: E731
        self.assertTrue(line()["ok"], line())
        (there / "lib/hub.mjs").write_text("// old")
        self.assertEqual((line()["ok"], line()["fix"]), (False, "air-chat"))
        self.assertIn("restart IDEA", care.fix("air-chat", self.project))
        self.assertTrue(line()["ok"], line())
        self.assertEqual((there / "lib/hub.mjs.before").read_text(), "// old")
        self.assertTrue((there / "data/waiting").is_file())


class Names(Base):
    def test_red_is_not_green(self):
        for word, bad in (("green", False), ("red", True), ("PASS", False), ("REWORK", True), ("big", False), (None, False)):
            self.assertEqual(ho.bad_end(mock.Mock(nodes={"a": {"kind": "deterministic-check"}}), "a", {"outcome": word}), bad, word)

    def test_the_shelf(self):
        x = {a["name"]: a for a in library.shelf(self.project)["agents"]}["hoghm"]
        self.assertEqual((x["onCall"], x["state"], x["source"]), (True, "asleep", "hoghm"))
        self.assertTrue(Path(x["file"]).is_file() and Path(x["rules"]).is_file() and x["agent"].startswith("codex "))


if __name__ == "__main__":
    unittest.main()
