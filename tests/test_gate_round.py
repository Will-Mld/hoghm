"""Gate answers keep the round from the question that Main saw."""
from unittest import mock

from tests.test_hoghm import Base, Build, ho


class GateRound(Base):
    def setUp(self):
        super().setUp()
        self.new(Build().agent("draft").gate("ask", ["draft"], "next").agent("next", ["ask"]))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.answer(action="REWORK")
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.st()["gates"]["ask"]["round"], 2)

    def test_air_uses_the_round_in_the_prompt(self):
        ctl = ho.Controller(self.rd, air_info={"mainChat": {"chat": "main"}, "controller": "controller"})
        ctl.plan, ctl.st = ho.load_run(self.rd)
        ctl.relay = mock.Mock()
        ctl.tell_main()
        prompt = ctl.relay.send.call_args.args[1]

        for rid, text in (("legacy", "GATE ask CONTINUE: first draft"),
                          ("late", "GATE ask CONTINUE 1: first draft")):
            ctl.take_air(None, {"id": rid, "from": "main", "text": text})
            self.assertEqual(ctl.st["nodes"]["ask"]["state"], "OPEN")
            self.assertIn("earlier round", ctl.relay.send.call_args.args[1])

        command = next(line for line in prompt.splitlines() if line.startswith("GATE "))
        self.assertIn("GATE ask CONTINUE 2:", command)
        ctl.take_air(None, {"id": "current", "from": "main", "text": command.replace("<the user's words>", "second draft")})
        self.assertEqual(ctl.st["gates"]["ask"]["answer"]["words"], "second draft")

    def test_cli_refuses_the_round_from_an_old_panel(self):
        args = ("answer", self.rd, "ask", "--action", "RESUME", "--words", "yes", "--message-id", "panel")
        for round_arg in ((), ("--round", "1")):
            reply = self.cli(*args, *round_arg)
            self.assertEqual(reply.returncode, 2)
            self.assertIn("earlier round", reply.stderr)
            self.assertFalse(list((self.rd / "inbox").iterdir()))

        reply = self.cli(*args, "--round", "2")
        self.assertEqual(reply.returncode, 0, reply.stderr)
        self.assertEqual(self.go(), "DONE")
