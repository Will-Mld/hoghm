"""Mistakes that an independent review found on 19 Dec 2026, all repaired. No model:
    python3 -B -m unittest tests.test_review"""
import json, os, subprocess, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import PY, ROOT, Base, Build, ho  # noqa: E402
import test_helpers as th  # noqa: E402
import hoghm_helpers as helpers  # noqa: E402
import hoghm_library as library  # noqa: E402
import hoghm_parts as parts  # noqa: E402


class Review(Base):
    def setUp(self):
        super().setUp()
        self.home = self.d / "home"  # never the user's own cards
        p = mock.patch.object(parts.Path, "home", lambda: self.home)
        p.start()
        self.addCleanup(p.stop)


class Console(Review):
    def test_f1_a_refusal_in_the_console_is_a_sentence_not_a_traceback(self):
        """hoghm.py runs as __main__; hoghm_helpers imports it again as 'hoghm', so hoghm.Problem is another class than the one main() catches."""
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), HOGHM_NO_HELPERS="1")
        r = subprocess.run([PY, "-B", str(ROOT / "hoghm.py"), "ask", "hi", "--project", str(self.project), "--helper", "nobody"], capture_output=True, text=True, env=env, timeout=60)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(r.returncode, 2, r.stderr)
        r = subprocess.run([PY, "-B", str(ROOT / "hoghm.py"), "helpers", "--project", str(self.project / "nowhere")], capture_output=True, text=True, env=env, timeout=60)
        self.assertNotIn("Traceback", r.stderr)


class Listing(Review):
    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_f2_one_bad_card_does_not_end_the_listing(self):
        self.put(self.project / ".hoghm/library/agents/odd.json", "[1, 2]")
        self.assertIn("hoghm", [x["name"] for x in library.contents(self.project)["agents"]])

    def test_f2_an_example_without_about(self):
        self.put(self.project / ".hoghm/library/examples/mine/short.json", "{}")
        self.assertIn("mine", [x["name"] for x in library.contents(self.project)["examples"]])


class Programs(th.Help):
    def test_f3_a_run_folder_with_a_space_can_ask_a_helper(self):
        """The id of the question is RUNFOLDER-mN; the helpers' program refuses ids that are not a file name of word characters, and the question is lost."""
        self.rd = self.project / ".hoghm" / "my run"
        self.program()
        plan = Build().agent("a", (), "notes %s" % (self.d / "notes"), "tool flow_where {}", "tool flow_send " + json.dumps({"type": "QUESTION", "to": "support", "blocking": True, "text": "Help\nFAKE: answer Here I am."}),
                             "later write \"{{out:a}}\" done", write=False)
        self.new(plan)
        with mock.patch.object(ho, "HELPER_LIMIT", 8):
            self.assertEqual(self.go(), "DONE")
        self.assertIn("Here I am.", [m["text"] for m in self.st()["messages"].values()])

    def test_f4_a_lock_left_by_the_other_system_is_not_for_ever(self):
        """controller.json of the helpers says 'other os' after a kill there: alive() is true for ever, nothing starts, and an answer never comes."""
        home = helpers.place()
        home.mkdir(parents=True)
        (home / "controller.json").write_text(json.dumps({"os": "posix" if os.name == "nt" else "nt", "pid": 2 ** 22 + 12345, "ident": "x", "id": "y"}))
        self.assertTrue(helpers.alive())  # fresh: its program shows every few seconds that it is there
        os.utime(home / "controller.json", (1, 1))
        started = []
        with mock.patch.object(helpers.air, "detached", lambda *a, **k: started.append(a)), mock.patch.dict(os.environ, {"HOGHM_NO_HELPERS": ""}):
            helpers.ensure(self.project)
        self.assertTrue(started, "a program that was killed on the other system is taken for alive")

    def test_f5_a_tell_that_is_only_a_piece_of_the_users_words_goes_at_once(self):
        """'own words' is a substring test: the helper can send the word 'yes' to an agent at once, because the user's question had that word in it."""
        h = helpers.Helpers()
        q = {"who": {"from": "user"}, "helper": "hoghm", "text": "Should I say yes to the agent of step b, or stop it? Don't do anything."}
        text, found = h.commands(q, "DO: tell run1 b: yes")
        self.assertEqual([c["state"] for c in found], ["ASKS"], "a fragment of the user's sentence counts as the user's own words")
        for text, words, own in (("tell b: use blue", "Use  blue", True), ("tell b: use blue, not red", "use blue", False), ('please tell b "use blue" and go on', "use blue", True),
                                 ("tell b: use blue. And pause.", "use blue", False), ("use blue", "use blue", False), ("tell b: «синий»", "синий", True), ("tell b: a+b", "a+b", True)):
            self.assertEqual(helpers.said_by(text, words), own, text)


class Sessions(Review):
    def test_f6_a_failure_before_the_first_words_keeps_the_old_session(self):
        """Library page sessions: 'After a failed attempt a fresh agent starts in any case'. The session is dropped only when the failed attempt had recorded one itself."""
        b = Build().agent("a", (), "write \"{{out:a}}\" done")
        self.new(b)
        st = self.st()
        at = "2026-01-01T00:00:00Z"
        seq = [st["seq"]]

        def ev(kind, **kw):
            seq[0] += 1
            ho.apply(st, dict({"seq": seq[0], "at": at, "event": kind}, **kw))
        ev("node-started", node="a", attempt=1, messages=[])
        ev("session", node="a", attempt=1, key="step:a", session="S1", how="new")
        ev("node-done", node="a", attempt=1, files={})
        ev("node-started", node="a", attempt=2, messages=[])  # goes on in S1 ... and dies while opening it
        ev("node-failed", node="a", attempt=2, error="the agent program ended", again=True)
        self.assertNotIn("step:a", st.get("sessions", {}), "the next attempt would open the same session again")


if __name__ == "__main__":
    unittest.main()
