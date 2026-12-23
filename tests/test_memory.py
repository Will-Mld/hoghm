"""The first memory custodian, decisions (W43): taking in from real runs, contradictions, secrets, retiring, the helper's way. No model:
    python3 -B -m unittest tests.test_memory"""
import json, shutil, subprocess, sys, threading, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import ROOT, Build, ho  # noqa: E402
from test_helpers import Help  # noqa: E402
from test_talk import J  # noqa: E402
import hoghm_helpers as helpers  # noqa: E402
import hoghm_memory as memory  # noqa: E402


def plan():
    return Build().agent("a", (), "tool flow_propose " + J({"text": "Add a security review"})).gate("ask", ("a",), "b").agent("b", ("ask",)).check("t", ("b",), "print(1)")


class Mem(Help):
    def start(self, name, b=None):
        """A run that waits at its gate, with a proposal of its step a open."""
        rd = self.project / ".hoghm" / name
        ho.new_run(self.save(b or plan()), self.project, rd, start_now=True)
        self.assertEqual(ho.Controller(rd, wait=False).run(), "WAITING_FOR_MAIN")
        return rd

    def finish(self, rd, words="fix 1 and 3", action="RESUME", reply="Not now", **kw):
        _, st = ho.load_run(rd)
        if reply:
            m = next(m for m in st["messages"].values() if m["to"] == "main" and m["open"])
            ho.send(rd, "ANSWER", {"words": reply, "messageId": "msg-7", "replyTo": m["id"]})
        ho.send(rd, "GATE", dict({"gate": "ask", "round": st["gates"]["ask"]["round"], "action": action, "words": words, "messageId": "msg-1", "answers": {}, "redo": []}, **kw))
        return ho.Controller(rd, wait=False).run()

    def run_of(self, name, **kw):
        rd = self.start(name)
        self.assertEqual(self.finish(rd, **kw), "DONE")
        return rd

    def store(self):
        return memory.home(self.project) / memory.STORE

    def lines(self):
        return [json.loads(x) for x in self.store().read_text(encoding="utf-8").splitlines()]

    def found(self, words=""):
        return memory.search(self.project, words)


