"""How a run has ended, and a way out of a run whose step keeps failing.
    python3 -B -m unittest tests.test_end"""
import json, unittest
from unittest import mock

import agent_flow as af
import hoghm as ho
import hoghm_air as air
from tests.test_hoghm import Base, Build
from tests.test_steer import says


def judged(word, *more):
    """a -> judge (PASS or REWORK, or what more says) -> after"""
    b = Build().agent("a").agent("judge", ["a"], 'lines "{{out:judge}}" %s | because' % word, write=False).agent("after", ["judge"])
    return says(b, judge=list(more) or ["PASS", "REWORK"])


def told(rd):
    """What a Main chat in Air would hear now."""
    c = ho.Controller(rd)
    c.plan, c.st = ho.load_run(rd)
    c.air_info, c.relay = {"controller": "hoghm-test", "mainChat": {"chat": "main"}}, mock.MagicMock()
    c.emit = lambda *a, **kw: None
    c.tell_main()
    return "\n".join(x.args[1] for x in c.relay.send.call_args_list)


class End(Base):
    def end(self):
        v = af.read_json(self.rd / "view.json")
        return v["end"], v["statusWord"]

    def test_good(self):
        self.new(judged("PASS").check("test", ["after"], "print('fine')"))
        self.assertEqual((self.go(), self.end()), ("DONE", ("good", "done")))

    def test_the_last_check_says_no(self):
        self.rd = self.project / ".hoghm" / "one"
        self.new(judged("REWORK"))
        self.assertEqual((self.go(), self.end()), ("DONE", ("bad", "done, but the last check said no")))
        self.assertIn("is done, but the last check said no.", told(self.rd))
        self.assertIn("(done, but the last check said no)", self.cli("runs", "--project", self.project).stdout)
        self.assertEqual(json.loads(self.cli("runs", "--project", self.project, "--json").stdout)[0]["end"], "bad")

    def test_a_later_check_counts(self):
        self.new(judged("REWORK").check("test", ["after"], "print('fine')"))
        self.go()
        self.assertEqual(self.end()[0], "good")

    def test_a_check_that_was_left_out(self):
        b = Build().agent("a", [], 'lines "{{out:a}}" small | x', write=False).check("test", ["a"], "print(1)", condition="a is big").agent("after", ["test"])
        self.new(says(b, a=["small", "big"]))
        self.assertEqual((self.go(), self.end()), ("DONE", ("untested", "done, not tested")))
        self.assertIn("DONE  (done, not tested)", self.cli("where", self.rd).stdout)
        self.rd = self.d / "checked later"
        self.new(says(b.check("again", ["a"], "print(2)"), a=["small", "big"]))
        self.go()
        self.assertEqual(self.end()[0], "good")

    def test_a_step_that_says_untested(self):
        self.new(judged("UNTESTED", "PASS", "UNTESTED"))
        self.go()
        self.assertEqual(self.end()[0], "untested")

    def test_no_end_yet(self):
        self.new(Build().agent("a").gate("ask", ["a"], "b").agent("b", ["ask"]))
        self.go()
        self.assertEqual(self.end(), (None, "waits for Main"))
        self.cli("answer", self.rd, "ask", "--action", "STOP", "--words", "enough", "--message-id", "m")
        self.go()
        self.assertEqual(self.end(), (None, "ended by Main"))


class WayOut(Base):
    def failing(self):
        self.new(Build().agent("a").check("test", ["a"], "raise SystemExit('still red')").agent("after", ["test"]))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")

    def stop(self, step="test", action="STOP"):
        return self.cli("answer", self.rd, step, "--action", action, "--words", "it won't get better", "--message-id", "m")

    def test_ended_for_good_without_a_controller(self):
        self.failing()
        item = af.read_json(self.rd / "view.json")["forMain"][0]
        self.assertIn("STOP", [e["answer"] for e in item["effects"]])
        r = self.stop()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Saved."), r.stderr)
        st = self.st()
        self.assertEqual((st["over"], st["endedAt"], st["nodes"]["after"]["state"], af.read_json(self.rd / "view.json")["forMain"]), ("ENDED_BY_MAIN", "test", "WAITING", []))

    def test_only_a_failed_step(self):
        self.failing()
        for step, action, words in (("after", "STOP", "Only a failed step can be answered"), ("test", "RESUME", "Only a failed step"), ("nothing", "STOP", "no gate 'nothing'")):
            r = self.stop(step, action)
            self.assertEqual(r.returncode, 2)
            self.assertIn(words, r.stderr)
        self.assertEqual(self.st()["over"], None)

    def test_a_controller_that_works(self):
        self.failing()
        p = self.cli("resume", self.rd, bg=True)
        self.wait_for(lambda: ho.lock_owner(self.rd) == "alive")
        self.assertEqual(self.stop().returncode, 0)
        p.communicate(timeout=30)
        self.assertEqual(self.st()["over"], "ENDED_BY_MAIN")

    def test_from_air(self):
        self.failing()
        text = told(self.rd)
        self.assertIn("GATE test STOP: <the user's words> (end the run for good)", text)
        self.assertIn("STOP (stop now; the run can go on later)", text)
        self.assertIn("- GATE test STOP: The run ends for good.", text)
        kind, body = air.parse_main("GATE test STOP: enough")
        ho.send(self.rd, kind, dict(body, messageId="air:1"))
        self.go()
        self.assertEqual(self.st()["over"], "ENDED_BY_MAIN")


if __name__ == "__main__":
    unittest.main()
