"""An abnormal command exit cannot select a custom outcome."""
import os
import unittest

from tests.test_hoghm import Base, Build


class CommandChoice(Base):
    def no_decision(self, end, code):
        b = Build().check("choose", [], "print('south', flush=True); " + end)
        b.check("next", ["choose"], "print('started')", condition="choose is south")
        b.sd["policies"]["outcomes"] = {"choose": ["north", "south"]}
        self.new(b)

        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        choice = self.st()["nodes"]["choose"]
        self.assertEqual(choice["state"], "FAILED")
        self.assertIsNone(choice["outcome"])
        self.assertIn("exit code %s" % code, choice["error"])
        self.assertEqual(self.states()["next"], "WAITING")

    def test_wrong_exit_code(self):
        self.no_decision("import sys; sys.exit(2)", 2)

    @unittest.skipIf(os.name == "nt", "Windows does not report a negative signal exit code")
    def test_killed_after_printing_choice(self):
        self.no_decision("import os, signal; os.kill(os.getpid(), signal.SIGTERM)", -15)