class TakingIn(Mem):
    def test_decisions_of_a_real_run(self):
        self.run_of("r1")
        self.assertEqual(memory.take_in(self.project), {"added": 2, "skipped": {}})
        gate, answer = sorted(self.found(), key=lambda x: x["kind"])[::-1]
        self.assertEqual((gate["kind"], gate["decided"], gate["words"], gate["run"], gate["plan"]["title"], gate["step"], gate["source"], gate["by"]), ("gate", "RESUME", "fix 1 and 3", "r1", "Test plan", "ask", "gate ask", "user"))
        self.assertEqual((gate["asked"], gate["where"]["event"], gate["answers"], gate["messageId"]), ("What now?", 11, {"q-ask": "fix 1 and 3"}, "msg-1"))
        self.assertEqual(len(gate["base"]), 1)
        self.assertTrue(gate["base"][0].startswith("a.txt (sha256:"))  # the file that the gate was asked about
        self.assertEqual((answer["kind"], answer["asked"], answer["askedBy"], answer["words"], answer["source"]), ("answer", "Add a security review", "a", "Not now", "message m6"))
        self.assertTrue(gate["when"].startswith("20") and gate["id"] == "r1#%d" % gate["where"]["event"])
        _, st = ho.load_run(self.rd.parent / "r1")  # every entry is found again in its run
        ev = ho.EventLog(self.rd.parent / "r1" / "events.jsonl").read()[0][gate["where"]["event"] - 1]
        self.assertEqual((ev["event"], ev["words"]), ("gate-answered", "fix 1 and 3"))

    def test_twice_changes_nothing(self):
        self.run_of("r1")
        memory.take_in(self.project)
        before = self.store().read_bytes()
        self.assertEqual(memory.take_in(self.project)["added"], 0)
        self.assertEqual(self.store().read_bytes(), before)

    def test_a_kill_in_the_middle_of_writing(self):
        self.run_of("r1")
        self.run_of("r2", words="other")
        memory.take_in(self.project)
        clean = self.store().read_bytes()
        lines = clean.splitlines(keepends=True)
        for cut in (b"", lines[0][:40]):  # killed before the first line, or inside it
            self.store().write_bytes(cut)
            self.assertEqual(memory.take_in(self.project)["added"], 4)
            self.assertEqual([x["id"] for x in self.lines()], [x["id"] for x in map(json.loads, lines)])
        self.store().write_bytes(b"".join(lines[:2]) + lines[2][:50])  # killed after two entries, the third unfinished
        self.assertEqual(memory.take_in(self.project)["added"], 2)
        self.assertEqual([x["id"] for x in self.lines()], [json.loads(x)["id"] for x in lines])
        self.assertEqual([x["seq"] for x in self.lines()], [1, 2, 3, 4])

    def test_a_stopped_run_goes_on_later(self):
        rd = self.start("r1")
        self.assertEqual(memory.take_in(self.project)["added"], 0)
        ho.send(rd, "CTRL", {"command": "stop"})
        ho.Controller(rd, wait=False).run()
        self.assertEqual(memory.take_in(self.project)["added"], 0)
        ho.Controller(rd, wait=False).run()  # goes on, waits at its gate again
        self.assertEqual(self.finish(rd), "DONE")
        self.assertEqual(memory.take_in(self.project)["added"], 2)
        self.assertEqual(memory.take_in(self.project)["added"], 0)

    def test_a_run_that_is_still_being_written(self):
        """Taking in while the controller works, with a line that is not finished yet."""
        rd = self.run_of("r1")
        f = rd / "events.jsonl"
        raw = f.read_bytes()
        f.write_bytes(raw[:raw.rfind(b"\n", 0, len(raw) - 1) + 1] + b'{"seq": 20, "at": "x", "ev')
        self.assertEqual(memory.take_in(self.project), {"added": 2, "skipped": {}})

    def hanging(self, name):
        """A run whose step a works (and hangs) in a thread."""
        rd = self.project / ".hoghm" / name
        ho.new_run(self.save(Build().agent("a", (), "hang").agent("b", ("a",))), self.project, rd, start_now=True)
        t = threading.Thread(target=lambda: ho.Controller(rd, wait=False).run(), daemon=True)
        t.start()
        self.addCleanup(t.join, 30)
        self.wait_for(lambda: ho.load_run(rd)[1]["nodes"]["a"]["state"] == "RUNNING")
        return rd

    def test_again_by_hand_and_end(self):
        rd = self.hanging("r1")
        self.assertEqual(self.cli("end", rd, "a", "--words", "too slow", "--message-id", "m1").returncode, 0)
        rd = self.hanging("r2")
        (rd / "out").mkdir(exist_ok=True)
        (rd / "out" / "a.txt").write_text("mine")
        self.assertEqual(self.cli("by-hand", rd, "a", "--words", "I made it", "--message-id", "m2").returncode, 0)
        rd = self.project / ".hoghm" / "r3"  # a step that fails, and the user sends the work back
        ho.new_run(self.save(Build().agent("a", (), "crash")), self.project, rd, start_now=True)
        self.assertEqual(ho.Controller(rd, wait=False).run(), "WAITING_FOR_MAIN")
        ho.send(rd, "CTRL", {"command": "again", "node": "a", "words": "use less memory", "messageId": "m3"})
        ho.Controller(rd, wait=False).run()
        memory.take_in(self.project)
        got = {x["kind"]: x for x in self.found()}
        self.assertEqual(sorted(got), ["again", "by-hand", "end"])
        self.assertEqual((got["again"]["words"], got["again"]["decided"], got["again"]["step"], got["again"]["run"]), ("use less memory", "AGAIN", "a", "r3"))
        self.assertEqual((got["by-hand"]["words"], got["by-hand"]["run"], got["end"]["words"], got["end"]["decided"]), ("I made it", "r2", "too slow", "ENDED"))
        self.assertTrue(all(x["key"] is None and x["differs"] is None for x in got.values()))  # work on a step is not a question that can be decided twice

    def test_an_old_or_damaged_run_folder(self):
        self.run_of("r1")
        (self.project / ".hoghm" / "junk").mkdir()
        (self.project / ".hoghm" / "junk" / "events.jsonl").write_text("not json\n")
        (self.project / ".hoghm" / "empty").mkdir()
        (self.project / ".hoghm" / "empty" / "events.jsonl").write_bytes(b"")
        old = self.run_of("r3")  # a run that lost its copy of the plan: the entries are still taken, with what is known
        shutil.rmtree(old / "plan")
        got = memory.take_in(self.project)
        self.assertEqual((got["added"], sorted(Path(x).name for x in got["skipped"])), (4, ["empty", "junk"]))
        self.assertEqual({x["run"] for x in self.found()}, {"r1", "r3"})
        self.assertIsNone([x for x in self.found() if x["run"] == "r3" and x["kind"] == "gate"][0]["plan"]["title"])
        self.assertEqual(self.cli("memory", "--project", self.project, "security").returncode, 0)

    def test_two_at_the_same_time(self):
        for n in ("r1", "r2", "r3"):
            self.run_of(n)
        ps = [subprocess.Popen([sys.executable, "-B", str(ROOT / "hoghm.py"), "memory", "--project", str(self.project), "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
        out = [p.communicate(timeout=90) for p in ps]
        self.assertEqual([p.returncode for p in ps], [0, 0, 0], out)
        ids = [x["id"] for x in self.lines()]
        self.assertEqual((len(ids), len(set(ids))), (6, 6))
        self.assertEqual([x["seq"] for x in self.lines()], list(range(1, 7)))
        for o, _ in out:
            self.assertEqual(len(json.loads(o)["entries"]), 6)


class Contradictions(Mem):
    def test_a_changed_decision_is_kept_beside_the_old_one(self):
        self.run_of("r1", words="fix 1 and 3")
        self.run_of("r2", words="fix 2 only")
        self.run_of("r3", words="fix 2 only")  # the same again: nothing changed
        memory.take_in(self.project)
        gates = [x for x in self.found() if x["kind"] == "gate"]
        self.assertEqual([(x["run"], x["differs"], x["changedBy"]) for x in gates], [("r3", None, None), ("r2", "r1#11", None), ("r1", None, "r2#11")])
        text = memory.say(gates[1], {x["id"]: x for x in self.found()})
        self.assertIn("DIFFERENT from the older r1#11: that one decided RESUME / fix 1 and 3", text)
        self.assertEqual(len(self.lines()), 6)  # nothing was overwritten
        hit = memory.search(self.project, "fix 1")  # a hit brings the entry that it contradicts
        self.assertEqual({x["run"] for x in hit if x["kind"] == "gate"}, {"r1", "r2"})

    def test_other_wording_is_not_guessed_as_a_contradiction(self):
        self.run_of("r1", words="yes, go ahead")
        self.finish(self.start("r2"), action="STOP", words="no, stop it")
        memory.take_in(self.project)
        self.assertEqual([x["differs"] for x in self.found() if x["kind"] == "gate"], ["r1#11", None])  # the program compares the decisions, not their meaning
        self.assertEqual([x["differs"] for x in self.found() if x["kind"] == "answer"], [None, None])  # the same words to the same question


class Secrets(Mem):
    def test_a_secret_is_not_taken_in(self):
        fake = ["sk-" + "a1b2" * 6, "AKIA" + "ABCD1234" * 2, "ghp_" + "x9" * 12, "-----BEGIN RSA PRIVATE KEY-----", "my password is Hunter22abc", "token: zq81mXk2", "aB3" * 12]
        for i, words in enumerate(fake):
            memory.take_in(self.project)  # runs with names that sort after
            self.run_of("s%d" % i, words="use " + words + " for it")
        self.run_of("fine", words="50 ships for free, commit 0f3a9c1d5e7b2a4c6e8f0a1b3c5d7e9f1a2b3c4d")
        memory.take_in(self.project)
        got = self.found()
        gates = [x for x in got if x["kind"] == "gate"]
        self.assertEqual(sorted(x["secret"] for x in gates), [False] + [True] * 7)
        for x in gates:
            if x["secret"]:
                self.assertEqual((x["words"], x["answers"]), (None, None))
                self.assertIn("looks like a secret", x["decided"])
        text = self.store().read_text()
        for w in fake:
            self.assertNotIn(w, text)
        self.assertIn("50 ships for free", text)
        self.assertEqual([x["differs"] for x in gates], [None] * 8)  # secrets take no part in contradictions

    def test_ordinary_words_are_no_secret(self):
        for t in ("The key is simple: take version 2", "the secret is patience and 3 tests", "Read D:/work/some-project-2026/Docs/Notes/Two-files-2026-12-19.md", "Test-2026-12-18-Hoghm-Plan-v2-final-result",
                  "4f2a9c0d1e5b6a7788990011223344556677aabb", "Пароль не нужен"):
            self.assertFalse(memory.looks_secret(t), t)

    def test_another_round_is_no_change_of_mind(self):
        ev = lambda seq, action, words: {"seq": seq, "at": "2026-01-0%dT00:00:00Z" % seq, "event": "gate-answered", "node": "g", "gate": "g", "action": action, "words": words, "answers": {}}
        got = list(memory.from_run([{"seq": 1, "at": "x", "event": "run-created", "run": "r"}, ev(2, "REWORK", "shorter"), ev(3, "RESUME", "good")], None))
        self.assertEqual([bool(x["key"]) for x in got], [False, True])

    def test_retire_words_may_not_be_a_secret(self):
        self.run_of("r1")
        with self.assertRaises(ho.Problem):
            memory.retire(self.project, "r1#11", "the key is sk-" + "a1b2" * 6)


class Retiring(Mem):
    def test_retire_keeps_the_entry_visible(self):
        self.run_of("r1")
        self.assertIn("Retired", self.cli("memory", "--project", self.project, "--retire", "r1#11", "--words", "the user changed the plan").stdout)
        gate = next(x for x in self.found() if x["id"] == "r1#11")
        self.assertEqual(gate["retired"]["words"], "the user changed the plan")
        self.assertIn("[RETIRED", memory.say(gate, {}))
        memory.take_in(self.project)
        self.assertIsNotNone(next(x for x in self.found() if x["id"] == "r1#11")["retired"])  # taking in never makes it valid again
        self.assertEqual(len(self.found()), 2)
        self.assertNotEqual(self.cli("memory", "--project", self.project, "--retire", "nope#1", "--words", "x").returncode, 0)
        self.assertNotEqual(self.cli("memory", "--project", self.project, "--retire", "r1#11").returncode, 0)

    def test_search_without_a_model(self):
        self.run_of("r1")
        out = self.cli("memory", "--project", self.project, "fix", "1")
        self.assertIn("decided: RESUME, the user's words: fix 1 and 3", out.stdout)
        self.assertIn("asked by the agent of step a: Add a security review", self.cli("memory", "--project", self.project).stdout)
        self.assertEqual(self.cli("memory", "--project", self.project, "nothing", "like", "it").stdout.strip(), "No decision found.")
        j = json.loads(self.cli("memory", "--project", self.project, "--json", "security").stdout)
        self.assertEqual([x["kind"] for x in j["entries"]], ["answer"])


class TheHelper(Mem):
    def setUp(self):
        super().setUp()
        self.card("decisions", keeps="decisions", instructions=["agents/decisions.md"])

    def test_what_the_agent_is_told(self):
        self.run_of("r1")
        memory.take_in(self.project)
        h = helpers.Helpers()
        card = helpers.on_call(self.project)["decisions"]
        text = h.words({"who": {"from": "user"}, "helper": "decisions", "text": "Why did we say fix 1 and 3?", "project": str(self.project)}, card, False)
        self.assertIn(str(self.store()), text)
        self.assertIn("fix 1 and 3", text)
        self.assertIn("r1#11", text)
        self.assertIn("Only the user's words are decisions", text)
        self.assertNotIn("The runs now", text)
        again = h.words({"who": {"from": "user"}, "helper": "decisions", "text": "And later?", "project": str(self.project)}, card, True)
        self.assertIn("--- Decisions", again)
        self.assertNotIn("Your store", again)

    def test_the_user_asks(self):
        self.run_of("r1")
        self.program()
        a = self.ask("Why was the fix chosen?\nFAKE: answer Because you said \"fix 1 and 3\", gate ask, r1.", helper="decisions")
        self.assertIn("fix 1 and 3", a["text"])
        self.assertIsNone(a["problem"])
        self.assertTrue(self.store().is_file())  # taken in by the helpers' program before the question was handed over

    def test_a_step_of_a_second_run_asks_over_the_bus(self):
        self.run_of("r1", words="fix 1 and 3")
        self.program()
        b = Build().agent("a", (), "notes %s" % (self.d / "bus-notes"), "tool flow_send " + J({"type": "QUESTION", "to": "decisions", "blocking": True, "text": "Why did we fix 1 and 3?\nFAKE: answer r1, gate ask, 2026: you said fix 1 and 3."}),
                          'later write "{{out:a}}" done', write=False)
        rd = self.project / ".hoghm" / "r2"
        ho.new_run(self.save(b), self.project, rd, start_now=True)
        self.assertEqual(ho.Controller(rd, wait=False).run(), "DONE")
        q, a = [m for m in ho.load_run(rd)[1]["messages"].values() if m["helper"]]
        self.assertEqual((q["to"], a["from"], a["to"]), ("decisions", "decisions", "a"))
        self.assertIn("r1, gate ask", a["text"])
        self.assertEqual([x["id"] for x in self.found("fix")], ["r1#11"])  # the store has what it was asked for
        self.assertIn("decisions: Helps with decisions", (rd / "logs" / "a-1.prompt.md").read_text())

    def test_a_store_that_cannot_be_updated_does_not_stop_the_answer(self):
        self.program()
        with mock.patch.object(memory, "take_in", side_effect=OSError("disk")):
            self.assertIsNone(self.ask("x\nFAKE: answer fine", helper="decisions")["problem"])


if __name__ == "__main__":
    unittest.main()
