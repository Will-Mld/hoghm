"""A full disk while a question to a helper or to the supervisor is saved, and a socket folder of somebody else.
    python3 -B -m unittest tests.test_full"""
import errno, json, os, sys, unittest
from unittest import mock

import hoghm_bus as bus
import hoghm_helpers as helpers
from tests.test_helpers import Help
from tests.test_hoghm import Base, Build, ho

FULL = OSError(errno.ENOSPC, "No space left on device")


class FullDisk(Help):
    def asking(self):
        """a asks the helper hoghm and waits; it writes its file when the answer comes"""
        return Build().agent("a", (), "tool flow_send " + json.dumps({"type": "QUESTION", "to": "hoghm", "blocking": True, "text": "Where?\nFAKE: answer here"}), "later write {{out:a}} x", write=False).agent("b", ["a"])

    def test_it_goes_on_when_the_disk_is_free_again(self):
        self.program()
        self.new(self.asking())
        put, tries = helpers.put, []
        def full_twice(*a):
            tries.append(1)
            if len(tries) <= 2:
                raise FULL
            return put(*a)
        with mock.patch.object(helpers, "put", side_effect=full_twice), mock.patch.object(ho, "HELPER_AGAIN", 0.2), mock.patch.object(helpers, "ensure", side_effect=FULL):
            self.assertEqual(self.go(), "DONE")
        self.assertEqual(len(tries), 3)
        self.assertIn("here", [m["text"] for m in self.st()["messages"].values() if m["type"] == "ANSWER"])

    def test_the_asker_hears_it_at_last(self):
        self.new(self.asking())
        with mock.patch.object(helpers, "put", side_effect=FULL), mock.patch.object(ho, "HELPER_AGAIN", 0.2), mock.patch.object(ho, "HELPER_LIMIT", 1):
            self.assertEqual(self.go(), "DONE")
        answer = next(m for m in self.st()["messages"].values() if m["type"] == "ANSWER")
        self.assertEqual(answer["from"], "controller")
        self.assertIn("could not answer: it could not be saved: [Errno 28] No space left on device. Go on without it, or ask Main.", answer["text"])

    def test_the_supervisor(self):
        self.card("lead", onCall=False, listens=True)
        b = Build().agent("a", (), "tool flow_send " + json.dumps({"type": "INFO", "to": "b", "text": "The price is 5."})).gate("ask", ["a"], "b").agent("b", ["ask"])
        b.sd["policies"]["supervisor"] = "lead"
        self.new(b)
        with mock.patch.object(helpers, "put", side_effect=FULL), mock.patch.object(ho, "HELPER_AGAIN", 0.2), mock.patch.object(ho, "HELPER_LIMIT", 1):
            self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertIn("No space left on device", self.st()["heard"]["problem"])


@unittest.skipUnless(sys.platform == "linux", "a socket folder exists only on Linux")
class Socket(Base):
    def test_a_folder_of_somebody_else(self):
        self.new(Build().agent("a"))
        real = os.lstat
        other = lambda p, *a, **kw: os.stat_result((0o40700, 0, 0, 2, os.getuid() + 1, 0, 0, 0, 0, 0)) if "hoghm-bus-" in str(p) else real(p, *a, **kw)
        with mock.patch.object(bus.os, "lstat", other):
            with self.assertRaises(ho.Problem) as e:
                ho.Controller(self.rd, wait=False).run()
        self.assertRegex(str(e.exception), r"^The folder /\S+hoghm-bus-\w+ belongs to another user of this PC, so Hoghm can't open its messages there\. Delete that folder, or set TMPDIR to a folder of your own, then: resume$")
        self.assertEqual(ho.lock_owner(self.rd), "gone")
        self.assertEqual(self.go(), "DONE")  # nothing is damaged


if __name__ == "__main__":
    unittest.main()
