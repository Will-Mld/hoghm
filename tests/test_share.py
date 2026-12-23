"""One Codex server for many clients (hoghm_share), with a played Codex:
    python3 -B -m unittest tests.test_share"""
import json, os, queue, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
import agent_flow as af  # noqa: E402


class Client:
    """Like codex-acp: starts 'codex app-server' and talks to it line by line."""

    def __init__(self, env, *args):
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(HERE.parent / "app/hoghm.py"), "_codex", *(args or ["app-server"])], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n, self.lines = 0, queue.Queue()
        threading.Thread(target=lambda: [self.lines.put(json.loads(x)) for x in self.p.stdout], daemon=True).start()

    def call(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"id": self.n, "method": method, "params": params}) + "\n")
        self.p.stdin.flush()
        while True:
            m = self.lines.get(timeout=60)
            if m.get("id") == self.n:
                return m["result"]

    def heard(self):
        return self.lines.get(timeout=20)

    def leave(self):
        self.p.stdin.close()
        code = self.p.wait(20)
        self.p.stdout.close()
        return code


class Share(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name) / "codex"
        self.home.mkdir()
        self.env = dict(os.environ, CODEX_HOME=str(self.home), HOGHM_CODEX=str(HERE / "fake_codex.py"), AIR_CLI_ACCESS="of this tab", HOGHM_SHARE_REST="3")
        self.clients = []
        self.addCleanup(self.end)

    def end(self):
        for c in self.clients:
            if c.p.poll() is None:
                c.p.kill()
                c.p.wait()
            for f in (c.p.stdin, c.p.stdout):
                f.close()
        until = time.time() + 20
        while self.keeper() and time.time() < until:
            time.sleep(0.1)
        self.assertFalse(self.keeper())  # nothing stays behind
        while time.time() < until:  # the keeper holds its log for a moment longer, and Windows then refuses to delete it
            try:
                (self.home / "hoghm-share/keeper.log").unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.1)

    def keeper(self):
        try:
            d = json.loads((self.home / "hoghm-share/controller.json").read_text())
            return d["pid"] if af.proc_identity(d["pid"]) == d["ident"] else None
        except (OSError, ValueError):
            return None

    def client(self, *args, **env):
        self.clients.append(Client(dict(self.env, **env), *args))
        return self.clients[-1]

    def test_two_clients_one_server(self):
        a, b = self.client(), self.client()
        x, y = a.call("hello", {"text": "привет"}), b.call("hello")
        self.assertEqual(x["pid"], y["pid"])
        self.assertEqual(x["got"], {"text": "привет"})
        self.assertEqual(x["air"], [])  # the passes of one tab are not for the others
        a.call("say", {"text": "to all"})
        self.assertEqual(b.heard(), {"method": "said", "params": {"text": "to all"}})
        self.assertEqual(a.leave(), 0)
        self.assertEqual(b.call("hello")["pid"], x["pid"])  # one leaves, the other goes on

    def test_long_messages(self):
        long = "x" * 2_500_000 + "é"
        self.assertEqual(self.client().call("hello", long)["got"], long)

    def test_the_server_ends_when_nobody_needs_it_and_comes_again(self):
        a = self.client()
        first, keeper = a.call("hello")["pid"], self.keeper()
        self.assertTrue(keeper)
        a.leave()
        until = time.time() + 20
        while self.keeper() and time.time() < until:
            time.sleep(0.1)
        self.assertIsNone(self.keeper())
        self.assertIsNone(af.proc_identity(first))
        self.assertNotEqual(self.client().call("hello")["pid"], first)

    def test_a_fall_of_the_server(self):
        """codex-acp sees that its "Codex" has ended with an error, and starts it again."""
        a = self.client()
        first = a.call("hello")["pid"]
        a.p.stdin.write(json.dumps({"method": "die"}) + "\n")
        a.p.stdin.flush()
        self.assertEqual(a.p.wait(20), 1)
        self.assertNotEqual(self.client().call("hello")["pid"], first)

    def test_a_killed_client_does_not_count(self):
        a = self.client()
        a.call("hello")
        a.p.kill()
        a.p.wait()
        until = time.time() + 20
        while self.keeper() and time.time() < until:
            time.sleep(0.1)
        self.assertIsNone(self.keeper())

    def test_the_server_outlives_the_tree_of_the_one_who_started_it(self):
        a, b = self.client(), None
        first = a.call("hello")["pid"]
        b = self.client()
        b.call("hello")
        if os.name == "nt":
            af.kill_tree_pid(a.p.pid)
        else:
            a.p.kill()
        a.p.wait()
        self.assertEqual(b.call("hello")["pid"], first)

    def test_other_arguments_and_an_old_codex_get_a_server_of_their_own(self):
        a = self.client("app-server", "-c", 'x="y z"')
        self.assertEqual(a.heard(), {"method": "alone", "params": ["app-server", "-c", 'x="y z"']})
        a.call("hello")
        self.assertFalse((self.home / "hoghm-share/controller.json").exists())
        a.leave()
        b = self.client(FAKE_OLD="1")
        self.assertEqual(b.heard(), {"method": "alone", "params": ["app-server"]})
        self.assertIn("no common server", (self.home / "hoghm-share/log").read_text())
        b.leave()


if __name__ == "__main__":
    unittest.main()
